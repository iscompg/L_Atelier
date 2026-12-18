"""Phase 8A and 8C: event capture, history imports, quality checks, calibration readiness and replay."""
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import observed
from app.main import create_app
from tests.test_onboarding import account, batch, restaurant

IST = timezone(timedelta(hours=5, minutes=30))
DAY = datetime(2026, 3, 2, 18, 0, tzinfo=IST)


def kitchen(client, name="Pilot"):
    account(client)
    rid = restaurant(client, name)
    batch(client, "stations", [["1", "Grill", "1"]])
    batch(client, "menu", [["1", "Kebab", "20000", "10", "1"], ["2", "Tikka", "24000", "20", "1"]])
    batch(client, "inventory", [["1", "Paneer", "kg", "10", "2"]])
    batch(client, "recipes", [["1", "1", "0.2"], ["2", "1", "0.2"]])
    return rid


def log(count, start=DAY, gap=5, cook=10, prefix="T"):
    """One grill, served strictly in turn: a finished day worked out by hand."""
    rows, free = [], start
    for n in range(count):
        received = start + timedelta(minutes=gap * n)
        begun = max(received, free)
        free = begun + timedelta(minutes=cook)
        rows.append([f"{prefix}{n}", "1", "1", *(t.isoformat() for t in (received, begun, free)), ""])
    return rows


def test_status_changes_are_timed_once(db_engine, owner_client):
    with owner_client() as client:
        assert client.patch("/orders/3/status", json={"status": "preparing", "reason": "other"}).status_code == 422
        before = datetime.now(timezone.utc)
        for status in ("preparing", "completed"):
            assert client.patch("/orders/3/status", json={"status": status}).is_success
        assert client.patch("/orders/3/status", json={"status": "completed"}).status_code == 409
        assert client.patch("/orders/4/status", json={"status": "cancelled", "reason": "out_of_stock"}).is_success
    with db_engine.connect() as conn:
        rows = conn.exec_driver_sql("SELECT order_id,status,occurred_at,reason FROM order_events ORDER BY occurred_at").all()
    assert [(r.order_id, r.status, r.reason) for r in rows] == [(3, "preparing", None), (3, "completed", None), (4, "cancelled", "out_of_stock")]
    assert all(before <= r.occurred_at for r in rows)  # orders 1 and 2 finished earlier and get no invented time


def test_movements_adjust_stock_and_refuse_mistakes(owner_client):
    def send(**body):
        return client.post("/operations/movements", json=dict(dict(ingredient_id=1, kind="delivery", quantity="3"), **body))
    with owner_client() as client:
        ordered = datetime.now(timezone.utc) - timedelta(days=2)
        assert float(send(reference="INV-1", ordered_at=ordered.isoformat(), supplier_id=1, cost_paise=90000).json()["quantity"]) == 5
        assert send(reference="INV-1").status_code == 409  # the same note twice
        assert send(supplier_id=99).status_code == 409 and send(ingredient_id=99).status_code == 404
        assert float(send(kind="waste", quantity="1", reason="spoiled").json()["quantity"]) == 4
        assert send(kind="waste", quantity="50", reason="spoiled").status_code == 409
        for bad in (dict(quantity="0"), dict(kind="waste"), dict(reason="spoiled"), dict(occurred_at="2099-01-01T00:00:00Z"), dict(occurred_at="2026-01-01T00:00:00"),
                    dict(kind="waste", reason="expired", cost_paise=5), dict(ordered_at="2026-01-02T00:00:00Z", occurred_at="2026-01-01T00:00:00Z")):
            assert send(**bad).status_code == 422, bad
        assert len(client.get("/operations/movements").json()["records"]) == 2
        assert float(client.get("/inventory").json()[0]["quantity"]) == 4
        assert client.get("/data/quality").json()["calibration"]["lead_days"] == [dict(ingredient="Paneer", deliveries=1, actual_days=2.0, recorded_days=1)]


