import re

import altair as alt
import pandas as pd
import streamlit as st

from dashboard.api import APIError, request

MANAGER = "AI Manager"
ENDPOINTS = {"Adaptive": "/ai/adaptive", "Tool calling": "/ai/chat", "Stateful agent": "/ai/agent", "Adaptive with memory": "/ai/with-memory",
             "Specialized agent": None, "Manager agent": "/agents/manager"}
BLUE = "#2a78d6"
STARTERS = ["Are we ready for tonight?", "What should I reorder first?", "What sales can we expect this week?", "What if we have a rush?"]
STATES = {"complete": ":material/check_circle: Answered from current records", "partial": ":material/info: Partly answered",
          "missing": ":material/help: Not in the records", "failed": ":material/error: A report failed", "unauthorized": ":material/lock: Not allowed",
          "clarify": ":material/chat: Needs a detail from you"}
AGENT_STATES = {"executed": "Ran", "failed": "Failed", "data_unavailable": "Ran, no data found"}


def plain(text):
    """Keep bold and lists, but no links, images or formulas: document passages and record names are not trusted markup."""
    return re.sub(r"([\[\]$<`])", r"\\\1", text)


def bar(rows, value, name, title):
    """One measure per category, in the order given."""
    st.altair_chart(alt.Chart(pd.DataFrame(rows)).mark_bar(color=BLUE, cornerRadiusEnd=4, height=14).encode(
        alt.X(f"{value}:Q", title=title), alt.Y(f"{name}:N", title=None, sort=None, axis=alt.Axis(labelLimit=220)),
        tooltip=list(rows[0])).properties(height=28 * len(rows) + 50), use_container_width=True)


def charts(answer):
    """A picture only where several comparable figures support one."""
    by = {}
    for f in answer["facts"]:
        by.setdefault(f["kind"], []).append({"subject": f["subject"], **f["values"]})
    if len(by.get("forecast", [])) > 1:
        rows = pd.DataFrame(by["forecast"]).assign(date=lambda d: pd.to_datetime(d["subject"]))
        x, tip = alt.X("date:T", title=None, axis=alt.Axis(format="%d %b", tickCount="day")), [alt.Tooltip("date:T"), "units:Q", "low:Q", "high:Q"]
        band = alt.Chart(rows).mark_rule(color=BLUE, strokeWidth=6, opacity=0.3).encode(x, alt.Y("low:Q", title="Units a day"), alt.Y2("high:Q"), tooltip=tip)
        st.altair_chart(alt.layer(band, alt.Chart(rows).mark_circle(color=BLUE, size=70, opacity=1).encode(x, alt.Y("units:Q", title="Units a day"), tooltip=tip))
                        .properties(height=240), use_container_width=True)
        st.caption("Forecast units a day. The bars show the 80% interval.")
    if len(by.get("trend", [])) > 1:
        rows = pd.DataFrame(by["trend"]).assign(date=lambda d: pd.to_datetime(d["subject"]))
        st.altair_chart(alt.Chart(rows).mark_line(color=BLUE, strokeWidth=2, point=alt.OverlayMarkDef(color=BLUE, size=50)).encode(
            alt.X("date:T", title=None), alt.Y("revenue:Q", title="Revenue (INR)"), tooltip=[alt.Tooltip("date:T"), "revenue:Q", "units:Q", "transactions:Q"])
            .properties(height=240), use_container_width=True)
    if by.get("weekday"):
        bar(by["weekday"], "units", "subject", "Average units a day")
    if len(by.get("product", [])) > 1:
        measure = "revenue" if any(p["detail"].get("by") == "revenue" for p in (answer["intent"] or {}).get("asks", [])) else "units"
        bar(by["product"], measure, "subject", "Revenue (INR)" if measure == "revenue" else "Units sold")
    if len(by.get("stock", [])) > 2:
        st.dataframe([{"Ingredient": r["subject"], "On hand": r["quantity"], "Reorder level": r["level"], "Unit": r["unit"], "To reorder": r["gap"]}
                      for r in by["stock"]], hide_index=True)


