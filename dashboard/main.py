from pathlib import Path

import streamlit as st

from dashboard import api

st.set_page_config(page_title="L'Atelier", layout="wide")
st.sidebar.title("L'Atelier")
names = ["Overview", "Sales", "Inventory", "Kitchen", "Staff", "Orders", "AI Manager"]
if not st.session_state.get("access_token"):
    with st.form("login", clear_on_submit=True):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in"):
            try:
                result = api.login(username, password)
                st.session_state.access_token = result["access_token"]
                st.rerun()
            except api.APIError as exc:
                st.error(str(exc))
    if api.request("/auth/options").get("registration"):
        with st.expander("Register a new account"):
            with st.form("register",clear_on_submit=True):
                new_name = st.text_input("New username")
                new_password = st.text_input("New password (12 or more characters)",type="password")
                if st.form_submit_button("Register"):
                    try:
                        created = api.request("/auth/register",method="POST",payload={"username":new_name,"password":new_password})
                        st.success(f"Account created. Sign in above. To join a restaurant, give its owner your user number: {created['user_id']}.")
                    except api.APIError as exc:
                        st.error(str(exc))
    st.stop()

try:
    if st.sidebar.button("Log out"):
        api.request("/auth/logout", method="POST")
        st.session_state.clear()
        st.rerun()
    user = api.request("/auth/me")
    memberships = {m["id"]:m for m in user["memberships"]}
    if not memberships:
        from dashboard.setup import add_restaurant
        add_restaurant()
        st.stop()
    current = user["restaurant_id"]
    if current not in memberships and len(memberships) == 1:  # e.g. just approved: there is only one restaurant to open
        api.request("/auth/restaurant", method="POST", payload={"restaurant_id": next(iter(memberships))})
        st.rerun()
    scope = (user["id"],current,memberships[current]["role"] if current in memberships else None)
    if st.session_state.get("active_scope") != scope:
        token = st.session_state.access_token
        st.session_state.clear()
        st.session_state.update(access_token=token, active_scope=scope)
    with st.sidebar.form("restaurant-choice"):
        selected = st.selectbox("Restaurant", list(memberships),
            index=list(memberships).index(current) if current in memberships else 0,
            format_func=lambda i: memberships[i]["name"])
        switch = st.form_submit_button("Switch restaurant")
    if switch and selected != current:
        api.request("/auth/restaurant", method="POST", payload={"restaurant_id":selected})
        st.rerun()
    if current not in memberships:
        st.info("Select a restaurant to continue.")
        st.stop()
except api.APIError as exc:
    if exc.status == 401:
        st.session_state.clear()
        st.rerun()
    st.error(str(exc))
    st.stop()
role = memberships[current]["role"]
with st.sidebar.expander("Change password"):
    with st.form("password",clear_on_submit=True):
        old, new = st.text_input("Current password",type="password"), st.text_input("New password (12 or more characters)",type="password")
        if st.form_submit_button("Change password"):
            try:
                api.request("/auth/password",method="POST",payload={"current":old,"new":new})
                st.success("Password changed. Other devices were signed out.")
            except api.APIError as exc:
                st.error(str(exc))
if role == "kitchen_staff":
    names = ["Kitchen","Inventory","Orders"]
if role == "service_staff":
    names = ["Orders"]
names.extend(["Knowledge Base", "Agent Memory", "Add Restaurant"])
if role in ("owner","manager"):
    names.extend(["Restaurant Setup", "Operations Center", "Agent Collaboration", "Demand Forecasting", "Digital Twin", "What-If Analysis", "Intelligent Scheduling"])
pages = [st.Page(Path("pages") / (name.lower().replace(" ", "_").replace("-", "_") + ".py"), title=name,
                 default=name == names[0]) for name in names]
st.navigation(pages, expanded=True).run()
