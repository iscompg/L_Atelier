"""Phase 8B: the Balaji sales records under a protocol fixed before any result was seen.

python -m evaluations.forecast_validation --freeze   write protocol_8b.json once (refuses to overwrite)
python -m evaluations.forecast_validation            run it once from a clean tree; writes new timestamped artifacts

Reads the published sales file, never a database. Models and splits are those of app/forecasting.py. The test dates were already
scored in Phase 6A for the chosen model and the baselines, so they are a repeat measurement and not a fresh holdout.
"""
import argparse
import csv
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np

from app import forecasting as f
from app.ingest import RAW, records
from evaluations.run import DIR
from evaluations.specialists import provenance

PATH = DIR / "protocol_8b.json"
METHODS = ("fixed", "expanding", "with_training")


def series():
    days = defaultdict(float)
    for row in records(RAW / "Balaji Fast Food Sales.txt", "order_id date item_name item_type item_price quantity transaction_amount transaction_type received_by time_of_sale"):
        days[datetime.strptime(row[1].replace("-", "/"), "%m/%d/%Y").date()] += int(row[5])
    return sorted(days.items())


def freeze():
    s = series()
    start, values = f.calendar(s)
    n = len(values)
    test = n - round(f.TEST * n)
    validation = test - round(f.VALIDATION * n)
    known = values[:validation]
    protocol = dict(
        dataset="data/raw/Balaji Fast Food Sales.txt", dataset_version=f.version(s), calendar_days=n, dates_with_records=len(s),
        splits={k: [str(start + timedelta(days=a)), str(start + timedelta(days=b - 1))] for k, a, b in (("train", 0, validation), ("validation", validation, test), ("test", test, n))},
        offsets=[validation, test, n], horizons=[1, 7], refit_days=f.REFIT_DAYS, models=f.MODELS,
        model_rule=f"Lowest validation MAE for each horizon; the simplest model within {f.SIMPLER - 1:.0%} of it.",
        target="Units on dates with records. A date without records is unknown: it is neither a target nor a zero.",
        wape="Sum of absolute errors divided by the sum of recorded units over the scored forecasts. Every scored date has at least one sale, so the denominator is never zero.",
        high_demand=dict(rule="recorded units at or above the 75th percentile of the training dates", units=float(np.nanquantile(known, .75))),
        intervals=dict(level=f.LEVEL, methods={"fixed": "quantiles of the errors in the calibration dates (what the application does)",
                                               "expanding": "the same, plus every error already known when each forecast is made",
                                               "with_training": "the expanding method, starting from rolling errors in the last 120 training days"},
                       rule="On validation only: calibrate on its first half, score on its second half at seven days. Choose the method closest to 80% coverage; "
                            "within 2 points of the closest, the narrowest. The application changes only if this rule chooses another method."),
        comparison="Mean absolute error of the chosen model minus each baseline on test targets, averaged by target date; 95% interval from 5,000 bootstrap samples of 7-date blocks, seed 0.",
        degradation="Test error of the chosen model in three equal parts of the test dates, and by days ahead.", once=True)
    with PATH.open("x", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(protocol, indent=1) + "\n")


def walk(name, values, weekday0, start, end, horizon):
    """Rolling forecasts as rows of (origin, target, days ahead, recorded, forecast), in the order app.forecasting.backtest scores them."""
    rows = sorted(f.pairs(values, weekday0, range(start, end), horizon, start - 1), key=lambda r: (r[0], r[1]))
    actual, out = f.backtest([name], values, weekday0, start, end, horizon)
    assert [r[3] for r in rows] == list(actual)
    return [(r[0], r[1], r[1] - r[0], r[3], float(p)) for r, p in zip(rows, out[name])]


def bands(method, past, scored):
    """Interval bounds for each scored forecast. An error is known only once its target date has passed."""
    out = []
    for origin, _, _, _, forecast in scored:
        errors = [r[3] - r[4] for r in past] + ([] if method == "fixed" else [r[3] - r[4] for r in scored if r[1] <= origin])
        low, high = f.interval_from(np.array(errors))
        out.append((max(forecast + low, 0), forecast + high))
    return out


def covered(scored, limits):
    return 100 * np.mean([a <= r[3] <= b for r, (a, b) in zip(scored, limits)]), float(np.mean([b - a for a, b in limits]))


def measures(rows):
    y, p = np.array([r[3] for r in rows]), np.array([r[4] for r in rows])
    e = p - y
    return dict(forecasts=len(rows), mae=round(float(np.abs(e).mean()), 2), rmse=round(float((e ** 2).mean() ** .5), 2), wape=round(100 * float(np.abs(e).sum() / y.sum()), 1),
                bias=round(float(e.mean()), 2))


def blocks(chosen, other):
    """Bootstrap interval of the difference in absolute error, by blocks of consecutive target dates."""
    gaps = defaultdict(list)
    for a, b in zip(chosen, other):
        gaps[a[1]].append(abs(a[4] - a[3]) - abs(b[4] - b[3]))
    daily, rng = np.array([np.mean(gaps[d]) for d in sorted(gaps)]), np.random.default_rng(0)
    size = 7
    starts = rng.integers(0, len(daily) - size + 1, (5000, math.ceil(len(daily) / size)))
    samples = [np.concatenate([daily[s:s + size] for s in row])[:len(daily)].mean() for row in starts]
    return round(float(daily.mean()), 2), *(round(float(x), 2) for x in np.quantile(samples, [.025, .975]))


