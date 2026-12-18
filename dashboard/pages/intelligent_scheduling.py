import altair as alt
import pandas as pd
import streamlit as st

from dashboard.api import APIError, request
from dashboard.forms import evaluated, explain, keep, preset_name, restore

BLUE = "#2a78d6"
STRATEGIES = {"fifo": "FIFO", "feasible_first": "Feasible first", "collaborative": "Collaborative", "collaborative_protect_stock": "Protect stock",
              "replanning": "Replanning"}
MEASURES = {"completed": "Completed orders", "mean_wait": "Mean wait (min)", "p90_wait": "90th percentile wait (min)", "max_wait": "Longest wait (min)",
            "waiting_at_end": "Unfinished: still waiting at end", "blocked_at_end": "Blocked by stock, staff or records", "kitchen_utilization": "Kitchen use %",
            "hard_violations": "Hard limits broken", "fallback_decisions": "Replanning fallbacks"}
FINDINGS = ("In synthetic tests (Phase 7C, 4,000 scenarios), replanning completed about 0.3 more orders per period than Collaborative and cut the mean "
            "wait by about one minute. Its edge over simpler rules disappeared when preparation took 25% longer than recorded, and the longest single "
            "wait was about 5 minutes longer. None of this has been measured in a real kitchen.")


def show(value):
    if value is None:
        return "n/a"
    return f"{value['mean']:g}" + (f" ± {value['sd']:g}" if value["sd"] else "")


def waits(run):
    """Minutes each order waited in one simulated run, from its timeline. Orders never started wait until the end."""
    arrived, out = {}, []
    for e in run["timeline"]:
        if e["kind"] == "arrival":
            arrived[e["subject"]] = e["minute"]
        elif e["kind"] == "start":
            out.append({"Order": e["subject"], "Arrived": arrived.get(e["subject"], 0), "Started": e["minute"],
                        "Waited (min)": round(e["minute"] - arrived.get(e["subject"], 0), 1)})
    return out


st.title("Intelligent Scheduling")
st.caption("Compares ways of choosing which order the kitchen starts next, on a copy of the current records. Nothing here starts an order, "
           "uses stock or changes a roster. Results come from the simulator only.")
try:
    snapshot = request("/simulation/snapshot")
except APIError as exc:
    st.error(str(exc))
    st.stop()

defaults = dict(plan_preset="normal", plan_minutes=120, plan_seeds=10, plan_current="fifo", plan_priority="waiting")
restore("plan_settings", defaults)
with st.form("scheduling"):
    preset = st.selectbox("Operating scenario", list(snapshot["presets"]), format_func=lambda p: f"{preset_name(p)}. {snapshot['presets'][p]}", key="plan_preset")
    a, b, c, d = st.columns(4)
    minutes = a.number_input("Minutes", 30, 480, step=30, key="plan_minutes")
    seeds = b.number_input("Random seeds", 5, 10, key="plan_seeds")
    current = c.selectbox("Current practice", list(STRATEGIES)[:4], format_func=STRATEGIES.get, key="plan_current")
    priority = d.selectbox("Most important", ["waiting", "completed"], format_func={"completed": "Orders completed", "waiting": "Short waits"}.get, key="plan_priority")
    if st.form_submit_button("Compare strategies"):
        question = dict(preset=preset, scenario=dict(minutes=minutes), current_policy=current, priority=priority, seeds=list(range(1, seeds + 1)))
        try:
            with st.spinner("Simulating every strategy..."):
                analysis = request("/what-if/analyse", method="POST", timeout=60, payload=dict(question=question))["analysis"]
                runs = request("/simulation/run", method="POST", timeout=60, payload=dict(preset=preset, scenario=dict(minutes=minutes),
                                                                                         seeds=list(range(1, seeds + 1))))
            st.session_state["scheduling_result"] = dict(analysis=analysis, runs=runs)
            keep("plan_settings", defaults)
        except APIError as exc:
            st.session_state.pop("scheduling_result", None)
            st.session_state.pop("plan_settings", None)
            st.error(str(exc))

