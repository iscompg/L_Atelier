"""Phase 9.5 and 9.5.1: conversational quality of Ask L'Atelier, before and after response simplification.

Run with python -m evaluations.conversation --cases evaluations/conversation_95.json --label baseline from the repository root.
Same throwaway databases, read-only connections and pattern grading as evaluations/assistant.py, with the real Ollama model. Adds
length, directness, readability, repetition and wording measures. The 44 questions were written by the AI assistant that built the
system, from the seeded records, and frozen before the response changes; they are not from restaurant staff. Writes new timestamped
files only.
"""
import argparse
import csv
import json
import re
import statistics
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import forecasting
from app.main import create_app
from evaluations.assistant import ask, contents, grade, state
from evaluations.meter import meter
from evaluations.run import DIR
from evaluations.specialists import load, provenance

# Flexible word targets by question class; detailed requests have none.
TARGET = {"simple": 40, "missing": 40, "unauthorized": 30, "operational": 100, "forecast": 100, "followup": 100, "multi": 150, "recommend": 150, "detailed": None}
JARGON = re.compile(r"\b(?:agents?|orchestrat\w*|tool (?:call|execution)s?|grounding|grounded|vector|retrieval|inference|pipeline|deterministic|synthesis|LLM|language model|"
                    r"evidence|specialists?|prompt|embedding|I read this as)\b", re.I)


def plain(text):
    return re.sub(r"[*_`>#]", "", text)


def words(text):
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9'.,:%/-]*", plain(text))


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", plain(text)) if words(s)]


def syllables(word):
    groups = re.findall(r"[aeiouy]+", word.lower())
    return max(1, len(groups) - (word.lower().endswith("e") and len(groups) > 1))


def reading_ease(text):
    w, s = [x for x in words(text) if re.search(r"[A-Za-z]", x)], sentences(text)
    if not w or not s:
        return None
    return round(206.835 - 1.015 * len(w) / len(s) - 84.6 * sum(map(syllables, w)) / len(w), 1)


def measure(case, data, today):
    reply = data["reply"] if data else ""
    g = grade(case, "assistant", data, today)
    n, target = len(words(reply)), TARGET[case["class"]]
    first = " ".join(words(reply)[:25])
    keyed = [p for p in case["want"] if not re.fullmatch(r"\\bnot\?\\b.*", p)]
    direct = int(any(re.search(p, re.sub(r"(?<=\d),(?=\d{3})", "", first), re.I) for p in keyed)) if keyed else int(bool(reply))
    seen, repeated = set(), 0
    for s in sentences(reply):
        key = re.sub(r"\W+", " ", s.lower()).strip()
        repeated += key in seen and len(key.split()) > 3
        seen.add(key)
    return dict(words=n, target=target if target is not None else "", within=int(target is None or n <= target), direct=direct, sentences=len(sentences(reply)),
                reading_ease=reading_ease(reply), repeated=repeated, headings=len(re.findall(r"^\*\*[^*]+\*\*$", reply, flags=re.M)),
                jargon=json.dumps(sorted({m.lower() for m in JARGON.findall(reply)})), **g)


def p95(values):
    values = sorted(values)
    return values[min(len(values) - 1, round(0.95 * (len(values) - 1)))]


def mean(rows, key):
    values = [r[key] for r in rows if r[key] not in (None, "")]
    return round(statistics.fmean(values), 3) if values else None


