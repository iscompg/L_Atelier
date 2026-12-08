from pathlib import Path

import streamlit as st

st.set_page_config(page_title="L'Atelier Arora", layout="wide")
st.sidebar.title("L'Atelier Arora")
names = ["Overview", "Sales", "Inventory", "Kitchen", "Staff", "Orders", "AI Manager"]
pages = [st.Page(Path("pages") / (name.lower().replace(" ", "_") + ".py"), title=name,
                 default=name == "Overview") for name in names]
st.navigation(pages).run()
