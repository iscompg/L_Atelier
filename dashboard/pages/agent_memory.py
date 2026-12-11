import streamlit as st
from dashboard.api import request, APIError
from app.memory import OPTIONS, TOPICS

st.title("Agent Memory")
role = st.session_state["active_scope"][2]

def fields(row=None):
    record = row or {}
    kinds = list(OPTIONS)
    kind = st.selectbox("Record type", kinds, index=kinds.index(record.get("kind","preference")))
    topics = list(TOPICS)
    topic = st.selectbox("Report",topics,index=topics.index(record.get("topic","orders")),format_func=TOPICS.get)
    secondary = ""
    if kind == "goal":
        other = [""]+[t for t in topics if t != topic]
        old = record.get("secondary","")
        secondary = st.selectbox("Additional report",other,index=other.index(old) if old in other else 0,
                                 format_func=lambda t: TOPICS.get(t,"None"))
    choices = list(OPTIONS[kind])
    choice = st.selectbox("Memory",choices,index=choices.index(record["choice"]) if record.get("choice") in choices else 0,
                          format_func=lambda c: OPTIONS[kind][c].format(subject=TOPICS[topic]))
    audience = ["personal"] + (["management"] if role in ("manager","owner") else []) + (["owner"] if role=="owner" else [])
    visibility = st.selectbox("Visibility",audience,index=audience.index(record.get("audience","personal")),disabled=bool(row))
    days = st.number_input("Validity in days",1,365,30)
    return dict(kind=kind,topic=topic,secondary=secondary,choice=choice,audience=visibility,days=days)

try:
    records = request("/memory")
    targets = {str(r["id"]):r for r in records}
    selected = st.selectbox("Record",[""]+list(targets),format_func=lambda k:targets[k]["text"] if k else "New record")
    row = targets.get(selected)
    if row:
        st.json({k:row[k] for k in ("kind","audience","author","editor","approved_by","created_at","updated_at","approved_at","expires_at","revision")})
    with st.container(key="memory_"+(selected or "new")):
        payload = fields(row)
        path = "/memory/"+selected
        params = {"revision":row["revision"]} if row else {}
        if st.button("Save edit for approval" if row else "Create draft"):
            request(path if row else "/memory",method="PUT" if row else "POST",payload=payload,params=params)
            st.rerun()
        if row:
            st.caption("Approval replaces the active record of the same type, audience and report combination.")
            if st.button("Approve",disabled=row["expired"] or bool(row["approved_at"])):
                request(path+"/approve",method="POST",params=params,timeout=90)
                st.rerun()
            if st.checkbox("Confirm deletion") and st.button("Delete memory"):
                request(path,method="DELETE",params=params)
                st.rerun()
    query = st.text_input("Search approved memories",max_chars=500)
    if st.button("Search",disabled=len(query.strip())<2):
        for match in request("/memory/search",method="POST",payload={"query":query},timeout=90):
            st.text(match["text"])
    if role in ("owner","manager"):
        st.subheader("Saved agent sessions")
        if row and row["kind"]=="goal" and row["approved_at"] and not row["expired"] and st.button("Start session for this goal"):
            request("/memory/sessions",method="POST",payload={"goal_id":selected,"revision":row["revision"]})
            st.rerun()
        for run in request("/memory/sessions"):
            st.text(f"{targets.get(run['goal_id'],{}).get('text','Unavailable goal')} | {run['status']} | {run['updated_at']}")
            if st.button("Recover and run with current data",key=run["id"]):
                result = request("/ai/recover/"+run["id"],method="POST",timeout=120)
                st.text(result["answer"]["reply"])
                for match in result["approved_context"]:
                    st.caption("Approved "+match["kind"])
                    st.text(match["text"])
except APIError as exc:
    st.error(str(exc))
