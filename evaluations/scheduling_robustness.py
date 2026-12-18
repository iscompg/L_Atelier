"""Phase 7C: scheduling strategies when preparation takes longer or shorter than recorded.

python -m evaluations.scheduling_robustness --freeze   write unseen_7c.json once (refuses to overwrite)
python -m evaluations.scheduling_robustness            run once from a clean tree

Every strategy sees the recorded (estimated) preparation time. The actual time of each started order is drawn from it and stays
hidden until the order finishes: actual = estimate x bias x exp(N(0, spread)), at least one minute, fixed per order and run.

Fixed before the run:
- A strategy qualifies for the application if its reward minus Collaborative has a 95% interval above zero at every noise setting,
  each pooled over all conditions.
- Among qualifying strategies the simplest is chosen (shortest first, then shortest first with aging, then replanning), unless a
  more complex one beats it by a pooled 95% interval above zero.
- Shortest first with aging is preferred to plain shortest first if it qualifies and plain shortest first makes the orders waiting
  over 60 minutes significantly more frequent than Collaborative while aging does not.
- The learned order-level agent is measured but cannot be chosen. Nothing is tuned after the run.
"""
import argparse
import csv
import hashlib
import json
import math
import random
import statistics
from datetime import datetime, timezone
from time import perf_counter

from app.scheduling import STRATEGIES
from app.simulation import COMPLETE, POLICIES, percentile, verify
from evaluations.rl import interval, shown
from evaluations.run import DIR
from evaluations.specialists import provenance
from rl.environment import ObservableSimulator, Weights, accrued, audit, closing
from rl.order_scenarios import FAMILIES
from rl.order_scenarios import make as generate
from rl.orders import OrderEnv, Scorer, play
from rl.order_train import OUT

PATH = DIR / "unseen_7c.json"
FIRST = 100_000_000
PER_CONDITION = 100
CONDITIONS = (*FAMILIES, "demand_surge", "long_period")
NOISE = {"exact": (1.0, 0.0), "10%": (1.0, .1), "20%": (1.0, .2), "30%": (1.0, .3), "underestimated": (1.25, .2)}
NAMES = {"fifo": "FIFO", "feasible_first": "Feasible first", "collaborative": "Collaborative", "shortest_first": "Shortest first",
         "shortest_first_aging": "Shortest first with aging", "replanning": "Replanning", "agent": "Order-level agent (research)"}
LONG = 20 * 60  # estimated seconds that make an order long
STARVED = 60


def make(condition, seed):
    return generate("busy", seed, period_minutes=300) if condition == "long_period" else generate(condition, seed)


class Uncertain(ObservableSimulator):
    """Completes each started order after its actual time. Policies still read the estimate through _length."""
    bias, spread, salt = 1.0, 0.0, ""

    def actual(self, key):
        estimate = self._length(self.orders[key]["lines"])
        rng = random.Random(f"{self.salt}:{self.bias}:{self.spread}:{key}")
        return max(60, round(estimate * self.bias * math.exp(rng.gauss(0, self.spread))))

    def _push(self, at, kind, data):
        if kind == COMPLETE and data in self.orders and self.orders[data]["arrived"] is not None and self.orders[data]["started"] == self.clock:
            at = self.clock + self.actual(data)
        super()._push(at, kind, data)


def uncertain(bias, spread, salt):
    return type("Uncertain", (Uncertain,), dict(bias=bias, spread=spread, salt=salt))


def broken(sim):
    """Limits broken: the usual audit, with completion checked against the actual time."""
    found = [x for x in audit(sim) if "wrong completion time" not in x]
    for r in sim.orders.values():
        if r["arrived"] is not None and r["started"] is not None:
            due = r["started"] + (sim.actual(r["item"].id) if isinstance(sim, Uncertain) else sim._length(r["lines"]))
            if r["finished"] != (due if due <= sim.end else None):
                found.append(f"{r['item'].subject} has the wrong completion time")
    return found


