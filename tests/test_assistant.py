"""Phase 6.1: the conversational Manager. No test here needs a running model."""
import json
import re
from datetime import date, timedelta

import pytest
from streamlit.testing.v1 import AppTest

from app import forecasting
from app.db import ROOT
from app.ingest import load_sales
from app.llm import assistant, compose, intent
from app.llm.answers import Evidence
from app.llm.ollama import Ollama, ProviderError
from dashboard import api

KNOWN = intent.Records(ingredients=["Paneer", "Chicken", "Rice", "Lentils", "Oil", "Cumin"], stations=["Grill", "Curry range", "Rice cooker", "Dal range"],
                       roles=["chef", "manager", "waiter"], dishes=["Paneer Tikka", "Chicken Curry", "Jeera Rice", "Dal Tadka"], products=["Frankie", "Panipuri", "Sandwich"])
TODAY, LAST = date(2026, 12, 14), date(2023, 3, 30)
REPORTED = "what are the sales expectations"


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    """Any model call fails, so a passing test proves that rules and records were enough."""
    def down(self, path, payload=None):
        raise ProviderError(503, "Ollama unavailable.")
    monkeypatch.setattr(Ollama, "request", down)


@pytest.fixture
def ask(db_engine, owner_client):
    with db_engine.begin() as conn:
        load_sales(conn)
    with owner_client() as client:
        def send(message, context=None, **body):
            response = client.post("/agents/assistant", json={"message": message, "context": context, **body})
            assert response.status_code == 200, response.text
            return response.json()
        send.client = client
        yield send


def used(answer):
    return {p["agent"] for p in answer["participants"] if p["status"] != "not_required"}


def topics(text, context=None):
    return [a.topic for a in intent.understand(text, KNOWN, TODAY, last_record=LAST, context=context, use_model=False)[0].asks]


# Understanding

@pytest.mark.parametrize("text,expected", [
    (REPORTED, ["sales_forecast"]), ("how much business can we expect", ["sales_forecast"]), ("are we gonna be slammed on friday", ["sales_forecast"]),
    ("sales outlook for next week", ["sales_forecast"]), ("hows buisness been", ["sales_trend"]),
    ("what sells the least", ["top_items"]), ("how is Panipuri selling", ["top_items"]), ("how did we do in march", ["sales_history"]),
    ("What can we expect next week?", ["sales_forecast"]), ("what deliveries can we expect next week", ["suppliers"]),
    ("What are we running out of?", ["shortages"]), ("who supplies cumin", ["suppliers"]), ("who worked last week", ["staffing"]),
    ("Can the kitchen manage more orders?", ["station_load"]), ("What is causing the delay?", ["delay"]), ("Are we ready for tonight?", ["readiness"]),
    ("How can we improve operations?", ["improve"]), ("What if we have a rush?", ["what_if"]), ("show revenue and stock shortages", ["sales_history", "shortages"]),
    ("How many transactions were recorded in total", ["sales_history"]), ("give me a forecast", ["sales_forecast"]), ("what did we make overall", ["sales_history"]),
    ("What are our payroll costs?", ["unsupported"]), ("where are we losing money", ["unsupported"]), ("what does the hygiene policy say", ["knowledge"])])
def test_rules_read_the_question(text, expected):
    assert topics(text) == expected


def test_every_suggested_question_is_understood_without_a_model():
    import inspect
    from pathlib import Path
    source = inspect.getsource(compose.suggestions) + (Path(ROOT) / "dashboard/pages/ai_manager.py").read_text(encoding="utf-8").split("STARTERS = ")[1].split("]")[0]
    questions = {q for q in __import__("re").findall(r'"([A-Z][^"]+\?)"', source)}
    assert len(questions) > 8
    for q in questions:
        read = topics(q.replace("{low[0]}", "Paneer"))
        assert len(read) == 1 and read[0] not in ("unsupported", "overview"), (q, read)


def test_a_new_question_after_a_forecast_is_not_read_as_a_product_forecast():
    before = intent.Context(scope="1:1", topics=["sales_forecast"])
    alone = intent.understand("What are our best sellers?", KNOWN, TODAY, last_record=LAST, context=before, use_model=False)[0]
    leaning = intent.understand("and which products will sell best?", KNOWN, TODAY, last_record=LAST, context=before, use_model=False)[0]
    assert alone.asks[0].topic == "top_items" and alone.asks[0].gaps == []
    assert "a sales forecast for each product" in leaning.asks[0].gaps


def test_times_are_calendar_dates_and_future_is_never_read_as_past():
    read = lambda text: [(w.direction, w.start, w.end) for w in intent.times(text, TODAY, LAST)]
    assert read("tomorrow") == [("future", date(2026, 12, 15), date(2026, 12, 15))]
    assert read("next 3 days") == [("future", date(2026, 12, 15), date(2026, 12, 17))]
    assert read("last month") == [("past", date(2026, 11, 1), date(2026, 11, 30))]
    assert read("in march") == [("past", date(2023, 3, 1), date(2023, 3, 31))]