def test_history_imports(db_engine, owner_client):
    sale = ["1", "2026-01-05", "Kebab", "200.00", "2", "400"]
    with TestClient(create_app(db_engine)) as client:
        rid = kitchen(client)
        assert batch(client, "sales_history", [sale], "preview")["added"] == 1
        assert client.get("/analytics/historical/sales").json()["transactions"] == 0  # a preview stores nothing
        bad = [["2", "2026-13-05", "Kebab", "200", "2", "400"], ["3", "2099-01-05", "Kebab", "200", "2", "400"], ["4", "2026-01-05", "Kebab", "200", "2", "500"],
               ["5", "2026-01-05", "Kebab", "-1", "2", "400"], ["6", "2026-01-05", "Kebab", "200", "0", "0"], ["7", "2026-01-05", "", "200", "1", "200"]]
        out = batch(client, "sales_history", [sale, *bad])
        assert out["status"] == "rejected" and [e["row"] for e in out["errors"]] == [3, 4, 5, 6, 7, 8] and out["added"] == 0
        assert client.get("/analytics/historical/sales").json()["transactions"] == 0  # all or nothing
        out = batch(client, "sales_history", [sale, ["2", *sale[1:]]])
        assert out["added"] == 2 and "1 sales match another" in out["warnings"][0]
        again = batch(client, "sales_history", [sale, ["3", *sale[1:]]])
        assert (again["added"], again["unchanged"]) == (1, 1)
        assert batch(client, "sales_history", [[*sale[:4], "3", "600"]])["errors"][0]["message"] == "Key already exists with different values."

        good = log(2)
        assert batch(client, "order_log", good)["added"] == 2
        assert batch(client, "order_log", good)["status"] == "already_applied"
        assert client.get("/orders").json() == []  # imported history never becomes live work
        t = [(DAY + timedelta(minutes=m)).isoformat() for m in (0, 5, 15)]
        wrong = [["a", "1", "1", t[1], t[0], t[2], ""], ["b", "1", "1", t[0], "", t[2], t[2]], ["c", "99", "1", t[0], "", "", ""], ["d", "1", "1", "2026-03-02T18:00:00", "", "", ""],
                 ["e", "1", "1", t[0], "", (DAY + timedelta(days=3)).isoformat(), ""], ["T0", "2", "1", t[1], "", "", ""]]
        errors = batch(client, "order_log", wrong)["errors"]
        assert [e["row"] for e in errors] == [2, 3, 4, 5, 6, 7]
        assert all(word in e["message"] for word, e in zip(("before", "both", "reference", "offset", "24 hours", "different times"), errors))
        batch(client, "suppliers", [["1", "Farm"]])
        assert batch(client, "supplier_items", [["1", "1", "0"]])["status"] == "applied"
        # Limits, tenant guard and roles.
        fields = client.get("/setup/configuration").json()["datasets"]["stations"]
        body = dict(restaurant_id=rid, headers=fields, mapping={k: k for k in fields}, rows=[[str(n), f"S{n}", "1"] for n in range(501)])
        assert client.post("/setup/imports/stations/preview", json=body).status_code == 422
        assert client.post("/setup/imports/stations/preview", json=dict(body, restaurant_id=1, rows=body["rows"][:1])).status_code == 409
        history = client.get("/setup/imports").json()
        assert {"applied", "rejected"} == {h["status"] for h in history}
    with owner_client() as client:
        fields = client.get("/setup/configuration").json()["datasets"]["sales_history"]
        assert client.post("/setup/imports/sales_history/commit", json=dict(restaurant_id=1, headers=fields, mapping={k: k for k in fields}, rows=[sale])).status_code == 409
        assert client.get("/data/quality").json()["forecasting"][0]["dates"] == 0  # the other restaurant's sales stay there


def test_quality_report_finds_planted_faults(db_engine, owner_client):
    with owner_client() as client:
        clean = client.get("/data/quality").json()
        assert clean["synthetic"] and not [i for i in clean["issues"] if i["severity"] == "error"]
        fields = {f["field"]: f for f in clean["fields"]}
        assert fields["Order received time"]["status"] == "recorded" and fields["Actual preparation duration"]["status"] == "missing"
        assert fields["Actual staff attendance"]["status"] == "missing" and fields["Waste and spoilage"]["records"] == 0
        with db_engine.begin() as conn:
            conn.exec_driver_sql("""INSERT INTO orders(id,created_at,status) VALUES (50,'not a time','pending'),(51,'2099-01-01T00:00:00+00:00','pending'),
                (52,'2026-01-01T10:00:00','completed'),(53,'2026-01-01T10:00:00+00:00','completed')""")
            conn.exec_driver_sql("INSERT INTO order_events(order_id,status,occurred_at) VALUES (53,'preparing','2026-01-01T09:00Z'),(53,'completed','2026-01-01T09:00:30Z')")
            conn.exec_driver_sql("UPDATE inventory SET unit='Kgs' WHERE id=1")
            conn.exec_driver_sql("DELETE FROM recipe_quantities WHERE menu_id=1")
        found = {i["check"]: i for i in client.get("/data/quality").json()["issues"]}
        assert found["Order time is not a full timestamp with an offset"]["examples"] == ["order 50", "order 52"]
        assert found["Order time is in the future"]["examples"] == ["order 51"]
        assert found["Order events out of sequence"]["examples"] == ["order 53"] and "order 53" in found["Order finished within one minute of starting"]["examples"]
        assert found["Order without any dish"]["count"] == 4
        assert found["Unit is written in an unusual way"]["examples"] == ["Paneer: Kgs"] and found["Dish without a recipe"]["examples"] == ["Paneer Tikka"]


