"""Train the Q-learning agents, one after another on one CPU core. Outputs go to artifacts/rl, which Git ignores.

python -m rl.train                     five seeds with the standard reward, and one seed for each other reward
python -m rl.train --episodes 300 --only standard-1     smoke run
"""
import argparse
import csv
import shutil
import statistics
from pathlib import Path
from time import perf_counter

from rl.environment import SchedulingEnv, Weights, play
from rl.qlearning import Config, train
from rl.scenarios import batch, make

OUT = Path(__file__).parent.parent / "artifacts" / "rl"
SEEDS = range(1, 6)
WEIGHTS = {"standard": Weights(), "completion_only": Weights(waiting=0, overdue=0), "waiting_heavy": Weights(waiting=3 / 60, overdue=3 / 60),
           "with_utilization": Weights(utilization=1.0)}
RUNS = {**{f"standard-{s}": ("standard", s) for s in SEEDS}, **{f"{w}-1": (w, 1) for w in WEIGHTS if w != "standard"}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=Config().episodes)
    parser.add_argument("--only", choices=list(RUNS), nargs="*")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(args.out).free < 10 ** 9:
        raise SystemExit("Less than 1 GB is free.")
    cases = [make(*c) for c in batch("validation", 10)]  # a fixed part of validation, for the learning curve only
    for name in args.only or RUNS:
        weights, seed = WEIGHTS[RUNS[name][0]], RUNS[name][1]
        env, begin = SchedulingEnv(weights), perf_counter()
        agent, metrics = train(Config(episodes=args.episodes, seed=seed), weights,
                               lambda a: dict(validation=round(statistics.mean(play(env, a.act, *c) for c in cases), 3)))
        taken = round(perf_counter() - begin, 1)
        agent.save(args.out / f"{name}.json", seconds=taken)
        with open(args.out / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(metrics[0]) if metrics else ["episode"])
            writer.writeheader()
            writer.writerows(metrics)
        print(name, f"{taken} s", metrics[-1] if metrics else "", flush=True)


if __name__ == "__main__":
    main()
