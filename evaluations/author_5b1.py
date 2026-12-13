"""Draft Phase 5B.1 questions with a writer that has never seen the manager's rules, code or earlier cases.

The writer is the local qwen2.5:3b model given only a plain description of the restaurant's reports. Every
draft is kept, in order, in drafts_5b1.json. Expected answers are labelled afterwards in unseen_5b1.json.
"""
import json

import httpx

from app.llm.ollama import Ollama
from evaluations.run import DIR

BRIEF = ("A restaurant assistant can see: which ingredients are low and how much to restock; how busy each cooking station is "
         "(Grill, Curry range, Rice cooker, Dal range) and which orders are blocked; how many orders are pending, preparing, "
         "completed or cancelled; which staff (chefs, waiters, manager) are available on each shift; and past sales, including "
         "totals, the top dish, and daily, weekly or monthly figures. It cannot see anything else and cannot change anything.")
WRITERS = ["the owner, typing quickly on a phone before opening", "a new manager on a first evening shift",
           "a head chef who talks informally", "an accountant who visits once a month",
           "a manager whose first language is not English", "an owner preparing for a busy festival night"]
KINDS = ["Each question must need two different areas.", "Each question must need three or more areas.",
         "Each question must describe a situation or worry without naming any area.",
         "Each question must mix something the assistant can see with something it cannot see."]
SCHEMA = {"type": "object", "required": ["questions"], "properties": {"questions": {
    "type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "string"}}}}


def main():
    provider, drafts = Ollama(), []
    for k, kind in enumerate(KINDS):
        for w, writer in enumerate(WRITERS):
            data = httpx.post(provider.url + "/api/chat", timeout=120, json={
                "model": provider.model, "stream": False, "format": SCHEMA, "options": {"temperature": 0.9, "seed": 100 * k + w},
                "messages": [{"role": "system", "content": BRIEF}, {"role": "user", "content":
                    f"Write 2 short, natural questions that {writer} would ask this assistant. {kind} Vary the wording."}]}).json()
            for text in json.loads(data["message"]["content"])["questions"]:
                drafts.append(dict(kind=k, writer=w, question=" ".join(text.split())))
    with (DIR / "drafts_5b1.json").open("x", encoding="utf-8", newline="\n") as stream:  # never overwrite drafts
        json.dump(drafts, stream, indent=1, ensure_ascii=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
