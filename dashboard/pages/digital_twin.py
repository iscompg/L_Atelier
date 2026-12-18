import altair as alt
import pandas as pd
import streamlit as st

from dashboard.api import APIError, request

BLUE, ORANGE = "#2a78d6", "#eb6834"
LABELS = {"fifo": "FIFO", "feasible_first": "Feasible first", "collaborative": "Collaborative",
          "collaborative_protect_stock": "Collaborative, protect stock", "replanning": "Replanning"}
METRICS = {"completed": "Completed", "throughput_per_hour": "Completed per hour", "mean_wait": "Mean wait (min)", "p90_wait": "90th percentile wait (min)", "max_wait": "Longest wait (min)",
           "mean_completion": "Mean completion (min)", "waiting_at_end": "Waiting at end", "blocked_at_end": "Blocked at end",
           "shortage_ingredients": "Short ingredients", "below_reorder": "Below reorder level", "kitchen_utilization": "Kitchen use %",
           "hard_violations": "Hard limits broken"}


def show(value):
    if value is None:
        return "n/a"
    return f"{value['mean']:g}" + (f" ± {value['sd']:g}" if value["sd"] else "")


st.title("Digital Twin")
st.caption("A simulation on a copy of the current records. Nothing here starts an order, uses stock or changes a roster.")
try:
    snapshot = request("/simulation/snapshot")
except APIError as exc:
    st.error(str(exc))
    st.stop()

with st.expander("Starting point: recorded restaurant state", expanded="twin" not in st.session_state):
    st.caption(f"{snapshot['source']}, read {snapshot['read_at'][:19]} UTC. {len(snapshot['pending'])} waiting and {len(snapshot['preparing'])} preparing orders.")
    for title, rows in (("Orders", [{"Order": o, "Status": s, "Dishes": ", ".join(f"{q} x {d}" for d, q in lines.items())}
                        for s in ("preparing", "pending") for o, lines in snapshot[s].items()]), ("Stations", snapshot["stations"]),
                        ("Stock", snapshot["stock"]), ("Dishes", snapshot["dishes"]), ("Staff", snapshot["staffing"])):
        st.text(title)
        if rows:
            st.dataframe(rows, hide_index=True)
        else:
            st.info("Nothing recorded.")

def describe(preset):
    return f"{preset.replace('_', ' ').capitalize()}. {snapshot['presets'][preset]}"


# Streamlit forgets the form when another page opens, but the result stays. Refill the form from the settings of that run.
ingredients = ["", *(s["ingredient"] for s in snapshot["stock"])]
defaults = dict(twin_preset=next(iter(snapshot["presets"])), twin_minutes=120, twin_seeds=5, twin_rate=0, twin_ingredient="", twin_amount=5.0, twin_after=30)
for key, value in {**defaults, **st.session_state.get("twin_settings", {})}.items():
    st.session_state.setdefault(key, value)
if st.session_state["twin_ingredient"] not in ingredients:
    st.session_state["twin_ingredient"] = ""

with st.form("simulate"):
    preset = st.selectbox("Scenario", list(snapshot["presets"]), format_func=describe, key="twin_preset")
    a, b, c = st.columns(3)
    minutes = a.number_input("Minutes to simulate", 10, 720, step=10, key="twin_minutes")
    seeds = b.number_input("Random seeds", 1, 10, key="twin_seeds")
    rate = c.number_input("New orders an hour (0 uses the scenario's own rate)", 0, 120, key="twin_rate")
    d, e, f = st.columns(3)
    ingredient = d.selectbox("Assumed delivery", ingredients, format_func=lambda i: i or "None", key="twin_ingredient")
    amount = e.number_input("Delivery amount", 0.1, 10000.0, key="twin_amount")
    after = f.number_input("Delivered after (minutes)", 0, 720, key="twin_after")
    if st.form_submit_button("Simulate"):
        scenario = dict(minutes=minutes, arrivals_per_hour=rate)
        if ingredient:
            scenario["deliveries"] = [dict(ingredient=ingredient, quantity=str(amount), minute=after)]
        try:
            with st.spinner("Simulating each policy..."):
                st.session_state["twin"] = request("/simulation/run", method="POST", timeout=45,
                                                   payload=dict(preset=preset, scenario=scenario, seeds=list(range(1, seeds + 1))))
            st.session_state["twin_settings"] = {key: st.session_state[key] for key in defaults}
        except APIError as exc:
            st.session_state.pop("twin", None)
            st.session_state.pop("twin_settings", None)
            st.error(str(exc))

result = st.session_state.get("twin")
if result:
    st.caption(f"Results for: {describe(result['preset'])} Press Simulate to apply any change made above.")
    if result["synthetic"]:
        st.warning("This scenario uses assumed conditions, listed under Assumptions. It is not a prediction of real trading.")
    if result["snapshot_fingerprint"] != snapshot["fingerprint"]:
        st.warning("Restaurant records have changed since this run. Simulate again.")
    compare, detail, assumed = st.tabs(["Policy comparison", "Inside one run", "Assumptions"])
    with compare:
        st.caption(f"Mean ± standard deviation over {len(result['seeds'])} random seeds. Every policy faced the same orders."
                   if len(result["seeds"]) > 1 else "No random arrivals, so one run is exact.")
        st.dataframe([{"Measure": label, **{LABELS[r["policy"]]: show(r["summary"][key]) for r in result["results"]}}
                      for key, label in METRICS.items()], hide_index=True)
        st.caption("An order that never started counts its wait up to the end of the run.")
        for r in result["results"]:
            st.markdown(f"- **{LABELS[r['policy']]}**: {r['description']}")
    with detail:
        runs = {r["policy"]: r for r in result["examples"]}
        policy = st.selectbox("Policy", list(runs), format_func=LABELS.get)
        one = runs[policy]
        st.caption(f"Seed {one['seed']}")
        queue = pd.DataFrame(one["queue"]).melt("minute", ["waiting", "preparing"], "state", "orders")
        st.text("Orders waiting and in preparation")
        st.altair_chart(alt.Chart(queue).mark_line(interpolate="step-after", strokeWidth=2).encode(
            alt.X("minute:Q", title="Minute"), alt.Y("orders:Q", title="Orders"),
            alt.Color("state:N", title=None, scale=alt.Scale(domain=["waiting", "preparing"], range=[BLUE, ORANGE]), legend=alt.Legend(orient="top")),
            tooltip=["minute", "state", "orders"]).properties(height=260), use_container_width=True)
        stations = pd.DataFrame(one["stations"])
        if not stations.empty:
            st.text("Share of station slot time used (%)")
            st.altair_chart(alt.Chart(stations).mark_bar(color=BLUE, cornerRadiusEnd=4, height=14).encode(
                alt.X("utilization_percent:Q", title=None, scale=alt.Scale(domain=[0, 100])), alt.Y("station:N", title=None, sort=None),
                tooltip=["station", "capacity", "utilization_percent"]).properties(height=28 * len(stations)), use_container_width=True)
        for title, rows in (("Stock", one["stock"]), ("Orders not started", [{"Order": u["order"], "Waiting for": ", ".join(u["waiting_for"]),
                            "Blocked": u["blocked"]} for u in one["unserved"]]), ("Timeline", one["timeline"])):
            st.text(title)
            if rows:
                st.dataframe(rows, hide_index=True)
            else:
                st.info("None.")
    with assumed:
        st.dataframe([{"What": x["name"], "Value": x["value"], "From": x["origin"]} for x in result["assumptions"]], hide_index=True)
        for note in result["unsupported"]:
            st.markdown("- " + note)
