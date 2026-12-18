"""Phase 6B: simulator rules against hand calculations, reproducibility, conservation, limits, API and isolation."""
import copy
from decimal import Decimal as D

import pytest

from app import simulation, simulation_api
from app.simulation import (Arrival, Delivery, Infeasible, LimitReached, Scenario, ScenarioError, Simulator, StaffChange, simulate)

ALL = list(simulation.POLICIES)


def restaurant(pending=None, preparing=None, minimums=None, available=None, capacity=None, stock=None, **extra):
    """Two dishes: 1 takes 10 minutes at Grill and 1 kg rice; 2 takes 20 minutes at Range and 2 kg rice."""
    capacity = capacity or {"Grill": 1, "Range": 1}
    return {"pending": pending or {}, "preparing": preparing or {}, "menu": {1: "Kebab", 2: "Curry", 3: "Mystery"},
            "recipes": {1: {"Rice": D(1)}, 2: {"Rice": D(2)}}, "dish_station": {1: "Grill", 2: "Range"},
            "minutes": {1: 10, 2: 20, 3: 5}, "stations": {n: (c, 0, c) for n, c in capacity.items()},
            "stock": {"Rice": (D(stock if stock is not None else 100), D(5), "kg")}, "lead": {"Rice": 1}, "minimums": minimums or {},
            "available": available or {"chef": 2}, "shifts": [], **extra}


def log(run, kind):
    return [(e.subject, e.minute) for e in run.timeline if e.kind == kind]


def test_hand_calculated_queue():
    # One grill slot, three 10-minute orders: starts at 0, 10, 20; waits 0, 10, 20.
    run = simulate(restaurant({1: {1: 1}, 2: {1: 2}, 3: {1: 1}}), Scenario(minutes=60), "fifo")
    assert log(run, "start") == [("Order 1", 0), ("Order 2", 10), ("Order 3", 20)]
    assert log(run, "complete") == [("Order 1", 10), ("Order 2", 20), ("Order 3", 30)]
    m = run.metrics
    assert (m.completed, m.throughput_per_hour, m.mean_wait, m.p50_wait, m.p90_wait, m.mean_completion) == (3, 3, 10, 10, 20, 20)
    assert run.stock[0].used == "4" and run.stock[0].end == "96"
    assert {s.station: s.utilization_percent for s in run.stations} == {"Grill": 50, "Range": 0}
    assert m.kitchen_utilization == 25 and run.violations == []


def test_fifo_waits_behind_the_oldest_order_and_feasible_first_passes_it():
    queue = restaurant({1: {1: 1}, 2: {1: 1}, 3: {2: 1}})
    assert log(simulate(queue, Scenario(minutes=60), "fifo"), "start") == [("Order 1", 0), ("Order 2", 10), ("Order 3", 10)]
    assert log(simulate(queue, Scenario(minutes=60), "feasible_first"), "start") == [("Order 1", 0), ("Order 3", 0), ("Order 2", 10)]


def test_fifo_sets_aside_only_orders_that_can_never_start():
    queue = restaurant({1: {3: 1}, 2: {1: 9}, 3: {1: 1}}, stock=3)
    run = simulate(queue, Scenario(minutes=30), "fifo")
    assert log(run, "start") == [("Order 3", 0)]
    assert run.metrics.blocked_at_end == 2 and run.metrics.shortage_ingredients == 1
    assert {u.order: u.waiting_for for u in run.unserved} == {
        "Order 1": ["a record of the station for Mystery", "a record of the recipe for Mystery"], "Order 2": ["stock of Rice"]}
    # A delivery that is still due keeps order 2 at the front of the queue.
    later = simulate(queue, Scenario(minutes=30, deliveries=[Delivery(ingredient="Rice", quantity=7, minute=5)]), "fifo")
    assert log(later, "start") == [("Order 2", 5), ("Order 3", 15)]
    assert (later.stock[0].start, later.stock[0].delivered, later.stock[0].used, later.stock[0].end) == ("3", "7", "10", "0")


def test_fifo_counts_stock_taken_by_orders_starting_at_the_same_moment():
    # Order 1 takes the rice order 2 would need, so order 2 can never start and must not hold back order 3.
    run = simulate(restaurant({1: {1: 4}, 2: {1: 3}, 3: {1: 1}}, stock=5, capacity={"Grill": 2, "Range": 1}), Scenario(minutes=60), "fifo")
    assert log(run, "start") == [("Order 1", 0), ("Order 3", 0)]


def test_more_running_orders_than_slots_do_not_stop_other_stations():
    run = simulate(restaurant({3: {2: 1}, 4: {1: 1}}, preparing={1: {1: 1}, 2: {1: 1}}), Scenario(minutes=60), "fifo")
    assert log(run, "start") == [("Order 3", 0), ("Order 4", 10)] and run.violations == []