def test_calibration_is_blocked_until_orders_are_timed(db_engine, owner_client):
    with owner_client() as client:
        demo = client.get("/data/quality").json()["calibration"]
        assert not demo["ready"] and "synthetic" in demo["summary"] and all(d["median_minutes"] is None for d in demo["durations"])
    with TestClient(create_app(db_engine)) as client:
        kitchen(client)
        empty = client.get("/data/quality").json()["calibration"]
        assert not empty["ready"] and empty["summary"].startswith("Blocked") and {n["status"] for n in empty["needs"]} == {"blocked"}
        rows = []
        for day in range(14):
            rows += log(3, DAY + timedelta(days=day), cook=12, prefix=f"k{day}-")
            rows += [[f"t{day}-{r[0]}", "2", *r[2:]] for r in log(3, DAY + timedelta(days=day, hours=3), cook=25, prefix="t")]
        assert batch(client, "order_log", rows)["status"] == "applied"
        full = client.get("/data/quality").json()["calibration"]
        assert full["ready"] and [(d["dish"], d["recorded_minutes"], d["median_minutes"], d["timed_orders"]) for d in full["durations"]] == [("Kebab", 10, 12.0, 42), ("Tikka", 20, 25.0, 42)]
        assert full["orders_by_hour"] == {"18": 3.0, "21": 3.0}
        assert {n["name"]: n["status"] for n in full["needs"]}["Staff attendance"] == "blocked"


def test_replay_reproduces_a_day_and_changes_nothing(db_engine):
    with TestClient(create_app(db_engine)) as client:
        kitchen(client)
        rows = log(12)
        rows += [["open", "1", "1", DAY.isoformat(), "", "", ""], ["gone", "1", "1", DAY.isoformat(), "", "", DAY.isoformat()]]
        batch(client, "order_log", rows)
        day, = client.get("/data/replay/days").json()
        assert day == dict(day="2026-03-02", orders=14, timed=12, cancelled=1, eligible=True, reason="")
        answer = client.get("/data/replay", params={"day": "2026-03-02"}).json()
        seen, *simulated = answer["outcomes"]
        assert seen["basis"] == "observed" and {o["basis"] for o in simulated} == {"simulated"}
        assert [o["strategy"] for o in simulated] == ["fifo", "collaborative", "shortest_first", "replanning"]
        # One slot, equal orders served in turn: every strategy must give exactly the observed day.
        assert all((o["mean_wait"], o["max_wait"], o["last_finish"]) == (27.5, 55, 120) for o in answer["outcomes"]) and not any(o["hard_violations"] for o in simulated)
        assert any("left out" in n for n in answer["notes"]) and any("cancelled" in n for n in answer["notes"])
        assert client.get("/data/replay", params={"day": "2026-03-03"}).status_code == 404
        batch(client, "order_log", log(3, DAY + timedelta(days=1), prefix="few"))
        assert client.get("/data/replay", params={"day": "2026-03-03"}).status_code == 409
        # Another restaurant sees none of it.
        with TestClient(create_app(db_engine)) as other:
            kitchen(other, "Other")
            assert other.get("/data/replay/days").json() == []


