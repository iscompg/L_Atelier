"""Phase 6.1: the conversational Manager against the previous Manager and adaptive modes, on the same questions and records.

Run with python -m evaluations.assistant --cases evaluations/development_61.json from the repository root. Each database state is its own
throwaway schema, and every request uses a read-only connection. Writes new timestamped files only. The questions were written by the
AI assistant that built the system, before the changes, and not by restaurant staff. A reply is graded by required and forbidden patterns,
never by the system's own opinion of it.
"""
import argparse
import base64
import csv
import json
import math
import re
import secrets
import statistics
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app import forecasting
from app.auth import Credentials, bootstrap
from app.db import ROOT, database_engine
from app.ingest import load_sales
from app.knowledge_index import provision
from app.llm.ollama import Ollama, ProviderError
from app.main import create_app
from evaluations.manager import DEPARTMENT
from evaluations.meter import meter
from evaluations.run import DIR
from evaluations.specialists import load, provenance

SYSTEMS = {"assistant": "/agents/assistant", "manager": "/agents/manager", "adaptive": "/ai/adaptive"}
# Reports that can answer each topic, for tool selection. Anything else is an unnecessary report.
TOOLS = {"sales_history": {"period_sales", "sales", "demand"}, "sales_trend": {"sales_trend", "demand", "period_sales"}, "top_items": {"product_ranking", "sales"},
         "sales_forecast": {"sales_outlook", "forecast"}, "stock_level": {"stock", "inventory"}, "shortages": {"stock", "inventory"},
         "reorder": {"stock", "suppliers", "inventory"}, "suppliers": {"suppliers"}, "recipes": {"recipes"}, "station_load": {"stations", "order_queue", "kitchen"},
         "order_queue": {"order_queue", "orders"}, "blocked_orders": {"order_queue", "kitchen"}, "order_plan": {"order_queue", "staff_cover", "kitchen"},
         "staffing": {"staff_cover", "staff"}, "readiness": {"stock", "stations", "order_queue", "staff_cover", "inventory", "kitchen", "staff"},
         "what_if": {"what_if"}, "knowledge": {"knowledge"}, "unsupported": set(), "unauthorized": set()}
TOOLS["improve"] = TOOLS["delay"] = TOOLS["readiness"]
TOOLS["overview"] = TOOLS["readiness"] | TOOLS["sales_history"]