def test_collaborative_starts_more_orders_than_arrival_order():
    # Four kg of rice: the oldest order alone uses all of it; the two smaller ones together do too.
    queue = restaurant({1: {1: 4}, 2: {1: 1}, 3: {2: 1}}, stock=4, capacity={"Grill": 2, "Range": 1})
    assert simulate(queue, Scenario(minutes=60), "feasible_first").metrics.completed == 1
    assert simulate(queue, Scenario(minutes=60), "collaborative").metrics.completed == 2
    protect = simulate(restaurant({1: {1: 4}, 2: {1: 1}}, stock=7), Scenario(minutes=60), "collaborative_protect_stock")
    assert log(protect, "start") == [("Order 2", 0)] and protect.metrics.below_reorder == 0


def test_running_orders_hold_slots_and_are_not_charged_again():
    snapshot = restaurant({2: {1: 1}}, preparing={1: {1: 3}}, stock=10)
    full = simulate(snapshot, Scenario(minutes=60), "fifo")
    assert log(full, "start") == [("Order 2", 10)] and full.stock[0].used == "1"
    assert full.metrics.running_completed == 1 and full.metrics.completed == 1
    assert log(simulate(snapshot, Scenario(minutes=60, running_share_left=0.5), "fifo"), "start") == [("Order 2", 5)]
    never = simulate(snapshot, Scenario(minutes=60, running_share_left=None), "fifo")
    assert log(never, "start") == [] and never.metrics.running_completed == 0 and never.violations == []


def test_multi_station_order_holds_every_slot_until_it_is_finished():
    run = simulate(restaurant({1: {1: 1, 2: 1}, 2: {1: 1}}), Scenario(minutes=60), "feasible_first")
    assert log(run, "start") == [("Order 1", 0), ("Order 2", 20)]  # the live system frees slots only on completion


def test_events_at_one_moment_are_processed_before_decisions():
    # At minute 10 the slot frees, rice arrives and a new order arrives; the older order gets the slot.
    snapshot = restaurant({1: {1: 1}, 2: {1: 5}}, stock=1)
    run = simulate(snapshot, Scenario(minutes=30, arrivals=[Arrival(minute=10, dishes={1: 1})],
                                      deliveries=[Delivery(ingredient="Rice", quantity=6, minute=10)]), "fifo")
    assert [(e.kind, e.subject) for e in run.timeline if e.minute == 10] == [
        ("complete", "Order 1"), ("delivery", "Rice"), ("arrival", "New order 1"), ("start", "Order 2")]


def test_work_ending_exactly_at_the_end_counts_and_nothing_starts_then():
    run = simulate(restaurant({1: {1: 1}, 2: {1: 1}}), Scenario(minutes=10), "fifo")
    assert run.metrics.completed == 1 and run.metrics.started == 1 and run.metrics.mean_wait == 5


def test_portion_times_and_lead_time_assumptions():
    run = simulate(restaurant({1: {1: 3}}), Scenario(minutes=60, preparation_time="per_portion"), "fifo")
    assert log(run, "complete") == [("Order 1", 30)]
    # The recorded lead time of one day is beyond a one-hour run.
    due = Scenario(minutes=60, deliveries=[Delivery(ingredient="Rice", quantity=5)])
    assert simulate(restaurant({1: {1: 1}}, stock=0), due, "fifo").metrics.completed == 0
    assert simulate(restaurant({1: {1: 1}}, stock=0), due.model_copy(update={"minutes": 1500}), "fifo").metrics.completed == 1


def test_staffing_minimum_stops_new_work_until_cover_arrives():
    snapshot = restaurant({1: {1: 1}}, preparing={9: {2: 1}}, minimums={"chef": 2}, available={"chef": 2})
    scenario = Scenario(minutes=60, staff=[StaffChange(role="chef", available=1), StaffChange(role="chef", available=2, minute=25)])
    for policy in ("fifo", "feasible_first", "collaborative"):
        run = simulate(snapshot, scenario, policy)
        assert log(run, "start") == [("Order 1", 25)] and log(run, "complete")[0] == ("Order 9", 20)


def test_recorded_shifts_limit_staff():
    shifts = [("chef", "2026-12-14T10:30:00+00:00", "2026-12-14T11:00:00+00:00")]
    snapshot = restaurant({1: {1: 1}, 2: {1: 1}, 3: {1: 1}, 4: {1: 1}, 5: {1: 1}}, minimums={"chef": 1}, shifts=shifts)
    run = simulate(snapshot, Scenario(minutes=120, follow_shifts=True, start_at="2026-12-14T10:00:00+00:00"), "fifo")
    assert log(run, "start") == [("Order 1", 30), ("Order 2", 40), ("Order 3", 50)]
    assert run.metrics.completed == 3 and run.metrics.blocked_at_end == 2


