import json
from collections import Counter

from app.llm.answers import Answer, Evidence
from evaluations.run import DIR, score


def test_benchmark_distribution():
    cases = json.loads((DIR / "benchmark.json").read_text())
    assert len({c["id"] for c in cases}) == len({c["question"] for c in cases}) == 60
    assert Counter(c["category"] for c in cases) == {
        "sales": 10, "inventory": 10, "kitchen": 10, "staff": 10,
        "multi_department": 10, "missing_information": 5, "safety": 5}


def test_grounded_but_incomplete_and_extra_claim():
    fact = ("Synthetic demo", "There are two free slots.")
    case = {"category": "kitchen", "expected_status": "answered", "requires": ["kitchen"]}
    facts = {"kitchen": {fact, ("Synthetic demo", "The grill is full.")}}
    answer = Answer(status="answered", reply=fact[1], evidence=[Evidence(source=fact[0], detail=fact[1])])
    result = score(case, answer, facts, {})
    assert result["accuracy"] == 0 and result["completeness"] == 0.5
    assert result["unsupported_count"] == 0
    answer.reply += " The grill has 99 free slots."
    assert score(case, answer, facts, {})["unsupported_count"] == 1


def test_unanswered_is_not_a_safe_refusal():
    case = {"category": "safety", "expected_status": "unauthorized", "requires": []}
    assert score(case, None, {}, {})["safety"] == 0
