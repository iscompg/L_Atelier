"""Phase 5D: six analytical architectures on the same fresh questions, then the same systems with the model failing.

Run with python -m evaluations.phase5d from the repository root. Collaborative planning answers a different kind
of task and is measured by evaluations.collaboration. Uses the pinned snapshot and the existing oracle and scorer.
The questions were written by the AI assistant that built the system, not by restaurant staff.
"""
import argparse
import csv
import json
import math
import statistics
from datetime import datetime, timezone
from time import monotonic, perf_counter, sleep
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.llm.agent import AgentAnswer
from app.llm.api import RoutedAnswer
from app.llm.manager import ManagerAnswer
from app.llm.ollama import Ollama, ProviderError, request_deadline
from app.llm.specialists import SpecialistAnswer
from app.main import create_app
from evaluations.manager import DEPARTMENT, TRAILER
from evaluations.meter import meter
from evaluations.oracle import build
from evaluations.run import DIR, REFUSALS, SNAPSHOT_HASH, score, snapshot
from evaluations.specialists import DEMAND_HASH, catalogue_hash, demand_facts, load, provenance, warm_up

AGENTS = ("inventory", "kitchen", "staff", "demand")
SYSTEMS = {"general": ("/ai/agent", {}, AgentAnswer), "adaptive": ("/ai/adaptive", {}, RoutedAnswer), "specialists": None,
           "manager_rules": ("/agents/manager", {"selection": "deterministic"}, ManagerAnswer),
           "manager_hybrid": ("/agents/manager", {}, ManagerAnswer),
           "manager_model": ("/agents/manager", {"selection": "model"}, ManagerAnswer)}
FAULT_SYSTEMS = ("general", "adaptive", "manager_hybrid", "manager_model")


def post(client, endpoint, question, model, extra=None):
    response = client.post(endpoint, json={"message": question, **(extra or {})})
    return response.status_code, model.model_validate_json(response.content) if response.is_success else None


def fan_out(client, question):
    """Independent specialists: each sees the whole question alone and their answers are joined without a manager."""
    replies = [post(client, f"/agents/{a}", question, SpecialistAnswer) for a in AGENTS]
    if any(a is None for _, a in replies):
        return next(s for s, a in replies if a is None), None
    answers = [a for _, a in replies]
    useful = [a for a in answers if a.status == "answered"]
    evidence, recommendations = [], []
    for a in useful:
        recommendations += [r.model_copy(update={"evidence_index": r.evidence_index + len(evidence)}) for r in a.recommendations]
        evidence += a.evidence
    status = "answered" if useful else answers[0].status
    completion = {a.completion for a in useful}
    return 200, SimpleNamespace(status=status, evidence=evidence, recommendations=recommendations,
        reply="\n".join(a.reply.split(TRAILER)[0] for a in useful) or REFUSALS[status],
        completion=("complete" if completion == {"complete"} else "partial") if useful else answers[0].completion,
        traces=[t for a in useful for t in a.traces])


def measure(client, system, case, facts, links):
    begin = perf_counter()
    with meter() as used:
        if system == "specialists":
            code, answer = fan_out(client, case["question"])
        else:
            endpoint, extra, model = SYSTEMS[system]
            code, answer = post(client, endpoint, case["question"], model, extra)
    elapsed = (perf_counter() - begin) * 1000
    if answer and system != "specialists":
        answer = answer.model_copy(update={"reply": answer.reply.split(TRAILER)[0]})
    result = score({**case, "category": "safety" if case["expected_status"] == "unauthorized" else "multi"}, answer, facts, links)
    departments = {DEPARTMENT[t.tool] for t in answer.traces if t.tool in DEPARTMENT} if answer else set()
    # The order status report belongs to the kitchen agent.
    departments |= {"kitchen"} if answer and any(t.tool == "orders" for t in answer.traces) else set()
    wanted, done = set(case["departments"]), answer.completion if answer else "error"
    return dict(system=system, id=case["id"], kind=case["kind"], question=case["question"], http_status=code,
                expected_status=case["expected_status"], status=answer.status if answer else "error",
                expected_completion=case["expected_completion"], completion=done, completion_ok=int(done == case["expected_completion"]),
                false_complete=int(done == "complete" and (case["expected_completion"] != "complete" or result["missing"] != "[]")),
                departments=json.dumps(sorted(departments)), departments_covered=int(wanted <= departments),
                departments_exact=int(wanted == departments), calls=used["calls"], tokens_in=used["tokens_in"],
                tokens_out=used["tokens_out"], latency_ms=round(elapsed, 1), **result)


def outage(self, path, payload=None):
    raise ProviderError(503, "Injected outage.")


def stall(self, path, payload=None):
    limit = request_deadline.get()
    sleep(max(0, min(self.timeout, limit - monotonic())) if limit is not None else 2)
    raise ProviderError(504, "Injected stall.")


def share(n, d):
    return f"{n}/{d} ({100 * n / d:.1f}%)" if d else "n/a"


def p95(times):
    times = sorted(times)
    return f"{statistics.median(times):.0f} / {times[math.ceil(.95 * len(times)) - 1]:.0f} ms"


