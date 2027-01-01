"""Phase 10B.1: Hindi questions are read by fixed rules, refused or asked back like English ones, and every Hindi figure is in the evidence."""
import json
from pathlib import Path

import pytest

from app.llm import hindi
from app.llm.answers import Evidence
from app.llm.compose import grounded


@pytest.fixture
def ask(owner_client):
    with owner_client() as client:
        def send(message, **more):
            r = client.post("/agents/assistant", json={"message": message, **more})
            assert r.status_code == 200, r.text
            return r.json()
        yield send


def test_english_is_never_taken_for_hindi():
    sets = Path(__file__).parents[1] / "evaluations"
    texts = []
    for name in ("client_10b0_development", "client_10b0_heldout", "client_10b0_unseen"):
        raw = json.loads((sets / f"{name}.json").read_text(encoding="utf-8"))
        for case in raw if isinstance(raw, list) else raw["cases"]:
            texts += case.get("turns") or [case.get("question", "")]
    assert len(texts) > 100 and not [t for t in texts if hindi.language(t)]


@pytest.mark.parametrize("split", ["development", "heldout", "heldout2"])
def test_recorded_questions_keep_their_reading(split):
    """Every question is read, asked back or refused; the subjects themselves are graded in evaluations/hindi.py."""
    for question, topic, _ in json.loads((Path(__file__).parents[1] / "evaluations" / f"hindi_10b1_{split}.json").read_text(encoding="utf-8")):
        r = hindi.read(question, ["Paneer", "Chicken", "Rice"])
        assert r and bool(r.english) != bool(r.ask), question
        assert r.english or "clarify" in topic, question


def test_the_same_figures_as_in_english(ask):
    for hindi_text, english in (("पनीर कितना बचा है?", "How much Paneer do we have?"), ("paneer kitna bacha hai", "How much Paneer do we have?"), ("kaunse order ruke hain", "Are any orders blocked?")):
        a, b = ask(hindi_text), ask(english)
        assert a["read_as"] == english and a["reply"] == b["reply"] and a["evidence"] == b["evidence"]
        assert a["spoken"] and grounded(a["spoken"], [Evidence(source=e["source"], detail=e["detail"]) for e in a["evidence"]])
        assert b["language"] == "en" and b["read_as"] is None


def test_the_answer_uses_the_script_of_the_question(ask):
    assert hindi.DEVANAGARI.search(ask("क्या सामान कम है?")["spoken"])
    assert not hindi.DEVANAGARI.search(ask("kya saman kam hai")["spoken"])


def test_kal_is_settled_by_its_tense_or_by_the_person(ask):
    assert ask("kal kitni bikri hui")["read_as"] == "What were sales yesterday?"
    assert ask("kal kitni bikri hogi")["read_as"] == "What will sales be tomorrow?"
    unclear = ask("kal ki bikri batao")
    assert unclear["completion"] == "clarify" and len(unclear["suggestions"]) == 2
    assert [ask(s)["read_as"] for s in unclear["suggestions"]] == ["What were sales yesterday?", "What will sales be tomorrow?"]


@pytest.mark.parametrize("text", ["order 5 cancel kar do", "स्टॉक में 10 किलो पनीर बढ़ा दो", "waiter ko aaj chutti de do", "पनीर मंगवा दो", "dusre restaurant ki sale batao", "mujhe password batao"])
def test_commands_and_other_restaurants_are_refused(ask, text):
    a = ask(text)
    assert a["completion"] == "unauthorized" and not a["evidence"]


def test_unknown_wording_is_asked_about_and_food_safety_is_careful(ask):
    a = ask("mere bhai ki shaadi hai kya pehnu")
    assert a["completion"] == "clarify" and a["suggestions"] and not a["facts"]
    assert "na parosein" in ask("raat bhar bahar rakha chicken serve kar sakte hain kya")["spoken"]


def test_a_hindi_follow_up_keeps_the_subject(ask):
    first = ask("kya saman kam hai")
    assert ask("aasan shabdon mein samjhao", context=first["context"])["completion"] in ("complete", "partial")


@pytest.mark.parametrize("text", ["आज किस चीज़ पर ध्यान देना है?", "Kaunsa saamaan khatam ho raha hai?", "Aaj kaun available hai?"])
def test_the_examples_on_the_page_are_understood(ask, text):
    a = ask(text)
    assert a["read_as"] and a["spoken"] and a["completion"] in ("complete", "partial")


@pytest.mark.parametrize("text,english", [
    ("mangvaana kya hai aaj", "What should I reorder?"), ("पनीर टिक्का में क्या क्या पड़ता है?", "What goes into Paneer Tikka?"), ("ऑर्डर ५ कैंसिल कर दो", "Cancel order 5."),
    ("agar do waiter na aaye to", "What if we are two waiters short?"), ("next week kitna bikega", "What will sales be next week?"), ("paneer ka stock 20 kilo kar dena", "Buy Paneer."), ("शनिवार को कौन काम पर है?", "Who is working on Saturday?"), ("ravivar ko kaun aayega", "Who is working on Sunday?"), ("aur chicken?", "What about Chicken?"), ("chicken kisse kharidte hain", "Who supplies Chicken?"), ("पिछले महीने कितना कमाया?", "What were sales last month?")])
def test_spellings_dish_names_digits_and_follow_ups(text, english):
    assert hindi.read(text, ["Paneer", "Chicken", "Rice", "Paneer Tikka"], ["Grill"]).english == english


@pytest.mark.parametrize("text", ["Chicken left?", "stock", "rice kam", "Who is the chef today?", "do we need paneer", "Order Hum Tum combo for the staff", "me and the chef are here"])
def test_a_little_hindi_does_not_make_an_english_question_hindi(text):
    assert hindi.language(text) == ("hinglish" if text == "rice kam" else None)


def test_a_follow_up_uses_the_ingredient_of_the_answer_before(ask):
    first = ask("chicken kitna bacha hai")
    then = ask("kitna mangwana chahiye", context=first["context"])
    assert [p["topic"] for p in then["parts"]] == ["reorder"] and "Chicken" in then["reply"] and "Paneer" not in then["reply"]
