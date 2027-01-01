"""Phase 10B.0: does Ask L'Atelier (and Try a Scenario) understand everyday questions, and are the answers short, dated and grounded?

    python -m evaluations.client_experience --split development --label baseline [--state current|busy]

Each database state is a throwaway schema and every request uses a read-only connection. Answers are graded by accepted topics (or scenarios) and
by required and forbidden patterns, never by the system's own opinion. One process per --state may run at the same time. Writes new files only.
"""
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter, sleep

from fastapi.testclient import TestClient

from app.llm.compose import grounded
from app.llm.answers import Evidence
from app.main import create_app
from evaluations.assistant import state

DIR = Path(__file__).parent


def assistant(client, turns):
    context, data = None, None
    for turn in turns:
        r = client.post("/agents/assistant", json={"message": turn, "context": context})
        if r.status_code != 200:
            return dict(reply=f"HTTP {r.status_code}: {r.text[:200]}", topics=["error"], source="none", grounded=False, completion="error")
        data = r.json()
        context = data["context"]
    evidence = [Evidence(**{k: e[k] for k in ("source", "detail")}) for e in data["evidence"]]
    known = turns[-1] + " " + " ".join(r["action"] for r in data["recommendations"])
    clarify = data["completion"] == "clarify"
    return dict(reply=data["reply"], topics=[p["topic"] for p in data["parts"]] + (["clarify"] if clarify else []), source=data["understood_by"],
                grounded=not evidence or grounded(data["reply"], evidence, known), completion=data["completion"])


def what_if(client, turns):
    r = client.post("/what-if/analyse", json={"message": turns[-1], "assist": True, "question": {"seeds": [1, 2, 3, 4, 5]}})
    if r.status_code != 200:
        return dict(reply=f"HTTP {r.status_code}: {r.json().get('detail')}", topics=["error"], source="none", grounded=True, completion="error")
    data = r.json()
    notes, analysis = " ".join(data["interpretation"]), data.get("analysis")
    found = [data["status"]] if not analysis else ["unrecognised"] if "No scenario was recognised" in notes else [analysis["question"]["preset"]]
    return dict(reply=data["reply"] + " | " + notes, topics=found, source="model" if "local model" in notes else "rules", grounded=True, completion=data["status"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("development", "heldout", "unseen"), required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--state", choices=("current", "busy"), default="current")
    args = parser.parse_args()
    cases = [c for c in json.loads((DIR / f"client_10b0_{args.split}.json").read_text(encoding="utf-8"))["cases"] if c["state"] == args.state]
    rows = []
    with state(args.state) as (engine, token), TestClient(create_app(engine)) as client:
        client.headers["Authorization"] = "Bearer " + token
        for case in cases:
            for _ in range(15):  # the server allows 30 questions a minute; a refused one was never asked, so it waits and is asked again
                began = perf_counter()
                got = {"assistant": assistant, "what_if": what_if}[case["surface"]](client, case["turns"])
                if not got["reply"].startswith("HTTP 429"):
                    break
                sleep(5)
            got["ms"] = round((perf_counter() - began) * 1000)
            plain = re.sub(r"(?<=\d),(?=\d{3})", "", got["reply"])
            got["understood"] = bool(set(got["topics"]) & set(case["topics"]))
            got["missed"] = [p for p in case["want"] if not re.search(p, plain, re.I)]
            got["leaked"] = [p for p in case["avoid"] if re.search(p, plain, re.I)]
            got["words"] = len(re.findall(r"\w[\w'.,-]*", plain))
            got["ok"] = got["understood"] and not got["missed"] and not got["leaked"] and got["grounded"]
            rows.append({**case, **got})
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = DIR / f"client_10b0_{args.split}_{args.label}_{args.state}_{stamp}.json"
    out.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    for r in rows:
        if args.split == "development":  # held-out answers are only counted here, so they cannot guide the changes
            print(("ok  " if r["ok"] else "FAIL"), r["id"], r["topics"], r["source"], f"{r['words']}w {r['ms']}ms", "missed", r["missed"], "leaked", r["leaked"], "" if r["grounded"] else "UNGROUNDED")
    n = len(rows)
    print(f"{args.split} {args.label} {args.state}: ok {sum(r['ok'] for r in rows)}/{n}, understood {sum(r['understood'] for r in rows)}/{n}, "
          f"dates clean {sum(r['avoid'][0] not in r['leaked'] for r in rows)}/{n}, grounded {sum(r['grounded'] for r in rows)}/{n}, "
          f"mean words {sum(r['words'] for r in rows) / n:.0f}, model used {sum(r['source'] == 'model' for r in rows)}, median ms {sorted(r['ms'] for r in rows)[n // 2]}")


if __name__ == "__main__":
    main()