def test_replay_hides_real_durations_and_later_orders():
    """Ten minutes on the menu, but the first kebab really took 40. No strategy may react before that shows."""
    snapshot = dict(menu={1: "Kebab", 2: "Tikka"}, minutes={1: 10, 2: 20}, dish_station={1: "Grill", 2: "Grill"}, stations={"Grill": (1, 0, 1)}, stock={}, lead={}, available={})

    def orders(long, extra=()):
        at = lambda m: DAY + timedelta(minutes=m)
        base = [(at(0), at(0), at(long), {1: 1}), (at(1), at(50), at(70), {2: 1}), (at(2), at(70), at(80), {1: 1})]
        return base + [(at(m), at(200 + m), at(210 + m), {1: 1}) for m in extra]
    starts = {}

    def spy(decide, key):
        def inner(sim):
            chosen = decide(sim)
            starts.setdefault(key, []).extend((sim.clock, o) for o in chosen)
            return chosen
        return inner
    original = dict(observed.STRATEGIES)
    try:
        for key, case in (("base", orders(40)), ("later", orders(40, extra=(60, 61)))):
            observed.STRATEGIES = {n: spy(d, (key, n)) for n, d in original.items()}
            out = observed.replay(snapshot, case, date(2026, 3, 2))
            assert all(o.started == len(case) and not o.hard_violations for o in out.outcomes)
        for n in original:
            assert starts["base", n][1][0] == 2400  # the slot frees at the real 40 minutes, not the recorded 10
            assert [s for s in starts["later", n] if s[0] < 3600] == [s for s in starts["base", n] if s[0] < 3600]
        assert starts["base", "shortest_first"][1][1] == "new:3" and starts["base", "fifo"][1][1] == "new:2"
    finally:
        observed.STRATEGIES = original


@pytest.mark.parametrize("path", ["/data/quality", "/data/replay/days", "/data/replay?day=2026-03-02", "/operations/movements"])
def test_only_owner_and_manager(db_engine, owner_client, path):
    with owner_client() as owner, TestClient(create_app(db_engine)) as staff:
        uid = account(staff)
        assert staff.get(path).status_code == 403
        owner.post("/auth/memberships", json={"user_id": uid, "role": "kitchen_staff"}).raise_for_status()
        staff.post("/auth/restaurant", json={"restaurant_id": 1}).raise_for_status()
        assert staff.get(path).status_code == 403
        assert staff.post("/operations/movements", json=dict(ingredient_id=1, kind="delivery", quantity="1")).status_code == 403
        staff.headers.pop("Authorization")
        assert staff.get(path).status_code == 401


def test_setup_inventory_and_status_pages(db_engine, owner_client, owner_credentials, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from app.db import ROOT
    from app.llm.ollama import Ollama, ProviderError
    from dashboard import api

    def down(*_):
        raise ProviderError(503, "down")
    monkeypatch.setattr(Ollama, "request", down)
    with owner_client() as client, TestClient(create_app(db_engine)) as joiner:
        uid = account(joiner)
        monkeypatch.setenv("RESTAURANT_API_URL", "http://testserver")
        monkeypatch.setattr(api.httpx, "request", client.request)
        app = AppTest.from_file(ROOT / "dashboard/main.py", default_timeout=60).run()
        app.text_input[0].set_value(owner_credentials["username"])
        app.text_input[1].set_value(owner_credentials["password"])
        app.button[0].click().run()

        def press(label):
            next(b for b in app.button if b.label == label).click().run()
            assert not app.exception and not [e for e in app.error if "API returned" in e.value]
        app.switch_page("pages/restaurant_setup.py").run()
        assert not app.exception and not app.error and any("demo restaurant" in w.value for w in app.warning)
        assert any("Needed for calibration" in d.value.columns for d in app.dataframe) and any("Field" in d.value.columns for d in app.dataframe)
        next(n for n in app.number_input if n.label == "User number").set_value(uid)
        press("Give access")
        assert [m["role"] for m in client.get("/auth/memberships").json()].count("service_staff") == 1
        press("Remove access")
        assert len(client.get("/auth/memberships").json()) == 1
        app.switch_page("pages/inventory.py").run()
        next(n for n in app.number_input if n.label == "Quantity").set_value(2.5)
        press("Save delivery")
        assert float(client.get("/inventory").json()[0]["quantity"]) == 4.5 and "now 4.5" in app.success[0].value
        app.switch_page("pages/operations_center.py").run()
        press("Check now")
        assert any("Language model: unavailable" in e.value for e in app.error) and any("Database: ok" in s.value for s in app.success)
