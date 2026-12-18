"""Phase 7B.1: how much better schedules could be, and whether choosing individual orders gets there.

python -m evaluations.rl_orders --freeze        write unseen_7b1.json once (refuses to overwrite)
python -m evaluations.rl_orders --feasibility   search against the existing policies, on development scenarios
python -m evaluations.rl_orders                 score the checkpoints in artifacts/rl_orders once, on validation then test

Fixed before the feasibility run and before training:
- Learning goes ahead only if the best schedules found beat Collaborative by more than 0.5 reward (half a completed order) on the
  light, moderate and busy development scenarios together, judged by the lower end of the 95% interval.
- The training seed, the strongest rule and the strongest untrained policy (rules and replanning) are chosen on validation.
- The agent is called better than one of them only if the paired 95% interval of its test reward minus theirs is above zero. It is
  considered for integration only if that holds against both.
- Everything else is secondary and is not corrected for the number of comparisons. Nothing is tuned after the test run.
Throwaway seeds from 90,000,000 were used while the search and the learner were being written. The test seeds were not.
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

import numpy as np

from app.simulation import percentile
from app.simulation_api import PRESETS, apply_preset
from evaluations.rl import interval, measure, shown
from evaluations.run import DIR
from evaluations.simulation import DEMO, convert
from evaluations.specialists import provenance
from rl import scenarios as earlier
from rl.environment import ACTIONS, SchedulingEnv, audit
from rl.environment import play as play_policy
from rl.kitchen import RULES, beam, exact, opening, replay
from rl.order_scenarios import FAMILIES, REALISTIC, UNSEEN, batch, make
from rl.order_train import OUT, SEEDS
from rl.orders import OrderEnv, Scorer, follow, play, replanner
from rl.qlearning import QAgent
from rl.train import OUT as EARLIER

PATH = DIR / "unseen_7b1.json"
SETS = {"test": 100, "unseen": 100}
DEMO_SEEDS = range(80_000_001, 80_000_021)
WIDTH = 16
NAMES = {"fifo": "FIFO", "feasible_first": "Feasible first (= oldest feasible order)", "collaborative": "Collaborative",
         "collaborative_protect_stock": "Collaborative, protect stock", "q_learning_7b": "Phase 7B Q-learning", "shortest": "Shortest first",
         "least_slot_time": "Least slot time first", "replanning": "Replanning the visible queue"}
SIMPLE = ("fifo", "feasible_first", "collaborative", "collaborative_protect_stock", "shortest", "least_slot_time")
FIELDS = ("reward", "completed", "completion_rate", "mean_wait", "p90_wait", "max_wait", "unfinished", "starved")


def frozen():
    sets = {"test": batch("test", SETS["test"]), "unseen": batch("unseen", SETS["unseen"], UNSEEN)}
    return {n: dict(cases=[list(c) for c in cs], scenarios_sha256=hashlib.sha256("\n".join(repr(make(*c)) for c in cs).encode()).hexdigest())
            for n, cs in sets.items()}


class Runner:
    """Order-level policies run through OrderEnv, the rest through SchedulingEnv. Both run the same Simulator."""

    def __init__(self, agents):
        self.orders, self.policies = OrderEnv(), SchedulingEnv()
        self.level = {**{r: follow(RULES[r]) for r in ("shortest", "least_slot_time")}, "replanning": replanner(), **agents}
        self.earlier = QAgent.load(EARLIER / "standard-3.json").act

    def run(self, name, snapshot, scenario, stream):
        if name in self.level:
            env, reward = self.orders, play(self.orders, self.level[name], snapshot, scenario, stream)
        else:
            choose = self.earlier if name == "q_learning_7b" else lambda _: ACTIONS.index(name)
            env, reward = self.policies, play_policy(self.policies, choose, snapshot, scenario, stream)
        return dict(measure(env, reward), waits=getattr(env, "waits", 0))


class Found:
    """A finished schedule in the form `measure` reads."""
    decisions = 0

    def __init__(self, sim):
        self.sim = sim


def best_found(snapshot, scenario, stream, rows):
    """Beam search with the future known, replayed through the Simulator; or a policy's schedule where that did better."""
    k = beam(opening(snapshot, scenario, stream), WIDTH)
    sim, reward = replay(snapshot, scenario, k.schedule(), stream)
    if abs(reward - k.total) > 1e-6:
        raise RuntimeError("The Simulator disagrees with the search.")
    row, top = dict(measure(Found(sim), reward), waits=0), max(rows, key=lambda r: r["reward"])
    return row if row["reward"] >= top["reward"] else {f: top[f] for f in row}


