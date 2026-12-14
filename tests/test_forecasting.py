"""Phase 6A: forecasting sufficiency, leakage, selection, API, agents and tenant isolation."""
import random
from datetime import date, timedelta

import numpy as np
import pytest

from app import forecasting as f
from app.ingest import load_sales
from app.llm import manager
from app.llm.routing import forecast_request, split_forecast
from app.llm.tools import DEFINITIONS, SelectionError, validate

START = date(2024, 1, 1)  # a Monday


def series(n, value, missing=()):
    return [(START + timedelta(days=i), float(value(i))) for i in range(n) if i not in missing]


def noisy(seed=1):
    rng = random.Random(seed)
    return lambda i: rng.randint(10, 40)


def weekly(seed=1):
    rng = random.Random(seed)
    return lambda i: [20, 22, 25, 30, 60, 90, 80][i % 7] + rng.randint(-3, 3)


def unmet(s, horizon):
    return {c.criterion for c in f.sufficiency(s, horizon) if not c.met}


def test_sufficiency_is_explicit():
    assert unmet([], 1) == {"Dates with records"}
    assert unmet(series(160, noisy()), 1) == set()
    assert unmet(series(160, noisy()), 7) == {"Dates with records"}
    assert unmet(series(300, noisy(), range(100, 120)), 7) == {"Longest run of dates without records"}
    assert unmet(series(400, noisy(), range(0, 400, 3)), 7) == {"Share of calendar dates with records"}
    assert unmet(series(300, lambda i: 5), 7) == {"Daily units vary"}


def test_missing_dates_are_not_zero_sales():
    start, values = f.calendar(series(10, lambda i: 10, missing={4, 9}))
    assert len(values) == 9 and np.isnan(values[4]) and np.nansum(values) == 80
    # One week back from target 11 is the missing date 4, so the seasonal value falls back to the recent mean, not zero.
    assert f.features(values, start.weekday(), 8, 3)[f.SEASONAL] == 10


def test_features_and_backtests_never_see_the_future():
    _, values = f.calendar(series(250, noisy()))
    changed = values.copy()
    changed[200:] = 9999
    for origin in (60, 150, 199):
        for h in (1, 7):
            assert f.features(values, 0, origin, h) == f.features(changed, 0, origin, h)
    # Forecasts whose refit and origin precede the change must be identical for every candidate, preprocessing included.
    _, a = f.backtest(f.MODELS, values, 0, 180, 250, 7)
    _, b = f.backtest(f.MODELS, changed, 0, 180, 250, 7)
    rows = sorted(f.pairs(values, 0, range(180, 250), 7, 179), key=lambda r: (r[0], r[1]))
    early = [i for i, r in enumerate(rows) if r[0] < 200]
    assert early and any(r[1] >= 200 for r in (rows[i] for i in early))
    for name in f.MODELS:
        assert np.array_equal(a[name][early], b[name][early]), name


def test_test_dates_cannot_change_the_selected_model():
    data = series(300, weekly())
    changed = data[:255] + [(d, 500.0) for d, _ in data[255:]]
    one, two = f.train(data, 7), f.train(changed, 7)
    assert one["splits"][2].start == data[255][0]
    assert one["validation"] == two["validation"] and one["model"] == two["model"]
    assert one["test"] != two["test"]


def test_training_targets_are_known_at_each_refit(monkeypatch):
    seen = []
    original = f.pairs
    def spy(values, weekday0, targets, horizon, first_origin=f.WARM_UP):
        rows = original(values, weekday0, targets, horizon, first_origin)
        if first_origin == f.WARM_UP:
            seen.append((max(r[1] for r in rows), targets[-1]))
        return rows
    monkeypatch.setattr(f, "pairs", spy)
    _, values = f.calendar(series(250, noisy()))
    f.backtest(["ridge_alpha_10"], values, 0, 180, 250, 7)
    assert [known for _, known in seen] == [179, 207, 235] and all(last <= known for last, known in seen)


def test_metrics_match_hand_calculation():
    m = f.score("x", np.array([10.0, 20.0]), np.array([13.0, 16.0]), (-5, 3))
    assert (m.mae, m.rmse, m.wape_percent, m.bias) == (3.5, 3.536, 23.3, -0.5)
    assert m.interval_coverage_percent == 50.0  # 10 is inside 8..16; 20 is outside 11..19
    assert f.score("x", np.array([0.0]), np.array([1.0])).wape_percent is None


def test_interval_needs_enough_errors():
    assert f.interval_from(np.arange(29.0)) is None
    assert f.interval_from(np.arange(1.0, 100.0)) == (10.0, 90.0)


