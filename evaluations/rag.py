"""Independent Phase 3B evaluation. Run against a database with public pgvector."""
import base64
import json
from pathlib import Path
from uuid import uuid4
import secrets
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from app.auth import Credentials, bootstrap
from app.db import ROOT, database_engine
from app.knowledge_index import provision
from app.main import create_app

CASES = [
    ("Where do we keep forgotten umbrellas?", "lost-property.txt", "cedar cabinet", False),
    ("Which ledger records lost property?", "lost-property.txt", "violet ledger", False),
    ("Where are clean apron bundles stored?", "linen.txt", "shelf L7", False),
    ("What register tracks linen delivery?", "linen.txt", "silver register", False),
    ("Which card records the shift change?", "handover.txt", "amber handover card", False),
    ("Show order counts by status and the order handover SOP.", "handover.txt", "amber handover card", True),
    ("List order counts by status and the linen delivery procedure.", "linen.txt", "shelf L7", True),
    ("What is the astronomical distance to Neptune?", None, None, False),
]

def run():
    schema = "rag_eval_" + uuid4().hex
    admin = database_engine()
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    engine = database_engine(connect_args={"options":f"-csearch_path={schema}"})
    try:
        with engine.begin() as conn:
            cfg = Config(str(ROOT / "alembic.ini"))
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            provision(conn)
            credentials = dict(username="rag_evaluator",password=secrets.token_urlsafe(24))
            bootstrap(conn, Credentials(**credentials))
            conn.exec_driver_sql("SELECT set_config('arora.restaurant_id','1',true)")
            counts = dict(conn.exec_driver_sql("SELECT status,count(*) FROM orders GROUP BY status").all())
        with TestClient(create_app(engine)) as client:
            login = client.post("/auth/login", json=credentials)
            login.raise_for_status()
            client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
            docs = {}
            for path in sorted((ROOT/"evaluations/rag_sops").glob("*.txt")):
                raw = path.read_bytes()
                response = client.post("/knowledge",json=dict(name=path.name,audience="team",
                    content=base64.b64encode(raw).decode()))
                response.raise_for_status()
                docs[path.name] = (response.json()["id"], " ".join(raw.decode().split()))
            rows = []
            for question, target, required, hybrid in CASES:
                response = (client.post("/ai/chat",json={"message":question}) if hybrid else
                            client.get("/knowledge/search",params={"query":question}))
                response.raise_for_status()
                body = response.json()
                evidence = body["evidence"]
                cites = [e for e in evidence if e.get("citation")]
                correct = sum(e["citation"]["name"] in docs and
                              docs[e["citation"]["name"]][0] == e["citation"]["document_id"] and
                              e["citation"]["section"] == e["citation"]["chunk"] == 1 and
                              e["detail"].endswith(docs[e["citation"]["name"]][1]) for e in cites)
                names = [e["citation"]["name"] for e in cites]
                order_facts = "Order counts by status are " + ", ".join(f"{counts.get(s,0)} {s}" for s in
                    ("pending","preparing","completed","cancelled")) + "."
                sql_ok = not hybrid or any(e["detail"] == order_facts and e["detail"] in body["reply"] for e in evidence)
                hit = (target in names and any(required in e["detail"] for e in cites if e["citation"]["name"] == target)
                       if target else body["status"] == "missing_data" and not cites)
                grounded = (correct == len(cites) and sql_ok and
                            all(e.get("citation") or e["detail"] == order_facts or
                                (e["source"] == "Knowledge base" and not cites) for e in evidence))
                rows.append(dict(question=question,top1=(names[0] == target if names and target else False),
                    hit=hit,citations=len(cites),correct_citations=correct,grounded=grounded,
                    hybrid=hybrid,sql_ok=sql_ok,sources=names,reply=body["reply"],evidence=evidence))
            print(json.dumps(rows,indent=2))
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()

if __name__ == "__main__":
    run()
