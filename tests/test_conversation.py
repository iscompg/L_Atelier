"""Phase 10B.0.2: spoken summaries, small talk and general advice. No test here needs a running model."""
import re
import pytest

from app.llm import advice, compose, intent
from app.llm.answers import Evidence, Fact
from app.llm.ollama import Ollama
from tests.test_assistant import KNOWN, LAST, TODAY, ask, no_model  # noqa: F401  (fixtures)

TIPS = "Small things bring people back.\n- Greet regulars by name.\n- Put a board outside.\n- Ask guests to tell a friend."


def topics(text, context=None):
    return [a.topic for a in intent.understand(text, KNOWN, TODAY, last_record=LAST, context=context, use_model=False)[0].asks]


@pytest.mark.parametrize("text,expected", [
    ("how are you?", "help"), ("bye", "help"), ("ok thanks", "help"), ("I don't understand", "help"), ("are you a robot?", "help"),
    ("any tips to get more customers?", "advice"), ("How do I motivate my team?", "advice"), ("how should I answer a bad review?", "advice"), ("ideas for social media", "advice"),
    # Anything the records can answer stays with them.
    ("how can we reduce waste?", "waste"), ("how is business?", "sales_trend"), ("what should I buy?", "reorder"), ("hi, what should I reorder?", "reorder"),
    ("how many staff are available?", "staffing"), ("what if we get more customers?", "what_if"),
])
def test_talk_advice_and_records_are_told_apart(text, expected):
    assert topics(text) == [expected]


@pytest.mark.parametrize("text", ["tips to handle customers with allergies", "advice on food safety training", "how do I fire someone and keep morale", "ideas to promote less tax"])
def test_the_model_never_gets_a_question_where_a_wrong_answer_can_hurt(text):
    assert "advice" not in topics(text)


def test_small_talk_is_answered_in_kind_and_never_claims_to_be_human():
    assert compose.small_talk("good evening").startswith("Good evening!") and compose.small_talk("bye").startswith("Goodbye")
    assert "not a person" in compose.small_talk("are you human?") and compose.small_talk("thanks a lot").startswith("You're welcome")


@pytest.mark.parametrize("question", ["Are we ready for tonight?", "What needs my attention right now?", "What should I reorder?", "Which ingredients are running low?"])
def test_the_spoken_summary_uses_only_figures_from_the_evidence(ask, question):  # noqa: F811
    a = ask(question)
    assert a["spoken"] and a["spoken"] not in a["reply"] and "Paneer" in a["spoken"]
    assert compose.grounded(a["spoken"], [Evidence(source=e["source"], detail=e["detail"]) for e in a["evidence"]])


def test_the_spoken_summary_says_which_order_waits_and_why(db_engine, ask):  # noqa: F811
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE inventory SET quantity=0 WHERE ingredient='Paneer'")
    said = ask("What needs my attention right now?")["spoken"]
    assert "Paneer has run out completely" in said


def test_a_plain_answer_gets_no_second_wording(ask):  # noqa: F811
    assert ask("How much rice do we have?")["spoken"] is None and ask("how are you?")["spoken"] is None


def test_explain_that_simply_turns_the_summary_into_the_answer(ask):  # noqa: F811
    first = ask("Are we ready for tonight?")
    again = ask("explain that simply", context=first["context"])
    assert again["reply"].startswith("You can open") and first["spoken"].startswith("You can open") and "at least 4 kg" in again["reply"] and again["spoken"] is None and again["details"]


def test_advice_is_labelled_works_once_and_only_for_the_person_who_asked(ask, monkeypatch):  # noqa: F811
    monkeypatch.setattr(Ollama, "say", lambda self, messages, words=160: TIPS)
    a = ask("any tips to get more customers?")
    assert "general advice" in a["reply"] and a["evidence"] == [] and a["advice_key"]
    send = lambda: ask.client.post("/agents/assistant/advice", json={"key": a["advice_key"]}).json()  # noqa: E731
    assert send() == {"status": "given", "text": TIPS, "reason": None}
    assert send()["status"] == "unavailable"
    key = advice.WAITING.put(user=-1, restaurant=1, question="tips")
    assert ask.client.post("/agents/assistant/advice", json={"key": key}).json()["status"] == "unavailable"


def test_answers_from_the_records_never_offer_model_advice(ask):  # noqa: F811
    assert ask("What should I reorder?")["advice_key"] is None and ask("any tips to get more customers?", use_model=False)["advice_key"] is None


@pytest.mark.parametrize("text", ["Raise sales by 20 percent.", "Studies show this works.", "Your sales are low, so advertise.", "See https://example.com", "word " * 300, ""])
def test_advice_that_states_what_it_cannot_know_is_refused(monkeypatch, text):
    monkeypatch.setattr(Ollama, "say", lambda self, messages, words=160: text)
    assert advice.give("tips?")[0] is None


