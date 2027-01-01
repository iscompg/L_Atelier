"""Phase 10B.3: answers laid out as a summary, issues, tables and comparisons. Every figure is recorded, and a delivery is never promised for tonight."""
import json
from types import SimpleNamespace

import pytest

from app.llm import hindi, present
from app.llm.answers import Evidence
from app.llm.compose import grounded


@pytest.fixture
def ask(owner_client):
    with owner_client() as client:
        def send(message, **more):
            r = client.post("/agents/assistant", json={"message": message, "use_model": False, **more})
            assert r.status_code == 200, r.text
            return r.json()
        yield send


@pytest.fixture
def scarce(db_engine):
    """Paneer is almost gone while an open order needs it; its supplier needs two days."""
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE inventory SET quantity=0.05 WHERE ingredient='Paneer'")
        conn.exec_driver_sql("UPDATE inventory_suppliers SET lead_days=2")
        conn.exec_driver_sql("INSERT INTO orders(id,created_at,status) VALUES (900,now()::text,'pending')")
        conn.exec_driver_sql("INSERT INTO order_items(order_id,menu_id,quantity,unit_price_paise) SELECT 900,id,2,100 FROM menu WHERE name='Paneer Tikka'")
    return db_engine


def words(answer):
    return json.dumps([answer["layout"], answer["notes"]], ensure_ascii=False)


@pytest.mark.parametrize("question", ["How is my restaurant performing?", "How is our restaurant performing overall?", "Give me a restaurant performance summary", "How are things going?"])
def test_a_broad_question_gets_a_summary_cards_and_ranked_issues(ask, question):
    a = ask(question)
    assert [p["topic"] for p in a["parts"]] == ["overview"]
    shown = a["layout"]
    assert shown["lead"] and len(shown["lead"]) < 160 and shown["tiles"] and shown["issues"]
    urgent = [i["urgent"] for i in shown["issues"]]
    assert urgent == sorted(urgent, reverse=True)
    assert a["reply"] and a["evidence"]  # the full text and its sources stay available


def test_tonight_is_told_apart_from_what_a_supplier_brings_later(ask, scarce):
    a = ask("What should I buy for tonight?")
    shown = a["layout"]
    assert "in 2 days at the earliest, not tonight" in a["reply"]
    orders = shown["tables"][-1]
    row = next(r for r in orders["rows"] if r[0] == "Paneer")
    assert row[-1] == "In 2 days" and "coming days" in orders["title"]
    assert "don't have enough Paneer for tonight" in shown["lead"] and "another way today" in shown["lead"]
    assert next(r for r in shown["tables"][0]["rows"] if r[0] == "Paneer")[-1] == "Not enough"


def test_a_same_day_supplier_is_not_called_too_late(ask, scarce):
    with scarce.begin() as conn:
        conn.exec_driver_sql("UPDATE inventory_suppliers SET lead_days=0")
    a = ask("What should I buy for tonight?")
    assert "too late" not in words(a) and "not tonight" not in a["reply"] and a["layout"]["tables"][-1]["rows"][0][-1] == "Today"


def test_an_unrecorded_lead_time_is_said_and_never_guessed(ask, scarce):
    with scarce.begin() as conn:
        conn.exec_driver_sql("DELETE FROM inventory_suppliers WHERE ingredient_id=(SELECT id FROM inventory WHERE ingredient='Paneer')")
    a = ask("Which ingredients should we reorder?")
    row = next(r for r in a["layout"]["tables"][0]["rows"] if r[0] == "Paneer")
    assert row[-1] in ("Not recorded", row[3]) and "tomorrow" not in " ".join(row).lower()


def test_tomorrow_weighs_the_lead_time_against_the_day(ask, scarce):
    assert "too late for that day" in ask("What should I prepare for tomorrow?")["layout"]["lead"]


