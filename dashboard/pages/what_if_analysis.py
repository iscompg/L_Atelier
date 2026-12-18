import altair as alt
import pandas as pd
import streamlit as st

from dashboard.api import APIError, request
from dashboard.forms import evaluated, explain, keep, preset_name, restore

BLUE, ORANGE = "#2a78d6", "#eb6834"
MEASURES = {"completed": "Completed orders", "throughput_per_hour": "Completed per hour", "mean_wait": "Mean wait (min)",
            "p90_wait": "90th percentile wait (min)", "max_wait": "Longest wait (min)", "blocked_at_end": "Blocked at end", "shortage_ingredients": "Short ingredients",
            "below_reorder": "Below reorder level", "kitchen_utilization": "Kitchen use %", "hard_violations": "Hard limits broken"}
POLICIES = {"fifo": "Strictly by arrival (FIFO)", "feasible_first": "Oldest order that fits", "collaborative": "As many orders as possible",
            "collaborative_protect_stock": "Protect stock", "replanning": "Replanning (search)"}


def show(value):
    if value is None:
        return "n/a"
    return f"{value['mean']:g}" + (f" ± {value['sd']:g}" if value["sd"] else "")


def changes(rows):
    return [{"Measure": d["label"], "Change": f"{d['change']:+g}", "95% interval": f"{d['low']:+g} to {d['high']:+g}", "Effect": d["effect"]} for d in rows]


st.title("What-If Analysis")
st.caption("Simulates alternatives on a copy of the current records and compares them with no change. Nothing is carried out.")
try:
    snapshot = request("/simulation/snapshot")
except APIError as exc:
    st.error(str(exc))
    st.stop()

stations = ["", *(s["station"] for s in snapshot["stations"])]
defaults = dict(ask_message="", ask_preset=next(iter(snapshot["presets"])), ask_minutes=120, ask_seeds=10, ask_priority="completed", ask_current="fifo",
                ask_delivery=None, ask_station="", ask_cover=None, ask_assist=False)
restore("ask_settings", defaults, dict(ask_station=stations))
with st.form("what_if_form"):
    message = st.text_input("Question (optional)", placeholder="What if we get 30 orders an hour and a delivery in 25 minutes?", max_chars=1500, key="ask_message")
    preset = st.selectbox("Scenario", list(snapshot["presets"]), format_func=lambda p: f"{preset_name(p)}. {snapshot['presets'][p]}", key="ask_preset")
    a, b, c = st.columns(3)
    minutes = a.number_input("Minutes to simulate", 10, 720, step=10, key="ask_minutes")
    seeds = b.number_input("Random seeds", 1, 10, key="ask_seeds")
    priority = c.selectbox("Most important", ["completed", "waiting", "stock"], format_func={"completed": "Orders completed", "waiting": "Short waits", "stock": "Keeping stock"}.get, key="ask_priority")
    current = st.selectbox("How does the kitchen choose orders now?", list(POLICIES), format_func=POLICIES.get, key="ask_current")
    st.text("Resources to test. These are assumptions, not changes.")
    d, e, f = st.columns(3)
    delivery = d.number_input("Delivery arrives after (minutes, empty for recorded lead time)", 0, 720, None, key="ask_delivery")
    station = e.selectbox("One extra slot at", stations, format_func=lambda s: s or "None", key="ask_station")
    cover = f.number_input("Staff cover arrives after (minutes)", 0, 720, None, key="ask_cover")
    assist = st.checkbox("Let the local model choose the scenario when the wording is unclear", key="ask_assist")
    if st.form_submit_button("Analyse"):
        question = dict(preset=preset, scenario=dict(minutes=minutes), current_policy=current, priority=priority, delivery_minutes=delivery,
                        cover_minutes=cover, extra_slots={station: 1} if station else {}, seeds=list(range(1, seeds + 1)))
        try:
            with st.spinner("Simulating the alternatives..."):
                st.session_state["what_if"] = request("/what-if/analyse", method="POST", timeout=60, payload=dict(
                    question=question, assist=assist, **({"message": message} if message.strip() else {})))
            keep("ask_settings", defaults)
        except APIError as exc:
            st.session_state.pop("what_if", None)
            st.session_state.pop("ask_settings", None)
            st.error(str(exc))

answer = st.session_state.get("what_if")
if answer and not answer["analysis"]:
    st.info(answer["reply"])