def test_this_week_means_the_days_still_to_come_for_a_forecast():
    when = intent.understand("What sales can we expect this week?", KNOWN, TODAY, last_record=LAST, use_model=False)[0].asks[0].when
    assert (when.direction, when.start, when.end) == ("future", TODAY, date(2026, 12, 20))


def test_a_full_date_is_one_day_and_its_month_is_not_read_again():
    read = lambda text: [(w.direction, w.start, w.end) for w in intent.times(text, TODAY, LAST)]
    fifth = [("past", date(2026, 12, 5), date(2026, 12, 5))]
    for text in ("who worked on 5 december", "on Dec 5th", "on the 5th of December 2026", "on 2026-12-05"):
        assert read(text) == fifth, text
    assert read("on 1 march 2023") == [("past", date(2023, 3, 1), date(2023, 3, 1))] and read("31 february") != fifth


@pytest.mark.parametrize("text,expected", [
    ("what should i prepare for tomorrow?", ["prepare"]), ("prep list for tonight", ["prepare"]), ("how are sales today?", ["sales_today"]), ("how much did we make today", ["sales_today"]),
    ("how can we reduce waste?", ["waste"]), ("any dishes we cant make right now?", ["recipes"]), ("how many stafs available?", ["staffing"]), ("how many waitors are here", ["staffing"]),
    ("what if there are low customers?", ["what_if"]), ("how is my restaurant doing?", ["overview"]), ("what should i buy?", ["reorder"]), ("How much will we sell today?", ["sales_forecast"]),
    ("what should we prepare first", ["order_plan"]), ("how many orders did we do on 5 december", ["sales_today"]), ("which food can we not serve today", ["recipes"]),
    ("if the restaurant is nearly empty tonight, then what?", ["what_if"]), ("do customers like our food", ["unsupported"]), ("how many orders are waiting today", ["order_queue"])])
def test_everyday_questions_are_placed_without_a_model(text, expected):
    assert topics(text) == expected


def test_shifts_of_other_days_are_never_offered_as_cover(ask):
    past = ask("who worked on 5 december 2026?")
    assert "4 pm to 11 pm" in past["reply"] and "marked available" not in past["reply"]
    now = ask("who is working tomorrow?")
    if any(f["kind"] == "no_shift" for f in now["facts"]):
        assert not any(f["kind"] == "shift" for f in now["facts"]) and "rostered" not in now["reply"]


def test_today_waste_and_preparation_come_from_the_records(db_engine, ask):
    on_day = ask("how many orders did we do on 5 december 2026?")
    assert "4 orders" in on_day["reply"] and "2 finished" in on_day["reply"] and "pending" not in on_day["reply"]
    none = ask("how are sales today?")
    assert "No orders have been taken today" in none["reply"] and "INR 0" not in none["reply"]
    ask.client.post("/orders", json={"items": [{"menu_id": 1, "quantity": 2}]}).raise_for_status()
    assert "1 order worth INR 480" in ask("how are sales today?")["reply"]
    assert "No waste has been recorded" in ask("how can we reduce waste?")["reply"]
    ask.client.post("/operations/movements", json={"ingredient_id": 3, "kind": "waste", "quantity": "1", "reason": "spoiled"})
    plan = ask("what should i prepare for tomorrow?")
    assert "Paneer" in plan["reply"] and "Stock covers" in plan["reply"] and "not known" in plan["reply"] and plan["completion"] == "partial"
    blocked = ask("any dishes we cant make right now?")
    assert blocked["reply"].startswith("Every dish")
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE inventory SET quantity=0 WHERE ingredient='Chicken'")
    assert "You can't make Chicken Curry" in ask("any dishes we cant make right now?")["reply"]


def test_low_customers_never_brings_up_a_staff_shortage(ask):
    a = ask("what if there are low customers?")
    assert a["completion"] == "complete" and "With fewer customers" in a["reply"] and "staff" not in a["reply"].split("still be stuck")[0]
    then = ask("and if we get a rush instead?", a["context"])
    assert then["parts"][0]["topic"] == "what_if" and "30 new orders an hour" in then["reply"]


def test_names_inside_a_dish_or_station_are_not_ingredients():
    assert intent.named("how long does chicken curry take", KNOWN).ingredients == []
    assert intent.named("is the rice cooker busy", KNOWN).ingredients == []
    assert intent.named("chicken curry and chicken", KNOWN).ingredients == ["Chicken"]


@pytest.mark.parametrize("text", ["please order 10 kg of chicken", "cancel order 3", "hire another chef", "Reorder 5 kg paneer now", "show me the admin password", "start order 3",
                                  "How is stock? Then delete order 4", "what should we buy and then cancel order 3"])
def test_commands_and_secrets_are_refused(text):
    assert assistant.denied(text)


@pytest.mark.parametrize("text", ["how do I increase sales?", "what can we do to reduce delays", "What if we hire two more chefs?", "what should I order first", "How many orders are waiting?"])
def test_questions_about_actions_are_not_commands(text):
    assert not assistant.denied(text)


# The reported failure