RANDOM = Scenario(minutes=240, arrivals_per_hour=25, max_quantity=3, deliveries=[Delivery(ingredient="Rice", quantity=10, minute=90)])


@pytest.mark.parametrize("policy", ALL)
def test_replay_and_conservation_across_seeds(policy):
    snapshot = restaurant({1: {1: 2}, 2: {2: 1}, 3: {1: 1, 2: 1}}, preparing={9: {1: 1}}, stock=60, capacity={"Grill": 2, "Range": 2})
    before = copy.deepcopy(snapshot)
    runs = [simulate(snapshot, RANDOM, policy, seed) for seed in range(8)]
    assert runs == [simulate(snapshot, RANDOM, policy, seed) for seed in range(8)]
    assert snapshot == before and len({r.metrics.orders for r in runs}) > 1
    for run in runs:
        assert run.violations == [] and D(run.stock[0].end) >= 0
        assert D(run.stock[0].start) + D(run.stock[0].delivered) - D(run.stock[0].used) == D(run.stock[0].end)
        assert all(0 <= s.utilization_percent <= 100 for s in run.stations)


def test_every_policy_meets_the_same_customers():
    snapshot = restaurant({1: {1: 1}})
    arrivals = [log(simulate(snapshot, RANDOM, p, 3), "arrival") for p in ALL]
    less = RANDOM.model_copy(update={"capacity": {"Grill": 3}, "stock": {"Rice": D(5)}})
    assert arrivals[0] and all(a == arrivals[0] for a in arrivals) and log(simulate(snapshot, less, "fifo", 3), "arrival") == arrivals[0]


def test_environment_interface_for_later_learning():
    sim = Simulator(restaurant({1: {1: 1}, 2: {1: 1}, 3: {3: 1}}), RANDOM)
    first = sim.reset(5)
    assert first["minute"] == 0 and [w["id"] for w in first["waiting"]] == ["order:1", "order:2", "order:3"]
    assert "arrivals" not in str(first) and sim.startable() == ["order:1", "order:2"]
    sim.apply("order:2")
    assert sim.startable() == []
    for order in ("order:1", "order:2", "order:3", "order:99"):
        with pytest.raises(Infeasible):
            sim.apply(order)
    assert sim.advance() and sim.observe()["minute"] > 0
    assert sim.reset(5) == first


def test_verifier_notices_broken_runs():
    sim = Simulator(restaurant({1: {1: 1}, 2: {1: 1}}), Scenario(minutes=30))
    sim.reset()
    sim.apply("order:1")
    sim.advance()
    sim.orders["order:2"]["started"] = 0  # claims a second order held the only slot, with no stock taken
    found = simulation.verify(sim)
    assert "Grill exceeds its capacity" in found and "Rice is not conserved" in found


def test_limits_and_unknown_names(monkeypatch):
    snapshot = restaurant({1: {1: 1}})
    for bad, text in ((Scenario(stock={"Gold": D(1)}), "ingredient"), (Scenario(capacity={"Oven": 1}), "station"),
                      (Scenario(staff=[StaffChange(role="pilot", available=1)]), "role"), (Scenario(dish_mix={77: 1}), "dish"),
                      (Scenario(minutes=2880, arrivals_per_hour=100), "500"), (Scenario(follow_shifts=True), "start time")):
        with pytest.raises(ScenarioError, match=text):
            simulate(snapshot, bad, "fifo")
    with pytest.raises(LimitReached):
        simulate(snapshot, RANDOM, "fifo", deadline=0.001)
    monkeypatch.setattr(simulation, "MAX_EVENTS", 5)
    with pytest.raises(LimitReached):
        simulate(snapshot, RANDOM, "fifo")


TABLES = ("tenant_orders", "tenant_order_items", "tenant_inventory", "tenant_inventory_usage", "tenant_staff", "tenant_staff_shifts",
          "tenant_kitchen_stations", "tenant_menu", "tenant_recipe_quantities", "monitor_alert", "monitor_proposal", "monitor_audit")


def state(engine):
    with engine.connect() as conn:
        return {t: sorted(map(str, conn.exec_driver_sql(f"SELECT * FROM {t}").all())) for t in TABLES}