def run(protocol):
    s = series()
    assert f.version(s) == protocol["dataset_version"], "The dataset changed after the protocol was frozen."
    start, values = f.calendar(s)
    validation, test, n = protocol["offsets"]
    weekday0, rows, text = start.weekday(), [], []

    def add(section, **row):
        rows.append(dict(section=section, **row))
    chosen = {}
    for h in protocol["horizons"]:
        scores = []
        for name in protocol["models"]:
            m = measures(walk(name, values[:test], weekday0, validation, test, h))
            add("validation", horizon=h, model=name, **m)
            scores.append((name, m["mae"]))
        best = min(x for _, x in scores)
        chosen[h] = next(name for name, x in scores if x <= best * f.SIMPLER)
    # Interval method, on validation only.
    name, middle = chosen[7], validation + (test - validation) // 2
    first, second = (walk(name, values[:b], weekday0, a, b, 7) for a, b in ((validation, middle), (middle, test)))
    training = walk(name, values[:validation], weekday0, validation - 120, validation, 7)
    trial = {m: covered(second, bands(m, training + first if m == "with_training" else first, second)) for m in METHODS}
    closest = min(abs(c - 80) for c, _ in trial.values())
    method = min((m for m, (c, _) in trial.items() if abs(c - 80) <= closest + 2), key=lambda m: trial[m][1])
    for m, (c, w) in trial.items():
        add("interval choice", horizon=7, model=m, coverage=round(c, 1), width=round(w, 1))
    # Test, after both choices.
    for h in protocol["horizons"]:
        name = chosen[h]
        scored = {m: walk(m, values, weekday0, test, n, h) for m in dict.fromkeys([name, *f.BASELINES])}
        for m, r in scored.items():
            add("test", horizon=h, model=m, **measures(r))
            if m != name:
                gap, low, high = blocks(scored[name], r)
                add("chosen minus baseline", horizon=h, model=m, mae=gap, low=low, high=high)
        mine, limit = scored[name], protocol["high_demand"]["units"]
        for part, keep in (("high demand", lambda r: r[3] >= limit), ("other days", lambda r: r[3] < limit)):
            add(part, horizon=h, model=name, **measures([r for r in mine if keep(r)]))
        for i, (a, b) in enumerate(zip(range(test, n, (n - test + 2) // 3), [*range(test + (n - test + 2) // 3, n, (n - test + 2) // 3), n]), 1):
            add(f"test part {i}", horizon=h, model=name, **measures([r for r in mine if a <= r[1] < b]))
        past = walk(name, values[:test], weekday0, validation, test, h)
        before = walk(name, values[:validation], weekday0, validation - 120, validation, h)
        for m in METHODS:
            c, w = covered(mine, bands(m, before + past if m == "with_training" else past, mine))
            add("test intervals", horizon=h, model=m, coverage=round(c, 1), width=round(w, 1))
        if h == 7:
            for ahead in range(1, 8):
                add(f"{ahead} days ahead", horizon=h, model=name, **measures([r for r in mine if r[2] == ahead]))
    return rows, chosen, method


def summarize(rows, chosen, method, code, protocol):
    out = ["# Phase 8B: real sales records", "", f"Commit `{code['commit']}`, uncommitted changes: {code['dirty']}. Protocol `{PATH.name}`, dataset version `{protocol['dataset_version']}`.", "",
           f"Chosen on validation: {', '.join(f'**{m}** for {h} day(s) ahead' for h, m in chosen.items())}. Interval method chosen on validation: **{method}**.", "",
           "The test dates were scored before, in Phase 6A, so this is a repeat measurement on them and not a fresh holdout.", ""]
    columns = ("forecasts", "mae", "low", "high", "rmse", "wape", "bias", "coverage", "width")
    for section in dict.fromkeys(r["section"] for r in rows):
        group = [r for r in rows if r["section"] == section]
        used = [c for c in columns if any(c in r for r in group)]
        out += [f"## {section.capitalize()}", "", "| Days | Model or method | " + " | ".join(used) + " |", "|---" * (len(used) + 2) + "|"]
        out += [f"| {r['horizon']} | {r['model']} | " + " | ".join(str(r.get(c, "")) for c in used) + " |" for r in group] + [""]
    return "\n".join(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    if parser.parse_args().freeze:
        freeze()
    else:
        protocol = json.loads(PATH.read_text(encoding="utf-8"))
        code = provenance(protocol)
        if code["dirty"]:
            raise SystemExit("Commit first: results must name the code they measure.")
        rows, chosen, method = run(protocol)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        with open(DIR / f"results_8b_{stamp}.csv", "x", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
            writer.writeheader()
            writer.writerows(rows)
        text = summarize(rows, chosen, method, code, protocol)
        with open(DIR / f"summary_8b_{stamp}.md", "x", encoding="utf-8", newline="\n") as out:
            out.write(text)
        print(text)
