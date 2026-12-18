"""Demand forecasting from recorded daily sales (Phase 6A). Read-only and CPU-only.

The target is units recorded on a day that has records. A date without records is unknown, not zero, and recorded
sales are not unconstrained demand: stockouts and lost sales are not recorded. Every feature uses only dates up to
the forecast origin. The model is chosen on the validation window alone, then scored once on the later test window.
"""
import hashlib
import json
from collections import OrderedDict
from datetime import date, datetime, timedelta
from threading import Lock
from time import perf_counter
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import numpy as np
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

Source = Literal["sales_history", "orders"]
MIN_DATES = {1: 150, 7: 200}  # observed dates needed for a next-day and a seven-day forecast
MIN_COVERAGE = 0.8            # share of calendar dates in the range that have records
MAX_GAP = 14                  # longest run of dates without records
VALIDATION, TEST = 0.20, 0.15  # shares of the calendar range, in chronological order after training
REFIT_DAYS = 28
WARM_UP = 28
LEVEL = 0.8                   # nominal interval coverage
MIN_RESIDUALS = 30            # validation errors needed before an interval is published
STALE_DAYS = 7
SIMPLER = 1.01                # prefer the simplest model whose validation MAE is within 1% of the best
TIMEZONE = "Asia/Kolkata"     # order timestamps are grouped into these local dates; no timezone is recorded

# Feature columns. The first five are also the naive baselines.
LAST, MEAN7, MEAN28, MEAN, SEASONAL, WEEKDAY8, SINCE, HORIZON = range(8)
BASELINES = {"historical_mean": MEAN, "moving_average_28": MEAN28, "moving_average_7": MEAN7,
             "seasonal_naive": SEASONAL, "last_observation": LAST}
AVERAGES = ("historical_mean", "moving_average_28", "moving_average_7")
ML = {  # simplest first, after the baselines
    "ridge_alpha_1000": lambda: make_pipeline(StandardScaler(), Ridge(alpha=1000)),
    "ridge_alpha_10": lambda: make_pipeline(StandardScaler(), Ridge(alpha=10)),
    "gradient_boosting_50": lambda: GradientBoostingRegressor(n_estimators=50, max_depth=2, learning_rate=0.05, random_state=0),
    "gradient_boosting_150": lambda: GradientBoostingRegressor(n_estimators=150, max_depth=2, learning_rate=0.05, random_state=0),
    "random_forest_leaf_40": lambda: RandomForestRegressor(100, min_samples_leaf=40, random_state=0, n_jobs=1),
    "random_forest_leaf_10": lambda: RandomForestRegressor(100, min_samples_leaf=10, random_state=0, n_jobs=1),
}
MODELS = [*BASELINES, *ML]


class Check(BaseModel):
    criterion: str
    required: str
    actual: str
    met: bool


class Metrics(BaseModel):
    model: str
    forecasts: int
    mae: float
    rmse: float
    wape_percent: float | None
    bias: float  # mean of forecast minus recorded
    interval_coverage_percent: float | None = None


class Day(BaseModel):
    date: date
    units: float


class Prediction(Day):
    horizon: int
    lower: float | None
    upper: float | None


class Split(BaseModel):
    name: Literal["train", "validation", "test"]
    start: date
    end: date
    observed_dates: int


class Forecast(BaseModel):
    status: Literal["supported", "insufficient_data"]
    source: Source
    source_label: str
    item: str | None
    horizon_days: int
    target: str = "units recorded per day with records"
    dataset_version: str
    training_cutoff: date | None
    days_since_cutoff: int | None
    stale: bool
    checks: list[Check]
    model: str | None = None
    selection_rule: str = "Lowest validation MAE; the simplest model within 1% of it is used."
    splits: list[Split] = Field(default_factory=list)
    validation: list[Metrics] = Field(default_factory=list)
    test: list[Metrics] = Field(default_factory=list)
    interval_level: float | None = None
    forecasts: list[Prediction] = Field(default_factory=list)
    history: list[Day] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    training_ms: float | None = None
    inference_ms: float | None = None
    cached: bool = False


def label(source, restaurant_id):
    if source == "orders":
        return "Synthetic demo orders" if restaurant_id == 1 else "Restaurant orders"
    return "Historical Balaji sales" if restaurant_id == 1 else "Restaurant sales history"