def score(sim, spent, decisions):
    w = Weights()
    new = [r for r in sim.orders.values() if r["arrived"] is not None]
    waits = [((r["started"] if r["started"] is not None else sim.end) - r["arrived"]) / 60 for r in new]
    long = [x for r, x in zip(new, waits) if not r["item"].unknown and sim._length(r["lines"]) >= LONG]
    heavy = [x for r, x in zip(new, waits) if len(r["item"].stations) >= 2]
    done = sum(r["finished"] is not None for r in new)
    return dict(reward=round(accrued(sim.orders, sim.end, w) + closing(sim.orders, w), 4), orders=len(new), completed=done,
                completion_rate=round(100 * done / len(new), 2) if new else None, mean_wait=round(statistics.mean(waits), 3) if new else None,
                p90_wait=round(percentile(waits, .9), 3) if new else None, max_wait=round(max(waits), 3) if new else None, unfinished=len(new) - done,
                starved=sum(x > STARVED for x in waits), long_wait=round(statistics.mean(long), 3) if long else None,
                multi_station_wait=round(statistics.mean(heavy), 3) if heavy else None, violations=len(broken(sim)),
                fallbacks=getattr(sim, "fallbacks", 0), decisions=decisions, ms_per_decision=round(1000 * spent / max(decisions, 1), 4))


def run(kind, name, snapshot, scenario, agent):
    if name == "agent":
        env = OrderEnv()
        env.simulator, spent, calls = kind, [0.0], [0]

        def timed(k, choices):
            begin = perf_counter()
            answer = agent(k, choices)
            spent[0] += perf_counter() - begin
            calls[0] += 1
            return answer
        play(env, timed, snapshot, scenario)
        return score(env.sim, spent[0], calls[0])
    policy, sim, spent, calls = {**POLICIES, **STRATEGIES}[name], kind(snapshot, scenario), 0.0, 0
    sim.reset(0)
    while True:
        begin = perf_counter()
        orders = policy(sim)
        spent, calls = spent + perf_counter() - begin, calls + 1
        for order in orders:
            sim.apply(order)
        if not sim.advance():
            return score(sim, spent, calls)


