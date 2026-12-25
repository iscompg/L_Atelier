"""Phase 7C: replanning in the application, its limits, and the Intelligent Scheduling page. Model calls are not needed."""
import pytest

from app import scheduling, what_if
from app.scheduling import _Plan, shortest_first
from app.simulation import POLICIES, Arrival, Delivery, Scenario, Simulator, StaffChange, simulate
from evaluations.scheduling_robustness import broken, uncertain
from rl.order_scenarios import FAMILIES, make
from tests.test_simulation import restaurant
from tests.test_what_if import ready, state  # noqa: F401  (fixture)

SEED = 120_000_000


def starts(run, before=None):
    return [(e.minute, e.subject) for e in run.timeline if e.kind == "start" and (before is None or e.minute < before)]


def same_station():
    """One Grill slot; order 1 is a 20-minute dish, order 2 a 10-minute one."""
    queue = restaurant({1: {2: 1}, 2: {1: 1}})
    queue["dish_station"][2] = "Grill"
    return queue


def test_short_work_goes_first_and_the_strategy_is_offered():
    assert "replanning" in POLICIES
    plain = Scenario(minutes=60)
    assert starts(simulate(same_station(), plain, "fifo")) == [(0, "Order 1"), (20, "Order 2")]
    assert starts(simulate(same_station(), plain, "replanning")) == [(0, "Order 2"), (10, "Order 1")]
    run = simulate(same_station(), plain, "replanning")
    assert run.metrics.max_wait == 10 and run.metrics.fallback_decisions == 0


@pytest.mark.parametrize("family", (*FAMILIES, "demand_surge", "larger_kitchen"))
def test_limits_hold_and_runs_repeat(family):
    for seed in range(3):
        case = make(family, SEED + seed)
        first, again = simulate(*case, "replanning", seed), simulate(*case, "replanning", seed)
        assert first.violations == [] and first.metrics.hard_violations == 0
        assert first.model_dump() == again.model_dump()


def test_the_future_does_not_change_decisions():
    queue = restaurant({1: {1: 1}, 2: {2: 1}, 3: {1: 4}, 4: {2: 1}}, available={"chef": 2}, minimums={"chef": 2}, stock=6)
    early = Scenario(minutes=90, arrivals=[Arrival(minute=5, dishes={1: 1})])
    later = early.model_copy(update=dict(arrivals=[*early.arrivals, Arrival(minute=40, dishes={1: 1})],
                                         deliveries=[Delivery(ingredient="Rice", quantity=50, minute=31)],
                                         staff=[StaffChange(role="chef", available=0, minute=45)]))
    plain, told = simulate(queue, early, "replanning"), simulate(queue, later, "replanning")
    assert starts(plain, 30) and starts(plain, 30) == starts(told, 30)


def test_the_plan_sees_estimates_not_actual_times():
    snapshot, scenario = make("busy", SEED)
    sim = uncertain(1.5, .3, "test")(snapshot, scenario)
    sim.reset(0)
    for order in POLICIES["replanning"](sim):
        sim.apply(order)
    sim.advance()
    plan = _Plan.of(sim)
    for finish, key, _ in plan.running:
        r = sim.orders[key]
        if r["started"] is not None:
            assert finish == max(r["started"] + sim._length(r["lines"]), sim.clock + 60) != r["started"] + sim.actual(key)
    while True:
        for order in POLICIES["replanning"](sim):
            sim.apply(order)
        if not sim.advance():
            break
    assert broken(sim) == []


def test_running_out_of_budget_falls_back_to_shortest_first(monkeypatch):
    case = make("overloaded", SEED)
    monkeypatch.setattr(scheduling, "BUDGET", 1)
    run = simulate(*case, "replanning")
    assert run.metrics.fallback_decisions > 0 and run.violations == []
    sim = Simulator(*case)
    sim.reset(0)
    while True:
        for order in shortest_first(sim):
            sim.apply(order)
        if not sim.advance():
            break
    assert starts(run) == [(e.minute, e.subject) for e in sim.timeline if e.kind == "start"]


def test_what_if_and_the_manager_report_trade_offs(db_engine, ready, monkeypatch):  # noqa: F811
    analysis = ready.post("/what-if/analyse", json={"question": {"preset": "peak_demand", "current_policy": "collaborative"}}).json()["analysis"]
    planned = next(c for c in analysis["candidates"] if c["key"] == "replanning")
    assert planned["summary"]["max_wait"] and any(d["measure"] == "max_wait" for d in planned["differences"])
    assert "a long order can wait longer" in planned["description"]
    run = ready.post("/simulation/run", json={"preset": "peak_demand", "seeds": [1, 2]}).json()
    assert [r["policy"] for r in run["results"]][-1] == "replanning" and "fallback_decisions" in run["results"][-1]["summary"]
    real = what_if.recommend

    def told(*args):
        out = real(*args)
        return out.model_copy(update=dict(trade_offs=["Longest wait (min): +4 (95% interval +1 to +7)"]))
    monkeypatch.setattr(what_if, "recommend", told)
    answer = ready.post("/agents/assistant", json={"message": "What if we have a rush?"}).json()
    text = answer["details"] or answer["reply"]
    assert "Gets worse: Longest wait (min): +4" in text  # the full figures stay one tap away
    if any(f["kind"] == "simulation_advice" and f["values"]["status"] == "recommended" for f in answer["facts"]):
        assert "The drawback: longest wait (min): +4." in answer["reply"]


