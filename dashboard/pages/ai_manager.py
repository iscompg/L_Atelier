import streamlit as st

from dashboard.api import APIError, request


def display(turn):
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


st.title("AI Manager")
st.caption("Ask about this restaurant's historical sales, inventory, orders, kitchen capacity and staffing.")
mode = st.radio("Execution mode", ["Adaptive", "Tool calling", "Stateful agent", "Adaptive with memory", "Specialized agent", "Manager agent"],
                index=5, horizontal=True)  # The manager is preferred because it names what it could not answer.
st.caption("Answers report what the records show. To compare candidate plans and submit one for review, use Agent Collaboration.")
specialist = None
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
for turn in history:
    display(turn)

if question := st.chat_input("Ask about restaurant analytics", max_chars=1500):
    user = {"role": "user", "content": question}
    display(user)
    try:
        with st.spinner("Checking restaurant analytics..."):
            context = [{"role": t["role"], "content": t["content"][:400]} for t in history[-12:] if not any(e.get("citation") for e in t.get("answer", {}).get("evidence", []))]
            endpoint = {"Adaptive with memory":"/ai/with-memory","Adaptive":"/ai/adaptive","Stateful agent":"/ai/agent",
                        "Tool calling":"/ai/chat","Specialized agent":f"/agents/{specialist}",
                        "Manager agent":"/agents/manager"}[mode]
            if mode == "Specialized agent" and not specialist:
                raise APIError("No specialist agent is available for this role.")
            answer = request(endpoint, method="POST", timeout=180,
                             payload={"message": question, "history": context})
    except APIError as exc:
        st.error(str(exc))
    else:
        for record in answer.pop("approved_context", []):
            st.caption("Approved " + record["kind"] + " | " + record["audience"])
            st.text(record["text"])
        assistant = {"role": "assistant", "content": answer["reply"], "answer": answer}
        history.extend([user, assistant])
        del history[:-12]
        display(assistant)
