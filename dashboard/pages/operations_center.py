import json
import streamlit as st
from dashboard.api import request, APIError

st.title("Operations Center")
try:
    data=request("/monitor")
    cfg=data["config"] or {}
    with st.expander("Monitoring settings",expanded=not cfg):
        with st.form("monitor_settings"):
            enabled=st.checkbox("Enable background scans",value=cfg.get("enabled",False))
            interval=st.number_input("Scan interval (seconds)",15,86400,cfg.get("interval_seconds",300))
            cooldown=st.number_input("Investigation cooldown (seconds)",1,86400,cfg.get("cooldown_seconds",900))
            expiry=st.number_input("Proposal validity (minutes)",1,1440,cfg.get("expiry_minutes",60))
            threshold=st.number_input("Kitchen occupancy threshold (%)",1,100,cfg.get("kitchen_percent",100))
            staffing=st.text_input('Minimum available by role (JSON, e.g. {"chef": 2})',json.dumps(cfg.get("staffing",{})))
            context=st.checkbox("Include team SOP and shared management memory references",value=cfg.get("include_context",False))
            if st.form_submit_button("Save settings"):
                try:
                    minimums=json.loads(staffing)
                except ValueError:
                    st.error("Enter a JSON object mapping each role to a minimum.")
                else:
                    request("/monitor/config",method="PUT",payload=dict(enabled=enabled,interval_seconds=interval,
                        cooldown_seconds=cooldown,expiry_minutes=expiry,kitchen_percent=threshold,
                        staffing=minimums,include_context=context))
                    st.rerun()
    if st.button("Run scan now",disabled=not cfg):
        summary=request("/monitor/run",method="POST",timeout=45)
        st.success(f"{summary['signals']} active conditions, {summary['proposals']} new proposals, {summary['failed']} failed investigations.")
        data=request("/monitor")
    with st.expander("System status"):
        if st.button("Check now"):
            for part in request("/diagnostics",timeout=15)["components"]:
                {"ok":st.success,"off":st.info}.get(part["status"],st.error)(f"{part['name']}: {part['status']}. {part['detail']}")
    tabs=st.tabs(["Alerts","Proposals","Audit log"])
    with tabs[0]:
        if not data["alerts"]:
            st.info("No alerts recorded.")
        for item in data["alerts"]:
            status="resolved" if item["resolved_at"] else item["severity"]
            with st.expander(f"#{item['id']} {item['kind']} | {status}"):
                st.json(item)
    with tabs[1]:
        if not data["proposals"]:
            st.info("No proposals recorded.")
        for p in data["proposals"]:
            with st.expander(f"Proposal {p['id']} | alert {p['alert_id']} | {p['effective_status']}"):
                st.text(p["action"])
                st.caption("Expires "+p["expires_at"])
                st.json(p["evidence"])
                st.write("Investigation trace")
                st.json(p["trace"])
                if p["effective_status"]=="pending":
                    with st.form(f"review_{p['id']}"):
                        decision=st.selectbox("Decision",["approved","rejected"])
                        feedback=st.text_input("Feedback",max_chars=500)
                        if st.form_submit_button("Record decision"):
                            request(f"/monitor/proposals/{p['id']}/review",method="POST",payload=dict(decision=decision,feedback=feedback))
                            st.rerun()
                elif p["reviewed_at"]:
                    st.text(f"Reviewed by user {p['reviewer']} at {p['reviewed_at']}. {p['feedback']}")
    with tabs[2]:
        st.dataframe(data["audit"],hide_index=True)
except APIError as exc:
    st.error(str(exc))