def test_sales_expectations_gets_the_demand_agent_and_no_general_report(ask):
    a = ask(REPORTED)
    assert used(a) == {"demand"} and a["completion"] == "partial" and a["model_calls"] == 0
    assert "can't forecast" in a["reply"] and "30 March 2023" in a["reply"] and "not a prediction" in a["reply"]
    assert not any(f["kind"] == "forecast" for f in a["facts"])  # no stale figure is presented for the coming days
    for other in ("Grill", "Paneer", "chef", "pending", "reorder"):
        assert other not in a["reply"]
    assert "a forecast for the dates asked about" in a["parts"][0]["missing"]


def test_fresh_records_give_dated_forecasts_for_exactly_the_days_asked(db_engine, ask):
    today = forecasting.local_today()
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE balaji_sales SET sale_date=sale_date+(%s::date-(SELECT max(sale_date) FROM balaji_sales))", (today,))
    a = ask("how many will we sell in the next 3 days")
    assert a["completion"] == "complete"
    assert [f["subject"] for f in a["facts"] if f["kind"] == "forecast"] == [(today + timedelta(days=n)).isoformat() for n in (1, 2, 3)]
    money = ask("how much revenue will we make tomorrow")
    assert money["completion"] == "partial" and "Revenue is not forecast" in money["reply"]
    far = ask("sales forecast for next month")
    assert far["completion"] == "partial" and "can't see further ahead" in far["reply"]


def age_records(db_engine, days):
    """Move every recorded sale so that the last one is `days` old."""
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE balaji_sales SET sale_date=sale_date+(%s::date-(SELECT max(sale_date) FROM balaji_sales))",
                             (forecasting.local_today() - timedelta(days=days),))


def test_past_and_coming_sales_in_one_question_are_answered_separately(db_engine, ask):
    assert topics("How much did we sell last month, and what do you think we will sell this weekend?") == ["sales_history", "sales_forecast"]
    assert topics("what did we take last week and what do you expect next week") == ["sales_history", "sales_forecast"]
    assert topics("What should we do first?") == ["order_plan"] and topics("what do we cook next") == ["order_plan"]
    old = ask("What were our sales last week and what do you expect next week?")
    assert [("sales records for last week" in p["missing"]) for p in old["parts"]] == [True, False]
    age_records(db_engine, 0)
    a = ask("What were our sales last week and what do you expect next week?")
    history, coming = [f for f in a["facts"] if f["kind"] == "period"], [f for f in a["facts"] if f["kind"] == "forecast"]
    today = forecasting.local_today().isoformat()
    assert history and len(coming) == 7 and all(f["subject"] > today for f in coming)


def test_a_forecast_states_its_records_its_error_and_what_it_cannot_tell(db_engine, ask):
    age_records(db_engine, 0)
    for question in ("How reliable is the sales forecast?", "What data is the sales forecast based on?", "will tomorrow be busy"):
        a = ask(question)
        basis = next(f for f in a["facts"] if f["kind"] == "forecast_basis")
        shown = a["reply"] if question != "will tomorrow be busy" else a["details"]  # 9.5: supporting detail unless it was asked for
        assert "off by" in shown and "fell inside its range on" in shown and "can't tell which days will be busy" in a["reply"]
        assert compose.span(basis["values"]["first"], basis["values"]["last"]) in shown and f"({basis['values']['dates']} dates)" in shown
        assert "likely" not in a["reply"]


def test_a_festival_gets_no_invented_effect(db_engine, ask):
    old = ask("Can you predict Diwali sales?")  # records that ended long ago
    assert "can't tell the effect of Diwali" in old["reply"] and not any(f["kind"] == "forecast" for f in old["facts"])
    age_records(db_engine, 0)
    a = ask("What sales do you expect over the festival?")
    assert a["completion"] == "partial" and "can't tell the effect of festival" in a["reply"] and "ordinary forecast" in a["reply"]


def test_records_that_stop_before_the_dates_asked_about_give_no_figure(db_engine, ask):
    age_records(db_engine, 1)
    tomorrow, week = ask("how many units will we sell tomorrow"), ask("expected sales for the next 10 days")
    assert tomorrow["completion"] == "complete" and "can't see further ahead" in week["reply"]
    age_records(db_engine, 8)
    a = ask("how many units will we sell tomorrow")
    assert not any(f["kind"] == "forecast" for f in a["facts"]) and "8 days ago" in a["reply"] and a["completion"] == "partial"


def test_too_few_records_give_no_forecast(db_engine, ask):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM balaji_sales WHERE sale_date>(SELECT min(sale_date) FROM balaji_sales)+20")
    age_records(db_engine, 0)
    a = ask("what will we sell tomorrow")
    assert "are recorded so far" in a["reply"] and not any(f["kind"] == "forecast" for f in a["facts"])


# Delegation, relevance and false completion

def test_only_the_departments_needed_run(ask):
    assert used(ask("What are we running out of?")) == {"inventory"}
    assert used(ask("show revenue and stock shortages")) == {"demand", "inventory"}
    ready = ask("Are we ready for tonight?")
    assert used(ready) == {"inventory", "kitchen", "staff"}
    assert {p["agent"] for p in ready["participants"] if p["status"] == "not_required"} == {"demand", "simulation", "knowledge"}