# Both read the tenant's scoped views. Cancelled orders and today's unfinished date are left out.
RECORDS = {
    "sales_history": """SELECT sale_date AS day,item_name AS item,quantity AS units,order_id AS id FROM balaji_sales""",
    "orders": f"""SELECT (o.created_at::timestamptz AT TIME ZONE '{TIMEZONE}')::date AS day,m.name AS item,i.quantity AS units,o.id
        FROM orders o JOIN order_items i ON i.order_id=o.id JOIN menu m ON m.id=i.menu_id WHERE o.status<>'cancelled'
        AND (o.created_at::timestamptz AT TIME ZONE '{TIMEZONE}')::date<(now() AT TIME ZONE '{TIMEZONE}')::date"""}


def daily(conn, source="sales_history", item=None):
    """Units per date that has records, oldest first."""
    return [(d, float(u)) for d, u in conn.exec_driver_sql(
        f"SELECT day,sum(units) FROM ({RECORDS[source]}) r WHERE %s::text IS NULL OR item=%s GROUP BY day ORDER BY day", (item, item))]


def items(conn, source="sales_history"):
    return conn.exec_driver_sql(f"SELECT DISTINCT item FROM ({RECORDS[source]}) r ORDER BY item").scalars().all()


def local_today():
    return datetime.now(ZoneInfo(TIMEZONE)).date()  # the same calendar the records use


def version(series):
    return hashlib.sha256(json.dumps([[d.isoformat(), u] for d, u in series]).encode()).hexdigest()


def calendar(series):
    """Values on a continuous calendar; dates without records are NaN."""
    start = series[0][0]
    values = np.full((series[-1][0] - start).days + 1, np.nan)
    for d, u in series:
        values[(d - start).days] = u
    return start, values


def longest_gap(values):
    seen = np.flatnonzero(~np.isnan(values))
    return int(np.diff(seen).max() - 1) if len(seen) > 1 else 0


def sufficiency(series, horizon):
    if not series:
        return [Check(criterion="Dates with records", required=f"at least {MIN_DATES[horizon]}", actual="0", met=False)]
    _, values = calendar(series)
    seen, coverage, gap = len(series), len(series) / len(values), longest_gap(values)
    constant = float(np.nanstd(values)) == 0
    return [Check(criterion="Dates with records", required=f"at least {MIN_DATES[horizon]}", actual=str(seen), met=seen >= MIN_DATES[horizon]),
            Check(criterion="Share of calendar dates with records", required=f"at least {MIN_COVERAGE:.0%}", actual=f"{coverage:.0%}",
                  met=coverage >= MIN_COVERAGE),
            Check(criterion="Longest run of dates without records", required=f"at most {MAX_GAP} days", actual=f"{gap} days", met=gap <= MAX_GAP),
            Check(criterion="Daily units vary", required="yes", actual="no" if constant else "yes", met=not constant)]


def features(values, weekday0, origin, horizon):
    """Features for origin + horizon, computed only from values[: origin + 1]."""
    past = values[:origin + 1]
    seen = np.flatnonzero(~np.isnan(past))

    def mean(window, default):
        window = window[~np.isnan(window)]
        return float(window.mean()) if len(window) else default
    target = origin + horizon
    overall = float(past[seen].mean())
    recent = mean(past[-28:], overall)
    same = past[[i for i in range(target - 7, max(target - 57, -1), -7) if i <= origin]]  # last 8 same weekdays
    known = same[~np.isnan(same)]
    weekday = (weekday0 + target) % 7
    return [past[seen[-1]], mean(past[-7:], recent), recent, overall, known[0] if len(known) else recent,
            float(known.mean()) if len(known) else recent, origin - seen[-1], horizon, *(float(weekday == k) for k in range(7))]


def pairs(values, weekday0, targets, horizon, first_origin=WARM_UP):
    """(origin, features, recorded units) for every recorded target in range, for each horizon."""
    out = []
    for target in targets:
        if not np.isnan(values[target]):
            for h in range(1, horizon + 1):
                if target - h >= first_origin:
                    out.append((target - h, target, features(values, weekday0, target - h, h), values[target]))
    return out


def predict(name, model, X):
    raw = X[:, BASELINES[name]] if name in BASELINES else model.predict(X)
    return np.maximum(raw, 0)


def fit(name, values, weekday0, known_to, horizon):
    """Fit on targets dated on or before known_to. Baselines need no fitting."""
    if name in BASELINES:
        return None
    rows = pairs(values, weekday0, range(known_to + 1), horizon)
    return ML[name]().fit(np.array([r[2] for r in rows]), np.array([r[3] for r in rows]))


