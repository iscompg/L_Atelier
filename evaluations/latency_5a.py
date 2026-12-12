"""Phase 5A latency diagnosis: where specialist and general agent time goes on inventory/kitchen cases.

Run with python -m evaluations.latency_5a [--repeats 3]. Isolated schema, alternating order,
new timestamped results_5a_latency_*.csv and summary_5a_latency_*.md. Model and SQL time are
measured in this process by wrapping the Ollama client and engine; application code is unchanged.
"""
import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from time import perf_counter

from fastapi.testclient import TestClient
from sqlalchemy import event

from app.llm.ollama import Ollama
from app.main import create_app
from evaluations.run import DIR, snapshot
from evaluations.specialists import CASES, WARMUP, provenance, warm_up

SELECTED = [c for c in CASES if c[0] in ("inventory", "kitchen")]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3, choices=range(1, 11))
    args = parser.parse_args(argv)
    cases = [dict(department=d, id=i, question=q) for d, i, q, _, _ in SELECTED]
    origin = provenance(cases)
    started = datetime.now(timezone.utc)
    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    usage = defaultdict(float)
    original = Ollama.request

    def timed_request(self, path, payload=None):
        begin = perf_counter()
        data = None
        try:
            data = original(self, path, payload)
            return data
        finally:
            # Ollama reports token counts and nanosecond durations in each response.
            for key in ("prompt_eval_count", "eval_count", "load_duration", "prompt_eval_duration", "eval_duration"):
                if isinstance(data, dict) and isinstance(data.get(key), int):
                    usage[key] += data[key] / (1e6 if key.endswith("duration") else 1)
            usage["model_ms"] += (perf_counter() - begin) * 1000
            usage["model_calls"] += 1
            usage["prompt_chars"] += len(json.dumps(payload or {}))

    rows, sequence = [], 0
    with snapshot() as (engine, token), TestClient(create_app(engine), headers={"Authorization": "Bearer " + token}) as client:
        @event.listens_for(engine, "before_cursor_execute")
        def before(conn, cursor, statement, parameters, context, executemany):
            conn.info.setdefault("sql_started", []).append(perf_counter())

        @event.listens_for(engine, "after_cursor_execute")
        def after(conn, cursor, statement, parameters, context, executemany):
            usage["sql_ms"] += (perf_counter() - conn.info["sql_started"].pop()) * 1000
            usage["sql_statements"] += 1

        origin.update(warm_up(client))
        Ollama.request = timed_request
        try:
            systems = [("specialist", None), ("general", "/ai/agent")]
            for rep in range(args.repeats):
                for index, c in enumerate(cases):
                    order = systems if (index + rep) % 2 == 0 else systems[::-1]
                    for position, (system, endpoint) in enumerate(order, 1):
                        usage.clear()
                        sequence += 1
                        begin = perf_counter()
                        response = client.post(endpoint or f"/agents/{c['department']}", json={"message": c["question"]})
                        total = (perf_counter() - begin) * 1000
                        body = response.json() if response.is_success else {}
                        nodes = {e["node"]: e["elapsed_ms"] for e in body.get("agent_trace", [])
                                 if e.get("outcome") == "elapsed"}
                        rows.append(dict(sequence=sequence, rep=rep + 1, system=system, id=c["id"], order=position,
                            http_status=response.status_code, total_ms=round(total, 2),
                            model_ms=round(usage["model_ms"], 2), model_calls=int(usage["model_calls"]),
                            prompt_chars=int(usage["prompt_chars"]), sql_ms=round(usage["sql_ms"], 2),
                            sql_statements=int(usage["sql_statements"]),
                            other_ms=round(total - usage["model_ms"] - usage["sql_ms"], 2),
                            prompt_tokens=int(usage["prompt_eval_count"]), output_tokens=int(usage["eval_count"]),
                            load_ms=round(usage["load_duration"], 2), prompt_eval_ms=round(usage["prompt_eval_duration"], 2),
                            output_ms=round(usage["eval_duration"], 2),
                            **{f"{n}_ms": nodes.get(n) for n in ("plan", "run_tools", "analyse", "verify")}))
        finally:
            Ollama.request = original
    with (DIR / f"results_5a_latency_{stamp}.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    summarize(rows, started, stamp, origin, args.repeats)


def summarize(rows, started, stamp, origin, repeats):
    def med(values):
        values = [v for v in values if v is not None]
        return f"{statistics.median(values):.0f}" if values else "n/a"

    def p95(values):
        values = sorted(values)
        return f"{values[math.ceil(.95 * len(values)) - 1]:.0f}"

    lines = ["# Phase 5A latency diagnosis", "",
             f"qwen2.5:3b | {started.isoformat()} | {len(SELECTED)} inventory/kitchen cases x {repeats} repeats x 2 systems",
             f"Commit `{origin['commit']}` | working tree {'dirty' if origin['dirty'] else 'clean'} | "
             f"cases SHA-256 `{origin['cases_sha256']}`", "",
             "Order alternates per case and repeat. Model time wraps every Ollama HTTP request; SQL time wraps every "
             "statement on the evaluation engine.",
             f"Warm-up before timing: POST /agents/{WARMUP[0]} took {origin['warmup_ms']:.0f} ms "
             f"(HTTP {origin['warmup_status']}), not measured.", "",
             "| System | Total median / p95 | Model median | Model calls | Prompt chars median | SQL median | "
             "SQL statements median | Other median |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for system in ("specialist", "general"):
        r = [x for x in rows if x["system"] == system]
        lines.append(f"| {system} | {med(x['total_ms'] for x in r)} / {p95([x['total_ms'] for x in r])} | "
                     f"{med(x['model_ms'] for x in r)} | {sum(x['model_calls'] for x in r)} | "
                     f"{med(x['prompt_chars'] for x in r)} | {med(x['sql_ms'] for x in r)} | "
                     f"{med(x['sql_statements'] for x in r)} | {med(x['other_ms'] for x in r)} |")
    lines += ["", "| System | Prompt tokens evaluated median | Prompt eval median | Output tokens median | "
              "Output median | Load median |", "|---|---:|---:|---:|---:|---:|"]
    for system in ("specialist", "general"):
        r = [x for x in rows if x["system"] == system and x["model_calls"]]
        lines.append(f"| {system} | {med(x['prompt_tokens'] for x in r)} | {med(x['prompt_eval_ms'] for x in r)} | "
                     f"{med(x['output_tokens'] for x in r)} | {med(x['output_ms'] for x in r)} | {med(x['load_ms'] for x in r)} |")
    spec = [x for x in rows if x["system"] == "specialist"]
    lines += ["", "Specialist node medians (ms): " + ", ".join(
        f"{n} {med(x[f'{n}_ms'] for x in spec)}" for n in ("plan", "run_tools", "analyse", "verify")), "",
        "| Position | System | Total median | Model median |", "|---|---|---:|---:|"]
    for position in (1, 2):
        for system in ("specialist", "general"):
            r = [x for x in rows if x["system"] == system and x["order"] == position]
            lines.append(f"| {'first' if position == 1 else 'second'} | {system} | {med(x['total_ms'] for x in r)} | "
                         f"{med(x['model_ms'] for x in r)} |")
    first = rows[0]
    lines += ["", f"First request of the run: {first['system']} {first['id']}, {first['total_ms']:.0f} ms total, "
              f"{first['model_ms']:.0f} ms model.", "", "Slowest five:"]
    for x in sorted(rows, key=lambda x: -x["total_ms"])[:5]:
        lines.append(f"- #{x['sequence']} {x['system']} {x['id']}: {x['total_ms']:.0f} ms (model {x['model_ms']:.0f}, "
                     f"SQL {x['sql_ms']:.0f} over {x['sql_statements']} statements)")
    (DIR / f"summary_5a_latency_{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
