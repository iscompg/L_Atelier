import streamlit as st

from dashboard import api
from dashboard.setup import configure

try:
    configure()
    with st.expander("Import history"):
        st.dataframe(api.request("/setup/imports"),hide_index=True)
except api.APIError as exc:
    st.error(str(exc))
