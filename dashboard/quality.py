"""Data quality and readiness, and staff access. Every figure comes from the API; nothing is scored."""
import streamlit as st

from dashboard import api


def quality():
    report = api.request("/data/quality", timeout=30)
    calibration = report["calibration"]
    if report["synthetic"]:
        st.warning("This is the demo restaurant. Its orders, stock and staff are invented, so they can show how this page works but prove nothing about a real kitchen.")
    st.subheader("What the records can support")
    rows = [{"Use": f"Forecast {name} from {s['label'].lower()}", "Ready": s[ready], "Found": f"{s['dates']} dates" + (f", {s['first_date']} to {s['last_date']}" if s["dates"] else ""),
             "Missing": "; ".join(f"{c['criterion'].lower()}: {c['actual']}, {c['required']} needed" for c in s[key] if not c["met"])}
            for s in report["forecasting"] for name, ready, key in (("the next day", "next_day_ready", "next_day"), ("seven days", "seven_day_ready", "seven_day"))]
    st.dataframe(rows, hide_index=True)
    (st.success if calibration["ready"] else st.info)("Scheduling calibration. " + calibration["summary"])
    st.dataframe([{"Needed for calibration": n["name"], "Status": n["status"], "Found": n["found"], "Needed": n["needed"], "How to get it": n["how"]} for n in calibration["needs"]],
                 hide_index=True)
    timed = [d for d in calibration["durations"] if d["usable"]]
    if timed:
        st.text("Measured preparation minutes, next to the menu's")
        st.dataframe([{"Dish": d["dish"], "Menu": d["recorded_minutes"], "Median": d["median_minutes"], "Fastest 10%": d["p10_minutes"], "Slowest 10%": d["p90_minutes"],
                       "Timed orders": d["timed_orders"]} for d in timed], hide_index=True)
    st.subheader("Problems in the records")
    if not report["issues"]:
        st.success(f"None of the {report['checks_run']} checks found a problem.")
    else:
        st.caption(f"{len(report['issues'])} of {report['checks_run']} checks found something. Records are never corrected automatically.")
        st.dataframe([{"Problem": i["check"], "Level": i["severity"], "Records": i["count"], "Examples": ", ".join(i["examples"]), "What to do": i["fix"]} for i in report["issues"]], hide_index=True)
    st.subheader("What is recorded")
    st.dataframe([{"Field": f["field"], "Status": f["status"], "Records": f["records"], "Expected": f["expected"], "Needed for": ", ".join(f["needed_for"]), "Meaning and limits": f["note"]}
                  for f in report["fields"]], hide_index=True)


def access():
    st.caption("Ask each person to register an account and tell you their user number.")
    people = api.request("/auth/memberships")
    st.dataframe([{"User number": p["user_id"], "Username": p["username"], "Role": p["role"].replace("_", " ")} for p in people], hide_index=True)
    with st.form("grant", clear_on_submit=True):
        number = st.number_input("User number", min_value=1, step=1)
        role = st.selectbox("Role", ["service_staff", "kitchen_staff", "manager"], format_func=lambda r: r.replace("_", " ").capitalize())
        if st.form_submit_button("Give access"):
            api.request("/auth/memberships", method="POST", payload={"user_id": number, "role": role})
            st.rerun()
    others = {p["user_id"]: p["username"] for p in people if p["role"] != "owner"}
    if others:
        with st.form("revoke"):
            gone = st.selectbox("Person", list(others), format_func=others.get)
            if st.form_submit_button("Remove access"):
                api.request(f"/auth/memberships/{gone}", method="DELETE")
                st.rerun()