def backtest(names, values, weekday0, start, end, horizon):
    """Rolling-origin forecasts for targets in [start, end). Each refit sees only targets known at its first origin."""
    # Origins stay at or after start - 1, so no origin uses fewer records than the split allows.
    rows = sorted(pairs(values, weekday0, range(start, end), horizon, start - 1), key=lambda r: (r[0], r[1]))
    actual, out = np.array([r[3] for r in rows]), {n: np.empty(len(rows)) for n in names}
    for block in range(start - 1, end, REFIT_DAYS):
        index = [i for i, r in enumerate(rows) if block <= r[0] < block + REFIT_DAYS]
        if index:
            X = np.array([rows[i][2] for i in index])
            for name in names:
                out[name][index] = predict(name, fit(name, values, weekday0, block, horizon), X)
    return actual, out


def score(name, actual, forecast, interval=None):
    error, total = forecast - actual, float(actual.sum())
    covered = None
    if interval:
        low, high = np.maximum(forecast + interval[0], 0), forecast + interval[1]
        covered = round(100 * float(((actual >= low) & (actual <= high)).mean()), 1)
    return Metrics(model=name, forecasts=len(actual), mae=round(float(np.abs(error).mean()), 3), rmse=round(float((error ** 2).mean() ** 0.5), 3),
                   wape_percent=round(100 * float(np.abs(error).sum()) / total, 1) if total else None, bias=round(float(error.mean()), 3),
                   interval_coverage_percent=covered)


def choose(validation):
    best = min(m.mae for m in validation)
    return next(m.model for m in validation if m.mae <= best * SIMPLER)  # listed simplest first


def interval_from(residuals):
    """Signed error quantiles (recorded minus forecast) with a finite-sample correction."""
    n, tail = len(residuals), (1 - LEVEL) / 2
    if n < MIN_RESIDUALS:
        return None
    ordered = np.sort(residuals)
    low = max(int(tail * (n + 1) + 1e-9) - 1, 0)
    return float(ordered[low]), float(ordered[min(n - 1 - low, n - 1)])


def train(series, horizon):
    """Split, select on validation, score once on test, then refit on every record. Assumes sufficient data."""
    began = perf_counter()
    start, values = calendar(series)
    weekday0, n = start.weekday(), len(values)
    first_test = n - round(TEST * n)
    first_validation = first_test - round(VALIDATION * n)
    bounds = (("train", 0, first_validation), ("validation", first_validation, first_test), ("test", first_test, n))
    # The validation run receives no test dates at all.
    actual, out = backtest(MODELS, values[:first_test], weekday0, first_validation, first_test, horizon)
    validation = [score(m, actual, out[m]) for m in MODELS]
    chosen = choose(validation)
    interval = interval_from(actual - out[chosen])
    # Scored after selection: the chosen model, with the naive baselines as reference. Rejected models are not scored here.
    actual, out = backtest(list(dict.fromkeys([chosen, *BASELINES])), values, weekday0, first_test, n, horizon)
    test = [score(m, actual, out[m], interval if m == chosen else None) for m in out]
    final = fit(chosen, values, weekday0, n - 1, horizon)
    trained = perf_counter()
    X = np.array([features(values, weekday0, n - 1, h) for h in range(1, horizon + 1)])
    units = predict(chosen, final, X)
    forecasts = [Prediction(date=start + timedelta(days=n - 1 + h), horizon=h, units=round(float(u), 1),
                            lower=round(max(float(u) + interval[0], 0), 1) if interval else None,
                            upper=round(float(u) + interval[1], 1) if interval else None)
                 for h, u in enumerate(units, 1)]
    return dict(model=chosen, validation=validation, test=test, interval_level=LEVEL if interval else None, forecasts=forecasts,
                splits=[Split(name=name, start=start + timedelta(days=a), end=start + timedelta(days=b - 1),
                              observed_dates=int((~np.isnan(values[a:b])).sum())) for name, a, b in bounds],
                training_ms=round((trained - began) * 1000, 1), inference_ms=round((perf_counter() - trained) * 1000, 2))


CACHE, CACHE_SIZE, LOCK = OrderedDict(), 64, Lock()