def stock_signal(generate, families, first, count=150):
    """Correlation between starting stock and the ingredients that later orders use. Both are in average orders and relative to what
    the kitchen can serve, so what is left is information about orders which have not arrived. (all, between ingredients of one kitchen)"""
    within, overall = ([], []), ([], [])
    for n in range(count):
        for family in families:
            snapshot, scenario = generate(family, first + n)
            rng, typical, held = random.Random(n), {}, {}
            dishes = list(snapshot["menu"])
            for _ in range(200):
                lines = {d: rng.randint(1, 3) for d in rng.sample(dishes, rng.choice([1, 1, 2, 3]))}
                for d, q in lines.items():
                    for g, a in snapshot["recipes"][d].items():
                        typical[g] = typical.get(g, 0) + float(a) * q / 200
                for s in {snapshot["dish_station"][d] for d in lines}:
                    held[s] = held.get(s, 0) + max(snapshot["minutes"][d] for d in lines) / 200 / snapshot["stations"][s][0]
            serve, later = scenario.minutes / max(held.values()), dict.fromkeys(typical, 0.0)
            for a in scenario.arrivals:
                for d, q in a.dishes.items():
                    for g, amount in snapshot["recipes"][d].items():
                        later[g] += float(amount) * q
            pairs = [(math.log(float(snapshot["stock"][g][0]) / typical[g] / serve), math.log(later[g] / typical[g] / serve))
                     for g in typical if later[g]]
            if len(pairs) > 1:
                a, b = zip(*pairs)
                overall[0].extend(a)
                overall[1].extend(b)
                within[0].extend(x - statistics.mean(a) for x in a)
                within[1].extend(x - statistics.mean(b) for x in b)
    return float(np.corrcoef(*overall)[0, 1]), float(np.corrcoef(*within)[0, 1])


