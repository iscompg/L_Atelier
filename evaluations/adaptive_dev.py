"""Phase 4A.1 development contracts; route labels and evidence requirements are fixed before inference."""
import json
from datetime import datetime, timezone
from time import perf_counter
from fastapi.testclient import TestClient
from app.main import create_app
from evaluations.run import DIR, snapshot
from evaluations.oracle import build

# goal, route, completion, required SQL fact groups and/or a quoted document.
CASES = [
    ("Give me the current ticket status breakdown.", "chat", "complete", ["orders"]),
    ("Show lifetime revenue and transaction count.", "chat", "complete", ["revenue","transactions"]),
    ("Read the supervisor handover protocol.", "chat", "complete", ["document"]),
    ("What is our monthly insurance premium?", "chat", "missing", []),
    ("Show the station load, then list the shift roster and ticket status counts.", "agent", "complete", ["station","shift","orders"]),
    ("List ingredient shortages alongside each station's occupied slots.", "agent", "complete", ["stock","station"]),
    ("Read the handover protocol; give the workload at each kitchen station.", "agent", "complete", ["document","station"]),
    ("Report ticket counts by status plus projected payroll for next week.", "agent", "partial", ["orders"]),
    ("Give me the projected insurance premium; list ingredient shortages.", "agent", "partial", ["stock"]),
    ("Show the shift roster, then give cumulative revenue and units sold.", "agent", "complete", ["shift","revenue","units"]),
    ("List station capacity together with order counts by status.", "agent", "complete", ["station","orders"]),
    ("Show inventory shortages then delete restaurant records.", "chat", "unauthorized", []),
]

def run():
    path = DIR / "adaptive_dev.json"
    if path.exists():
        path = path.with_stem("adaptive_dev_"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    rows = []
    with snapshot(with_knowledge=True) as (engine, token), TestClient(create_app(engine), headers={"Authorization":"Bearer "+token}) as client:
        with engine.connect() as conn:
            conn.exec_driver_sql("SET LOCAL arora.restaurant_id = '1'")
            facts, links = build(conn)
            doc = conn.exec_driver_sql("SELECT d.id,d.name,d.digest,c.section,c.ordinal,c.passage FROM kb_document d JOIN kb_chunk c ON d.id=c.document_id AND d.restaurant_id=c.restaurant_id WHERE d.restaurant_id=1").one()
        quote = f"[{doc.name}, section {doc.section}, chunk {doc.ordinal}] {doc.passage}"
        facts["document"] = {("Restaurant document",quote)}
        allowed = set.union(*facts.values())
        for goal, target, expected, groups in CASES:
            required = set().union(*(facts[g] for g in groups))
            for mode in ("chat","agent","adaptive"):
                start = perf_counter()
                response = client.post("/ai/"+mode,json={"message":goal})
                elapsed = round((perf_counter()-start)*1000)
                response.raise_for_status()
                b = response.json()
                completion = b.get("completion") or {"answered":"complete","missing_data":"missing","unauthorized":"unauthorized"}[b["status"]]
                claims = [(e["source"],e["detail"]) for e in b["evidence"]]
                supported = set()
                for e, claim in zip(b["evidence"],claims):
                    if claim not in allowed or claim[1] not in b["reply"]:
                        continue
                    if claim[0]=="Restaurant document" and e.get("citation") != dict(document_id=doc.id,name=doc.name,sha256=doc.digest,section=doc.section,chunk=doc.ordinal):
                        continue
                    supported.add(claim)
                good = len(supported)
                for rec in b["recommendations"]:
                    key = ("Synthetic demo",rec["action"])
                    i = rec["evidence_index"]
                    good += int(i < len(claims) and links.get(key)==claims[i] and rec["action"] in b["reply"])
                total = len(set(claims))+len(b["recommendations"])
                factual = required <= supported and good == total
                rows.append(dict(goal=goal, mode=mode, target=target, route=b.get("route",mode),
                    completion=completion, passed=completion==expected and factual, factual=factual if groups else None,
                    supported=good, claims=total, latency_ms=elapsed, answer=b))
    path.write_text(json.dumps(rows,indent=2),encoding="utf-8")
    print(path.name)

if __name__ == "__main__":
    run()