def test_intelligent_scheduling_page(db_engine, ready, owner_credentials, monkeypatch):  # noqa: F811
    from streamlit.testing.v1 import AppTest
    from app.db import ROOT
    from dashboard import api
    monkeypatch.setenv("RESTAURANT_API_URL", "http://testserver")
    monkeypatch.setattr(api.httpx, "request", ready.request)
    operational = lambda: {k: v for k, v in state(db_engine).items() if k.startswith("tenant_")}
    before = operational()
    app = AppTest.from_file(ROOT / "dashboard/main.py", default_timeout=90).run()
    app.text_input[0].set_value(owner_credentials["username"])
    app.text_input[1].set_value(owner_credentials["password"])
    app.button[0].click().run()
    app.switch_page("pages/intelligent_scheduling.py").run()
    assert not app.exception and not app.error
    app.selectbox[0].set_value("peak_demand")
    app.selectbox[1].set_value("collaborative")
    next(b for b in app.button if b.label == "Compare strategies").click().run()
    assert not app.exception and not app.error
    table = next(d.value for d in app.dataframe if "Measure" in d.value.columns)
    assert list(table.columns) == ["Measure", "No change: Collaborative", "FIFO", "Feasible first", "Protect stock", "Replanning"]
    assert "Longest wait (min)" in list(table["Measure"])
    assert any("4,000 scenarios" in m.value for m in app.markdown)
    points = app.table[0].value["Answer"].to_dict()
    assert points["Current strategy"].startswith("Collaborative") and points["Basis"].startswith("Simulated") and "Not observed" in points["Basis"]
    # The form keeps the evaluated settings after a visit elsewhere, and an unsent change never relabels the result.
    app.switch_page("pages/digital_twin.py").run()
    app.switch_page("pages/intelligent_scheduling.py").run()
    assert (app.selectbox[0].value, app.selectbox[1].value) == ("peak_demand", "collaborative")
    app.selectbox[0].set_value("combined").run()
    assert any(c.value.startswith("This sends:") and "Peak demand, 120 minutes" in c.value for c in app.caption)
    assert any("Not available. No day has enough orders" in i.value for i in app.info)
    next(b for b in app.button if b.label == "Submit for human review").click().run()
    assert not app.exception and app.success and "waiting in Operations Center" in app.success[-1].value
    proposals = ready.get("/monitor").json()["proposals"]
    assert proposals and proposals[0]["status"] == "pending" and proposals[0]["evidence"]["question"]["preset"] == "peak_demand"
    assert operational() == before  # comparing and submitting change no restaurant records


def test_summary_names_the_strategy_its_figures_belong_to():
    """A result left to a person must not show a benefit without saying whose it is."""
    from streamlit.testing.v1 import AppTest

    def page():
        from dashboard.forms import explain
        import streamlit as st
        advice = st.session_state["advice"]
        explain({"question": {"current_policy": "fifo", "preset": "rush", "scenario": {"minutes": 60, "arrivals_per_hour": 0}, "seeds": [1], "preference": "wait"}, "recommendation": advice, "synthetic": False,
                 "candidates": [{"key": "no_change", "title": "No change", "summary": {}, "differences": []}, {"key": "replanning", "title": "Replanning", "summary": {}, "differences": []}]},
                {}, {"fifo": "FIFO"})
    gain = [{"label": "Mean wait (min)", "change": -2, "low": -3, "high": -1, "effect": "better"}]
    for status, candidate, start, benefit in (("recommended", "replanning", "Replanning", "Mean wait"), ("human_review", "replanning", "None. Replanning did best", "Mean wait"),
                                              ("human_review", None, "None. Keep", "None that"), ("keep_current", None, "None. Keep", "None that")):
        app = AppTest.from_function(page)
        app.session_state["advice"] = {"status": status, "candidate": candidate, "confirmation": gain, "trade_offs": []}
        app.run()
        assert not app.exception, app.exception
        points = app.table[0].value["Answer"].to_dict()
        assert points["Recommended strategy"].startswith(start) and points["Expected benefit"].startswith(benefit)
