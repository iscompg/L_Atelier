import streamlit as st

from dashboard.api import APIError, request

st.title("Agent Collaboration")
st.caption("The Inventory, Kitchen and Staff agents propose work, object to conflicts and revise. "
           "Plans are suggestions for review: approving one does not start, buy or reschedule anything.")
with st.form("collaborate"):
    message = st.text_input("What should be planned?", "Which pending orders can we start now?", max_chars=1500)
    assist = st.checkbox("Let the local model choose the objective when the wording is unclear")
    if st.form_submit_button("Plan"):
        try:
            with st.spinner("Agents are comparing proposals..."):
                st.session_state["collaboration"] = request("/agents/collaborate", method="POST", timeout=45,
                                                            payload=dict(message=message, assist=assist))
        except APIError as exc:
            st.session_state.pop("collaboration", None)
            st.error(str(exc))


def cite(items):
    return ", ".join(str(i + 1) for i in items)


def table(rows, empty):
    if rows:
        st.dataframe(rows, hide_index=True)
    else:
        st.info(empty)


result = st.session_state.get("collaboration")
if result and result["status"] != "planned":
    st.info(result["reply"])
elif result:
    st.caption(f"Objective: {result['work']['objective'].replace('_', ' ')} (from {result['objective_source']}) | "
               f"Revision rounds: {result['rounds']}")
    if result["unknowns"]:
        st.warning("Not recorded, so not checked: " + "; ".join(result["unknowns"]))
    unresolved = [c for c in result["conflicts"] if c["status"] == "unresolved"]
    if unresolved:
        st.error("Unresolved conflicts: " + "; ".join(f"{c['kind'].replace('_', ' ')} at {c['resource']}" for c in unresolved))
    plans, conflicts, proposals, revisions, messages, evidence = st.tabs(
        ["Candidate plans", "Conflicts", "Proposals", "Revisions", "Messages", "Evidence"])
    with plans:
        for plan in result["plans"]:
            with st.container(border=True):
                st.markdown(f"**{plan['key'].replace('_', ' ').capitalize()}** | feasibility: {plan['feasibility']}")
                st.caption(plan["description"])
                for label, rows in (
                        ("Start", [{"Work": x["subject"], "Quantity": x["quantity"]} for x in plan["start"]]),
                        ("Hold", [{"Work": x["subject"], "Quantity": x["quantity"], "Waiting for": ", ".join(x["waiting_for"])}
                                  for x in plan["deferred"]]),
                        ("Review replenishment", [{"Ingredient": x["ingredient"], "Amount": f"{x['quantity']} {x['unit']}",
                                                   "Recorded lead time (days)": x["lead_days"]} for x in plan["replenish"]]),
                        ("Constraint checks", plan["checks"])):
                    if rows:
                        st.text(label)
                        st.dataframe(rows, hide_index=True)
                for item in plan["review_cover"]:
                    st.text("Review staffing: " + item)
                if plan["feasibility"] != "infeasible" and st.button("Submit for human review", key="submit_" + plan["key"]):
                    try:
                        sent = request("/monitor/plans", method="POST", timeout=45, payload=dict(
                            work=result["work"], plan=plan["key"], fingerprint=plan["fingerprint"]))
                        st.success(f"Proposal {sent['proposal']} is waiting in Operations Center.")
                    except APIError as exc:
                        st.error(str(exc))
    with conflicts:
        table([{"ID": c["id"], "Conflict": c["kind"].replace("_", " "), "Limit": c["hardness"], "Resource": c["resource"],
                "Departments": ", ".join(c["departments"]), "Proposals": ", ".join(c["proposals"]), "Required": c["required"],
                "Available": c["available"], "Status": c["status"], "Resolution": c["resolution"], "Evidence": cite(c["evidence"])}
               for c in result["conflicts"]], "No conflicts were found between the proposals.")
    with proposals:
        table([{"Agent": p["agent"], "Action": p["action"].replace("_", " "), "Subject": p["subject"], "Quantity": p["quantity"],
                "Needs": ", ".join(f"{n['amount']} {n['unit']} {n['resource']}" for n in p["needs"]),
                "Depends on": ", ".join(p["depends_on"]), "Not recorded": ", ".join(p["unknown"]), "Status": p["status"],
                "Evidence": cite(p["evidence"])} for p in result["proposals"]], "No proposals were made.")
    with revisions:
        table([{"Round": r["round"], "Agent": r["agent"], "Proposal": r["proposal"], "Before": r["before"], "After": r["after"],
                "Because of": ", ".join(r["because_of"])} for r in result["revisions"]], "No proposal needed revising.")
    with messages:
        table([{"Round": m["round"], "From": m["sender"], "To": m["recipient"], "Type": m["kind"], "Message": m["text"],
                "Evidence": cite(m["evidence"])} for m in result["messages"]], "No messages were exchanged.")
    with evidence:
        table([{"No.": i, "Agent": e["agent"], "Records": e["source"], "Fact": e["detail"]}
               for i, e in enumerate(result["evidence"], 1)], "No evidence was read.")
    for note in result["approved_context"]:
        st.caption(f"Approved {note['kind']} | {note['audience']}: {note['text']}")