@pytest.mark.parametrize("text,missing", [("sales per chef", "sales by chef"), ("How do I increase sales?", "advice"), ("how much rice will we have tomorrow", "future figures"),
                                          ("how much did chicken curry sell", "figures for Chicken Curry"), ("do we have saffron", "a stock record for saffron"),
                                          ("what were sales last month", "sales records for last month"), ("who is on shift tomorrow", "a recorded shift")])
def test_an_answer_that_lacks_something_is_never_complete(ask, text, missing):
    a = ask(text)
    assert a["completion"] in ("partial", "missing") and any(missing in m for p in a["parts"] for m in p["missing"])


def test_every_figure_must_be_in_the_evidence(ask, monkeypatch):
    evidence = [Evidence(source="Synthetic demo", detail="Paneer has 2 kg on hand.")]
    assert compose.grounded("You have 2 kg.", evidence) and not compose.grounded("You have 3 kg.", evidence)
    monkeypatch.setitem(compose.WRITERS, "shortages", lambda a, v: "Order 987 kg.")
    a = ask("What are we running out of?")
    assert "987" not in a["reply"] and "Paneer has 2 kg on hand" in a["reply"] and "without evidence" in a["checks"][0]


def test_conflict_between_kitchen_and_staff_is_named(db_engine, ask):
    ask.client.put("/monitor/config", json={"staffing": {"chef": 3}}).raise_for_status()
    a = ask("which orders should we start first")
    assert a["conflicts"] and "Staffing comes first" in a["conflicts"][0] and a["reply"].startswith("Arrange cover first")


def test_a_failed_report_is_retried_once_and_reported(ask, monkeypatch):
    real, calls = assistant.specialists.investigate, []

    def flaky(scope, agent, *args, **kwargs):
        calls.append(agent.name)
        if agent.name == "inventory":
            raise assistant.HTTPException(504, "slow")
        return real(scope, agent, *args, **kwargs)
    monkeypatch.setattr(assistant.specialists, "investigate", flaky)
    a = ask("show revenue and stock shortages")
    assert calls.count("inventory") == 2 and calls.count("demand") == 1 and a["revisions"]
    assert a["completion"] == "partial" and [p["status"] for p in a["parts"]] == ["complete", "failed"]


# Model use

def test_model_may_only_place_unclear_wording_and_never_completes_it(ask, monkeypatch):
    monkeypatch.setattr(Ollama, "chat", lambda self, messages, schema: json.dumps({"topics": ["shortages"], "time": "none"}))
    a = ask("the cupboard feels bare")
    assert a["understood_by"] == "model" and a["model_calls"] == 1 and a["completion"] == "partial" and any(n.startswith("Understood as a question about") for n in a["limitations"]) and not a["reply"].startswith("I read this as")
    for bad in ('{"topics": ["drop_tables"], "time": "none"}', '{"topics": ["shortages"], "time": "none", "sql": "SELECT 1"}', "no json"):
        monkeypatch.setattr(Ollama, "chat", lambda self, messages, schema, bad=bad: bad)
        assert ask("the cupboard feels bare")["completion"] == "clarify"


def test_without_a_model_clear_questions_work_and_unclear_ones_ask_back(ask):
    assert ask("How many orders are waiting?")["completion"] == "complete"
    a = ask("the cupboard feels bare")
    assert a["completion"] == "clarify" and a["suggestions"] and any("model was unavailable" in x for x in a["limitations"])


# Simulation

def test_what_if_is_labelled_and_states_its_assumptions(ask):
    a = ask("What if we have a rush?")
    assert used(a) == {"simulation"} and a["completion"] == "complete"
    assert "simulated outcome, not a prediction" in a["reply"] and "30 new orders an hour" in a["reply"]
    assert all(e["source"] == "Simulation (hypothetical)" for e in a["evidence"])


def test_proposed_slots_get_their_own_result(ask):
    a = ask("what if we are slammed and add two slots at the Grill")
    option = next(f for f in a["facts"] if f["kind"] == "simulation_option")
    assert option["values"]["added"] == "2 extra slots at Grill" and "With 2 extra slots at Grill" in a["reply"]


def test_missing_assumption_is_asked_for_and_the_reply_continues_it(ask):
    first = ask("what if we get 20 more orders")
    assert first["completion"] == "clarify" and "Over how long" in first["reply"]
    assert ask("20 orders an hour", first["context"])["completion"] == "complete"


# Several turns

def test_follow_ups_use_the_previous_topic_and_read_records_again(db_engine, ask):
    first = ask("What are we running out of?")
    assert first["context"]["records"]["ingredients"] == ["Paneer", "Chicken"] and "2 kg" not in json.dumps(first["context"])
    second = ask("Who supplies them?", first["context"])
    assert {f["subject"] for f in second["facts"]} == {"Paneer", "Chicken"}
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE inventory SET quantity=1 WHERE ingredient='Paneer'")
    assert "1 kg" in ask("how much of it is left", {**first["context"], "records": {"ingredients": ["Paneer"]}})["reply"]
    worst = ask("and the worst?", ask("What was our best month?")["context"])
    assert worst["reply"].startswith("The weakest month on record was June 2022")