def test_simulation_api_reads_only(db_engine, owner_client):
    with owner_client() as client:
        client.put("/monitor/config", json={"staffing": {"chef": 2}}).raise_for_status()
        client.post("/orders", json={"items": [{"menu_id": 2, "quantity": 2}]}).raise_for_status()
        before = state(db_engine)
        view = client.get("/simulation/snapshot").json()
        assert view["pending"] == {"3": {"Paneer Tikka": 1}, "5": {"Chicken Curry": 2}} and view["preparing"] == {"4": {"Dal Tadka": 2}}
        for preset in simulation_api.PRESETS:
            answer = client.post("/simulation/run", json={"preset": preset, "seeds": [1, 2, 3]})
            answer.raise_for_status()
            answer = answer.json()
            assert answer["synthetic"] == (preset != "current") and answer["snapshot_fingerprint"] == view["fingerprint"]
            assert len(answer["seeds"]) == (1 if preset == "current" else 3)
            assert all(r["summary"]["hard_violations"]["high"] == 0 for r in answer["results"])
            assert {a["origin"] for a in answer["assumptions"]} == {"recorded", "assumed"}
        assert state(db_engine) == before
        assert client.post("/simulation/run", json={"scenario": {"capacity": {"Oven": 1}}}).status_code == 422
        assert client.post("/simulation/run", json={"scenario": {"minutes": 99999}}).status_code == 422
        assert client.post("/simulation/run", json={"seeds": list(range(11))}).status_code == 422
        assert client.post("/simulation/run", json={"restaurant_id": 2}).status_code == 422
        # A live order changes the next snapshot but not an earlier result.
        client.patch("/orders/5/status", json={"status": "preparing"}).raise_for_status()
        assert client.get("/simulation/snapshot").json()["fingerprint"] != view["fingerprint"]


def test_simulation_tenants_roles_and_missing_minimum(db_engine, owner_client):
    with owner_client() as client:
        refused = client.post("/simulation/run", json={"preset": "staffing_shortage"})
        assert refused.status_code == 422 and "No staffing minimum" in refused.json()["detail"]
        assert any("No staffing minimum" in x for x in client.get("/simulation/snapshot").json()["unsupported"])
        client.post("/restaurants", json=dict(name="Second", location="Pune", cuisine="Cafe", operating_hours="9-5")).raise_for_status()
        empty = client.get("/simulation/snapshot").json()
        assert empty["pending"] == {} and empty["stock"] == [] and empty["source"] == "Restaurant operations"
        ran = client.post("/simulation/run", json={"preset": "peak_demand"}).json()
        assert all(r["summary"]["orders"]["high"] == 0 for r in ran["results"])
        client.post("/auth/restaurant", json={"restaurant_id": 1}).raise_for_status()
        for role in ("kitchen_staff", "service_staff"):
            with db_engine.begin() as conn:
                conn.exec_driver_sql("UPDATE restaurant_memberships SET role=%s WHERE restaurant_id=1", (role,))
            assert client.get("/simulation/snapshot").status_code == 403 and client.post("/simulation/run", json={}).status_code == 403
        assert client.post("/simulation/run", json={}, headers={"Authorization": "Bearer " + "x" * 43}).status_code == 401


def test_digital_twin_page(db_engine, owner_client, owner_credentials, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from app.db import ROOT
    from dashboard import api
    with owner_client() as client:
        monkeypatch.setenv("RESTAURANT_API_URL", "http://testserver")
        monkeypatch.setattr(api.httpx, "request", client.request)
        app = AppTest.from_file(ROOT / "dashboard/main.py", default_timeout=60).run()
        app.text_input[0].set_value(owner_credentials["username"])
        app.text_input[1].set_value(owner_credentials["password"])
        app.button[0].click().run()
        app.switch_page("pages/digital_twin.py").run()
        assert not app.exception and not app.error
        app.selectbox[0].set_value("peak_demand")
        next(b for b in app.button if b.label == "Simulate").click().run()
        assert not app.exception and not app.error and "assumed conditions" in app.warning[0].value
        table = next(d.value for d in app.dataframe if "Measure" in d.value.columns)
        assert list(table.columns) == ["Measure", "FIFO", "Feasible first", "Collaborative", "Collaborative, protect stock", "Replanning"]
        # Leaving the page and returning keeps the form in step with the result still on screen.
        next(n for n in app.number_input if n.label == "Minutes to simulate").set_value(60)
        app.selectbox[0].set_value("inventory_shortage")
        next(b for b in app.button if b.label == "Simulate").click().run()
        app.switch_page("pages/what_if_analysis.py").run()
        app.switch_page("pages/digital_twin.py").run()
        assert not app.exception and not app.error
        assert app.session_state["twin"]["preset"] == app.selectbox[0].value == "inventory_shortage"
        assert next(n for n in app.number_input if n.label == "Minutes to simulate").value == 60
        assert any(c.value.startswith("Results for: Inventory shortage.") for c in app.caption)
