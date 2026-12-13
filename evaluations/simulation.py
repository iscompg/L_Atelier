"""Phase 6B: the simulator against an independent minute-by-minute calculation, and policies on equal scenarios.

python -m evaluations.simulation --cases 6b1 --freeze   write unseen_6b1.json once (refuses to overwrite)
python -m evaluations.simulation --cases 6b1            run it; writes new timestamped artifacts

6b is the first set. It exposed a FIFO defect and a fault in this reference, so 6b1 was drawn from a new seed after both fixes.

The reference below steps one minute at a time in whole grams and shares no code with app/simulation.py or planning.py.
"""
import argparse
import csv
import hashlib
import json
import random
import statistics
from datetime import datetime, timezone
from decimal import Decimal
from itertools import combinations
from time import perf_counter

from app.simulation import POLICIES, Scenario, simulate
from app.simulation_api import PRESETS, apply_preset
from evaluations.run import DIR
from evaluations.specialists import provenance

CASE_SEEDS = {"6b": 20261215, "6b1": 20261216}
STATIONS, GOODS = ("Grill", "Range", "Oven"), ("Rice", "Oil", "Paneer")
SEEDS = range(101, 121)
# The demo restaurant's recorded values with two more waiting orders and a chef minimum; grams and slots.
DEMO = dict(dishes={"1": dict(minutes=12, station="Grill", uses={"Paneer": 200, "Oil": 10}), "2": dict(minutes=18, station="Curry range", uses={"Chicken": 250, "Oil": 20}),
                    "3": dict(minutes=8, station="Rice cooker", uses={"Rice": 100, "Cumin": 2}), "4": dict(minutes=10, station="Dal range", uses={"Lentils": 120, "Oil": 10, "Cumin": 2})},
            capacity={"Grill": 2, "Curry range": 2, "Rice cooker": 1, "Dal range": 1},
            stock={"Paneer": 2000, "Chicken": 3000, "Rice": 15000, "Lentils": 8000, "Oil": 5000, "Cumin": 1000},
            reorder={"Paneer": 4000, "Chicken": 5000, "Rice": 5000, "Lentils": 3000, "Oil": 1000, "Cumin": 200},
            pending=[{"1": 1}, {"2": 1, "3": 1, "4": 1}, {"2": 1, "3": 1, "4": 1}], preparing=[{"4": 2}], chefs=2, minimum=2)


def generated(seed):
    rng, cases = random.Random(seed), []
    for n in range(60):
        dishes = {str(d): dict(minutes=rng.randint(3, 30), station=rng.choice(STATIONS), uses={g: rng.randint(50, 900) for g in rng.sample(GOODS, rng.randint(1, 3))})
                  for d in range(1, 6)}
        if n % 6 == 0:
            dishes["5"]["uses"] = None  # no recorded recipe

        def order():
            return {d: rng.randint(1, 3) for d in rng.sample(sorted(dishes), rng.choice([1, 1, 2]))}
        minutes = rng.randint(40, 200)
        cases.append(dict(id=f"s-{n + 1:02}", minutes=minutes, dishes=dishes, capacity={s: rng.randint(1, 3) for s in STATIONS},
            stock={g: rng.randint(1000, 9000) for g in GOODS}, reorder={g: rng.randint(0, 1500) for g in GOODS},
            pending=[order() for _ in range(rng.randint(1, 5))], preparing=[order() for _ in range(rng.randint(0, 2))],
            arrivals=sorted(([rng.randint(0, minutes - 1), order()] for _ in range(rng.randint(0, 6))), key=lambda a: a[0]),
            deliveries=[[rng.choice(GOODS), rng.randint(500, 5000), rng.randint(0, minutes)] for _ in range(rng.randint(0, 2))],
            chefs=3, minimum=2, staff=[[1, (a := rng.randint(0, 30))], [3, a + rng.randint(5, 40)]] if rng.random() < .3 else []))
    return cases


def convert(case):
    """The case in the simulator's own input form, with kilograms as decimals."""
    def kg(x):
        return Decimal(x) / 1000

    def lines(o):
        return {int(d): q for d, q in o.items()}
    dishes, first = case["dishes"], len(case["preparing"]) + 1
    snapshot = dict(pending={i: lines(o) for i, o in enumerate(case["pending"], first)}, preparing={i: lines(o) for i, o in enumerate(case["preparing"], 1)},
        menu={int(d): f"Dish {d}" for d in dishes}, recipes={int(d): {g: kg(a) for g, a in x["uses"].items()} for d, x in dishes.items() if x["uses"]},
        dish_station={int(d): x["station"] for d, x in dishes.items()}, minutes={int(d): x["minutes"] for d, x in dishes.items()},
        stations={s: (c, 0, c) for s, c in case["capacity"].items()}, stock={g: (kg(a), kg(case["reorder"][g]), "kg") for g, a in case["stock"].items()},
        lead={}, minimums={"chef": case["minimum"]}, available={"chef": case["chefs"]}, shifts=[])
    scenario = None
    if "minutes" in case:
        scenario = Scenario(minutes=case["minutes"], arrivals=[dict(minute=t, dishes=lines(o)) for t, o in case["arrivals"]],
            deliveries=[dict(ingredient=g, quantity=kg(a), minute=t) for g, a, t in case["deliveries"]],
            staff=[dict(role="chef", available=n, minute=t) for n, t in case["staff"]])
    return snapshot, scenario