saved = st.session_state.get("scheduling_result")
if saved and saved["analysis"]:
    result, runs = saved["analysis"], saved["runs"]
    strategies = [c for c in result["candidates"] if c["key"] == "no_change" or c["key"] in STRATEGIES]
    titles = {c["key"]: "No change: " + STRATEGIES[result["question"]["current_policy"]] if c["key"] == "no_change" else STRATEGIES[c["key"]] for c in strategies}
    advice = result["recommendation"]
    if result["snapshot_fingerprint"] != snapshot["fingerprint"]:
        st.warning("Restaurant records have changed since this comparison. Run it again before submitting.")
    if result["synthetic"]:
        st.warning("This scenario uses assumed conditions, listed under Assumptions. It is not a prediction of real trading.")
    if advice["status"] == "recommended" and advice["candidate"] in titles:
        st.success(f"**Recommended in simulation: {titles[advice['candidate']]}.** {advice['reason']}")
    elif advice["status"] == "recommended":
        st.info(f"The best alternative here is not a scheduling strategy. See What-If Analysis. {advice['reason']}")
    elif advice["status"] == "human_review":
        st.error(f"**A person needs to decide.** {advice['reason']}")
    else:
        st.info(f"**Keep the current practice.** {advice['reason']}")
    if advice["trade_offs"]:
        st.markdown("Gets worse: " + "; ".join(advice["trade_offs"]) + ".")
    explain(result, titles, STRATEGIES)

    compare, sequence, fairness, limits, submit = st.tabs(["Strategies", "Order sequence", "Waiting trade-offs", "Resources and assumptions", "Send for review"])
    with compare:
        st.caption(f"Mean ± standard deviation over {len(result['question']['seeds'])} seeds. Every strategy meets the same orders.")
        st.dataframe([{"Measure": label, **{titles[c["key"]]: show(c["summary"].get(key)) for c in strategies}} for key, label in MEASURES.items()], hide_index=True)
        st.dataframe([{"Strategy": titles[c["key"]], "Feasibility": c["feasibility"], "Against current practice": "; ".join(
            f"{d['label']} {d['change']:+g} ({d['effect']})" for d in c["differences"] if d["measure"] in ("completed", "mean_wait", "max_wait")), "How it chooses": c["description"]}
            for c in strategies], hide_index=True)
    examples = {r["policy"]: r for r in runs["examples"]}
    with sequence:
        policy = st.selectbox("Strategy", list(examples), index=list(examples).index("replanning"), format_func=STRATEGIES.get, key="sequence")
        st.caption(f"One run, seed {examples[policy]['seed']}: the order in which work started.")
        st.dataframe(waits(examples[policy]), hide_index=True)
    with fairness:
        rows = pd.DataFrame([dict(row, Strategy=STRATEGIES[p]) for p, run in examples.items() for row in waits(run)])
        if rows.empty:
            st.info("No order started in this run.")
        else:
            st.text("How long each order waited, one run per strategy")
            st.altair_chart(alt.Chart(rows).mark_tick(color=BLUE, thickness=2).encode(
                alt.X("Waited (min):Q"), alt.Y("Strategy:N", title=None, sort=list(STRATEGIES.values())), tooltip=["Order", "Waited (min)"]).properties(height=220),
                use_container_width=True)
        st.caption("Short orders going first lowers the mean wait but can make a long order wait longer. No strategy can promise a maximum wait: "
                   "stock, staff and free slots decide when an order can start.")
    with limits:
        one = examples[policy]
        st.text("Station slot time used (%)")
        st.dataframe(one["stations"], hide_index=True)
        st.text("Orders not started at the end, and what held them")
        st.dataframe([{"Order": u["order"], "Waiting for": ", ".join(u["waiting_for"])} for u in one["unserved"]] or [{"Order": "None"}], hide_index=True)
        st.dataframe([{"What": x["name"], "Value": x["value"], "From": x["origin"]} for x in result["assumptions"]], hide_index=True)
        for note in [*result["limitations"], FINDINGS]:
            st.markdown("- " + note)
    with submit:
        st.caption("A reviewer decides in Operations Center. Approval records the decision and changes nothing in the restaurant.")
        ready = [c["key"] for c in strategies[1:] if c["feasibility"] != "infeasible"]
        if not ready:
            st.info("Every alternative breaks a recorded limit.")
        else:
            sending = st.selectbox("Strategy to review", ready, index=ready.index(advice["candidate"]) if advice["candidate"] in ready else 0, format_func=titles.get)
            st.caption(f"This sends: {titles[sending]}. Evaluated for: {evaluated(result['question'], STRATEGIES)}.")
            if st.button("Submit for human review"):
                try:
                    sent = request("/monitor/what-if", method="POST", timeout=60, payload=dict(
                        question=result["question"], candidate=sending, fingerprint=result["fingerprint"]))
                    st.success(f"Proposal {sent['proposal']} is waiting in Operations Center.")
                except APIError as exc:
                    st.error(str(exc))

with st.expander("Replay a past day"):
    st.caption("Repeats a day that was really recorded and simulates other ways of ordering its work. Needs start and finish times for its orders.")
    try:
        days = request("/data/replay/days")
        ready_days = {d["day"]: d for d in days if d["eligible"]}
        if not ready_days:
            st.info("Not available. No day has enough orders with recorded start and finish times. "
                    + (f"Latest day, {days[0]['day']}: {days[0]['reason']}" if days else "No orders are recorded."))
        else:
            day = st.selectbox("Day", list(ready_days), format_func=lambda d: f"{d}: {ready_days[d]['timed']} timed orders")
            if st.button("Replay this day"):
                with st.spinner("Replaying the day..."):
                    st.session_state["replay"] = request("/data/replay", params={"day": day}, timeout=45)
            answer = st.session_state.get("replay")
            if answer and answer["day"]["day"] == day:
                st.dataframe([{"Strategy": o["strategy"].replace("_", " ").capitalize(), "Basis": o["basis"], "Orders": o["orders"], "Mean wait (min)": o["mean_wait"],
                               "90th percentile wait (min)": o["p90_wait"], "Longest wait (min)": o["max_wait"], "Last order finished (min)": o["last_finish"]}
                              for o in answer["outcomes"]], hide_index=True)
                for note in [answer["source"] + ".", *answer["notes"]]:
                    st.markdown("- " + note)
    except APIError as exc:
        st.error(str(exc))
