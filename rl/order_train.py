"""Train the order-level agents, one after another on one CPU core, to artifacts/rl_orders, which Git ignores.

python -m rl.order_train                              five seeds
python -m rl.order_train --episodes 300 --seeds 1     smoke run
"""
import argparse
import shutil
import statistics
from pathlib import Path
from time import perf_counter

from rl.kitchen import opening
from rl.order_scenarios import batch, make
from rl.orders import Config, complete, train

OUT = Path(__file__).parent.parent / "artifacts" / "rl_orders"
SEEDS = range(1, 6)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=Config().episodes)
    parser.add_argument("--seeds", type=int, nargs="*", default=list(SEEDS))
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(args.out).free < 10 ** 9:
        raise SystemExit("Less than 1 GB is free.")
    cases = [make(*c) for c in batch("development", 100)]  # for the learning curve only
    for seed in args.seeds:
        begin = perf_counter()
        agent, metrics = train(Config(seed=seed, episodes=args.episodes),
                               progress=lambda a: dict(development=round(statistics.mean(complete(opening(*c), a) for c in cases), 3)))
        taken = round(perf_counter() - begin, 1)
        agent.save(args.out / f"seed-{seed}.json", seconds=taken, metrics=metrics)
        print(seed, f"{taken} s", metrics, flush=True)


if __name__ == "__main__":
    main()