def reference(case, policy, given=None):
    """Step through every minute. FIFO and feasible-first are decided here; for other policies the given starts are judged."""
    dishes, free, stock = case["dishes"], dict(case["capacity"]), dict(case["stock"])
    orders, busy, chefs, problems = {}, {s: 0 for s in free}, case["chefs"], []

    def new(name, lines, at):
        need = {}
        for d, q in lines.items():
            for g, a in (dishes[d]["uses"] or {}).items():
                need[g] = need.get(g, 0) + a * q
        orders[name] = dict(at=at, need=need, places={dishes[d]["station"] for d in lines}, length=max(dishes[d]["minutes"] for d in lines),
                            broken=any(not dishes[d]["uses"] for d in lines), start=None, end=None)
        return orders[name]
    for i, lines in enumerate(case["preparing"], 1):
        o = new(f"Order {i}", lines, None)
        o["start"] = 0
        for s in o["places"]:
            free[s] -= 1
    for i, lines in enumerate(case["pending"], len(case["preparing"]) + 1):
        new(f"Order {i}", lines, 0)

    def fits(group):
        return (not any(o["broken"] for o in group) and all(sum(s in o["places"] for o in group) <= max(free[s], 0) for s in free)
                and all(sum(o["need"].get(g, 0) for o in group) <= stock[g] for g in stock))
    for now in range(case["minutes"] + 1):
        for o in orders.values():
            if o["start"] is not None and o["end"] is None and o["start"] + o["length"] == now:
                o["end"] = now
                for s in o["places"]:
                    free[s] += 1
        if now == case["minutes"]:
            break
        for g, a, t in case["deliveries"]:
            stock[g] += a * (t == now)
        for n, t in case["staff"]:
            chefs = n if t == now else chefs
        for i, (t, lines) in enumerate(case["arrivals"], 1):
            if t == now:
                new(f"New order {i}", lines, now)
        waiting, begin = [k for k, o in orders.items() if o["start"] is None], []
        if given is not None:
            begin = [k for k in waiting if given.get(k) == now]
            if begin and (chefs < case["minimum"] or not fits([orders[k] for k in begin])):
                problems.append(f"limit broken at {now}")
            if policy == "collaborative" and chefs >= case["minimum"]:
                able = [k for k in waiting if fits([orders[k]])]
                best = next((n for n in range(min(len(able), sum(max(n, 0) for n in free.values())), 0, -1) if any(fits([orders[k] for k in c]) for c in combinations(able, n))), 0)
                if len(begin) != best:
                    problems.append(f"{len(begin)} started at {now}, {best} possible")
        elif chefs >= case["minimum"]:
            for k in waiting:
                o = orders[k]
                if fits([orders[x] for x in begin] + [o]):
                    begin.append(k)
                elif policy == "fifo":
                    due = {g: sum(a for x, a, t in case["deliveries"] if x == g and now < t < case["minutes"]) for g in stock}
                    if not o["broken"] and all(a + sum(orders[x]["need"].get(g, 0) for x in begin) <= stock[g] + due[g] for g, a in o["need"].items()):
                        break
        for k in begin:
            o = orders[k]
            o["start"] = now
            for s in o["places"]:
                free[s] -= 1
            for g, a in o["need"].items():
                stock[g] -= a
        for s in free:
            busy[s] += case["capacity"][s] - free[s]
    use = {s: round(100 * busy[s] / (case["capacity"][s] * case["minutes"]), 1) for s in free}
    return {k: (o["start"], o["end"]) for k, o in orders.items() if o["at"] is not None}, stock, use, problems


