import base64
import streamlit as st
from dashboard.api import request, APIError

st.title("Knowledge Base")
role = st.session_state["active_scope"][2]
try:
    catalog = request("/knowledge")
    if not catalog["ready"]:
        st.warning("The PostgreSQL document index needs installation.")
    editor = role in ("owner", "manager")
    if editor:
        with st.form("document-upload", clear_on_submit=True):
            file = st.file_uploader("Restaurant document (up to 1 MiB)", type=["pdf","docx","txt"])
            audience = st.selectbox("Visible to", ["team","management"] + (["owner"] if role == "owner" else []))
            if st.form_submit_button("Upload and index", disabled=not catalog["ready"]) and file:
                if file.size > 1024**2:
                    st.error("Choose a file of 1 MiB or less.")
                else:
                    request("/knowledge", method="POST", timeout=180, payload={"name":file.name,"audience":audience,
                            "content":base64.b64encode(file.getvalue()).decode()})
                    st.rerun()
    query = st.text_input("Search restaurant documents", max_chars=500)
    if st.button("Search", disabled=len(query.strip()) < 2 or not catalog["ready"]):
        for item in request("/knowledge/search", params={"query":query},timeout=90)["evidence"]:
            st.text(item["detail"])
    for doc in catalog["documents"]:
        st.text(f"{doc['name']} | {doc['audience']} | indexed {doc['indexed_at']}")
        if editor:
            path = f"/knowledge/{doc['id']}"
            if st.button("Re-index", key=path+"index"):
                request(path+"/reindex",method="POST",timeout=180)
                st.rerun()
            if st.checkbox("Confirm deletion",key=path+"confirm") and st.button("Delete",key=path+"delete"):
                request(path,method="DELETE")
                st.rerun()
except APIError as exc:
    st.error(str(exc))
