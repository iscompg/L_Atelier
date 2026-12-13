import altair as alt
import pandas as pd
import streamlit as st

from dashboard.api import APIError, request

BLUE, ORANGE = "#2a78d6", "#eb6834"
SOURCES = {"sales_history": "Sales history", "orders": "Orders in this system"}


def words(model):
    return model.replace("_", " ")


st.title("Demand Forecasting")
st.caption("Forecasts of units for the next day or seven days after the last record. Historical charts show records, not predictions.")
left, middle, right = st.columns(3)
source = left.selectbox("Records", list(SOURCES), format_func=SOURCES.get)
horizon = middle.selectbox("Horizon", [7, 1], format_func=lambda d: "Seven days" if d == 7 else "Next day")
try:
    audit = request("/forecasts/audit", params={"source": source})
    item = right.selectbox("Item", [None, *(i["item"] for i in audit["items"])], format_func=lambda i: i or "All items")
    params = {"source": source, "horizon": horizon, **({"item": item} if item else {})}
    with st.spinner("Comparing forecasting models on past dates..."):
        result = request("/forecasts/demand", params=params, timeout=60)
except APIError as exc:
    st.error(str(exc))
    st.stop()

if result["stale"]:
    st.warning(f"The records end on {result['training_cutoff']}. The forecast covers the days right after that date, not the coming days.")
if result["status"] != "supported":
    st.info(result["limitations"][0])

chart, models, quality = st.tabs(["Forecast", "Model comparison", "Data quality"])
with chart:
    history = pd.DataFrame(result["history"], columns=["date", "units"])
    if history.empty:
        st.info("No records for this selection.")
    else:
        history["date"] = pd.to_datetime(history["date"])
        # Dates without records become gaps in the line, never zeros.
        history = history.set_index("date").asfreq("D").reset_index().assign(series="Recorded")
        ahead = pd.DataFrame(result["forecasts"], columns=["date", "units", "lower", "upper"]).assign(series="Forecast")
        ahead["date"] = pd.to_datetime(ahead["date"])
        color = alt.Color("series:N", title=None, scale=alt.Scale(domain=["Recorded", "Forecast"], range=[BLUE, ORANGE]),
                          legend=alt.Legend(orient="top"))
        x, y = alt.X("date:T", title=None), alt.Y("units:Q", title="Units per day")
        layers = [alt.Chart(history).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=20)).encode(x, y, color,
                  tooltip=["date:T", "units:Q"])]
        if not ahead.empty:
            tip = ["date:T", alt.Tooltip("units:Q", title="forecast"), "lower:Q", "upper:Q"]
            if ahead["lower"].notna().all():
                layers.append(alt.Chart(ahead).mark_rule(strokeWidth=6, opacity=0.3).encode(
                    x, alt.Y("lower:Q", title="Units per day"), alt.Y2("upper:Q"), color, tooltip=tip))
            layers.append(alt.Chart(ahead).mark_circle(size=70, opacity=1).encode(x, y, color, tooltip=tip))
        st.altair_chart(alt.layer(*layers).properties(height=340), use_container_width=True)
        st.caption("Last 90 dates with records. Gaps are dates without records."
                   + (" Orange bars are 80% intervals." if result["interval_level"] else ""))
    if result["forecasts"]:
        st.dataframe([{"Date": f["date"], "Forecast units": f["units"], "Low": f["lower"], "High": f["upper"]}
                      for f in result["forecasts"]], hide_index=True)
        st.caption(f"Model: {words(result['model'])} | Trained on records to {result['training_cutoff']} | "
                   f"{result['source_label']}, version {result['dataset_version'][:12]}")
    for note in result["limitations"]:
        st.markdown("- " + note)
with models:
    if not result["validation"]:
        st.info("No models were compared because the records do not support a forecast.")
    else:
        st.markdown(f"**Chosen: {words(result['model'])}.** {result['selection_rule']}")
        table = pd.DataFrame(result["validation"]).assign(model=lambda d: d["model"].map(words))
        st.altair_chart(alt.Chart(table).mark_bar(color=BLUE, cornerRadiusEnd=4, height=14).encode(
            alt.X("mae:Q", title="Mean absolute error on validation dates (units, lower is better)"), alt.Y("model:N", sort="x", title=None, axis=alt.Axis(labelLimit=220)),
            tooltip=["model", "mae", "rmse", "wape_percent", "bias"]).properties(height=28 * len(table)), use_container_width=True)
        for name, rows in (("Validation, used to choose", result["validation"]), ("Test, scored once after choosing", result["test"])):
            st.text(name)
            st.dataframe([{"Model": words(m["model"]), "MAE": m["mae"], "RMSE": m["rmse"], "WAPE %": m["wape_percent"], "Bias": m["bias"],
                           "Interval coverage %": m["interval_coverage_percent"], "Forecasts": m["forecasts"]} for m in rows], hide_index=True)
        st.dataframe([{"Split": s["name"], "From": s["start"], "To": s["end"], "Dates with records": s["observed_dates"]}
                      for s in result["splits"]], hide_index=True)
with quality:
    checks = result["checks"]
    st.dataframe([{"Requirement": c["criterion"], "Needed": c["required"], "Found": c["actual"], "Met": c["met"]} for c in checks],
                 hide_index=True)
    if audit["transactions"]:
        for column, (name, value) in zip(st.columns(4), (("Transactions", audit["transactions"]), ("Dates with records", audit["dates_with_records"]),
                ("Dates without records", audit["calendar_days"] - audit["dates_with_records"]), ("Duplicate records", audit["duplicate_records"] or 0))):
            column.metric(name, value)
        st.caption(f"{audit['source_label']}: {audit['first_date']} to {audit['last_date']}")
        st.dataframe([{"Item": i["item"], "Units": i["units"], "Dates": i["dates"], "Share of dates %": i["coverage_percent"],
                       "On current menu": i["on_menu"], "Enough records": i["forecast_supported"]} for i in audit["items"]], hide_index=True)
    for note in audit["notes"]:
        st.markdown("- " + note)