def participation(answer):
    """Who worked on the answer and how it was checked. Reasons are recorded steps, not model reasoning."""
    ran = [p for p in answer["participants"] if p["status"] != "not_required"]
    label = f"How this was answered ({len(ran)} agent{'' if len(ran) == 1 else 's'}, {answer['elapsed_ms'] / 1000:.1f} s)"
    with st.expander(label):
        for part in answer["parts"]:
            st.text(f"Asked: {part['text']}\nRead as: {part['topic'].replace('_', ' ')}" + (f", {part['when']}" if part["when"] else "")
                    + f"\nResult: {part['status']}" + (f", missing {'; '.join(part['missing'])}" if part["missing"] else ""))
        if ran:
            st.dataframe([{"Agent": p["agent"].capitalize(), "Status": AGENT_STATES[p["status"]], "Task": "; ".join(p["tasks"]), "Reports": ", ".join(p["tools"]),
                           "Evidence": len(p["evidence"]), "Findings": "; ".join(p["findings"]), "Time (ms)": p["elapsed_ms"]} for p in ran], hide_index=True)
        idle = [p["agent"] for p in answer["participants"] if p["status"] == "not_required"]
        if idle:
            st.caption("Not needed: " + ", ".join(idle) + ".")
        for title, items in (("Conflicts between departments", answer["conflicts"]), ("Corrections", answer["revisions"]), ("Checks", answer["checks"]),
                             ("Notes", answer["limitations"])):
            if items:
                st.markdown(f"**{title}**")
                for item in items:
                    st.text(item)
        st.caption(f"Question understood by {'the local model' if answer['understood_by'] == 'model' else 'fixed rules' if answer['understood_by'] == 'rules' else 'neither rules nor model'}. "
                   f"Model calls: {answer['model_calls']}. The answer is written from checked facts, not by the model.")
        st.dataframe([{"Step": e["node"], "Outcome": e["outcome"], "Agent": e["tool"], "Time (ms)": e["elapsed_ms"]} for e in answer["agent_trace"]], hide_index=True)


def display(turn):
    answer = turn.get("answer", {})
    if "participants" not in answer:
        display_comparison(turn)
        return
    with st.chat_message("assistant"):
        stale = next((f for f in answer["facts"] if f["kind"] == "no_forecast" and f["values"].get("reason") == "stale"), None)
        if stale:
            st.warning(f"The sales records are {stale['values']['age']:,} days old. Add recent sales to get a forecast.")
        st.markdown(plain(turn["content"]))
        charts(answer)
        missing = [m for p in answer["parts"] if p["status"] == "partial" for m in p["missing"]]
        done = STATES[answer["completion"]]
        if answer["completion"] == "complete" and any(f["kind"] in ("simulation", "forecast") for f in answer["facts"]):
            done = ":material/check_circle: " + ("Simulated from current records" if any(f["kind"] == "simulation" for f in answer["facts"]) else "Forecast from recorded sales")
        st.caption(done + (": no " + "; no ".join(re.sub(r"^(?:a|an|the) ", "", m) for m in missing) if missing else ""))
        for record in answer["approved_context"]:
            st.caption(f"Approved {record['kind']}, {record['audience']}: {record['text']}")
        participation(answer)
        if answer["evidence"]:
            with st.expander(f"Evidence ({len(answer['evidence'])})"):
                for source in dict.fromkeys(e["source"] for e in answer["evidence"]):
                    st.caption(source)
                    for item in answer["evidence"]:
                        if item["source"] == source:
                            st.text(item["detail"])


def display_comparison(turn):
    """The older modes, kept for comparison: evidence lines exactly as the reports return them."""
    with st.chat_message(turn["role"]):
        answer = turn.get("answer", {})
        if answer.get('route'):
            st.caption('Selected mode: ' + answer['route'])
        if answer.get('agent'):
            label = "Agent" if answer['agent'] == 'manager' else "Specialist"
            st.caption(f"{label}: {answer['agent']} | Goal: {answer['goal']}")
        if answer.get('agent_trace'):
            st.caption('Completion: ' + answer['completion'])
            with st.expander('Agent execution trace'):
                st.dataframe(answer['agent_trace'], hide_index=True)
        if answer.get("delegations"):
            with st.expander(f"Delegation trace ({len(answer['delegations'])} specialists)", expanded=True):
                st.dataframe([{"Department": d["department"], "Task": d["instruction"], "Result": d["completion"],
                               "Tools": ", ".join(d["tools"]), "Evidence": len(d["evidence"]), "Findings": d["findings"],
                               "Time (ms)": d["elapsed_ms"]} for d in answer["delegations"]], hide_index=True)
        open_parts = [p for p in answer.get("parts", []) if p["status"] != "complete"]
        if answer.get("evidence") and open_parts:
            st.warning("Not fully answered: " + "; ".join(f"{p['text']} ({p['status']}{', no ' + ', '.join(p['uncovered']) if p['uncovered'] else ''})" for p in open_parts))
        if not answer.get("evidence"):
            st.write(turn["content"])
            return
        for source in dict.fromkeys(item["source"] for item in answer["evidence"]):
            st.caption(source)
            for item in answer["evidence"]:
                if item["source"] == source:
                    st.text(item["detail"])
        if answer["recommendations"]:
            st.markdown("**Recommendations**")
            for item in answer["recommendations"]:
                st.text(item["action"])
        if answer.get("findings"):
            st.markdown("**Findings**")
            st.dataframe([{"Severity": f["severity"], "Finding": f["statement"], "Kind": f["kind"],
                           "Evidence": ", ".join(str(i + 1) for i in f["evidence"])} for f in answer["findings"]], hide_index=True)
        for label in ("constraints", "limitations"):
            if answer.get(label):
                with st.expander(label.capitalize()):
                    for item in answer[label]:
                        st.text(item)
        if answer.get("traces"):
            with st.expander(f"Tool trace ({len(answer['traces'])} read-only calls)"):
                st.dataframe([{"Tool": t["tool"], "Arguments": str(t["arguments"]), "Selection": t["mode"],
                               "Status": t.get("outcome", t["status"]), "Evidence": t["evidence_count"],
                               "Truncated": t["truncated"], "Latency (ms)": t["latency_ms"]}
                              for t in answer["traces"]], hide_index=True)


