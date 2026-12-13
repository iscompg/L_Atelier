"""Phase 6A: forecasting against naive baselines on withheld later dates, and refusal of unsupported records.

python -m evaluations.forecasting --freeze   write unseen_6a.json once (refuses to overwrite)
python -m evaluations.forecasting            run it and the Balaji records; writes new timestamped artifacts

Synthetic series test the method, not a restaurant. Each has seven later days that the forecaster never receives.
The naive forecasts here are computed separately and share no code with app/forecasting.py.
"""
import argparse
import csv
import hashlib
import json
import math
import random
import statistics
from datetime import date, datetime, timedelta, timezone

import sklearn

from app import forecasting
from evaluations.run import DIR, snapshot
from evaluations.specialists import provenance

PATH = DIR / "unseen_6a.json"
START = date(2025, 1, 1)
WEEK = [0.7, 0.75, 0.8, 0.9, 1.2, 1.5, 1.3]


def generate(kind, rng, days):
    level, out, shock = rng.randint(30, 80), [], 0.0
    week = WEEK[:]
    rng.shuffle(week)
    for i in range(days):
        mean = level
        if kind.startswith("weekly"):
            mean *= week[i % 7]
        if kind == "weekly_trend":
            mean *= 1 + 0.6 * i / days
        if kind == "level_shift" and i > days * 0.7:
            mean *= 1.5
        if kind == "autocorrelated":
            shock = 0.8 * shock + rng.gauss(0, level * 0.12)
            mean += shock
        out.append(5 if kind == "constant" else max(0, round(rng.gauss(mean, level * 0.2))))
    return out


