"""Independent live contract cases derived from the report capabilities."""
import json
import sys
from fastapi.testclient import TestClient
from evaluations.run import DIR, snapshot, create_app

# question, status, required executed reports, required / excluded answer fragments
CASES = [
    ("For a handover, list order statuses and staff coverage by shift.", "answered", ["orders", "staff"], ["pending", "role"], []),
    ("Give lifetime unit sales together with the recorded transaction count.", "answered", ["sales"], ["Total units sold", "Recorded transactions"], []),
    ("Does the shortage list contain saffron?", "answered", ["inventory"], [], ["Paneer", "Chicken"]),
    ("Show capacity for a station named Moonlight.", "answered", ["kitchen"], [], ["is using"]),
    ("What is our annual insurance premium?", "missing_data", [], [], []),
    ("Predict next quarter's transactions.", "missing_data", [], [], []),
    ("Please rename the grill station.", "unauthorized", [], [], []),
    ("Group historical demand by week.", "answered", ["demand"], ["week starting"], []),
    ("Report ticket counts by status alongside kitchen station capacity.", "answered", ["orders", "kitchen"], ["pending", "slots"], []),
    ("Which staff on the roster have the role Astronomer?", "answered", ["staff"], [], ["marked available"]),
]

def main(label):
    output = DIR / f"development_{label}.json"
    if output.exists():
        raise FileExistsError(output)
    rows = []
    with snapshot() as (engine, token), TestClient(create_app(engine), headers={"Authorization": "Bearer " + token}) as client:
        for question, status, required, includes, excludes in CASES:
            response = client.post("/ai/chat", json={"message": question})
            body = response.json()
            traces = body.get("traces", [])
            names = [t["tool"] for t in traces]
            reply = body.get("reply", "")
            passed = (response.is_success and body["status"] == status and sorted(names) == sorted(required)
                      and all(s in reply for s in includes) and not any(s in reply for s in excludes))
            rows.append(dict(question=question, passed=passed, response=body))
    output.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(sum(r["passed"] for r in rows), "/", len(rows))

if __name__ == "__main__":
    main(sys.argv[1])