@pytest.mark.parametrize("question", ["What needs my attention right now?", "Are we ready for tonight?", "What should I prepare for tonight?", "Which ingredients should we reorder?", "What if we have a rush?",
                                      "आज रात के लिए क्या खरीदना है?", "aaj kis cheez par dhyan dena hai", "agar achanak bheed ho jaye to"])
def test_every_figure_is_recorded_and_nothing_missing_is_filled_in(ask, question):
    a = ask(question)
    layout = present.Layout(**a["layout"])
    evidence = [Evidence(source=e["source"], detail=e["detail"]) for e in a["evidence"]]
    extra = " ".join(r["action"] for r in a["recommendations"]) + " 2 " + " ".join(str(int(f["values"]["minutes"] // 1440)) for f in a["facts"] if f["kind"] == "oldest")
    extra += " " + " ".join(str(sum(f["values"][k] for f in a["facts"] if f["kind"] == "role")) for k in ("available", "total"))
    assert grounded(present.flat(layout), evidence, question + extra)
    if any(f["kind"] == "no_sales" for f in a["facts"]):
        assert not any("sales" in t["label"].lower() for t in a["layout"]["tiles"])


def test_a_figure_without_evidence_drops_the_layout(ask, monkeypatch):
    monkeypatch.setitem(present.WRITERS, "reorder", lambda *a: present.Layout(lead="Order 98765 kg."))
    a = ask("Which ingredients should we reorder?")
    assert a["layout"] is None and a["reply"]


def test_hindi_answers_are_wholly_in_hindi_and_keep_tonight(ask):
    a = ask("आज रात के लिए क्या खरीदना है?")
    assert a["read_as"] == "What should I reorder for tonight?"
    shown = a["layout"]
    for text in (shown["lead"], *(t["title"] for t in shown["tables"]), *(c for t in shown["tables"] for c in t["columns"]), *shown["points"], *a["notes"], *a["suggestions"]):
        assert hindi.DEVANAGARI.search(text), text
    roman = ask("aaj raat ke liye kya khareedna hai")
    assert roman["read_as"] == a["read_as"] and not hindi.DEVANAGARI.search(words(roman) + "".join(roman["suggestions"]))


def test_hindi_follow_ups_read_back_as_a_question():
    for deva, roman in hindi.FOLLOW_UPS.values():
        assert hindi.read(deva, ["Paneer"]).english and hindi.read(roman, ["Paneer"]).english, deva
    assert hindi.read(hindi.follow_up("Who supplies Paneer?", "hi"), ["Paneer"]).english == "Who supplies Paneer?"


def test_a_simulation_is_compared_with_no_change(ask):
    a = ask("What if we have a rush?")
    shown, facts = a["layout"], {f["kind"]: f["values"] for f in a["facts"]}
    assert len(shown["names"]) == 2 and shown["points"] and any("copy of your records" in n for n in a["notes"])
    assert any("ordinary period is an assumption" in p for p in shown["points"])
    done = next(m for m in shown["comparison"] if m["label"] == "Orders finished")
    assert (done["before"], done["after"]) == (facts["simulation_usual"]["completed"], facts["simulation"]["completed"])


def test_uncertainty_is_kept_in_plain_words():
    answer = SimpleNamespace(language="en", facts=[], limitations=[], parts=[SimpleNamespace(topic="prepare", missing=[
        "a forecast for the dates asked about", "a recorded shift for that date", "certainty that this is what you meant", "the staff report, which failed", "a record of Saffron"])])
    told = present.notes(answer)
    assert len(told) == 5 and told[-1] == "Not in your records: Saffron." and "misunderstood" in told[2]


def test_a_plain_question_keeps_its_plain_answer(ask):
    for question in ("How much Paneer do we have?", "Is that enough?", "Who is available today?"):
        assert ask(question)["layout"] is None


def test_an_allergen_question_in_hindi_warns_in_hindi(ask):
    a = ask("क्या पनीर में gluten है?")
    if a["completion"] == "missing":
        assert "न परोसें" in a["spoken"]
