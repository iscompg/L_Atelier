"""Rerun the original benchmark in either Phase 4A mode, preserving prior artifacts."""
import argparse
from datetime import datetime, timezone
from evaluations import run as benchmark

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("agent","chat","adaptive"))
    parser.add_argument("--phase", choices=("4a","4a1"), default="4a")
    args = parser.parse_args()
    mode = args.mode
    suffix = f"_{args.phase}_{mode}"
    for filename in ("results"+suffix+".csv","summary"+suffix+".md"):
        if (benchmark.DIR/filename).exists():
            suffix += datetime.now(timezone.utc).strftime("_%Y%m%dT%H%M%S%fZ")
            break
    benchmark.SUFFIX = suffix
    benchmark.run("/ai/"+mode)

if __name__ == "__main__":
    main()
