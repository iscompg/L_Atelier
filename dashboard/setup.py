import base64
import hashlib
import json

import streamlit as st

from app.import_files import MAX_BYTES, spreadsheet
from dashboard import api


def add_restaurant():
    st.title("Add Restaurant")
    with st.form("new-restaurant"):
        values = {k:st.text_input(label,max_chars=200) for k,label in
                  [("name","Restaurant name"),("location","Location"),("cuisine","Cuisine"),
                   ("operating_hours","Operating hours (local time)")]}
        if st.form_submit_button("Create restaurant"):
            if not all(v.strip() for v in values.values()):
                st.error("Complete all four restaurant details.")
                return
            try:
                api.request("/restaurants",method="POST",payload=values)
                st.rerun()
            except api.APIError as exc:
                st.error(str(exc))


def configure():
    config = api.request("/setup/configuration")
    restaurant = config["restaurant"]
    st.title("Restaurant Setup")
    st.text(" | ".join(v for v in [restaurant["name"],restaurant["location"],restaurant["cuisine"],
                                  restaurant["operating_hours"]] if v))
    dataset = st.selectbox("Dataset",list(config["datasets"]))
    fields = config["datasets"][dataset]
    st.caption("Use local numeric IDs. Add stations before menu items, then ingredients before recipes. Prices are in paise. Staff availability is 1 or 0.")
    mode = st.radio("Entry method",["Manual entry","Upload file"],horizontal=True)
    if mode=="Manual entry":
        headers = fields
        rows = [[st.text_input(k,key=f"{dataset}-{k}",max_chars=200) for k in fields]]
        mapping = {k:k for k in fields}
    else:
        for col,fmt in zip(st.columns(2),("csv","xlsx")):
            col.download_button(f"Download {fmt.upper()} template",spreadsheet(fields,fmt),file_name=f"{dataset}.{fmt}")
        upload = st.file_uploader("Upload CSV or Excel (512 KiB, up to 500 rows)",type=["csv","xlsx"],key=dataset)
        if upload is None:
            return
        if upload.size>MAX_BYTES:
            st.error("File exceeds 512 KiB.")
            return
        parsed = api.request("/setup/file",method="POST",payload={"format":upload.name.rsplit(".",1)[-1].lower(),
            "content":base64.b64encode(upload.getvalue()).decode()})
        headers,rows = parsed["headers"],parsed["rows"]
        if not rows:
            st.info("Add data below the template header.")
            return
        mapping = {k:st.selectbox(f"Source column for {k}",headers,index=headers.index(k) if k in headers else 0,
                                  key=f"map-{dataset}-{k}") for k in fields}
    body = {"restaurant_id":restaurant["id"],"headers":headers,"mapping":mapping,"rows":rows}
    key = hashlib.sha256(json.dumps([dataset,body]).encode()).hexdigest()
    path = f"/setup/imports/{dataset}/"
    if st.button("Validate and preview"):
        st.session_state.setup_preview = (key,api.request(path+"preview",method="POST",payload=body))
    cached = st.session_state.get("setup_preview")
    if cached and cached[0]==key:
        result = cached[1]
        if result["errors"]:
            st.error("Correct these rows and preview again.")
            st.dataframe(result["errors"],hide_index=True)
        elif result["status"]=="already_applied":
            st.info("This import has already been applied.")
        else:
            st.caption(f"{len(rows)} rows validated. Showing the first 20.")
            st.dataframe(result["preview"],hide_index=True)
            if st.button("Save configuration"):
                saved = api.request(path+"commit",method="POST",payload=body)
                if saved["errors"]:
                    st.dataframe(saved["errors"],hide_index=True)
                else:
                    st.success(f"Import {saved['status'].replace('_',' ')}.")
                st.session_state.pop("setup_preview",None)