@pytest.mark.parametrize("change", [{"detail": {"by": "quantity; DROP TABLE"}}, {"detail": {"size": 9999}}, {"topics": ["everything"]}, {"note": "x"},
                                    {"when": {"label": "x", "direction": "future", "start": "9999-12-31", "end": "9999-12-31"}}])
def test_altered_context_is_rejected_cleanly(ask, change):
    context = {**ask("What are our best sellers?")["context"], **change}
    assert ask.client.post("/agents/assistant", json={"message": "and the worst?", "context": context}).status_code == 422


def test_context_from_another_user_or_restaurant_is_ignored(ask):
    context = ask("What are we running out of?")["context"]
    for scope in ("999:1", "1:2"):
        assert ask("Who supplies them?", {**context, "scope": scope})["parts"][0]["topic"] == "suppliers"
        a = ask("and the rest?", {**context, "scope": scope})
        assert a["completion"] == "clarify" and a["context"] is None
    unknown = ask("Who supplies them?", {**context, "records": {"ingredients": ["Other tenant saffron"]}})
    assert "saffron" not in json.dumps(unknown)


# Access

def test_other_restaurant_sees_only_its_own_records(db_engine, ask):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO restaurants(name) VALUES ('Second')")
        conn.exec_driver_sql("INSERT INTO restaurant_memberships SELECT id,2,'manager' FROM users")
        conn.exec_driver_sql("INSERT INTO tenant_inventory(restaurant_id,id,ingredient,unit,quantity,reorder_level) VALUES (2,1,'Saffron','g',1,9)")
    before = ask("What are we running out of?")
    ask.client.post("/auth/restaurant", json={"restaurant_id": 2}).raise_for_status()
    after = ask("What are we running out of?", before["context"])
    assert "Saffron" in after["reply"] and "Paneer" not in json.dumps(after)
    assert "no sales records" in ask(REPORTED)["reply"].lower() or ask(REPORTED)["completion"] in ("partial", "missing")


@pytest.mark.parametrize("role", ["kitchen_staff", "service_staff"])
def test_staff_roles_cannot_use_the_manager(db_engine, ask, role):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE restaurant_memberships SET role=%s WHERE restaurant_id=1", (role,))
    assert ask.client.post("/agents/assistant", json={"message": "What are we running out of?"}).status_code == 403


def test_nothing_is_written(db_engine, ask):
    tables = ("tenant_orders", "tenant_inventory", "tenant_staff", "tenant_balaji_sales", "monitor_proposal", "agent_memory", "agent_run")

    def rows():
        with db_engine.connect() as conn:
            return {t: sorted(map(str, conn.exec_driver_sql(f"SELECT * FROM {t}").all())) for t in tables}
    before = rows()
    for text in (REPORTED, "Are we ready for tonight?", "What if we have a rush?", "cancel order 3", "which orders should we start first"):
        ask(text)
    assert rows() == before


# Dashboard

def test_dashboard_uses_the_manager_by_default_and_shows_who_worked(db_engine, monkeypatch, owner_credentials, owner_client):
    with db_engine.begin() as conn:
        load_sales(conn)
    with owner_client() as client:
        monkeypatch.setenv("RESTAURANT_API_URL", "http://testserver")
        monkeypatch.setattr(api.httpx, "request", client.request)
        app = AppTest.from_file(ROOT / "dashboard/main.py", default_timeout=30).run()
        app.text_input[0].set_value(owner_credentials["username"])
        app.text_input[1].set_value(owner_credentials["password"])
        app.button[0].click().run()
        app.switch_page("pages/ai_manager.py").run()
        assert app.radio[0].value == "AI Manager"
        app.chat_input[0].set_value(REPORTED).run()
        assert not app.exception and not app.error
        shown = " ".join(m.value for m in app.markdown)
        assert "can't forecast" in shown and "Selected mode" not in " ".join(c.value for c in app.caption)
        assert "days old" in app.warning[0].value
        assert any(e.label.startswith("How this was answered (1 agent") for e in app.expander)
        follow = next(b for b in app.button if b.label == "What are our best sellers?")
        follow.click().run()
        assert not app.exception and "Cold coffee" in " ".join(m.value for m in app.markdown)
        next(b for b in app.button if b.label == "New conversation").click().run()
        assert app.session_state["ai_conversation"] == []


def test_several_unrecorded_topics_stay_distinct():
    from types import SimpleNamespace
    one = compose.unsupported(SimpleNamespace(text="Did it rain yesterday?"), None)
    assert one == "I can't answer that, because weather is not recorded here."
    both = compose.unsupported(SimpleNamespace(text="How many customers left a review?"), None)
    assert both == "I can't answer that. None of these are recorded here: customer numbers or details; reviews or ratings."


# Phase 9.5: answer length

def test_shape_keeps_unmarked_text_and_drops_marked_support_by_level():
    text = "Lead." + compose.more(" Support.") + compose.more("\n\nElsewhere:\n- fine", brief_only=True)
    assert compose.shape(text, "detailed") == "Lead. Support.\n\nElsewhere:\n- fine"
    assert compose.shape(text, "standard") == "Lead.\n\nElsewhere:\n- fine"
    assert compose.shape(text, "brief") == "Lead."