elif answer:
    result = answer["analysis"]
    candidates, advice = result["candidates"], result["recommendation"]
    titles = {c["key"]: c["title"] for c in candidates}
    for note in answer["interpretation"]:
        st.caption(note)
    if result["snapshot_fingerprint"] != snapshot["fingerprint"]:
        st.warning("Restaurant records have changed since this analysis. Run it again before submitting.")
    if result["synthetic"]:
        st.warning("This scenario uses assumed conditions, listed under Assumptions. It is not a prediction of real trading.")
    if advice["status"] == "recommended":
        st.success(f"**Recommended in simulation: {titles[advice['candidate']]}.** {advice['reason']}")
    elif advice["status"] == "human_review":
        st.error(f"**A person needs to decide.** {advice['reason']}")
    else:
        st.info(f"**No change recommended.** {advice['reason']}")
    if advice["trade_offs"]:
        st.markdown("Gets worse: " + "; ".join(advice["trade_offs"]) + ".")
    if advice["with_resources"]:
        st.markdown(f"With resources the restaurant does not have now, **{titles[advice['with_resources']]}** did better in simulation.")
    explain(result, titles, POLICIES)

    compare, detail, assumed, submit = st.tabs(["Side by side", "Differences", "Assumptions and limits", "Send for review"])
    with compare:
        st.caption(f"Mean ± standard deviation over {len(result['question']['seeds'])} seeds. Every alternative starts from the same records and meets the same orders."
                   if any(v and v["sd"] for c in candidates for v in c["summary"].values()) else "No random arrivals, so each result is exact.")
        st.dataframe([{"Measure": label, **{c["title"]: show(c["summary"][key]) for c in candidates}} for key, label in MEASURES.items()], hide_index=True)
        rows = pd.DataFrame([{"alternative": c["title"], "wait": c["summary"]["mean_wait"]["mean"], "completed": c["summary"]["completed"]["mean"],
                              "resources": "Needs added resources" if c["needs_resources"] else "Current resources"}
                             for c in candidates if c["summary"]["mean_wait"]])
        if not rows.empty:
            st.text("Trade-off: more completed orders (right) and shorter waits (down) are better")
            base = alt.Chart(rows).encode(alt.X("completed:Q", title="Mean completed orders", scale=alt.Scale(zero=False, padding=30)),
                                          alt.Y("wait:Q", title="Mean wait (minutes)", scale=alt.Scale(zero=False, padding=20)),
                                          tooltip=["alternative", "completed", "wait", "resources"])
            st.altair_chart(base.mark_circle(size=110, opacity=1).encode(alt.Color("resources:N", title=None, legend=alt.Legend(orient="top"),
                scale=alt.Scale(domain=["Current resources", "Needs added resources"], range=[BLUE, ORANGE]))).properties(height=320),
                use_container_width=True)
        st.dataframe([{"Alternative": c["title"], "Feasibility": c["feasibility"], "Why": " ".join(c["reasons"]),
                       "Needs": "; ".join(c["needs_resources"]), "Not beaten on every objective": c["efficient"]} for c in candidates], hide_index=True)
    with detail:
        picked = st.selectbox("Alternative", [c["key"] for c in candidates[1:]], format_func=titles.get)
        chosen = next(c for c in candidates if c["key"] == picked)
        st.caption(chosen["description"])
        st.dataframe(changes(chosen["differences"]), hide_index=True)
        if advice["confirmation"] and advice["candidate"] == picked:
            st.text("Check on separate seeds")
            st.dataframe(changes(advice["confirmation"]), hide_index=True)
    with assumed:
        st.dataframe([{"What": x["name"], "Value": x["value"], "From": x["origin"]} for x in result["assumptions"]], hide_index=True)
        for s in result["skipped"]:
            st.markdown(f"- Not tested: {s['title']}. {s['reason']}")
        for note in result["limitations"]:
            st.markdown("- " + note)
    with submit:
        st.caption("A reviewer decides in Operations Center. Approval records the decision and changes nothing in the restaurant.")
        ready = [c["key"] for c in candidates[1:] if c["feasibility"] != "infeasible"]
        if not ready:
            st.info("Every alternative breaks a recorded limit.")
        else:
            start = ready.index(advice["candidate"]) if advice["candidate"] in ready else 0
            sending = st.selectbox("Alternative to review", ready, index=start, format_func=titles.get)
            st.caption(f"This sends: {titles[sending]}. Evaluated for: {evaluated(result['question'], POLICIES)}.")
            if st.button("Submit for human review"):
                try:
                    sent = request("/monitor/what-if", method="POST", timeout=60, payload=dict(
                        question=result["question"], candidate=sending, fingerprint=result["fingerprint"]))
                    st.success(f"Proposal {sent['proposal']} is waiting in Operations Center.")
                except APIError as exc:
                    st.error(str(exc))
