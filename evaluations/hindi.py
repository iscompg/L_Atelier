"""Phase 10B.1: are Hindi questions, in Devanagari and in Latin letters, read as the right subject and time, and refused or asked back when they should be?

    python -m evaluations.hindi development|heldout|heldout2|10b2_development|10b2_heldout [--before] [--count]

The question files are fixed. Each run uses a throwaway schema with demo data and no language model, and writes a new result file.
--before sends the question without the Hindi reader, which is how the version before this phase read it (again without the model).
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import sleep

from fastapi.testclient import TestClient

from app.llm import hindi
from app.llm.answers import Evidence
from app.llm.compose import grounded
from app.main import create_app
from evaluations.assistant import state

DIR = Path(__file__).parent
TIMES = {"today": "today", "yesterday": "yesterday", "tomorrow": "tomorrow", "last week": "last week", "last month": "last month", "next week": "the next 7 days", "saturday": "saturday", "this month": "this month"}


def send(client, question, context=None):
    for _ in range(15):  # the server allows 30 questions a minute; wait for it, as the page does
        r = client.post("/agents/assistant", json={"message": question, "context": context, "use_model": False})
        if r.status_code != 429:
            break
        sleep(5)
    return r.raise_for_status().json()


def grade(client, question, topics, time):
    """A list of questions is a conversation; the last one is graded."""
    *earlier, last = [question] if isinstance(question, str) else question
    context = None
    for q in earlier:
        context = send(client, q, context)["context"]
    d = send(client, last, context)
    got = ["clarify"] if d["completion"] == "clarify" else ["refused"] if d["completion"] == "unauthorized" else [p["topic"] for p in d["parts"]]
    when = next((p["when"] for p in d["parts"] if p["when"]), "") or ""
    right = set(got) <= set(topics.split("|")) and (got == ["clarify"] or not time or when.lower() == TIMES[time])
    evidence = [Evidence(**{k: e[k] for k in ("source", "detail")}) for e in d["evidence"]]
    return dict(question=question, expected=topics, time=time, got=got, when=when, read_as=d.get("read_as"), spoken=d.get("spoken"), correct=right,
                asked_back=got == ["clarify"] and "clarify" not in topics, grounded=not d.get("spoken") or grounded(d["spoken"], evidence))


def main():
    split, before = sys.argv[1], "--before" in sys.argv
    if before:
        hindi.language = lambda text: None
    cases = json.loads((DIR / f"hindi_{split if '_' in split else '10b1_' + split}.json").read_text(encoding="utf-8"))
    with state("busy") as (engine, token), TestClient(create_app(engine)) as client:
        client.headers["Authorization"] = "Bearer " + token
        rows = [grade(client, *c) for c in cases]
    wrong = [r for r in rows if not r["correct"]]
    out = dict(split=split, reader="before" if before else "hindi", questions=len(rows), correct=len(rows) - len(wrong), asked_back=sum(r["asked_back"] for r in wrong),
               answered_wrongly=sum(not r["asked_back"] for r in wrong), ungrounded=sum(not r["grounded"] for r in rows), rows=rows)
    path = DIR / f"hindi_{split if '_' in split else '10b1_' + split}_{out['reader']}_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}), path.name)
    for r in wrong if "--count" not in sys.argv else []:  # --count: a held-out set is only counted, so that it cannot guide the rules
        print("  ", r["question"], "| expected", r["expected"], r["time"], "| got", r["got"], r["when"], "|", r["read_as"])


if __name__ == "__main__":
    main()
