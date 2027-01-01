"""Phase 10B.1: capacity check, availability of the team, order times and the priority of planned steps."""
from tests.test_simulation import state


def test_capacity_uses_the_simulator_and_changes_nothing(db_engine, owner_client):
    before = state(db_engine)
    with owner_client() as client:
        r = client.post("/simulation/capacity", json={"minutes": 60})
        assert r.status_code == 200, r.text
        c = r.json()
        assert [x["rate"] for x in c["loads"]] == [5, 10, 15, 20, 30, 45]
        ok = [x["copes"] for x in c["loads"]]
        first = ok.index(False) if False in ok else None
        assert c["falls_behind_at"] == (None if first is None else c["loads"][first]["rate"])
        assert c["keeps_up_to"] == (45 if first is None else c["loads"][first - 1]["rate"] if first else None)
        # The same numbers as the run the Restaurant Simulator page sends for the same rate: one question, one answer.
        for load in c["loads"]:
            body = {"preset": "normal", "scenario": {"minutes": 60, "arrivals_per_hour": load["rate"]}, "seeds": [1, 2, 3, 4, 5], "policies": ["fifo"]}
            run = client.post("/simulation/run", json=body).json()["results"][0]["summary"]
            assert (load["orders"], load["completed"], load["mean_wait"]) == tuple(run[k]["mean"] for k in ("orders", "completed", "mean_wait"))
        assert client.post("/simulation/capacity", json={"minutes": 5000}).status_code == 422
    assert state(db_engine) == before


def test_capacity_assumes_the_minimum_team_and_says_so(owner_client):
    with owner_client() as client:
        config = dict(enabled=False, interval_seconds=300, cooldown_seconds=900, expiry_minutes=60, kitchen_percent=100, staffing={"chef": 9}, include_context=False)
        assert client.put("/monitor/config", json=config).status_code == 200
        full, real = (client.post("/simulation/capacity", json={"full_team": x}).json() for x in (True, False))
        assert full["assumed_team"] == ["chef: 9"] and not real["assumed_team"]
        assert real["keeps_up_to"] is None and not any(x["completed"] for x in real["loads"][1:] if x["completed"] > full["loads"][-1]["completed"])


def member(client, role, db_engine):
    """A signed-in colleague with one role in restaurant 1."""
    from app.auth import Credentials, new_user
    login = {"username": "c_" + role, "password": "a-long-test-password"}
    with db_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,1,%s)", (new_user(conn, Credentials(**login)), role))
    return {"Authorization": "Bearer " + client.post("/auth/login", json=login).json()["access_token"]}


def test_availability_is_changed_by_owners_and_managers_only(db_engine, owner_client, add_restaurant):
    with owner_client() as client:
        person = client.get("/staff").json()[0]
        for role in ("kitchen_staff", "service_staff"):
            assert client.patch(f"/staff/{person['id']}", json={"available": False}, headers=member(client, role, db_engine)).status_code == 403
        r = client.patch(f"/staff/{person['id']}", json={"available": not person["available"]}, headers=member(client, "manager", db_engine))
        assert r.status_code == 200 and r.json()["available"] == 1 - person["available"]
        after = client.get("/staff").json()
        assert {p["id"]: p["available"] for p in after}[person["id"]] == 1 - person["available"] and len(after) > 1
        assert client.patch("/staff/99999", json={"available": True}).status_code == 404
        assert client.patch(f"/staff/{person['id']}", json={"available": 3}).status_code == 422
        add_restaurant(db_engine, client)  # the same id belongs to another restaurant now, and stays out of reach
        assert client.patch(f"/staff/{person['id']}", json={"available": True}).status_code == 404


def test_orders_carry_the_time_of_their_last_change(owner_client):
    with owner_client() as client:
        dish = client.get("/menu").json()[0]["id"]
        made = client.post("/orders", json={"items": [{"menu_id": dish, "quantity": 1}]}).json()["order_id"]
        find = lambda: next(o for o in client.get("/orders").json() if o["id"] == made)  # noqa: E731
        assert find()["changed_at"] is None
        client.patch(f"/orders/{made}/status", json={"status": "cancelled", "reason": "entry_mistake"}).raise_for_status()
        assert find()["changed_at"] and find()["status"] == "cancelled"


def test_every_step_has_a_priority_and_urgent_work_comes_as_now(owner_client):
    with owner_client() as client:
        for goal in ("tonight", "low_stock", "business"):
            steps = client.post("/agents/goals", json={"goal": goal}).json()["steps"]
            assert all(s["priority"] in ("now", "today", "later") and s["who"] in ("Manager", "Kitchen") for s in steps)
            assert all(s["priority"] == "now" for s in steps if s["action"].startswith(("Start order", "Find cover", "For order")))