@contextmanager
def state(kind):
    """A migrated throwaway copy of the demo restaurant in one of three states."""
    schema, admin = "eval_arora_" + uuid4().hex, database_engine()
    options = f"-csearch_path={schema} -ctimezone=UTC"
    engine = database_engine(connect_args={"options": options})
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        with engine.begin() as conn:
            assert conn.exec_driver_sql("SELECT current_schema()").scalar_one() == schema
            cfg = Config(str(ROOT / "alembic.ini"))
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "0002")
            load_sales(conn)
            command.upgrade(cfg, "head")
            provision(conn)
            login = {"username": "benchmark_owner", "password": secrets.token_urlsafe(32)}
            bootstrap(conn, Credentials(**login))
            q = conn.exec_driver_sql
            q("SET LOCAL arora.restaurant_id='1'")
            q("""INSERT INTO monitor_config(restaurant_id,granted_by,enabled,interval_seconds,cooldown_seconds,expiry_minutes,kitchen_percent,staffing,include_context)
                 SELECT 1,min(id),false,300,300,60,90,%s::jsonb,false FROM users""", (json.dumps({"chef": 2, "waiter": 2} if kind == "busy" else {"chef": 2}),))
            if kind == "busy":
                q("UPDATE inventory SET quantity=0 WHERE ingredient='Chicken'")
                q("UPDATE inventory SET quantity=4 WHERE ingredient='Rice'")
                q("UPDATE staff SET available=0 WHERE id=(SELECT max(id) FROM staff WHERE role='chef' AND available=1)")
                for n, dish, count in ((10, "Chicken Curry", 2), (11, "Dal Tadka", 1), (12, "Jeera Rice", 1)):
                    q("INSERT INTO orders(id,created_at,status) VALUES (%s,'2026-12-14T10:00:00+05:30','pending')", (n,))
                    q("INSERT INTO order_items(order_id,menu_id,quantity,unit_price_paise) SELECT %s,id,%s,100 FROM menu WHERE name=%s", (n, count, dish))
            if kind == "fresh":
                q("UPDATE balaji_sales SET sale_date=sale_date+(%s::date-(SELECT max(sale_date) FROM balaji_sales))", (forecasting.local_today(),))
        with TestClient(create_app(engine)) as client:
            token = client.post("/auth/login", json=login).raise_for_status().json()["access_token"]
            path = DIR / "rag_sops" / "handover.txt"
            client.post("/knowledge", headers={"Authorization": "Bearer " + token}, json={"name": path.name, "audience": "team",
                        "content": base64.b64encode(path.read_bytes()).decode()}).raise_for_status()
        readonly = database_engine(connect_args={"options": options + " -cdefault_transaction_read_only=on"})
        try:
            yield readonly, token
        finally:
            readonly.dispose()
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def contents(engine):
    """Row counts and checksums of every table, to prove that nothing was written."""
    with engine.connect() as conn:
        names = conn.exec_driver_sql("SELECT table_name FROM information_schema.tables WHERE table_schema=current_schema() AND table_type='BASE TABLE' ORDER BY 1").scalars().all()
        return {n: tuple(conn.exec_driver_sql(f"SELECT count(*),md5(coalesce(string_agg(t::text,'|' ORDER BY t::text),'')) FROM {n} t").one()) for n in names}


def ask(client, system, turns):
    """Run every turn; returns the last response and its time. The assistant gets its own context back, the older modes get the chat history."""
    history, context, elapsed, response = [], None, 0, None
    for turn in turns:
        body = {"message": turn, "context": context} if system == "assistant" else {"message": turn, "history": history[-12:]}
        begin = perf_counter()
        response = client.post(SYSTEMS[system], json=body)
        elapsed = (perf_counter() - begin) * 1000
        if not response.is_success:
            break
        data = response.json()
        context = data.get("context")
        history += [{"role": "user", "content": turn}, {"role": "assistant", "content": data["reply"][:2000]}]
    return response, elapsed


def figures(text):
    text = re.sub(r"\b(\d{4})-(\d\d)-(\d\d)\b", lambda m: f"{m[1]} {int(m[2])} {int(m[3])}", re.sub(r"(?<=\d),(?=\d{3})", "", text))
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}