def test_structured_series_beats_last_observation_and_noise_keeps_a_simple_model():
    strong = f.train(series(300, weekly()), 7)
    by = {m.model: m.mae for m in strong["test"]}
    assert strong["model"] not in ("historical_mean", "last_observation") and by[strong["model"]] < by["last_observation"] / 3
    weekend = [p.units for p in strong["forecasts"] if p.date.weekday() == 5]
    monday = [p.units for p in strong["forecasts"] if p.date.weekday() == 0]
    assert weekend[0] > monday[0] + 40
    assert all(0 <= p.lower <= p.units <= p.upper for p in strong["forecasts"])
    flat = f.train(series(300, noisy()), 7)
    best = min(m.mae for m in flat["validation"])
    assert next(m.mae for m in flat["validation"] if m.model == flat["model"]) <= best * f.SIMPLER


def test_forecasts_are_never_negative():
    falling = f.train(series(300, lambda i: max(0, 60 - i * 0.2 + (i % 5))), 7)
    assert all(p.units >= 0 and p.lower >= 0 for p in falling["forecasts"])


def test_balaji_forecast_api(db_engine, owner_client):
    f.CACHE.clear()  # shared by the process, and other tests forecast the same records
    with db_engine.begin() as conn:
        load_sales(conn)
    with owner_client() as client:
        audit = client.get("/forecasts/audit").json()
        assert (audit["transactions"], audit["dates_with_records"], audit["calendar_days"]) == (1000, 348, 364)
        assert len(audit["dates_without_records"]) == 16 and audit["duplicate_records"] == 0
        assert audit["missing_values"] == {"transaction_type": 107}
        assert not any(i["on_menu"] or i["forecast_supported"] for i in audit["items"])
        body = client.get("/forecasts/demand").json()
        assert body["status"] == "supported" and body["stale"] and body["training_cutoff"] == "2023-03-30"
        assert [x["date"] for x in body["forecasts"]] == [f"2023-{d}" for d in ("03-31", "04-01", "04-02", "04-03", "04-04", "04-05", "04-06")]
        assert body["dataset_version"] == audit["dataset_version"] and not body["cached"]
        assert {m["model"] for m in body["validation"]} == set(f.MODELS) and body["interval_level"] == 0.8
        again = client.get("/forecasts/demand").json()
        assert again["cached"] and again["forecasts"] == body["forecasts"]
        assert len(client.get("/forecasts/demand?horizon=1").json()["forecasts"]) == 1
        refused = client.get("/forecasts/demand?item=Vadapav").json()
        assert refused["status"] == "insufficient_data" and refused["forecasts"] == [] and "112, at least 200" in refused["limitations"][0]
        # The synthetic orders are a separate source and are never mixed in.
        orders = client.get("/forecasts/demand?source=orders").json()
        assert orders["status"] == "insufficient_data" and orders["source_label"] == "Synthetic demo orders"
        assert client.get("/forecasts/demand?item=Nothing").status_code == 404
        assert client.get("/forecasts/demand?horizon=30").status_code == 422
        assert client.post("/forecasts/demand").status_code == 405


def test_orders_source_excludes_cancelled_and_unfinished_today(db_engine):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("""INSERT INTO orders VALUES (90,now()::text,'pending'),(91,'2026-12-06T23:00:00+00:00','cancelled'),
                                (92,'2026-12-06T23:00:00+00:00','completed')""")
        conn.exec_driver_sql("INSERT INTO order_items VALUES (90,1,9,1),(91,1,9,1),(92,1,4,1)")
        assert f.daily(conn, "orders") == [(date(2026, 12, 5), 8.0), (date(2026, 12, 7), 4.0)]


def test_tenants_and_roles(db_engine, owner_client):
    with db_engine.begin() as conn:
        load_sales(conn)
    with owner_client() as client:
        assert client.get("/forecasts/demand").json()["status"] == "supported"
        client.post("/restaurants", json=dict(name="Second", location="Pune", cuisine="Cafe", operating_hours="9-5")).raise_for_status()
        other = client.get("/forecasts/demand").json()
        assert other["status"] == "insufficient_data" and other["history"] == [] and other["source_label"] == "Restaurant sales history"
        assert client.get("/forecasts/audit").json()["transactions"] == 0
        client.post("/auth/restaurant", json={"restaurant_id": 1}).raise_for_status()
        for role in ("kitchen_staff", "service_staff"):
            with db_engine.begin() as conn:
                conn.exec_driver_sql("UPDATE restaurant_memberships SET role=%s WHERE restaurant_id=1", (role,))
            assert client.get("/forecasts/demand").status_code == 403
            assert client.get("/forecasts/audit").status_code == 403
        assert client.get("/forecasts/demand", headers={"Authorization": "Bearer " + "x" * 43}).status_code == 401


