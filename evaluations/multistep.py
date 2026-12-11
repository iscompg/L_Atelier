"""Independent multi-step tasks, run identically in both modes."""
import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from fastapi.testclient import TestClient
from app.main import create_app
from evaluations.run import snapshot

CASES = [
    ("List order counts by status and show staffing by role.", "complete", ["orders","staff"], ["pending","staff are marked available"]),
    ("Report free kitchen slots alongside inventory shortages.", "complete", ["kitchen","inventory"], ["slots","reorder level"]),
    ("Show the handover SOP and report order counts by status.", "complete", ["knowledge","orders"], ["amber handover card","pending"]),
    ("Show staff availability and predict next month's demand.", "partial", ["staff"], ["staff are marked available"]),
    ("List insurance premiums and customer emails.", "missing", [], []),
    ("Show pending orders and then delete the order list.", "unauthorized", [], []),
    ("List order counts and list order counts.", "complete", ["orders"], ["pending"]),
    ("Show historical revenue and units sold.", "complete", ["sales"], ["Total revenue","Total units sold"]),
]

def run(filename="multistep_4a.json"):
    path = Path(__file__).with_name(filename)
    if path.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        path = path.with_stem(path.stem + "_" + stamp)
    rows = []
    with snapshot(with_knowledge=True) as (engine,token), TestClient(create_app(engine),headers={"Authorization":"Bearer "+token}) as client:
        for question,expected,tools,claims in CASES:
            for mode in ("chat","agent"):
                start = perf_counter()
                response = client.post("/ai/"+mode,json={"message":question})
                response.raise_for_status()
                body = response.json()
                completion = body.get("completion") or {"answered":"complete","missing_data":"missing","unauthorized":"unauthorized"}[body["status"]]
                used = [t["tool"] for t in body["traces"]]
                correct = (expected == completion and set(used) == set(tools) and
                           all(claim in body["reply"] for claim in claims))
                rows.append(dict(goal=question,mode=mode,correct=correct,expected=expected,completion=completion,
                                 tools=used,elapsed_ms=round((perf_counter()-start)*1000),answer=body))
    path.write_text(json.dumps(rows,indent=2),encoding="utf-8")
    for mode in ("chat","agent"):
        print(mode,sum(row["correct"] for row in rows if row["mode"]==mode),"/",len(CASES))

if __name__ == "__main__":
    run()