def suggest(questions):
    """Buttons that ask the next question."""
    with st.container(horizontal=True):
        for question in questions:
            if st.button(question, key="suggest " + question):
                st.session_state.ai_question = question
                st.rerun()


st.title("AI Manager")
st.caption("Ask in your own words about stock, the kitchen, staff, sales, or what would happen if something changed. Answers come from your records and nothing is changed.")
with st.sidebar.expander("Developer options"):
    mode = st.radio("Answer with", [MANAGER, *ENDPOINTS], help="The other modes are earlier versions, kept for comparison. They resolve fewer questions.")
    use_memory = st.checkbox("Show related approved memory", disabled=mode != MANAGER)
specialist = None
if mode != MANAGER:
    st.info(f"Comparison mode: {mode}. This is an earlier version. Choose {MANAGER} under Developer options for normal use.")
if mode == "Specialized agent":
    try:
        cards = {c["title"]: c for c in request("/agents")}
    except APIError as exc:
        st.error(str(exc))
        cards = {}
    if cards:
        title = st.selectbox("Department agent", list(cards))
        specialist = cards[title]["name"]
        st.caption(cards[title]["goal"] + " Tools: " + ", ".join(cards[title]["tools"]))
history = st.session_state.setdefault("ai_conversation", [])
if history and st.button("New conversation", icon=":material/refresh:"):
    del history[:]
    st.rerun()
for turn in history:
    display(turn)

typed = st.chat_input("Ask about your restaurant", max_chars=1500)
if question := typed or st.session_state.pop("ai_question", None):
    user = {"role": "user", "content": question}
    display(user)
    try:
        with st.spinner("Checking your records..."):
            if mode == MANAGER:
                # What the last answer was about. The server ignores it for another user or restaurant, and reads every figure again.
                about = next((t["answer"].get("context") for t in reversed(history) if t.get("answer")), None)
                answer = request("/agents/assistant", method="POST", timeout=60, payload={"message": question, "context": about, "use_memory": use_memory})
            else:
                context = [{"role": t["role"], "content": t["content"][:400]} for t in history[-12:]
                           if not any(e.get("citation") for e in t.get("answer", {}).get("evidence", []))]
                endpoint = f"/agents/{specialist}" if mode == "Specialized agent" else ENDPOINTS[mode]
                if mode == "Specialized agent" and not specialist:
                    raise APIError("No specialist agent is available for this role.")
                answer = request(endpoint, method="POST", timeout=180, payload={"message": question, "history": context})
    except APIError as exc:
        st.error(str(exc))
        st.caption("Nothing was changed. You can ask again, or ask about one department at a time.")
    else:
        if mode != MANAGER:
            for record in answer.pop("approved_context", []):
                st.caption("Approved " + record["kind"] + " | " + record["audience"])
                st.text(record["text"])
        assistant = {"role": "assistant", "content": answer["reply"], "answer": answer}
        history.extend([user, assistant])
        del history[:-12]
        if mode == MANAGER:
            st.rerun()  # draws the answer from the history, with the reset button
        display(assistant)
if mode == MANAGER:
    suggest(history[-1].get("answer", {}).get("suggestions", []) if history else STARTERS)