def write(rows, out):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with open(DIR / f"results_7c_robustness_{stamp}.csv", "x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with open(DIR / f"summary_7c_robustness_{stamp}.md", "x", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out))


def frozen():
    cases = [(c, FIRST + n) for n in range(PER_CONDITION) for c in CONDITIONS]
    return dict(cases=[list(c) for c in cases], scenarios_sha256=hashlib.sha256("\n".join(repr(make(*c)) for c in cases).encode()).hexdigest())


def main():
    data = json.loads(PATH.read_text(encoding="utf-8"))
    code = provenance(data)
    if code["dirty"]:
        raise SystemExit("Commit first: results must name the code they measure.")
    if data != json.loads(json.dumps(frozen())):
        raise SystemExit("The scenario generator no longer produces the frozen scenarios.")
    agent = Scorer.load(OUT / "seed-4.json")  # the agent chosen on validation in Phase 7B.1
    names = ["fifo", "feasible_first", "collaborative", *STRATEGIES, "agent"]
    rows, begin = [], perf_counter()
    for noise, (bias, spread) in NOISE.items():
        for condition, seed in data["cases"]:
            case, kind = make(condition, seed), uncertain(bias, spread, f"{condition}:{seed}")
            rows += [dict(noise=noise, family=condition, seed=seed, policy=n, **run(kind, n, *case, agent)) for n in names]
    taken = perf_counter() - begin

    def gaps(a, b, field, noise=None, family=None):
        def values(p):
            return [r[field] for r in rows if r["policy"] == p and noise in (None, r["noise"]) and family in (None, r["family"])]
        return [x - y for x, y in zip(values(a), values(b), strict=True) if x is not None and y is not None]

    def mean(p, field, noise=None):
        return statistics.mean(r[field] for r in rows if r["policy"] == p and noise in (None, r["noise"]) and r[field] is not None)

    qualified = [n for n in STRATEGIES if all(interval(gaps(n, "collaborative", "reward", x))[1] > 0 for x in NOISE)]
    chosen = qualified[0] if qualified else None
    for n in qualified[1:]:
        if interval(gaps(n, chosen, "reward"))[1] > 0:
            chosen = n
    if chosen == "shortest_first" and "shortest_first_aging" in qualified:
        if interval(gaps("shortest_first", "collaborative", "starved"))[1] > 0 and interval(gaps("shortest_first_aging", "collaborative", "starved"))[1] <= 0:
            chosen = "shortest_first_aging"
    out = ["# Phase 7C: scheduling when preparation times are uncertain", "",
           f"Commit `{code['commit']}`, uncommitted changes: {code['dirty']}. `{PATH.name}` SHA-256 `{hashlib.sha256(PATH.read_bytes()).hexdigest()}`. "
           f"{len(data['cases'])} synthetic scenarios under each of {len(NOISE)} noise settings, {len(rows)} runs in {taken / 60:.0f} minutes.", "",
           f"**Qualified** (reward above Collaborative at every noise setting): {', '.join(NAMES[n] for n in qualified) or 'none'}. "
           f"**Chosen by the rule:** {NAMES[chosen] if chosen else 'none'}.", "",
           "## Reward minus Collaborative, paired, mean and 95% interval", "", "| Strategy | " + " | ".join(NOISE) + " |", "|---|" + "---|" * len(NOISE)]
    out += [f"| {NAMES[n]} | " + " | ".join(shown(gaps(n, "collaborative", "reward", x)) for x in NOISE) + " |" for n in names if n != "collaborative"]
    out += ["", "## All settings together", "", "| Strategy | Reward | Completed | Completion % | Mean wait | 90th pct. wait | Longest wait | Unfinished | Waited over 60 min |"
            " Wait, long orders | Wait, orders on 2+ stations | Limits broken | Fallbacks | ms per decision |", "|---|" + "---:|" * 14]
    for n in names:
        out.append(f"| {NAMES[n]} | " + " | ".join(f"{mean(n, f):.2f}" for f in ("reward", "completed", "completion_rate", "mean_wait", "p90_wait", "max_wait",
                   "unfinished", "starved", "long_wait", "multi_station_wait")) + f" | {sum(r['violations'] for r in rows if r['policy'] == n)} | "
                   f"{sum(r['fallbacks'] for r in rows if r['policy'] == n)} | {mean(n, 'ms_per_decision'):.3f} |")
    out += ["", "## Who waits: difference from Collaborative, all settings", "",
            "| Strategy | Completed | Mean wait | 90th pct. wait | Longest wait | Waited over 60 min | Wait, long orders | Wait, orders on 2+ stations |", "|---|---|---|---|---|---|---|---|"]
    out += [f"| {NAMES[n]} | " + " | ".join(shown(gaps(n, "collaborative", f)) for f in ("completed", "mean_wait", "p90_wait", "max_wait", "starved", "long_wait",
            "multi_station_wait")) + " |" for n in names if n != "collaborative"]
    out += ["", "## Each condition, reward minus Collaborative, all noise settings", "", "| Condition | " + " | ".join(NAMES[n] for n in (*STRATEGIES, "agent")) + " |",
            "|---|" + "---|" * (len(STRATEGIES) + 1)]
    out += [f"| {c} | " + " | ".join(shown(gaps(n, "collaborative", "reward", family=c)) for n in (*STRATEGIES, "agent")) + " |" for c in CONDITIONS]
    out += ["", "## Replanning against the simpler rules", "", "| Noise | Replanning minus shortest first | Replanning minus aging | Agent minus replanning |", "|---|---|---|---|"]
    out += [f"| {x} | {shown(gaps('replanning', 'shortest_first', 'reward', x))} | {shown(gaps('replanning', 'shortest_first_aging', 'reward', x))} | "
            f"{shown(gaps('agent', 'replanning', 'reward', x))} |" for x in NOISE]
    out += ["", f"Limits broken in all {len(rows)} runs: {sum(r['violations'] for r in rows)}."]
    write(rows, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    if parser.parse_args().freeze:
        with PATH.open("x", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(frozen(), separators=(",", ":")) + "\n")
    else:
        main()