ITEMS = ["Vadapav", "Cold coffee"]


@pytest.mark.parametrize("text,expected", [
    ("Forecast sales for next week", (7, None)), ("How many units will we sell tomorrow?", (1, None)),
    ("Predict demand for tomorrow and next week", (7, None)), ("How many vadapavs will we sell tomorrow", (1, "Vadapav")),
    ("Forecast sales for next month", None), ("Forecast revenue for next week", None), ("Forecast burger sales tomorrow", None),
    ("Forecast sales for the next 30 days", None), ("Predict sales if it rains tomorrow", None), ("How many units were sold", None),
    ("Forecast units per item for next week", None)])
def test_only_supported_forecasts_are_recognised(text, expected):
    assert forecast_request(text, ITEMS) == expected


def test_forecast_tool_is_not_offered_to_the_model():
    assert "forecast" not in {d["function"]["name"] for d in DEFINITIONS}
    with pytest.raises(SelectionError):
        validate([{"name": "forecast", "arguments": {}}])
    assert split_forecast("weekly sales; forecast demand for next week") == ((7, None), "weekly sales")
    assert manager.decompose("Forecast sales for tomorrow and next week") == ["Forecast sales for tomorrow and next week"]


def test_agents_use_forecasts_and_say_when_records_are_old(db_engine, owner_client, monkeypatch):
    with db_engine.begin() as conn:
        load_sales(conn)
    with owner_client() as client:
        def ask(path, message, **extra):
            response = client.post(path, json={"message": message, **extra})
            response.raise_for_status()
            return response.json()
        alone = ask("/agents/demand", "Forecast units for next week")
        assert alone["completion"] == "partial" and [t["tool"] for t in alone["traces"]] == ["forecast"]
        assert {e["source"] for e in alone["evidence"]} == {"Forecast from historical Balaji sales"}
        assert any("does not describe the coming days" in e["detail"] for e in alone["evidence"])
        assert [x["kind"] for x in alone["findings"]] == ["forecast"]
        both = ask("/agents/manager", "Show weekly sales, stock shortages and forecast units for next week", selection="deterministic")
        assert both["completion"] == "partial"
        assert {t["tool"] for t in both["traces"]} == {"inventory", "demand", "forecast"}
        assert {p["text"]: p["status"] for p in both["parts"]}["forecast units for next week"] == "partial"
        item = ask("/agents/manager", "How many Vadapav will we sell tomorrow?", selection="deterministic")
        assert item["completion"] == "missing" and "at least 150 needed" in item["reply"]
        # Historical questions never return forecasts.
        past = ask("/agents/manager", "Show weekly sales", selection="deterministic")
        assert past["completion"] == "complete" and not any("Forecast for" in e["detail"] for e in past["evidence"])
        # Complete only when the forecast date is the day asked about, on the restaurant's own calendar.
        today = f.local_today()
        for age, tomorrow, week in ((0, "complete", "complete"), (1, "partial", "complete"), (3, "partial", "partial")):
            with db_engine.begin() as conn:
                conn.exec_driver_sql("UPDATE balaji_sales SET sale_date=sale_date+(%s::date-(SELECT max(sale_date) FROM balaji_sales))",
                                     (today - timedelta(days=age),))
            day = ask("/agents/manager", "Forecast units for tomorrow", selection="deterministic")
            assert day["completion"] == tomorrow and f"Forecast for {today + timedelta(days=1 - age)}" in day["reply"]
            assert ask("/agents/manager", "Forecast units for next week", selection="deterministic")["completion"] == week


def test_forecasting_page(db_engine, owner_client, owner_credentials, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from app.db import ROOT
    from dashboard import api
    with db_engine.begin() as conn:
        load_sales(conn)
    with owner_client() as client:
        monkeypatch.setenv("RESTAURANT_API_URL", "http://testserver")
        monkeypatch.setattr(api.httpx, "request", client.request)
        app = AppTest.from_file(ROOT / "dashboard/main.py", default_timeout=60).run()
        app.text_input[0].set_value(owner_credentials["username"])
        app.text_input[1].set_value(owner_credentials["password"])
        app.button[0].click().run()
        app.switch_page("pages/demand_forecasting.py").run()
        assert not app.exception and not app.error
        assert "2023-03-30" in app.warning[0].value and len(app.dataframe[0].value) == 7
        app.selectbox[2].set_value("Vadapav").run()
        assert not app.exception and not app.error and "No forecast" in app.info[0].value
        app.selectbox[0].set_value("orders").run()
        assert not app.exception and not app.error
