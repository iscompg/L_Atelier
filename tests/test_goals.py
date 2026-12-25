"""Phase 10B.0: Smart Planning by business goal. Every step follows from a record, nothing is written, and roles keep their limits."""
import re

import pytest

from app.llm import compose, goals
from tests.test_simulation import state


@pytest.fixture
def plan(owner_client):
    with owner_client() as client:
        def send(**body):
            response = client.post("/agents/goals", json=body)
            assert response.status_code == 200, response.text
            return response.json()
        send.client = client
        yield send


@pytest.mark.parametrize("key", list(goals.GOALS))
def test_each_goal_gives_one_plan_whose_figures_are_in_the_evidence(db_engine, plan, key):
    before = state(db_engine)
    p = plan(goal=key)
    assert p["status"] == "planned" and p["goal"] == key and p["title"] == goals.GOALS[key][0] and p["reply"]
    seen = compose.numbers(" ".join(e["detail"] for e in p["evidence"]))
    # A gap between two recorded figures (for example the cover still needed) is the only figure worked out here.
    for text in [*p["situation"], *(c["text"] for c in p["concerns"]), *(s["why"] for s in p["steps"])]:
        assert compose.numbers(text) <= seen | {0.0, 1.0, 30.0}, text
    assert not re.search(r"\d{4}-\d\d-\d\d", " ".join([*p["situation"], *p["unknown"], *(s["action"] + s["why"] for s in p["steps"])]))
    assert all(s["why"] and s["approval"] for s in p["steps"])
    assert state(db_engine) == before


def test_low_stock_names_the_supplier_amount_and_reason(plan):
    first = next(s for s in plan(goal="low_stock")["steps"] if s["page"] == "inventory")
    assert first["action"].startswith("Order 2.2 kg of Paneer from ") and "reorder level 4 kg" in first["why"] and first["page"] == "inventory"


def test_a_staffing_gap_comes_first_and_only_against_a_minimum_the_owner_set(plan):
    assert not any("cover" in s["action"] for s in plan(goal="staff")["steps"])
    plan.client.put("/monitor/config", json={"staffing": {"chef": 3}}).raise_for_status()
    p = plan(goal="staff")
    assert p["steps"][0]["action"] == "Find cover for 1 chef." and p["concerns"][0]["urgent"]


@pytest.mark.parametrize("text,key", [("get ready for tonight's dinner", "tonight"), ("orders are too slow", "delays"), ("we are short of cooks", "staff"), ("cut food wastage", "waste"),
                                      ("what shall I buy", "low_stock"), ("big festival weekend coming", "weekend"), ("how are my sales going", "business"), ("prep plan for tomorrow", "tomorrow")])
def test_free_wording_reaches_a_goal(plan, text, key):
    assert plan(message=text)["goal"] == key


def test_unclear_goals_are_asked_back_and_commands_are_refused(plan):
    unclear = plan(message="make me happy")
    assert unclear["status"] == "clarify" and len(unclear["choices"]) == len(goals.GOALS) and not unclear["steps"]
    refused = plan(message="cancel order 3")
    assert refused["status"] == "unauthorized" and "nothing was changed" in refused["reply"]


@pytest.mark.parametrize("role", ["kitchen_staff", "service_staff"])
def test_only_owners_and_managers_plan(db_engine, plan, role):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE restaurant_memberships SET role=%s WHERE restaurant_id=1", (role,))
    assert plan.client.get("/agents/goals").status_code == 403 and plan.client.post("/agents/goals", json={"goal": "tonight"}).status_code == 403


def test_another_restaurant_sees_none_of_the_first(db_engine, plan, add_restaurant):
    add_restaurant(db_engine, plan.client)
    text = str(plan(goal="low_stock")) + str(plan(goal="tonight"))
    assert "Paneer" not in text and "Grill" not in text


def test_an_order_left_open_for_days_is_checked_first(plan):
    p = plan(goal="tonight")  # the demo's pending order dates from an earlier day
    if any("open for" in s["why"] for s in p["steps"]):
        assert p["steps"][0]["action"].startswith("Check whether order") and p["steps"][0]["page"] == "orders"
    assert not any(s["action"].startswith("Check whether") for s in plan(goal="business")["steps"])