def forecast(conn, restaurant_id, horizon=7, source="sales_history", item=None, today=None):
    """Forecast from the current records. Training results are cached per restaurant and exact record set."""
    if horizon not in MIN_DATES:
        raise HTTPException(422, "Supported horizons are 1 and 7 days.")
    if item is not None and item not in items(conn, source):
        raise HTTPException(404, "No records for that item.")
    series = daily(conn, source, item)
    digest, checks = version(series), sufficiency(series, horizon)
    today = today or local_today()
    cutoff = series[-1][0] if series else None
    age = (today - cutoff).days if cutoff else None
    base = dict(source=source, source_label=label(source, restaurant_id), item=item, horizon_days=horizon, dataset_version=digest,
                training_cutoff=cutoff, days_since_cutoff=age, stale=age is not None and age > STALE_DAYS, checks=checks,
                history=[Day(date=d, units=u) for d, u in series[-90:]])
    notes = ["Recorded sales are not full demand: stockouts and lost sales are not recorded.",
             "Dates without records are treated as unknown, not as zero sales."]
    if base["stale"]:
        notes.append(f"Records end on {cutoff}, {age} days ago. The forecast covers the days right after that date, not the coming days.")
    if not all(c.met for c in checks):
        failed = "; ".join(f"{c.criterion.lower()}: {c.actual}, {c.required} needed" for c in checks if not c.met)
        return Forecast(status="insufficient_data", **base, limitations=[f"No forecast: {failed}.", *notes])
    key = (restaurant_id, source, item, horizon, digest)
    with LOCK:  # one training run at a time in this process
        cached = key in CACHE
        if not cached:
            CACHE[key] = train(series, horizon)
            while len(CACHE) > CACHE_SIZE:
                CACHE.popitem(last=False)
        CACHE.move_to_end(key)
        result = CACHE[key]
    tests = {m.model: m for m in result["test"]}
    baseline = min((m for m in result["validation"] if m.model in BASELINES), key=lambda m: m.mae)
    if result["model"] in BASELINES:
        notes.append("No trained model was clearly better than a simple average on the validation dates, so the baseline is used.")
    elif tests[result["model"]].mae >= tests[baseline.model].mae:
        notes.append(f"On the test dates the chosen model was no better than the {baseline.model.replace('_', ' ')} baseline.")
    if result["model"] in AVERAGES:
        notes.append("This forecast is an average of past days. It cannot tell in advance which days will be busy or quiet.")
    if result["interval_level"]:
        notes.append(f"Intervals come from validation errors. They were built for {LEVEL:.0%} coverage and covered "
                     f"{tests[result['model']].interval_coverage_percent}% of the test dates.")
    if horizon == 7:
        notes.append("Values are for single days that have records. No seven-day total is given.")
    return Forecast(status="supported", **base, **result, cached=cached, limitations=notes)


class ItemCoverage(BaseModel):
    item: str
    transactions: int
    dates: int
    coverage_percent: float
    units: int
    on_menu: bool
    forecast_supported: bool


class Audit(BaseModel):
    source: Source
    source_label: str
    dataset_version: str
    transactions: int
    first_date: date | None = None
    last_date: date | None = None
    days_since_last_record: int | None = None
    calendar_days: int = 0
    dates_with_records: int = 0
    dates_without_records: list[date] = Field(default_factory=list)
    longest_gap_days: int = 0
    duplicate_records: int | None = None
    missing_values: dict[str, int] = Field(default_factory=dict)
    units_per_date: dict[str, float] = Field(default_factory=dict)
    units_per_transaction: dict[str, float] = Field(default_factory=dict)
    transactions_per_date: dict[str, float] = Field(default_factory=dict)
    weekday_mean_units: dict[str, float] = Field(default_factory=dict)
    weekday_variance_percent: float | None = None
    weekday_permutation_p: float | None = None
    autocorrelation: dict[str, float | None] = Field(default_factory=dict)
    items: list[ItemCoverage] = Field(default_factory=list)
    sufficiency: dict[str, list[Check]] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


def spread(x):
    x = np.asarray(x, dtype=float)
    return {k: round(float(v), 2) for k, v in dict(min=x.min(), median=np.median(x), mean=x.mean(), max=x.max(), std=x.std()).items()}


def weekday_share(units, days):
    groups = [units[days == k] for k in range(7) if (days == k).any()]
    return sum(len(g) * (g.mean() - units.mean()) ** 2 for g in groups) / max(((units - units.mean()) ** 2).sum(), 1e-12)