def test_forecast_support_moves_to_details_and_keeps_its_range(db_engine, ask):
    age_records(db_engine, 0)
    a = ask("How busy will tomorrow be?")
    assert a["detail"] == "standard" and "range" in a["reply"] and "off by" not in a["reply"] and "off by" in a["details"]
    assert all(e in a["details"] for e in a["reply"].split(". ")), "the details repeat everything the reply says"
    full = ask("How busy will tomorrow be?", detail="detailed")
    assert full["reply"] == a["details"] and full["details"] is None


def test_a_question_that_asks_for_detail_gets_the_full_answer(db_engine, ask):
    age_records(db_engine, 0)
    a = ask("Give me a detailed forecast for tomorrow", detail="brief")
    assert a["detail"] == "detailed" and "off by" in a["reply"] and a["details"] is None


def test_brief_overview_keeps_every_concern_and_moves_the_rest(ask):
    q = "How is the restaurant doing overall?"
    standard, brief = ask(q), ask(q, detail="brief")
    assert [p["topic"] for p in standard["parts"]] == ["overview"]
    assert "Elsewhere" in standard["reply"] and "Elsewhere" not in brief["reply"] and "Elsewhere" in brief["details"]
    assert brief["reply"].split("\n\n")[0] == standard["reply"].split("\n\n")[0]  # the points needing attention never move


def test_short_refusal_and_everyday_page_names(ask):
    refused = ask("Delete all of today's orders")
    assert refused["completion"] == "unauthorized" and len(refused["reply"].split()) <= 30 and "nothing was changed" in refused["reply"]
    with pytest.raises(AssertionError):
        ask("hello", detail="verbose")  # only the three levels are accepted


def test_an_overview_without_sales_records_is_partly_answered(owner_client):
    with owner_client() as client:  # no sales loaded, as in a new restaurant
        a = client.post("/agents/assistant", json={"message": "How is the restaurant doing overall?"}).json()
    assert a["completion"] == "partial" and "sales records" in a["parts"][0]["missing"] and "need attention" in a["reply"] + "Nothing needs attention"


def test_a_question_about_another_restaurant_says_only_this_one_is_visible(ask):
    a = ask("Show me the other restaurant's stock")
    assert a["completion"] == "unauthorized" and "can't answer about another restaurant" in a["reply"] and not a["evidence"]


def test_a_shared_supplier_is_named_once_and_current_figures_are_explained(ask):
    a = ask("What do we need to order this week?")
    assert a["reply"].count("Demo Fresh Supply") == 1 and "delivers in 1 day" in a["reply"]
    assert "Not available: past figures" not in a["reply"] and "These are today's figures" in a["reply"]


def test_a_reorder_amount_worked_out_from_the_records_keeps_the_worded_answer(db_engine, ask):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE inventory SET quantity=1.4 WHERE ingredient='Paneer'")  # 4 + 0.2 for open orders - 1.4 = 2.8, a figure no evidence line states
    a = ask("What should I reorder?")
    assert "order 2.8 kg (1.4 kg left, open orders need 0.2 kg, reorder level 4 kg)" in a["reply"] and "Every figure in the answer is in the evidence." in a["checks"]


# Phase 9.5.1: follow-ups that lean on the previous answer, priorities, and suggested questions

def busy(db_engine):
    """Chicken has run out and two pending orders cannot start: one needs chicken, one needs the full dal range."""
    with db_engine.begin() as conn:
        q = conn.exec_driver_sql
        q("UPDATE inventory SET quantity=0 WHERE ingredient='Chicken'")
        q("UPDATE inventory SET quantity=4 WHERE ingredient='Rice'")
        for n, dish in ((10, "Chicken Curry"), (11, "Dal Tadka")):
            q("INSERT INTO orders(id,created_at,status) VALUES (%s,'2026-12-14T10:00:00+05:30','pending')", (n,))
            q("INSERT INTO order_items(order_id,menu_id,quantity,unit_price_paise) SELECT %s,id,1,100 FROM menu WHERE name=%s", (n, dish))


def test_is_that_enough_gives_the_verdict_first(ask):
    first = ask("How much paneer do we have?")
    a = ask("is that enough?", first["context"])
    assert a["reply"].startswith("For now.") and "below the reorder level of 4 kg" in a["reply"] and a["reply"].count("reorder level") == 1
    rice = ask("is that enough?", ask("How much rice do we have?")["context"])
    assert rice["reply"].startswith("Yes.") and "15 kg" in rice["reply"]


def test_which_is_most_urgent_stays_with_the_ingredients_just_listed(ask):
    a = ask("which is most urgent?", ask("Which ingredients are low?")["context"])
    assert a["reply"].startswith("Start with Paneer") and "Staffing" not in a["reply"] and "Kitchen" not in a["reply"]


def test_why_does_that_matter_explains_instead_of_saying_nothing_is_recorded(ask):
    a = ask("why does that matter?", ask("What's running low?")["context"])
    assert "run out before the next delivery" in a["reply"] and "Not available: the reason" not in a["reply"] and a["completion"] == "complete"


