"""Phase 7B: the trained Q-learning agent against the existing policies, on frozen synthetic scenarios.

python -m evaluations.rl --freeze   write unseen_7b.json once (refuses to overwrite)
python -m evaluations.rl            score the checkpoints in artifacts/rl; writes new timestamped artifacts

Fixed before any training:
- The strongest existing policy is the one with the highest mean reward on validation. So is the agent used, out of five training seeds.
- The main result is the agent's reward minus the strongest policy's, paired by scenario, on the test set, with a 95% interval.
  The agent is called better only if that interval is above zero.
- Everything else is secondary and is not corrected for the number of comparisons.
Results use each test scenario once per policy. Nothing is tuned afterwards.
"""
import argparse
import copy
import csv
import hashlib
import json
import random
import statistics
from datetime import datetime, timezone
from time import perf_counter

import numpy as np
from scipy.stats import t as student
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold

from app.simulation import percentile, simulate
from app.simulation_api import PRESETS, apply_preset
from app.what_if import Question, analyse
from evaluations.run import DIR
from evaluations.simulation import DEMO, convert
from evaluations.specialists import provenance
from rl.environment import ACTIONS, FEATURES, SchedulingEnv, Weights, audit, play
from rl.qlearning import QAgent, discretize
from rl.scenarios import FAMILIES, UNSEEN, batch, make
from rl.train import OUT, RUNS, SEEDS, WEIGHTS

PATH = DIR / "unseen_7b.json"
STARVED = 60  # minutes of waiting; assumed, the restaurant records no target
SETS = {"test": 60, "unseen": 60}  # scenarios per family
DEMO_SEEDS = range(40_000_001, 40_000_021)
NAMES = dict(zip(ACTIONS, ("FIFO", "Feasible first", "Collaborative", "Collaborative, protect stock")))


def fingerprint(cases):
    return hashlib.sha256("\n".join(repr(make(*c)) for c in cases).encode()).hexdigest()


def frozen():
    sets = {"test": batch("test", SETS["test"]), "unseen": batch("unseen", SETS["unseen"], UNSEEN)}
    return {name: dict(cases=[list(c) for c in cases], scenarios_sha256=fingerprint(cases)) for name, cases in sets.items()}


def demo():
    snapshot, _ = convert(DEMO)
    snapshot["menu"] = {1: "Paneer Tikka", 2: "Chicken Curry", 3: "Jeera Rice", 4: "Dal Tadka"}
    return [(p, s, snapshot, apply_preset(snapshot, p)) for p in PRESETS if p != "current" for s in DEMO_SEEDS]


def chooser(name, agents, seed):
    """choose(observation) for a named policy."""
    if name in ACTIONS:
        return lambda _, a=ACTIONS.index(name): a
    if name == "random":
        rng = random.Random(f"random:{seed}")
        return lambda _: rng.randrange(len(ACTIONS))
    return agents[name].act


def measure(env, reward):
    """One finished episode as a row."""
    sim = env.sim
    new = [r for r in sim.orders.values() if r["arrived"] is not None]
    waits = [((r["started"] if r["started"] is not None else sim.end) - r["arrived"]) / 60 for r in new]
    done = sum(r["finished"] is not None for r in new)
    slots = sum(sim.capacity.values()) * sim.end
    return dict(reward=round(reward, 4), orders=len(new), completed=done, completion_rate=round(100 * done / len(new), 2) if new else None,
                mean_wait=round(statistics.mean(waits), 3) if new else None, p90_wait=round(percentile(waits, .9), 3) if new else None,
                max_wait=round(max(waits), 3) if new else None, unfinished=len(new) - done, starved=sum(w > STARVED for w in waits),
                utilization=round(100 * sum(sim.busy_time.values()) / slots, 2) if slots else None, decisions=env.decisions, violations=len(audit(sim)))


def planned(snapshot, scenario, current):
    """The Phase 6C analysis asked once, before the period. It is told the true arrival rate and any planned staffing or delivery
    change, which no other policy knows, but not the actual orders."""
    if scenario.arrivals:
        scenario = scenario.model_copy(update=dict(arrivals=[], arrivals_per_hour=min(60 * len(scenario.arrivals) / scenario.minutes, 240), max_quantity=3))
    best = analyse(snapshot, Question(scenario=scenario, current_policy=current, priority="waiting")).recommendation.candidate
    return best if best in ACTIONS else current


def interval(gaps):
    mean = statistics.mean(gaps)
    margin = float(student.ppf(.975, len(gaps) - 1)) * statistics.stdev(gaps) / len(gaps) ** .5
    return mean, mean - margin, mean + margin