def audit(conn, restaurant_id, source="sales_history", today=None):
    records = conn.exec_driver_sql(f"SELECT day,item,units,id FROM ({RECORDS[source]}) r ORDER BY day,id").all()
    series = daily(conn, source)
    out = Audit(source=source, source_label=label(source, restaurant_id), dataset_version=version(series),
                transactions=len({r.id for r in records}), sufficiency={f"{h}_day": sufficiency(series, h) for h in MIN_DATES})
    if not series:
        out.notes.append("There are no records.")
        return out
    start, values = calendar(series)
    units, days = np.array([u for _, u in series]), np.array([d.weekday() for d, _ in series])
    out.first_date, out.last_date = series[0][0], series[-1][0]
    out.days_since_last_record = ((today or local_today()) - out.last_date).days
    out.calendar_days, out.dates_with_records, out.longest_gap_days = len(values), len(series), longest_gap(values)
    out.dates_without_records = [start + timedelta(days=int(i)) for i in np.flatnonzero(np.isnan(values))[:100]]
    if source == "sales_history":
        out.duplicate_records = conn.exec_driver_sql("""SELECT coalesce(sum(n-1),0)::int FROM (SELECT count(*) n FROM balaji_sales GROUP BY
            sale_date,item_name,item_price,quantity,transaction_amount,transaction_type,received_by,time_of_sale) d""").scalar_one()
        out.missing_values = {"transaction_type": conn.exec_driver_sql(
            "SELECT count(*) FROM balaji_sales WHERE transaction_type IS NULL").scalar_one()}
    per_day, per_order = {}, {}
    for r in records:
        per_day.setdefault(r.day, set()).add(r.id)
        per_order[r.id] = per_order.get(r.id, 0) + r.units
    out.units_per_date, out.units_per_transaction = spread(units), spread(list(per_order.values()))
    out.transactions_per_date = spread([len(v) for v in per_day.values()])
    out.weekday_mean_units = {("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[k]: round(float(units[days == k].mean()), 2)
                              for k in range(7) if (days == k).any()}
    if len(series) >= 30:
        share, rng = weekday_share(units, days), np.random.default_rng(0)
        shuffled = sum(weekday_share(rng.permutation(units), days) >= share for _ in range(999))
        out.weekday_variance_percent, out.weekday_permutation_p = round(100 * share, 2), round((shuffled + 1) / 1000, 3)
        for lag in (1, 7):
            a, b = values[:-lag], values[lag:]
            both = ~np.isnan(a) & ~np.isnan(b)
            varied = both.sum() >= 30 and a[both].std() > 0 and b[both].std() > 0
            out.autocorrelation[f"lag_{lag}"] = round(float(np.corrcoef(a[both], b[both])[0, 1]), 3) if varied else None
    menu = {n.casefold() for n in conn.exec_driver_sql("SELECT name FROM menu").scalars()}
    grouped = {}
    for r in records:
        grouped.setdefault(r.item, []).append(r)
    for name, rows in grouped.items():
        by_day = {}
        for r in rows:
            by_day[r.day] = by_day.get(r.day, 0.0) + r.units
        # An item is judged on its own records against the whole restaurant's dates.
        ok = all(c.met for c in sufficiency(sorted(by_day.items()), 1)) and len(by_day) / len(values) >= MIN_COVERAGE
        out.items.append(ItemCoverage(item=name, transactions=len({r.id for r in rows}), dates=len(by_day),
            coverage_percent=round(100 * len(by_day) / len(values), 1), units=sum(r.units for r in rows),
            on_menu=name.casefold() in menu, forecast_supported=ok))
    out.items.sort(key=lambda i: -i.units)
    if not any(i.on_menu for i in out.items):
        out.notes.append("No recorded item is on the current menu, so these forecasts cannot set preparation or purchasing amounts for it.")
    if out.weekday_permutation_p is not None and out.weekday_permutation_p > 0.05:
        out.notes.append("Weekday differences are no larger than chance would produce.")
    if out.calendar_days < 730:
        out.notes.append("Less than two years of records: yearly seasonality cannot be estimated.")
    out.notes += ["Stockouts, closures and lost sales are not recorded.", "Dates without records are unknown, not zero."]
    return out


router = APIRouter(prefix="/forecasts", tags=["Forecasts"])


@router.get("/audit", response_model=Audit)
def audit_endpoint(request: Request, source: Source = "sales_history"):
    return audit(request.state.conn, request.state.restaurant_id, source)


@router.get("/demand", response_model=Forecast)
def forecast_endpoint(request: Request, horizon: Literal["1", "7"] = "7", source: Source = "sales_history",
                      item: Annotated[str | None, Query(max_length=200)] = None):
    return forecast(request.state.conn, request.state.restaurant_id, int(horizon), source, item)