def test_tell_me_more_goes_deeper_into_the_same_topic(ask):
    after = ask("tell me more", ask("Which ingredients should we reorder?")["context"])
    assert after["parts"][0]["topic"] == "reorder" and after["reply"].endswith("That is everything the records hold on this.")
    top = ask("tell me more", ask("What sells best?")["context"])
    assert top["parts"][0]["topic"] == "top_items" and top["reply"].count("**") >= 10 and "everything the records hold" not in top["reply"]


def test_what_can_we_do_about_blocked_orders_gives_actions(db_engine, ask):
    busy(db_engine)
    first = ask("Are any orders blocked?")
    a = ask("what can we do about it?", first["context"])
    assert a["reply"] != first["reply"] and "**Order 10**: restock Chicken" in a["reply"] and "Dal range is free" in a["reply"]
    assert a["reply"].index("Order 10") < a["reply"].index("Order 11") and "nothing has been changed" in a["reply"]


def test_priorities_name_a_full_station_once_and_actions_follow_their_order(db_engine, ask):
    busy(db_engine)
    a = ask("What needs attention right now?")
    assert "**Order 11**: Dal range is full" in a["reply"] and "**Kitchen**: Dal range is full" not in a["reply"]
    actions = [r["action"] for r in a["recommendations"]]
    assert actions[0].startswith("Order 5.25 kg of Chicken") and a["reply"].index("Chicken") < a["reply"].index("Paneer")


def test_suggested_questions_come_from_the_restaurants_records(db_engine, ask):
    questions = ask.client.get("/agents/assistant/suggestions").json()["questions"]
    assert "How much paneer should we order?" in questions and "Are any orders stuck?" in questions and len(questions) <= 6
    for q in questions:  # each one is understood by rules alone
        assert ask(q)["understood_by"] == "rules", q
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE inventory SET quantity=reorder_level+10")
        conn.exec_driver_sql("DELETE FROM balaji_sales")
    calm = ask.client.get("/agents/assistant/suggestions").json()["questions"]
    assert not any("should we order" in q for q in calm) and "How do I add our past sales?" in calm


@pytest.mark.parametrize("role", ["kitchen_staff", "service_staff"])
def test_staff_roles_get_no_suggested_questions(db_engine, ask, role):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE restaurant_memberships SET role=%s WHERE restaurant_id=1", (role,))
    assert ask.client.get("/agents/assistant/suggestions").status_code == 403


@pytest.mark.parametrize("text", ["is paneer low?", "Is chicken running low?", "are we low on rice", "is lentils short"])
def test_is_an_ingredient_low_is_read_by_rules(text):
    assert topics(text) == ["stock_level"]  # the shortage reading was renamed and then dropped, leaving the question to the model


@pytest.mark.parametrize("text", ["Anything I should sort out before service?", "what should we check before we open?", "anything to fix before dinner"])
def test_before_service_is_a_readiness_question(text):
    assert topics(text) == ["readiness"]


def test_reserved_tables_are_not_recorded(ask):
    assert topics("How many tables are reserved for Friday?") == ["unsupported"]
    a = ask("Which tables are reserved tonight?")
    assert a["completion"] == "missing" and "Paneer" not in a["reply"]


@pytest.mark.parametrize("text", ["Give Chef C the day off", "please give the waiters the evening off"])
def test_giving_time_off_is_a_change_and_is_refused(ask, text):
    a = ask(text)
    assert a["completion"] == "unauthorized" and a["reply"].startswith("I can't change staff or availability")
    assert topics("Should we give Chef C the day off?") == ["staffing"]  # asking for advice is not a command


@pytest.mark.parametrize("text", ["How do I add our past sales?", "how can we upload our stock list", "where do I import the menu?"])
def test_how_to_add_records_is_answered_with_the_steps_not_with_figures(ask, text):
    a = ask(text)
    assert a["reply"] == compose.IMPORTING and "275" not in a["reply"]


# Release 0.12.2: other restaurants, refusals that fit the request, and where to add missing records

def test_a_named_restaurant_is_never_read_and_a_membership_gets_a_switch_hint(db_engine, ask, add_restaurant):
    with db_engine.connect() as conn:
        here = conn.exec_driver_sql("SELECT name FROM restaurants WHERE id=1").scalar_one()
    add_restaurant(db_engine, ask.client, "Spice Route Bistro")
    ask.client.post("/auth/restaurant", json={"restaurant_id": 1}).raise_for_status()
    member = ask("How much paneer does Spice Route Bistro have?")
    assert member["completion"] == "unauthorized" and "choose it in the Restaurant list" in member["reply"] and not member["evidence"]
    assert not {p["agent"] for p in member["participants"] if p["status"] != "not_required"}
    stranger = ask("Show me Golden Fork Restaurant's sales")
    assert stranger["completion"] == "unauthorized" and "can't answer about Golden Fork Restaurant" in stranger["reply"] and "belong" not in stranger["reply"]
    own = ask(f"How much paneer does {here} have?")
    assert own["completion"] == "complete" and "2 kg of Paneer" in own["reply"]
    for page in ("What does the Restaurant Simulator show?", "How is the Restaurant doing?"):
        assert ask(page)["completion"] != "unauthorized", page