def run(path):
    raw = path.read_bytes()
    data, rows = json.loads(raw), []
    for case in data["cases"]:
        snapshot, scenario = convert(case)
        for policy in POLICIES:
            begin = perf_counter()
            result = simulate(snapshot, scenario, policy)
            elapsed = (perf_counter() - begin) * 1000
            starts = {e.subject: e.minute for e in result.timeline if e.kind == "start"}
            ends = {e.subject: e.minute for e in result.timeline if e.kind == "complete"}
            orders, stock, use, problems = reference(case, policy, None if policy in ("fifo", "feasible_first") else starts)
            differences = list(problems)
            if {k: (starts.get(k), ends.get(k)) for k in orders} != orders:
                differences.append("start or completion times")
            if {s.ingredient: Decimal(s.end) * 1000 for s in result.stock} != stock:
                differences.append("final stock")
            # One decimal place can round either way on exact halves.
            if any(abs(s.utilization_percent - use[s.station]) > 0.1 for s in result.stations):
                differences.append("utilization")
            rows.append(dict(id=case["id"], policy=policy, orders=result.metrics.orders, completed=result.metrics.completed, differences="; ".join(differences),
                             own_check="; ".join(result.violations), repeatable=simulate(snapshot, scenario, policy) == result, ms=round(elapsed, 2)))
    snapshot, _ = convert(data["demo"])
    snapshot["menu"] = {1: "Paneer Tikka", 2: "Chicken Curry", 3: "Jeera Rice", 4: "Dal Tadka"}
    compared = {}
    for preset in PRESETS:
        if preset != "current":
            for policy in POLICIES:
                compared[preset, policy] = [simulate(snapshot, apply_preset(snapshot, preset), policy, seed).metrics for seed in SEEDS]
    return rows, compared, hashlib.sha256(raw).hexdigest()


def summarize(rows, compared, digest, code, source):
    def spread(values):
        return f"{statistics.mean(values):.1f} ± {statistics.stdev(values):.1f}"
    out = ["# Phase 6B simulator", "", f"Commit `{code['commit']}`, uncommitted changes: {code['dirty']}. `{source}` SHA-256 `{digest}`.", "",
           "## Agreement with an independent minute-by-minute calculation", "", "| Policy | Scenarios | Orders | Identical | Own checks broken | Repeatable | Slowest run (ms) |",
           "|---|---|---|---|---|---|---|"]
    for policy in POLICIES:
        r = [x for x in rows if x["policy"] == policy]
        out.append(f"| {policy} | {len(r)} | {sum(x['orders'] for x in r)} | {sum(not x['differences'] for x in r)} | {sum(bool(x['own_check']) for x in r)} | "
                   f"{sum(x['repeatable'] for x in r)} | {max(x['ms'] for x in r)} |")
    out += ["", "For FIFO and feasible-first, the reference decides every start itself. For the collaborative policies it replays the simulator's starts, "
            "checks every limit, and for `collaborative` confirms by exhaustive search that no larger set could have started at that minute.", ""]
    out += [f"- {x['id']} {x['policy']}: {x['differences'] or x['own_check']}" for x in rows if x["differences"] or x["own_check"]] or ["No differences."]
    out += ["", f"## Policies on the demo restaurant, {len(SEEDS)} seeds ({SEEDS[0]} to {SEEDS[-1]}), two hours", "",
            "Mean ± standard deviation. Order rates and shortages are synthetic. All policies face the same orders for each seed.", "",
            "| Scenario | Policy | Orders | Completed | Mean wait (min) | 90th percentile wait | Blocked at end | Kitchen use % | Seeds with more completed than FIFO / fewer |",
            "|---|---|---|---|---|---|---|---|---|"]
    for (preset, policy), ms in compared.items():
        base = compared[preset, "fifo"]
        more, fewer = (sum(f(m.completed, b.completed) for m, b in zip(ms, base)) for f in (int.__gt__, int.__lt__))
        out.append(f"| {preset} | {policy} | {spread([m.orders for m in ms])} | {spread([m.completed for m in ms])} | {spread([m.mean_wait for m in ms])} | "
                   f"{spread([m.p90_wait for m in ms])} | {spread([m.blocked_at_end for m in ms])} | {spread([m.kitchen_utilization for m in ms])} | "
                   + (f"{more} / {fewer} |" if policy != "fifo" else "|"))
    out += ["", f"Hard limits broken in {sum(len(m) for m in compared.values())} policy runs: {sum(x.hard_violations for m in compared.values() for x in m)}."]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--cases", choices=list(CASE_SEEDS), default="6b1")
    args = parser.parse_args()
    path = DIR / f"unseen_{args.cases}.json"
    if args.freeze:
        with path.open("x", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(dict(demo=DEMO, cases=generated(CASE_SEEDS[args.cases])), separators=(",", ":")) + "\n")
    else:
        code = provenance(json.loads(path.read_text(encoding="utf-8")))
        if code["dirty"]:
            raise SystemExit("Commit first: results must name the code they measure.")
        rows, compared, digest = run(path)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        with open(DIR / f"results_{args.cases}_{stamp}.csv", "x", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        text = summarize(rows, compared, digest, code, path.name)
        with open(DIR / f"summary_{args.cases}_{stamp}.md", "x", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(text)