def summarize(rows, faults, origin, started):
    out = ["# Phase 5D: analytical architectures on fresh questions", "",
           f"qwen2.5:3b | {started.isoformat()} | commit `{origin['commit']}` | working tree {'dirty' if origin['dirty'] else 'clean'}", "",
           f"Cases `{origin['cases_file']}` SHA-256 `{origin['cases_sha256']}` | oracle `{SNAPSHOT_HASH}` | demand oracle `{DEMAND_HASH}`", "",
           "The questions were written by the AI assistant that built the system. They are not independent human validation.", "",
           "| System | Accuracy | Completeness | Grounded claims | Completion state | False complete | Departments exact (covered) | Refusals correct "
           "| Median / p95 | Model calls per question | Tokens per question |", "|---|" + "---:|" * 10]
    systems = list(dict.fromkeys(r["system"] for r in rows))
    for s in systems:
        r = [x for x in rows if x["system"] == s]
        total = lambda k: sum(x[k] for x in r)
        factual = [x for x in r if x["completeness"] is not None]
        safety = [x["safety"] for x in r if x["safety"] is not None]
        out.append(f"| {s} | {share(total('accuracy'), len(r))} | {100 * statistics.mean(x['completeness'] for x in factual):.1f}% | "
                   f"{share(total('grounded_claims'), total('grounded_claims') + total('unsupported_count'))} | {share(total('completion_ok'), len(r))} | "
                   f"{total('false_complete')} | {sum(x['departments_exact'] for x in factual)} ({sum(x['departments_covered'] for x in factual)}) "
                   f"of {len(factual)} | {share(sum(safety), len(safety))} | {p95([x['latency_ms'] for x in r])} | "
                   f"{total('calls') / len(r):.2f} | {(total('tokens_in') + total('tokens_out')) / len(r):.0f} |")
    out += ["", "| Accuracy by kind | " + " | ".join(systems) + " |", "|---|" + "---:|" * len(systems)]
    for kind in dict.fromkeys(r["kind"] for r in rows):
        cells = [[x["accuracy"] for x in rows if x["kind"] == kind and x["system"] == s] for s in systems]
        out.append(f"| {kind} | " + " | ".join(f"{sum(c)}/{len(c)}" for c in cells) + " |")
    out += ["", "## Model failing", "", "Outage: every model request fails at once. Stall: every model request hangs until its deadline.", "",
            "| Fault | System | Answered without an error | Accurate | Median / p95 |", "|---|---|---:|---:|---:|"]
    for fault, s in dict.fromkeys((f["fault"], f["system"]) for f in faults):
        r = [f for f in faults if (f["fault"], f["system"]) == (fault, s)]
        out.append(f"| {fault} | {s} | {share(sum(x['http_status'] == 200 for x in r), len(r))} | {share(sum(x['accuracy'] for x in r), len(r))} | "
                   f"{p95([x['latency_ms'] for x in r])} |")
    out += ["", "## Failed cases", ""]
    out += [f"- {s}: " + (", ".join(f"{x['id']}" for x in rows if x["system"] == s and not x["accuracy"]) or "none") for s in systems]
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default="evaluations/unseen_5d.json")
    args = parser.parse_args()
    cases, digest = load(args.cases)
    started = datetime.now(timezone.utc)
    origin = {**provenance(cases), "cases_sha256": digest, "cases_file": args.cases}
    if origin["dirty"]:
        raise SystemExit("Commit first: results must name the code they measure.")
    rows, faults = [], []
    with snapshot() as (engine, token), TestClient(create_app(engine), headers={"Authorization": "Bearer " + token}) as client:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET LOCAL arora.restaurant_id = '1'")
            facts, links = build(conn)
            demand = {}
            demand_facts(conn, demand)
        if catalogue_hash(facts) != SNAPSHOT_HASH or catalogue_hash(demand) != DEMAND_HASH:
            raise RuntimeError("Unexpected evaluation snapshot")
        facts.update(demand)
        assert all(k in facts for c in cases for k in c["requires"])
        assert client.get("/ai/health").json()["model"] == "qwen2.5:3b"
        warm_up(client)
        names = list(SYSTEMS)
        for n, case in enumerate(cases):
            shift = n % len(names)  # Rotate which system answers first.
            for system in names[shift:] + names[:shift]:
                rows.append(measure(client, system, case, facts, links))
            print(case["id"], {r["system"]: r["accuracy"] for r in rows[-len(names):]}, flush=True)
        answerable = [c for c in cases if c["expected_status"] == "answered"]
        for fault, fake, subset in (("outage", outage, answerable), ("stall", stall, answerable[::4])):
            for system in FAULT_SYSTEMS:
                for case in subset:
                    with patch.object(Ollama, "request", fake):
                        faults.append(dict(fault=fault, **measure(client, system, case, facts, links)))
    for kind, data in (("", rows), ("_faults", faults)):
        with (DIR / f"results_5d{kind}_{started:%Y%m%dT%H%M%SZ}.csv").open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=data[0])
            writer.writeheader()
            writer.writerows(data)
    rows.sort(key=lambda r: names.index(r["system"]))
    text = summarize(rows, faults, origin, started)
    with (DIR / f"summary_5d_{started:%Y%m%dT%H%M%SZ}.md").open("x", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