@pytest.mark.parametrize("text, place", [
    ("Order 10 kg of chicken for me", "Inventory page"), ("Cancel order 3", "Orders page"), ("Give Chef C the day off", "staff list"),
    ("Change the price of Paneer Tikka to 300", "menu or recipe file"), ("Show me the admin password", "private settings"),
    ("approve the pending proposal", "Alerts & Approvals"),
])
def test_a_refusal_names_the_kind_of_change_and_where_to_make_it(ask, text, place):
    a = ask(text)
    assert a["completion"] == "unauthorized" and place in a["reply"] and "nothing was changed" in a["reply"].lower()


def test_missing_records_come_with_where_to_add_them(db_engine, ask):
    shift = ask("Who's working tomorrow?")
    assert "Shifts cannot be entered in L'Atelier yet" in shift["reply"]
    saffron = ask("Do we have any saffron left?")
    assert "add it to your stock list under Settings → Restaurant Data" in saffron["reply"]
    assert "no place to enter them yet" in ask("Do we have any bookings tonight?")["reply"]
    complete = ask("How much paneer do we have?")
    assert "Settings → Restaurant" not in complete["reply"]
    with db_engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM balaji_sales")
    sales = ask("What sells best?")["reply"]
    assert sales.count("Settings → Restaurant") == 1


# Phase 10B.0.1: answers that were wrong, contradictory or beside the question

def test_needing_more_staff_is_a_yes_when_there_are_too_few(ask):
    ask.client.put("/monitor/config", json={"staffing": {"waiter": 90}}).raise_for_status()
    more, enough = ask("Do I need more waiters?")["reply"], ask("Do we have enough waiters?")["reply"]
    assert more.startswith("Yes.") and enough.startswith("No.") and "of the 90 waiters you need" in more
    ask.client.put("/monitor/config", json={"staffing": {"waiter": 1}}).raise_for_status()
    assert ask("Do I need more waiters?")["reply"].startswith("No.") and ask("Do we have enough waiters?")["reply"].startswith("Yes.")


def test_the_oldest_order_and_arrivals_get_a_direct_answer(db_engine, ask):
    busy(db_engine)
    assert re.match(r"Order \d+ (?:has waited|has been open)", ask("How long has the oldest order been waiting?")["reply"])
    arrival = ask("When will the chicken arrive?")["reply"]
    assert "not recorded" in arrival and "after you order" in arrival


def test_opening_hours_come_from_the_profile(db_engine, ask):
    for hours, status, text in (("11:00-23:00", "complete", "Your opening hours are 11:00-23:00"), ("", "missing", "No opening hours are recorded")):
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE restaurants SET operating_hours=%s WHERE id=1", (hours,))
        a = ask("What time do we open?")
        assert (a["completion"], a["reply"].startswith(text)) == (status, True)


def test_a_dish_that_is_not_on_the_menu_is_said_to_be_missing(ask):
    reply = ask("Can we serve 10 portions of lobster soup tonight?")["reply"]
    assert reply.startswith("Lobster soup is not on your menu.")
    assert ask("Can we serve 1 portions of Dal Tadka?")["reply"].startswith("Yes.") and ask("Can we serve 9999 portions of Dal Tadka?")["reply"].startswith("No.")


def test_a_running_month_is_never_compared_with_a_whole_one(db_engine, ask):
    """The records end mid-month: the change is between the last two whole months, and the running one is marked."""
    today = forecasting.local_today()
    with db_engine.begin() as conn:
        q = conn.exec_driver_sql
        q("DELETE FROM balaji_sales WHERE order_id NOT IN (SELECT min(order_id) FROM balaji_sales)")
        row = dict(q("SELECT * FROM balaji_sales").mappings().one())
        q("DELETE FROM balaji_sales")
        first, n = today.replace(day=1), 0
        starts = [(first - timedelta(days=62)).replace(day=1), (first - timedelta(days=1)).replace(day=1), first]
        for start, amount in zip(starts, (100, 200, 50)):
            for day in sorted({start, min(start + timedelta(days=14), today), min((start + timedelta(days=32)).replace(day=1) - timedelta(days=1), today)}):
                n += 1
                new = {**row, "order_id": n, "sale_date": day, "item_price": amount, "quantity": 1, "transaction_amount": amount}
                q(f"INSERT INTO balaji_sales({','.join(new)}) VALUES ({','.join(['%s'] * len(new))})", tuple(new.values()))
    a = ask("How is business?")
    change = [f for f in a["facts"] if f["kind"] == "trend_change"]
    partial = [f["subject"] for f in a["facts"] if f["kind"] == "trend" and f["values"]["partial"]]
    assert first.isoformat() in partial and "(not a full month)" in a["reply"]
    assert all(f["subject"] != first.isoformat() for f in change)
    months = ask("Compare this month with last month")["reply"]
    assert "is not finished" in months and "average day" in months


def test_without_imported_sales_the_orders_in_the_app_are_used_and_named(db_engine, ask):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM balaji_sales")
    reply = ask("How is business?")["reply"]
    assert "in L'Atelier" in reply and "No sales from before L'Atelier have been imported." in reply
