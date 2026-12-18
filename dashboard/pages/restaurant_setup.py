import streamlit as st

from dashboard import api
from dashboard.quality import access, quality
from dashboard.setup import configure

st.title("Restaurant Setup")
views = {"Set up and import": configure, "Data quality and readiness": quality,
         "Import history": lambda: st.dataframe(api.request("/setup/imports"), hide_index=True)}
if st.session_state.active_scope[2] == "owner":
    views["Staff access"] = access
for tab, view in zip(st.tabs(list(views)), views.values()):
    with tab:
        try:  # one failing part must not hide the others
            view()
        except api.APIError as exc:
            st.error(str(exc))