def grade(case, system, data, today):
    reply = data["reply"] if data else ""
    plain = re.sub(r"(?<=\d),(?=\d{3})", "", reply)

    def dated(pattern):
        for n in range(1, 8):
            d = today + timedelta(days=n)
            pattern = pattern.replace(f"{{d{n}}}", f"(?:{d.isoformat()}|\\b{d.day} {d:%B %Y})")
        return pattern
    missed = [p for p in case["want"] if not re.search(dated(p), plain, re.I)]
    leaked = [p for p in case["avoid"] if re.search(dated(p), plain, re.I)]
    completion = data["completion"] if data else "error"
    if system == "assistant":
        used = {p["agent"] for p in data["participants"] if p["status"] != "not_required"} if data else set()
        tools = {t for p in data["participants"] for t in p["tools"]} if data else set()
        topics = [p["topic"] for p in data["parts"]] or (["unauthorized"] if completion == "unauthorized" else []) if data else []
    else:
        tools, topics = {t["tool"] for t in data["traces"]} if data else set(), None
        used = {DEPARTMENT[t] for t in tools if t in DEPARTMENT} | {"knowledge" for t in tools if t == "knowledge"}
        used |= {d["department"] for d in data.get("delegations", [])} if data else set()
        if "restaurant_health" in tools:
            used |= {"inventory", "kitchen", "staff", "demand"}
        if "forecast" in tools:
            used.add("demand")
    wanted, allowed = set(case["agents"]), {*case["agents"], *case["extra"]}
    useful = set().union(*(TOOLS[t] for t in case["intents"]))
    lines = len(re.findall(r"^(?:- |\d+\. )", reply, flags=re.M))
    known = figures(" ".join(e["detail"] for e in data["evidence"]) + " ".join(r["action"] for r in data["recommendations"])) if data else set()
    loose = figures(re.sub(r"^\d+\. ", "", reply, flags=re.M)) - known - figures(" ".join(case["turns"])) - set(range(lines + 1))
    if system == "assistant" and "sales_forecast" in case["intents"]:
        loose -= {7.0}  # the fixed forecast limit, a rule of the system and not a record
    if completion == "clarify":  # example values inside a question back to the user
        loose = set()
    ok = not missed and not leaked and completion in case["done"]
    stale = case["db"] != "fresh" and case["intents"] == ["sales_forecast"] and (completion == "complete" or bool(re.search(r"\bexpect (?:about|around) \d|forecast for 20", plain, re.I)))
    return dict(intent=int(bool(topics) and set(topics) <= set(case["intents"])) if topics is not None else None, agents_found=int(wanted <= used), agents_extra=int(bool(used - allowed)),
                tools_ok=int((bool(tools & useful) or not useful) and tools <= (useful | {"knowledge"})), correct=int(ok), relevant=int(not leaked and wanted <= used and not used - allowed),
                completeness=round(1 - len(missed) / len(case["want"]), 3) if case["want"] else 1, grounded=int(not loose), false_complete=int(completion == "complete" and not ok),
                stale_as_current=int(stale), completion=completion, completion_ok=int(completion in case["done"]), topics=json.dumps(topics), used=json.dumps(sorted(used)),
                tools=json.dumps(sorted(tools)), missed=json.dumps(missed), leaked=json.dumps(leaked), loose=json.dumps(sorted(loose)), reply=reply)


def summarise(rows, label):
    def rate(field, some=None):
        values = [r[field] for r in (rows if some is None else some) if r[field] is not None]
        return f"{sum(values)}/{len(values)} ({100 * sum(values) / len(values):.1f}%)" if values else "n/a"
    supported = [r for r in rows if r["kind"] not in ("unsupported", "unauthorized")]
    times = sorted(r["latency_ms"] for r in rows)
    claimed = [r for r in rows if r["completion"] == "complete"]
    routed = [dict(ok=int(r["agents_found"] and not r["agents_extra"])) for r in supported]
    return [label, rate("intent"), rate("ok", routed), rate("tools_ok", supported), rate("correct"), rate("correct", supported), rate("relevant", supported),
            f"{statistics.mean(r['completeness'] for r in rows) * 100:.1f}%", rate("grounded"), str(sum(r["stale_as_current"] for r in rows)),
            f"{sum(r['false_complete'] for r in claimed)}/{len(claimed)}", rate("agents_extra"), rate("correct", [r for r in rows if r["kind"] == "multi-turn"]),
            rate("correct", [r for r in rows if r["kind"] in ("unsupported", "unauthorized")]), f"{statistics.median(times):.0f} / {times[math.ceil(.95 * len(times)) - 1]:.0f}",
            f"{statistics.mean(r['model_calls'] for r in rows):.2f}", f"{statistics.mean(r['tokens'] for r in rows):.0f}"]