def test_a_numbered_list_is_a_list_and_not_a_figure(monkeypatch):
    monkeypatch.setattr(Ollama, "say", lambda self, messages, words=160: "Try this. 1) skip\n1. Smile.\n2. Say thanks.".replace(" 1) skip", ""))
    assert advice.give("tips?")[0] == "Try this.\n- Smile.\n- Say thanks."


def test_a_missing_model_is_reported_and_not_hidden(ask):  # noqa: F811
    a = ask("any tips to get more customers?")
    r = ask.client.post("/agents/assistant/advice", json={"key": a["advice_key"]}).json()
    assert r["status"] == "unavailable" and r["text"] is None


def test_waiting_questions_are_bounded(monkeypatch):
    waiting = advice.Waiting()
    keys = [waiting.put(1, 1, str(i)) for i in range(advice.KEEP + 20)]
    assert len(waiting.items) == advice.KEEP and waiting.take(keys[0], 1, 1) is None and waiting.take(keys[-1], 1, 1) == str(advice.KEEP + 19)


@pytest.mark.parametrize("role", ["kitchen_staff", "service_staff"])
def test_staff_cannot_get_advice(db_engine, ask, role):  # noqa: F811
    key = ask("any tips to get more customers?")["advice_key"]
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE restaurant_memberships SET role=%s WHERE restaurant_id=1", (role,))
    assert ask.client.post("/agents/assistant/advice", json={"key": key}).status_code == 403


def test_advice_needs_a_session(ask):  # noqa: F811
    ask.client.headers.pop("Authorization")
    ask.client.cookies.clear()
    assert ask.client.post("/agents/assistant/advice", json={"key": "x" * 20}).status_code == 401


@pytest.mark.parametrize("held,left,first,then", [
    ([], "2", "the missing waiter first", None),
    ([("station_full", "Rice cooker")], "2", "start with the kitchen", "sort out the missing waiter"),
    ([("insufficient_stock", "Paneer")], "2", "restock Paneer first", "sort out the missing waiter"),
    ([("station_full", "Rice cooker")], "0", "reorder Paneer first", "sort out the missing waiter"),
])
def test_the_first_step_that_is_spoken_is_the_first_point_in_the_list(held, left, first, then):
    facts = [Fact(kind="minimum", subject="waiter", evidence=0, values={"minimum": 3, "available": 2, "met": False}),
             Fact(kind="stock", subject="Paneer", evidence=0, values={"quantity": float(left), "level": 4.0, "unit": "kg", "low": True}),
             *(Fact(kind="blocked", subject="9", evidence=0, values={"reason": reason, "resource": what}) for reason, what in held)]
    asks = intent.understand("What needs my attention right now?", KNOWN, TODAY, last_record=LAST, use_model=False)[0].asks
    said = compose.speak(asks, facts)
    assert first in said and (then is None or said.index(first) < said.index(then))


@pytest.mark.parametrize("text,says", [
    ("Is it safe to serve chicken that was left out overnight?", "don't serve it"), ("can we still use the paneer that smells funny", "don't serve it"), ("I think a guest got food poisoning", "don't serve it"),
    ("Can I fire a waiter who is always late?", "labour office"), ("is it legal to keep the tips?", "labour office"), ("how do I pay less tax", "accountant"),
])
def test_questions_where_a_guess_can_hurt_get_a_careful_reply_and_no_figures(text, says):
    assert topics(text) == ["help"] and says in compose.small_talk(text) and not any(c.isdigit() for c in compose.small_talk(text))


@pytest.mark.parametrize("text", ["should I fire order 9 now?", "can we serve order 8 now?", "how much chicken was spoiled this week?", "how much rice do we have?", "is it safe to take more orders tonight?", "can I use the raw paneer stock for order 3?"])
def test_kitchen_language_is_not_mistaken_for_law_or_food_safety(text):
    assert topics(text) != ["help"]


def test_an_allergy_question_says_to_check_and_not_to_guess(ask):  # noqa: F811
    assert "don't serve the dish if you aren't sure" in ask("A guest has a nut allergy, what can I serve?")["reply"]
def test_an_order_nobody_closed_is_never_the_one_to_start_next(db_engine, ask):  # noqa: F811
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE orders SET created_at=now() - interval '3 days' WHERE id=3")
    a = ask("Which order should we start next?")
    assert "check" in a["spoken"].lower() and "still needed" in a["spoken"] and "Start order 3" not in a["reply"]
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE orders SET created_at=now() - interval '5 minutes' WHERE id=3")
    fresh = ask("Which order should we start next?")
    assert fresh["spoken"].startswith("Order 3 is next") and "still needed" not in fresh["reply"]


def test_the_answer_comes_before_the_background(ask):  # noqa: F811
    a = ask("Who is available today?")["reply"]
    assert re.match(r"\d+ of \d+", a) and "No shift is recorded" in a
    assert "general ideas" in ask("How can I improve?")["reply"]