def freeze():
    rng, cases = random.Random(20261214), []
    for kind in ("noise", "weekly", "weekly_trend", "weekly_missing", "level_shift", "autocorrelated"):
        for n in range(4):
            days = rng.randint(280, 420)
            values = generate(kind, rng, days + 7)
            gone = sorted(rng.sample(range(1, days - 1), days // 12)) if kind == "weekly_missing" else []
            cases.append(dict(id=f"{kind}-{n + 1}", kind=kind, values=values[:days], later=values[days:], missing=gone, expected={"1": True, "7": True}))
    for name, days, gone, expected in (("short", 120, [], (False, False)), ("half_the_dates", 380, list(range(0, 380, 2)), (False, False)),
            ("three_week_gap", 320, list(range(150, 171)), (False, False)), ("constant", 300, [], (False, False)),
            ("next_day_only", 175, [], (True, False)), ("empty", 0, [], (False, False))):
        cases.append(dict(id=name, kind=name, values=generate("constant" if name == "constant" else "weekly", rng, days), later=[], missing=gone,
                          expected=dict(zip(("1", "7"), expected))))
    with PATH.open("x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(cases, separators=(",", ":")) + "\n")


def mae(pairs):
    return statistics.mean(abs(a - b) for a, b in pairs)


def run():
    raw = PATH.read_bytes()
    rows, refusals = [], []
    for case in json.loads(raw):
        gone = set(case["missing"])
        series = [(START + timedelta(days=i), float(v)) for i, v in enumerate(case["values"]) if i not in gone]
        for horizon in (1, 7):
            supported = all(c.met for c in forecasting.sufficiency(series, horizon))
            refusals.append(dict(id=case["id"], horizon=horizon, expected=case["expected"][str(horizon)], supported=supported))
        if not case["later"]:
            continue
        result = forecasting.train(series, 7)
        known = [v for _, v in series]
        last = [known[-1]] * 7
        seasonal = []
        for h in range(7):  # the latest recorded value on the same weekday
            day = series[-1][0] + timedelta(days=h + 1)
            seasonal.append(next(v for d, v in reversed(series) if d.weekday() == day.weekday()))
        mean28 = statistics.mean(v for d, v in series if d > series[-1][0] - timedelta(days=28))
        predicted = [p.units for p in result["forecasts"]]
        low = min(m.mae for m in result["validation"] if m.model in forecasting.BASELINES)
        rows.append(dict(id=case["id"], kind=case["kind"], model=result["model"], later_mae=round(mae(zip(predicted, case["later"])), 3),
            last_observation_mae=round(mae(zip(last, case["later"])), 3), seasonal_naive_mae=round(mae(zip(seasonal, case["later"])), 3),
            moving_average_28_mae=round(mae(zip([mean28] * 7, case["later"])), 3),
            inside_interval=sum(p.lower <= y <= p.upper for p, y in zip(result["forecasts"], case["later"])),
            validation_mae=next(m.mae for m in result["validation"] if m.model == result["model"]), best_baseline_validation_mae=low,
            test_mae=next(m.mae for m in result["test"] if m.model == result["model"]),
            training_ms=result["training_ms"], inference_ms=result["inference_ms"]))
    with snapshot() as (engine, _), engine.connect() as conn:
        conn.exec_driver_sql("SELECT set_config('arora.restaurant_id','1',false)")
        real = {h: forecasting.forecast(conn, 1, h) for h in (1, 7)}
        item_status = {i: forecasting.forecast(conn, 1, 1, item=i).status for i in forecasting.items(conn)}
    return rows, refusals, real, item_status, hashlib.sha256(raw).hexdigest()


def summarize(rows, refusals, real, item_status, digest, code):
    right = sum(r["expected"] == r["supported"] for r in refusals)
    out = ["# Phase 6A forecasting", "", f"Commit `{code['commit']}`, uncommitted changes: {code['dirty']}. `{PATH.name}` SHA-256 `{digest}`. "
           f"scikit-learn {sklearn.__version__}. Model seeds are 0.", "",
           f"Supported or refused as expected: {right} of {len(refusals)} record sets and horizons.", "",
           "## Synthetic series, mean absolute error on seven withheld later days", "",
           "| Kind | Series | Chosen models | Forecaster | Last observation | Seasonal naive | 28-day mean | Inside 80% interval |", "|---|---|---|---|---|---|---|---|"]
    keys = ("later_mae", "last_observation_mae", "seasonal_naive_mae", "moving_average_28_mae")
    for kind in [*dict.fromkeys(r["kind"] for r in rows), None]:
        group = [r for r in rows if kind in (None, r["kind"])]
        means = [f"{statistics.mean(r[k] for r in group):.2f}" for k in keys]
        inside = sum(r["inside_interval"] for r in group)
        out.append(f"| {kind or 'all'} | {len(group)} | {', '.join(sorted({r['model'] for r in group})) if kind else ''} | " + " | ".join(means)
                   + f" | {inside}/{7 * len(group)} ({100 * inside / (7 * len(group)):.0f}%) |")
    wins = {k: sum(r["later_mae"] < r[k] for r in rows) for k in keys[1:]}
    times = sorted(r["training_ms"] for r in rows)
    out += ["", "Series where the forecaster had the lower error: " + ", ".join(f"{v} of {len(rows)} against {k[:-4].replace('_', ' ')}" for k, v in wins.items()) + ".",
            f"Training median {statistics.median(times):.0f} ms, p95 {times[math.ceil(.95 * len(times)) - 1]:.0f} ms; "
            f"inference at most {max(r['inference_ms'] for r in rows):.2f} ms. No language model is called."]
    for horizon, r in real.items():
        out += ["", f"## Balaji records, {horizon} day{'s' if horizon > 1 else ''} ahead", "",
                f"Dataset version `{r.dataset_version}`, records to {r.training_cutoff}. Chosen on validation: **{r.model}**. "
                + " ".join(f"{s.name.capitalize()} {s.start} to {s.end} ({s.observed_dates} dates)." for s in r.splits), "",
                "| Model | Split | MAE | RMSE | WAPE % | Bias | Interval coverage % |", "|---|---|---|---|---|---|---|"]
        out += [f"| {m.model} | {split} | {m.mae} | {m.rmse} | {m.wape_percent} | {m.bias} | {m.interval_coverage_percent or ''} |"
                for split, ms in (("validation", r.validation), ("test", r.test)) for m in ms]
    out += ["", "Item forecasts: " + ", ".join(f"{i} {s.replace('_', ' ')}" for i, s in item_status.items()) + "."]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    if parser.parse_args().freeze:
        freeze()
    else:
        code = provenance(json.loads(PATH.read_text(encoding="utf-8")))
        if code["dirty"]:
            raise SystemExit("Commit first: results must name the code they measure.")
        rows, *rest = run()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        with open(DIR / f"results_6a_{stamp}.csv", "x", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        text = summarize(rows, *rest, code)
        with open(DIR / f"summary_6a_{stamp}.md", "x", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(text)