def shown(gaps, digits=2):
    mean, low, high = interval(gaps)
    return f"{mean:+.{digits}f} ({low:+.{digits}f} to {high:+.{digits}f})"


def richer_state(current, episodes=500):
    """Would a fuller state help? At sampled decision points, play every distinct action and then `current` to the end on the same
    future. Learn each action's gain from the table's bins or from all features, and score the choices on held-out episodes."""
    rows, rng, env, base = [], random.Random(77), SchedulingEnv(), ACTIONS.index(current)
    for group, case in enumerate(batch("validation", episodes // len(FAMILIES))):
        case = (case[0], case[1] + 500_000)  # apart from the scenarios that choose the checkpoint
        snapshot, scenario = make(*case)
        obs, points = env.reset(snapshot, scenario), []
        while not env.done:
            points.append((obs, copy.deepcopy(env, {id(snapshot): snapshot, id(scenario): scenario})))
            obs, *_ = env.step(base if rng.random() < .8 else rng.randrange(len(ACTIONS)))
        for obs, start in rng.sample(points, min(3, len(points))):
            got = {}
            for action in range(len(ACTIONS)):
                same = start.equivalent(action)
                if same[0] < action:
                    got[action] = got[same[0]]
                    continue
                trial = copy.deepcopy(start, {id(snapshot): snapshot, id(scenario): scenario})
                total, done = 0.0, False
                a = action
                while not done:
                    _, reward, done, _ = trial.step(a)
                    total, a = total + reward, base
                got[action] = total
            rows.append((group, obs, discretize(obs), [got[a] - got[base] for a in range(len(ACTIONS))]))
    groups, gains = np.array([r[0] for r in rows]), np.array([r[3] for r in rows])
    x, picks = np.array([r[1] for r in rows]), {"table": np.zeros(len(rows), int), "features": np.zeros(len(rows), int)}
    for fit, held in GroupKFold(5).split(x, groups=groups):
        cells = {}
        for i in fit:
            cells.setdefault(rows[i][2], []).append(gains[i])
        for i in held:
            mean = np.mean(cells[rows[i][2]], axis=0) if rows[i][2] in cells else np.zeros(len(ACTIONS))
            picks["table"][i] = base if mean.max() <= 0 else mean.argmax()
        guess = np.stack([np.zeros(len(held)) if a == base else HistGradientBoostingRegressor(max_iter=100, max_depth=4, random_state=0)
                          .fit(x[fit], gains[fit, a]).predict(x[held]) for a in range(len(ACTIONS))], axis=1)
        picks["features"][held] = np.where(guess.max(axis=1) <= 0, base, guess.argmax(axis=1))
    index = np.arange(len(rows))
    return dict(points=len(rows), **{name: gains[index, p].tolist() for name, p in picks.items()}, perfect=gains.max(axis=1).tolist(),
                different=int((gains.max(axis=1) > 1e-9).sum()))


def main():
    data = json.loads(PATH.read_text(encoding="utf-8"))
    code = provenance(data)
    if code["dirty"]:
        raise SystemExit("Commit first: results must name the code they measure.")
    if data != json.loads(json.dumps(frozen())):
        raise SystemExit("The scenario generator no longer produces the frozen scenarios.")
    agents = {name: QAgent.load(OUT / f"{name}.json") for name in RUNS}
    logs = {name: list(csv.DictReader(open(OUT / f"{name}.csv", encoding="utf-8"))) for name in RUNS}
    seconds = {name: json.loads((OUT / f"{name}.json").read_text())["seconds"] for name in RUNS}

    # Choices made on validation.
    validation = [make(*c) for c in batch("validation", 50)]
    chosen, strongest = {}, {}
    for label, weights in WEIGHTS.items():
        env = SchedulingEnv(weights)
        fixed = {a: statistics.mean(play(env, chooser(a, agents, 0), *c) for c in validation) for a in ACTIONS}
        learned = {n: statistics.mean(play(env, agents[n].act, *c) for c in validation) for n in RUNS if RUNS[n][0] == label}
        strongest[label], chosen[label] = max(fixed, key=fixed.get), max(learned, key=learned.get)
        print(label, fixed, learned, flush=True)
    best, agent = strongest["standard"], chosen["standard"]
    standard = [f"standard-{s}" for s in SEEDS]

    # Every policy once on every scenario.
    everything = [("test", f, s, *make(f, s), 0) for f, s in data["test"]["cases"]] + [("unseen", f, s, *make(f, s), 0) for f, s in data["unseen"]["cases"]]
    everything += [("demo", p, s, snapshot, scenario, s) for p, s, snapshot, scenario in demo()]
    rows, env, plans = [], SchedulingEnv(), {}
    for group, family, seed, snapshot, scenario, stream in everything:
        key = (group, family, None if group == "demo" else seed)
        if key not in plans:
            plans[key] = planned(snapshot, scenario, best)
        for name in (*ACTIONS, "random", "what_if", *standard):
            reward = play(env, chooser(plans[key] if name == "what_if" else name, agents, f"{family}:{seed}"), snapshot, scenario, stream)
            rows.append(dict(set=group, family=family, seed=seed, policy=name, **measure(env, reward)))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with open(DIR / f"results_7b_{stamp}.csv", "x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    def values(policy, field, group, family=None):
        return [r[field] for r in rows if r["policy"] == policy and r["set"] == group and family in (None, r["family"])]

    def gaps(a, b, field, group, family=None):
        return [x - y for x, y in zip(values(a, field, group, family), values(b, field, group, family)) if x is not None and y is not None]

    def title(name):
        return {"random": "Random", "what_if": "What-if analysis (told the true rate)", agent: "**Q-learning**"}.get(name, NAMES.get(name, name))
    main_result = interval(gaps(agent, best, "reward", "test"))
    verdict = "better than" if main_result[1] > 0 else "worse than" if main_result[2] < 0 else "not distinguishable from"
    out = ["# Phase 7B: Q-learning against the existing policies", "",
           f"Commit `{code['commit']}`, uncommitted changes: {code['dirty']}. `{PATH.name}` SHA-256 `{hashlib.sha256(PATH.read_bytes()).hexdigest()}`.",
           f"Agent `{agent}`, checkpoint SHA-256 `{hashlib.sha256((OUT / f'{agent}.json').read_bytes()).hexdigest()}`. All scenarios are synthetic.", "",
           f"Strongest existing policy on validation: **{NAMES[best]}**. Main result, {len(values(agent, 'reward', 'test'))} test scenarios: the agent's reward is "
           f"{shown(gaps(agent, best, 'reward', 'test'), 3)} against it, so it is **{verdict}** it.", ""]
    for group, words in (("test", "Test set: conditions seen in training, new kitchens and orders"), ("unseen", "Conditions never used in training"),
                         ("demo", "Demo restaurant, six presets")):
        out += [f"## {words}", "", "| Policy | Reward | Completed | Completion % | Mean wait | 90th pct. wait | Longest wait | Unfinished | Waited over 60 min | Limits broken |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for name in (*ACTIONS, "random", "what_if", agent):
            def mean(field):
                return statistics.mean(v for v in values(name, field, group) if v is not None)
            out.append(f"| {title(name)} | {mean('reward'):.2f} | {mean('completed'):.2f} | {mean('completion_rate'):.1f} | {mean('mean_wait'):.2f} | {mean('p90_wait'):.1f} | "
                       f"{mean('max_wait'):.1f} | {mean('unfinished'):.2f} | {mean('starved'):.2f} | {sum(values(name, 'violations', group))} |")
        out += ["", f"Agent minus each policy, paired by scenario, mean and 95% interval ({len(values(agent, 'reward', group))} scenarios):", "",
                "| Against | Reward | Completed | Mean wait | 90th pct. wait | Waited over 60 min | Reward higher / equal / lower |", "|---|---|---|---|---|---|---|"]
        for name in (*ACTIONS, "random", "what_if"):
            g = gaps(agent, name, "reward", group)
            out.append(f"| {title(name)} | " + " | ".join(shown(gaps(agent, name, f, group)) for f in ("reward", "completed", "mean_wait", "p90_wait", "starved"))
                       + f" | {sum(x > 1e-9 for x in g)} / {sum(abs(x) <= 1e-9 for x in g)} / {sum(x < -1e-9 for x in g)} |")
        out.append("")
    out += [f"## Each condition: agent minus {NAMES[best]}", "", "| Set | Condition | Reward | Completed | Mean wait | Hindsight: best fixed policy per scenario, reward |", "|---|---|---|---|---|---|"]
    for group, family in dict.fromkeys((r["set"], r["family"]) for r in rows):
        top = [max(x) - b for *x, b in zip(*(values(a, "reward", group, family) for a in ACTIONS), values(best, "reward", group, family))]
        out.append(f"| {group} | {family} | " + " | ".join(shown(gaps(agent, best, f, group, family)) for f in ("reward", "completed", "mean_wait")) + f" | {statistics.mean(top):+.2f} |")
    out += ["", "The last column needs the future, so no policy can reach it by switching once. It shows how much a better fixed choice could add.", "",
            "## Training stability", "", f"| Seed | Seconds | States visited | Validation curve, reward at each fifth of training | Test reward minus {NAMES[best]} |", "|---|---:|---:|---|---|"]
    for name in standard:
        curve = [x["validation"] for x in logs[name]]
        out.append(f"| {name[-1]} | {seconds[name]:.0f} | {len(agents[name].q)} | {', '.join(curve[max(len(curve) // 5, 1) - 1::max(len(curve) // 5, 1)])} | {shown(gaps(name, best, 'reward', 'test'), 3)} |")
    out += ["", "## What the agent does", "", "| Set | " + " | ".join(NAMES.values()) + f" | Orders started differ from {NAMES[best]} |", "|---|" + "---:|" * (len(ACTIONS) + 1)]
    latency = []
    for group in ("test", "unseen", "demo"):
        counts, differ = [0] * len(ACTIONS), 0
        for g, _, _, snapshot, scenario, stream in everything:
            if g != group:
                continue
            obs = env.reset(snapshot, scenario, stream)
            while not env.done:
                begin = perf_counter()
                a = agents[agent].act(obs)
                latency.append((perf_counter() - begin) * 1e6)
                counts[a] += 1
                differ += ACTIONS.index(best) not in env.equivalent(a)
                obs, *_ = env.step(a)
        total = sum(counts) or 1
        out.append(f"| {group} | " + " | ".join(f"{100 * c / total:.0f}%" for c in counts) + f" | {100 * differ / total:.1f}% of {total} decisions |")
    out += ["", f"Choosing an action takes {statistics.median(latency):.0f} µs at the median and {percentile(latency, .95):.0f} µs at the 95th percentile, "
            "after the four policies have proposed their orders.", "", "## Other reward weights", "",
            "Each agent was trained with one seed and is judged by its own reward against the strongest existing policy under that reward (chosen on validation).", "",
            "| Reward | Strongest policy | Reward difference | Completed | Mean wait |", "|---|---|---|---|---|"]
    cases = [(s, sc) for g, _, _, s, sc, _ in everything if g == "test"]
    for label, weights in WEIGHTS.items():
        scored = SchedulingEnv(weights)
        pair = []
        for name in (chosen[label], strongest[label]):
            pair.append([measure(scored, play(scored, chooser(name, agents, 0), *c)) for c in cases])
        out.append(f"| {label} | {NAMES[strongest[label]]} | " + " | ".join(
            shown([a[f] - b[f] for a, b in zip(*pair) if a[f] is not None]) for f in ("reward", "completed", "mean_wait")) + " |")
    probe = richer_state(best)
    out += ["", "## Would a richer state or a DQN help?", "",
            f"{probe['points']} decision points from separate scenarios. Every action was tried on the same future, followed by {NAMES[best]}. Gain in episode reward from one changed decision, held-out:", "",
            "| Choice learned from | Mean gain |", "|---|---|", f"| The table's bins | {shown(probe['table'], 3)} |", f"| All {len(FEATURES)} features, gradient boosting | {shown(probe['features'], 3)} |",
            f"| Perfect knowledge of the future | {shown(probe['perfect'], 3)} |", "", f"A different action would have been better at {probe['different']} of {probe['points']} points.", ""]
    late = [(s, sc) for g, f, _, s, sc, _ in everything if f == "surprise_delivery"]
    known = [simulate(*c, "fifo").metrics for c in late]
    blind = [r for r in rows if r["family"] == "surprise_delivery" and r["policy"] == "fifo"]
    out += ["## Access to future information", "", "The simulator's FIFO keeps a place for an order that a scheduled delivery will rescue. No other policy reads future events. "
            "Here FIFO cannot see deliveries either. Simulator FIFO minus this one, on the surprise deliveries:", "",
            f"completed {shown([a.completed - b['completed'] for a, b in zip(known, blind)])}, mean wait {shown([a.mean_wait - b['mean_wait'] for a, b in zip(known, blind)])}.", "",
            f"Limits broken in all {len(rows)} episodes: {sum(r['violations'] for r in rows)}."]
    text = "\n".join(out) + "\n"
    with open(DIR / f"summary_7b_{stamp}.md", "x", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    if parser.parse_args().freeze:
        with PATH.open("x", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(frozen(), separators=(",", ":")) + "\n")
    else:
        main()
