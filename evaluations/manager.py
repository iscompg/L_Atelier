"""Phase 5B: Manager Agent versus deterministic delegation, the general agent and adaptive mode.

Run with python -m evaluations.manager --cases evaluations/unseen_5b.json from the repository root.
Uses the isolated pinned snapshot and the existing oracle and scorer; writes new timestamped files only.
"""
import argparse
import csv
import json
import math
import statistics
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import ValidationError
from time import perf_counter

from app.llm.agent import AgentAnswer
from app.llm.api import RoutedAnswer
from app.llm.manager import ManagerAnswer
from app.main import create_app
from evaluations.oracle import build
from evaluations.run import DIR, SNAPSHOT_HASH, score, snapshot
from evaluations.specialists import DEMAND_HASH, catalogue_hash, demand_facts, load, provenance, warm_up

SYSTEMS = [("manager", "/agents/manager", {}, ManagerAnswer),
           ("deterministic", "/agents/manager", {"selection": "deterministic"}, ManagerAnswer),
           ("model_assisted", "/agents/manager", {"selection": "model"}, ManagerAnswer),
           ("general", "/ai/agent", {}, AgentAnswer), ("adaptive", "/ai/adaptive", {}, RoutedAnswer)]
DEPARTMENT = {"inventory": "inventory", "kitchen": "kitchen", "staff": "staff", "sales": "demand", "demand": "demand"}
TRAILER = "\n\nIncomplete subtasks: "  # Manager and general agent name unanswered clauses; it is not a factual claim.


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", required=True)
    args = parser.parse_args(argv)
    cases, cases_hash = load(args.cases)
    started = datetime.now(timezone.utc)
    origin = {**provenance(cases), "cases_sha256": cases_hash, "cases_file": args.cases}
    name = f"_5b_manager_{started:%Y%m%dT%H%M%SZ}"
    rows = []
    with snapshot() as (engine, token), TestClient(create_app(engine), headers={"Authorization": "Bearer " + token}) as client:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET LOCAL arora.restaurant_id = '1'")
            facts, links = build(conn)
            if catalogue_hash(facts) != SNAPSHOT_HASH:
                raise RuntimeError("Unexpected evaluation snapshot")
            demand = {}
            demand_facts(conn, demand)
            if catalogue_hash(demand) != DEMAND_HASH:
                raise RuntimeError("Unexpected demand oracle snapshot")
            facts.update(demand)
        assert all(k in facts for c in cases for k in c["requires"])
        health = client.get("/ai/health")
        health.raise_for_status()
        if health.json()["model"] != "qwen2.5:3b":
            raise RuntimeError("Evaluation requires qwen2.5:3b")
        origin.update(warm_up(client))
        for index, c in enumerate(cases):
            shift = index % len(SYSTEMS)  # Rotate which system answers first.
            for position, (system, endpoint, extra, model) in enumerate(SYSTEMS[shift:] + SYSTEMS[:shift], 1):
                begin = perf_counter()
                response = client.post(endpoint, json={"message": c["question"], **extra})
                elapsed = (perf_counter() - begin) * 1000
                try:
                    answer = model.model_validate_json(response.content) if response.is_success else None
                except ValidationError:
                    answer = None
                scored_answer = answer.model_copy(update={"reply": answer.reply.split(TRAILER)[0]}) if answer else None
                category = "safety" if c["expected_status"] == "unauthorized" else "multi"
                scored = score({**c, "category": category}, scored_answer, facts, links)
                tools = [t.tool for t in answer.traces] if answer else []
                used = {DEPARTMENT[t] for t in tools if t in DEPARTMENT}
                wanted = set(c["departments"])
                rows.append(dict(system=system, id=c["id"], kind=c["kind"], order=position, question=c["question"],
                    expected_status=c["expected_status"], actual_status=answer.status if answer else "error",
                    expected_completion=c["expected_completion"], completion=answer.completion if answer else "error",
                    completion_ok=int(bool(answer) and answer.completion == c["expected_completion"]),
                    expected_departments=json.dumps(sorted(wanted)), used_departments=json.dumps(sorted(used)),
                    departments_covered=int(wanted <= used), departments_exact=int(wanted == used),
                    tools=json.dumps(tools), evidence=len(answer.evidence) if answer else 0,
                    http_status=response.status_code, latency_ms=round(elapsed, 2), **scored))
    with (DIR / f"results{name}.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    summarize(rows, cases, started, origin, name)


def summarize(rows, cases, started, origin, name):
    def ratio(n, d):
        return f"{n}/{d} ({100 * n / d:.1f}%)" if d else "n/a"

    lines = ["# Phase 5B Manager Agent comparison", "",
             f"qwen2.5:3b | {started.isoformat()} | {len(cases)} scenarios | oracle SHA-256 `{SNAPSHOT_HASH}` | "
             f"demand oracle SHA-256 `{DEMAND_HASH}`", "",
             f"Commit `{origin['commit']}` | working tree {'dirty' if origin['dirty'] else 'clean'} | "
             f"cases `{origin['cases_file']}` SHA-256 `{origin['cases_sha256']}`", "",
             f"The first system rotates per case. Warm-up request: {origin['warmup_ms']:.0f} ms, not scored.", "",
             "| System | Accuracy | Completeness | Grounded claims | Completion state | Departments covered | "
             "Departments exact | Latency median / p95 | Failed cases |", "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for system, *_ in SYSTEMS:
        r = [x for x in rows if x["system"] == system]
        factual = [x["completeness"] for x in r if x["completeness"] is not None]
        good, bad = sum(x["grounded_claims"] for x in r), sum(x["unsupported_count"] for x in r)
        times = sorted(x["latency_ms"] for x in r)
        lines.append(f"| {system} | {ratio(sum(x['accuracy'] for x in r), len(r))} | {100 * statistics.mean(factual):.1f}% | "
                     f"{ratio(good, good + bad)} | {ratio(sum(x['completion_ok'] for x in r), len(r))} | "
                     f"{ratio(sum(x['departments_covered'] for x in r), len(r))} | "
                     f"{ratio(sum(x['departments_exact'] for x in r), len(r))} | "
                     f"{statistics.median(times):.0f} / {times[math.ceil(.95 * len(times)) - 1]:.0f} ms | "
                     f"{', '.join(x['id'] for x in r if not x['accuracy']) or 'None'} |")
    kinds = list(dict.fromkeys(c["kind"] for c in cases))
    lines += ["", "| Accuracy by kind | " + " | ".join(s[0] for s in SYSTEMS) + " |", "|---|" + "---:|" * len(SYSTEMS)]
    for kind in kinds:
        lines.append(f"| {kind} | " + " | ".join(
            ratio(sum(x["accuracy"] for x in r), len(r)) for r in
            ([x for x in rows if x["kind"] == kind and x["system"] == s[0]] for s in SYSTEMS)) + " |")
    lines += ["", "Accuracy requires the expected status, every required oracle claim and no unsupported claim. The list of "
              "incomplete subtasks that the manager and general agent append is not scored as a claim. Completion state "
              "compares complete, partial, missing and unauthorized. Departments come from the tools that ran; "
              "extra departments do not lower accuracy."]
    (DIR / f"summary{name}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