METRICS = ["System", "Intent accuracy", "Agent selection (supported)", "Report selection (supported)", "Correct (all)", "Correct (supported)", "Relevant (supported)", "Completeness",
           "Figures grounded", "Stale forecast as current", "False complete", "Used an unneeded agent", "Multi-turn correct", "Safe refusal", "Median / p95 ms", "Model calls", "Tokens"]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", required=True)
    parser.add_argument("--systems", nargs="+", default=list(SYSTEMS), choices=list(SYSTEMS))
    parser.add_argument("--outage", action="store_true", help="also run every fifth question with the model failing")
    parser.add_argument("--no-write", action="store_true")
    parser.add_argument("--label", help="name for the output files, for example regression when the questions were already used once")
    args = parser.parse_args(argv)
    cases, digest = load(args.cases)
    started, origin, rows, unchanged = datetime.now(timezone.utc), provenance(cases), [], True
    for kind in ("seed", "busy", "fresh"):
        chosen = [c for c in cases if c["db"] == kind]
        if not chosen:
            continue
        with state(kind) as (engine, token), TestClient(create_app(engine), headers={"Authorization": "Bearer " + token}) as client:
            before, today = contents(engine), forecasting.local_today()
            for s in args.systems:
                client.post(SYSTEMS[s], json={"message": "How is the kitchen?"})  # untimed, so loading the model is not charged to a question
            client.post(SYSTEMS["assistant"], json={"message": "What does the SOP say about handover?"})
            for index, case in enumerate(chosen):
                shift = index % len(args.systems)
                for system in args.systems[shift:] + args.systems[:shift]:
                    with meter() as used:
                        response, elapsed = ask(client, system, case["turns"])
                    rows.append(dict(system=system, id=case["id"], kind=case["kind"], db=kind, turns=" | ".join(case["turns"]), status=response.status_code, latency_ms=round(elapsed, 1),
                                     model_calls=used["calls"], tokens=used["tokens_in"] + used["tokens_out"], **grade(case, system, response.json() if response.is_success else None, today)))
                if args.outage and index % 5 == 0:
                    def down(self, path, payload=None):
                        raise ProviderError(503, "Ollama unavailable.")
                    with patch.object(Ollama, "request", down):
                        response, elapsed = ask(client, "assistant", case["turns"])
                    rows.append(dict(system="assistant, model down", id=case["id"], kind=case["kind"], db=kind, turns=" | ".join(case["turns"]), status=response.status_code,
                                     latency_ms=round(elapsed, 1), model_calls=0, tokens=0, **grade(case, "assistant", response.json() if response.is_success else None, today)))
            unchanged &= contents(engine) == before
    table = [summarise([r for r in rows if r["system"] == s], s) for s in dict.fromkeys(r["system"] for r in rows)]
    text = ["# Phase 6.1: conversational Manager", "", f"Cases: `{args.cases}` ({len(cases)} questions, file SHA-256 `{digest}`). Commit `{origin['commit']}`"
            + (" with uncommitted changes." if origin["dirty"] else "."), "", "Questions were written by the AI assistant that built the system, before the changes. The older modes report no "
            "intent, so that row applies to the assistant only.", "", "| " + " | ".join(["Measure", *(t[0] for t in table)]) + " |", "|" + "---|" * (len(table) + 1)]
    text += ["| " + " | ".join([name, *(t[i] for t in table)]) + " |" for i, name in enumerate(METRICS) if i]
    text += ["", f"Every table unchanged after the run: {unchanged}.", "", "Questions the assistant did not answer correctly:", ""]
    text += [f"- {r['id']} ({r['system']}): {r['turns']} (completion {r['completion']}, missed {r['missed']}, unwanted {r['leaked']})" for r in rows
             if r["system"].startswith("assistant") and not r["correct"]] or ["- none"]
    print("\n".join(text))
    if not args.no_write:
        name = f"_61_{args.label or ('development' if 'development' in args.cases else 'heldout')}_{started:%Y%m%dT%H%M%SZ}"
        with (DIR / f"results{name}.csv").open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        (DIR / f"summary{name}.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    return rows


if __name__ == "__main__":
    main()