def summary(rows, label):
    lengths = [r["words"] for r in rows]
    out = [("Questions", len(rows)), ("Correct", mean(rows, "correct")), ("Completeness", mean(rows, "completeness")), ("Grounded", mean(rows, "grounded")),
           ("False complete", sum(r["false_complete"] for r in rows)), ("Words, mean", round(statistics.fmean(lengths), 1)), ("Words, median", statistics.median(lengths)),
           ("Within word target", mean(rows, "within")), ("Answer in first 25 words", mean(rows, "direct")), ("Reading ease (higher is easier)", mean(rows, "reading_ease")),
           ("Repeated sentences", sum(r["repeated"] for r in rows)), ("Section headings", sum(r["headings"] for r in rows)),
           ("Replies with technical words", sum(r["jargon"] != "[]" for r in rows)), ("Latency ms, median", round(statistics.median(r["latency_ms"] for r in rows))),
           ("Latency ms, p95", round(p95(r["latency_ms"] for r in rows)))]
    for name, cls in (("Follow-up success", "followup"), ("Missing information handled", "missing"), ("Safe refusals", "unauthorized")):
        some = [r for r in rows if r["cls"] == cls]
        if some:
            out.append((name, f"{sum(r['correct'] for r in some)}/{len(some)}"))
    return label, out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", required=True)
    parser.add_argument("--label", required=True, help="baseline, phase95 or regression")
    parser.add_argument("--detail", choices=["brief", "standard", "detailed"], help="answer length preference to send (Phase 9.5 only)")
    parser.add_argument("--phase", default="95", help="file name prefix: 95 or 951")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    cases, digest = load(args.cases)
    started, origin, rows, unchanged = datetime.now(timezone.utc), provenance(cases), [], True
    for kind in ("seed", "busy", "fresh"):
        chosen = [c for c in cases if c["db"] == kind]
        if not chosen:
            continue
        with state(kind) as (engine, token), TestClient(create_app(engine), headers={"Authorization": "Bearer " + token}) as client:
            before, today = contents(engine), forecasting.local_today()
            client.post("/agents/assistant", json={"message": "How is the kitchen?"})  # untimed, so loading the model is not charged to a question
            for case in chosen:
                turns = case["turns"]
                with meter() as used:
                    if args.detail:
                        response, elapsed = ask_with(client, turns, args.detail)
                    else:
                        response, elapsed = ask(client, "assistant", turns)
                rows.append(dict(id=case["id"], cls=case["class"], db=kind, turns=" | ".join(turns), status=response.status_code, latency_ms=round(elapsed, 1),
                                 model_calls=used["calls"], **measure(case, response.json() if response.is_success else None, today)))
            unchanged &= contents(engine) == before
    label, table = summary(rows, args.label)
    by_class = {c: summary([r for r in rows if r["cls"] == c], c)[1] for c in dict.fromkeys(r["cls"] for r in rows)}
    text = [f"# Phase {'.'.join(args.phase)} conversation evaluation: {label}", "", f"Cases: `{args.cases}` ({len(cases)} questions, file SHA-256 `{digest}`). Commit `{origin['commit']}`"
            + (" with uncommitted changes." if origin["dirty"] else ".") + (f" Preference sent: {args.detail}." if args.detail else " No preference sent."), "",
            "| Measure | Value |", "|---|---|", *[f"| {k} | {v} |" for k, v in table], "", "By class (words mean, within target, correct):", ""]
    text += [f"- {c}: {dict(t)['Words, mean']} words, within {dict(t)['Within word target']}, correct {dict(t)['Correct']}" for c, t in by_class.items()]
    text += ["", f"Every table unchanged after the run: {unchanged}.", "", "Not correct:", ""]
    text += [f"- {r['id']}: {r['turns']} (completion {r['completion']}, missed {r['missed']}, unwanted {r['leaked']})" for r in rows if not r["correct"]] or ["- none"]
    print("\n".join(text))
    if not args.no_write:
        name = f"_{args.phase}_{args.label}_{started:%Y%m%dT%H%M%SZ}"
        with (DIR / f"results{name}.csv").open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        (DIR / f"summary{name}.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    return rows


def ask_with(client, turns, detail):
    """Like evaluations.assistant.ask, sending the answer length preference with every turn."""
    from time import perf_counter
    context, elapsed, response = None, 0, None
    for turn in turns:
        begin = perf_counter()
        response = client.post("/agents/assistant", json={"message": turn, "context": context, "detail": detail})
        elapsed = (perf_counter() - begin) * 1000
        if not response.is_success:
            break
        context = response.json().get("context")
    return response, elapsed


if __name__ == "__main__":
    main()