def table(rows, names, group, title):
    out = ["| Policy | Reward | Completed | Completion % | Mean wait | 90th pct. wait | Longest wait | Unfinished | Waited over 60 min | Limits broken |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name in names:
        mine = [r for r in rows if r["policy"] == name and r["set"] == group]
        out.append(f"| {title(name)} | " + " | ".join(f"{statistics.mean(r[f] for r in mine if r[f] is not None):.2f}" for f in FIELDS)
                   + f" | {sum(r['violations'] for r in mine)} |")
    return out


def gaps(rows, a, b, field, group, families=None):
    def values(p):
        return [r[field] for r in rows if r["policy"] == p and r["set"] == group and (families is None or r["family"] in families)]
    return [x - y for x, y in zip(values(a), values(b), strict=True) if x is not None and y is not None]


def write(kind, rows, out):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with open(DIR / f"results_7b1_{kind}_{stamp}.csv", "x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with open(DIR / f"summary_7b1_{kind}_{stamp}.md", "x", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out))


def feasibility(code, small_count=40, full_count=100):
    runner, rows, proofs = Runner({}), [], []
    names = [*SIMPLE, "replanning"]
    for size, per_family in (("small", small_count), ("full", full_count)):
        for family, seed in batch("development", per_family):
            case = make(family, seed, size == "small")
            label = dict(set=size, family=family, seed=seed)
            mine = [dict(label, policy=n, **runner.run(n, *case, 0)) for n in names]
            rows += [*mine, dict(label, policy="best_found", **best_found(*case, 0, mine))]
            if size == "small":
                root = opening(*case)
                start, begin = beam(root, WIDTH), perf_counter()
                k, proven = exact(root, start)
                taken = perf_counter() - begin
                sim, reward = replay(*case, k.schedule())
                if abs(reward - k.total) > 1e-6 or audit(sim):
                    raise RuntimeError("The Simulator disagrees with exact search.")
                proofs.append(dict(orders=len(root.orders), proven=proven, optimum=k.total, beam=start.total, seconds=taken,
                                   **{r["policy"]: r["reward"] for r in mine}))
    sure = [p for p in proofs if p["proven"]]
    gate = gaps(rows, "best_found", "collaborative", "reward", "full", REALISTIC)
    passed = interval(gate)[1] > .5
    old = stock_signal(earlier.make, ("normal", "peak_demand", "kitchen_bottleneck", "inventory_shortage"), 10_000_000)
    new = stock_signal(make, (*REALISTIC, "overloaded", "stock_short"), 40_000_000)

    def title(n):
        return "**Best schedule found** (knows the future)" if n == "best_found" else NAMES[n]
    out = ["# Phase 7B.1: are better schedules possible?", "",
           f"Commit `{code['commit']}`, uncommitted changes: {code['dirty']}. Development scenarios, all synthetic.", "",
           f"**Gate:** on {len(gate)} light, moderate and busy scenarios the best schedule found is {shown(gate)} reward above Collaborative. "
           f"The rule needed a lower end above 0.5, so learning {'goes ahead' if passed else 'does not go ahead'}.", "",
           f"## Full-size kitchens ({full_count * len(FAMILIES)} scenarios, beam search of width {WIDTH}, approximate)", "",
           *table(rows, [*names, "best_found"], "full", title), "", "Difference from Collaborative, paired, mean and 95% interval:", "",
           "| Condition | Best found: reward | Shortest first: reward | Replanning (no future): reward | Best found: completed | Best found: mean wait | Best found: over 60 min |",
           "|---|---|---|---|---|---|---|"]
    columns = (("best_found", "reward"), ("shortest", "reward"), ("replanning", "reward"), ("best_found", "completed"), ("best_found", "mean_wait"),
               ("best_found", "starved"))
    for family in (*FAMILIES, None):
        chosen = [family] if family else None
        out.append(f"| {family or 'all'} | " + " | ".join(shown(gaps(rows, p, "collaborative", f, "full", chosen)) for p, f in columns) + " |")
    short = [p["optimum"] - p["beam"] for p in sure]
    out += ["", f"## Small kitchens ({len(proofs)} scenarios, up to {max(p['orders'] for p in proofs)} orders, exhaustive search)", "",
            f"The optimum was proven in {len(sure)} of {len(proofs)}. The other {len(proofs) - len(sure)} reached the limit and are left out below, "
            f"which leaves out mostly the larger ones. Beam search had already found the optimum in {sum(x < 1e-6 for x in short)} of the {len(sure)}; "
            f"it was {statistics.mean(short):.3f} reward short on average and {max(short):.2f} at worst.", "",
            "| Policy | Optimum minus policy, reward | Schedules already optimal |", "|---|---|---:|"]
    out += [f"| {NAMES[n]} | {shown([p['optimum'] - p[n] for p in sure])} | {sum(p['optimum'] - p[n] < 1e-3 for p in sure)} of {len(sure)} |" for n in names]
    out += ["", "## Does starting stock say anything about orders that have not arrived?", "",
            "Correlation between starting stock and what later orders use, both in average orders and relative to the kitchen's capacity.", "",
            "| Generator | All | Between ingredients of one kitchen |", "|---|---:|---:|",
            f"| Phase 7B | {old[0]:.2f} | {old[1]:.2f} |", f"| Phase 7B.1 | {new[0]:.2f} | {new[1]:.2f} |", "",
            f"Limits broken in all {len(rows)} schedules: {sum(r['violations'] for r in rows)}."]
    write("feasibility", rows, out)


def test(code, data):
    agents = {f"seed-{s}": Scorer.load(OUT / f"seed-{s}.json") for s in SEEDS}
    logs = {n: json.loads((OUT / f"{n}.json").read_text(encoding="utf-8")) for n in agents}
    runner, names = Runner(agents), [*SIMPLE, "q_learning_7b", "replanning", *agents]
    validation = [make(*c) for c in batch("validation", 100)]
    scores = {n: statistics.mean(runner.run(n, *c, 0)["reward"] for c in validation) for n in names}
    agent, rule = max(agents, key=scores.get), max(SIMPLE, key=scores.get)
    bar = max((*SIMPLE, "replanning"), key=scores.get)
    cases = [(g, f, s, *make(f, s), 0) for g in ("test", "unseen") for f, s in data[g]["cases"]]
    snapshot, _ = convert(DEMO)
    snapshot["menu"] = {1: "Paneer Tikka", 2: "Chicken Curry", 3: "Jeera Rice", 4: "Dal Tadka"}
    cases += [("demo", p, s, snapshot, apply_preset(snapshot, p), s) for p in PRESETS if p != "current" for s in DEMO_SEEDS]
    rows = []
    for group, family, seed, snap, scenario, stream in cases:
        label = dict(set=group, family=family, seed=seed)
        mine = [dict(label, policy=n, **runner.run(n, snap, scenario, stream)) for n in names]
        rows += [*mine, dict(label, policy="best_found", **best_found(snap, scenario, stream, mine))]

    def title(n):
        return {"best_found": "Best schedule found (knows the future)", agent: "**Order-level agent**"}.get(n, NAMES.get(n, n))

    def verdict(other):
        _, low, high = interval(gaps(rows, agent, other, "reward", "test"))
        return "better than" if low > 0 else "worse than" if high < 0 else "not distinguishable from"
    out = ["# Phase 7B.1: choosing individual orders", "",
           f"Commit `{code['commit']}`, uncommitted changes: {code['dirty']}. `{PATH.name}` SHA-256 `{hashlib.sha256(PATH.read_bytes()).hexdigest()}`.",
           f"Agent `{agent}`, checkpoint SHA-256 `{hashlib.sha256((OUT / f'{agent}.json').read_bytes()).hexdigest()}`. All scenarios are synthetic.", "",
           "Validation reward: " + ", ".join(f"{NAMES.get(n, n)} {v:.3f}" for n, v in scores.items()) + ".", "",
           f"**Main results, {len(data['test']['cases'])} test scenarios, reward:**", "",
           f"- Against {NAMES[rule]}, the strongest rule: {shown(gaps(rows, agent, rule, 'reward', 'test'), 3)}. The agent is **{verdict(rule)}** it."]
    if bar != rule:
        out.append(f"- Against {NAMES[bar]}, the strongest untrained policy: {shown(gaps(rows, agent, bar, 'reward', 'test'), 3)}. The agent is **{verdict(bar)}** it.")
    out += [f"- {title(n)} against Collaborative: {shown(gaps(rows, n, 'collaborative', 'reward', 'test'), 3)}." for n in (rule, "replanning", agent)]
    listed = [*SIMPLE, "q_learning_7b", "replanning", agent, "best_found"]
    for group, words in (("test", "Test set"), ("unseen", "Conditions never used in training"), ("demo", "Demo restaurant, six presets")):
        out += ["", f"## {words}", "", *table(rows, listed, group, title), "", "Agent minus each policy, paired, mean and 95% interval:", "",
                "| Against | Reward | Completed | Mean wait | 90th pct. wait | Waited over 60 min | Longest wait |", "|---|---|---|---|---|---|---|"]
        out += [f"| {title(n)} | " + " | ".join(shown(gaps(rows, agent, n, f, group)) for f in ("reward", "completed", "mean_wait", "p90_wait", "starved", "max_wait")) + " |"
                for n in listed if n != agent]
    out += ["", "## Each condition, reward above Collaborative", "",
            "| Set | Condition | Shortest first | Replanning | Agent | Best found | Agent minus Replanning |", "|---|---|---|---|---|---|---|"]
    for group, family in dict.fromkeys((r["set"], r["family"]) for r in rows):
        out.append(f"| {group} | {family} | " + " | ".join(shown(gaps(rows, p, "collaborative", "reward", group, [family])) for p in ("shortest", "replanning", agent, "best_found"))
                   + f" | {shown(gaps(rows, agent, 'replanning', 'reward', group, [family]))} |")
    out += ["", "## Training seeds", "",
            f"| Seed | Seconds | Development reward by round | Validation | Test minus {NAMES[rule]} | Test minus Replanning |", "|---|---:|---|---:|---|---|"]
    out += [f"| {n[-1]} | {logs[n]['seconds']:.0f} | {', '.join(str(m['development']) for m in logs[n]['metrics'])} | {scores[n]:.3f} | "
            f"{shown(gaps(rows, n, rule, 'reward', 'test'), 3)} | {shown(gaps(rows, n, 'replanning', 'reward', 'test'), 3)} |" for n in agents]
    out += ["", "## Cost and behaviour", "", "| Policy | Milliseconds per decision, mean | 95th percentile | Decisions where it waited on purpose |", "|---|---:|---:|---:|"]
    for n in ("shortest", "replanning", agent):
        kitchen, spent = OrderEnv(), []

        def timed(k, choices, inner=runner.level[n]):
            begin = perf_counter()
            answer = inner(k, choices)
            spent.append(1000 * (perf_counter() - begin))
            return answer
        for _, _, _, snap, scenario, stream in cases[:120]:
            play(kitchen, timed, snap, scenario, stream)
        mine = [r for r in rows if r["policy"] == n]
        out.append(f"| {title(n)} | {statistics.mean(spent):.2f} | {percentile(spent, .95):.2f} | {100 * sum(r['waits'] for r in mine) / sum(r['decisions'] for r in mine):.1f}% |")
    out += ["", f"Limits broken in all {len(rows)} episodes: {sum(r['violations'] for r in rows)}."]
    write("test", rows, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--feasibility", action="store_true")
    args = parser.parse_args()
    if args.freeze:
        with PATH.open("x", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(frozen(), separators=(",", ":")) + "\n")
    else:
        saved = json.loads(PATH.read_text(encoding="utf-8"))
        state = provenance(saved)
        if state["dirty"]:
            raise SystemExit("Commit first: results must name the code they measure.")
        if saved != json.loads(json.dumps(frozen())):
            raise SystemExit("The scenario generator no longer produces the frozen scenarios.")
        if args.feasibility:
            feasibility(state)
        else:
            test(state, saved)
