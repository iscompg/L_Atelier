from decimal import Decimal
from math import ceil

import streamlit as st

from dashboard import api


def inr(value):
    return f"\u20b9{Decimal(str(value)):,.2f}"


def grid(rows, empty="No records.", money=(), paise=()):
    if not rows:
        st.info(empty)
        return
    display = []
    for row in rows:
        cells = {}
        for key, value in row.items():
            label = key.replace("_", " ").capitalize()
            if key in money:
                value = inr(value)
            if key in paise:
                value = inr(Decimal(value) / 100)
                label = label.replace("paise", "INR")
            cells[label] = value
        display.append(cells)
    st.dataframe(display, hide_index=True, use_container_width=True)


def metrics(values):
    for column, (label, value) in zip(st.columns(len(values)), values):
        column.metric(label, value)


def overview():
    health = api.request("/analytics/health")
    st.subheader("Historical sales | Balaji" if st.session_state.active_scope[1]==1 else "Historical sales")
    sales = health["historical_balaji"]
    if not sales["transactions"]:
        st.info("No historical sales recorded for this restaurant.")
    metrics([("Revenue", inr(sales["revenue_inr"])), ("Transactions", sales["transactions"]),
             ("Units sold", sales["units"])])
    st.divider()
    st.subheader("Synthetic operations" if st.session_state.active_scope[1]==1 else "Restaurant operations")
    ops = health["synthetic_operations"]
    metrics([("Pending orders", ops["orders"]["pending"]), ("Available staff", ops["available_staff_snapshot"]),
             ("Free station slots", ops["remaining_station_slots"])])
    st.subheader("Operational alerts")
    alerts = [("Ingredients below reorder level", ops["ingredients_below_threshold"]),
              ("Stations at capacity", ops["full_stations"]), ("Blocked pending orders", ops["blocked_pending_orders"])]
    if not any(count for _, count in alerts):
        st.success("No active alerts.")
    for label, count in alerts:
        if count:
            st.warning(f"{label}: {count}")


def sales():
    left, right, group = st.columns(3)
    start = left.date_input("From", value=None)
    end = right.date_input("Through", value=None)
    period = group.selectbox("Demand period", ["day", "week", "month"])
    if start and end and start > end:
        st.warning("Choose an end date on or after the start date.")
        return
    dates = {k:v.isoformat() for k,v in [("start_date",start),("end_date",end)] if v}
    base = "/analytics/historical/"
    totals = api.request(base+"sales", params=dates)
    metrics([("Revenue", inr(totals["revenue_inr"])), ("Transactions", totals["transactions"]),
             ("Units sold", totals["units"])])
    if not totals["transactions"]:
        st.info("No transactions in this date range.")
        return
    st.subheader("Demand trend")
    trend = api.request(base+"demand", params={**dates,"period":period})
    st.bar_chart(trend, x="period_start", y="units", x_label="Period starting", y_label="Units sold")
    st.subheader("Popular dishes")
    grid(api.request(base+"popular-dishes", params=dates), money=("revenue_inr",))
    st.subheader("Transactions")
    pages = ceil(totals["transactions"]/50)
    page = st.number_input("Page", min_value=1, max_value=pages, value=1, key=f"sales-page-{start}-{end}")
    grid(api.request(base+"sales/records", params={**dates,"limit":50,"offset":50*(page-1)}),
         money=("unit_price_inr","revenue_inr"))


def inventory():
    st.subheader("Reorder requirements")
    grid(api.request("/analytics/operations/shortages"), "All ingredients meet their reorder thresholds.")
    st.subheader("Stock levels")
    grid(api.request("/inventory"))


def kitchen():
    st.subheader("Station utilization")
    grid(api.request("/analytics/operations/kitchen"))
    st.subheader("Pending order bottlenecks")
    grid(api.request("/analytics/operations/bottlenecks"), "No pending orders are blocked.")


def staff():
    st.subheader("Staff roster")
    roster = api.request("/staff")
    grid([{**row, "available":bool(row["available"])} for row in roster])
    st.subheader("Availability by role and shift")
    grid(api.request("/analytics/operations/staff"))
    st.subheader("Individual shifts")
    grid(api.request("/operations/shifts")["records"])


def orders():
    if message := st.session_state.pop("order_notice", None):
        st.success(message)
    records = api.request("/orders")
    grid(records, "No orders yet.", paise=("total_paise",))
    role = st.session_state.active_scope[2]
    if role != "kitchen_staff":
        create, update = st.tabs(["Create order", "Update status"])
    else:
        update = st.container()
    if role != "kitchen_staff":
        with create:
            menu = {r["id"]: r for r in api.request("/menu")}
            selected = st.multiselect("Menu items", list(menu), format_func=lambda i: menu[i]["name"])
            with st.form("create-order"):
                items = []
                for i in selected:
                    row = menu[i]
                    qty = st.number_input(f"{row['name']} ({inr(Decimal(row['price_paise'])/100)} each)",
                                          min_value=1, max_value=100, key=f"quantity-{i}")
                    items.append({"menu_id":i, "quantity":qty})
                if st.form_submit_button("Create pending order", disabled=not items):
                    result = api.request("/orders", method="POST", payload={"items":items})
                    st.session_state.order_notice = f"Created order #{result['order_id']}."
                    st.rerun()
    with update:
        active = {r["id"]:r["status"] for r in records if r["status"] in ("pending","preparing")}
        if not active:
            st.info("No active orders.")
            return
        oid = st.selectbox("Order", list(active), format_func=lambda i: f"#{i} | {active[i]}")
        with st.form("update-status"):
            choices = []
            if role != "service_staff":
                choices.append("preparing" if active[oid]=="pending" else "completed")
            if role != "kitchen_staff":
                choices.append("cancelled")
            status = st.selectbox("New status", choices)
            if st.form_submit_button("Update order"):
                result = api.request(f"/orders/{oid}/status", method="PATCH", payload={"status":status})
                st.session_state.order_notice = f"Order #{oid} is {result['status']}."
                st.rerun()


def render(title, source, view):
    st.title(title)
    if st.session_state.active_scope[1] != 1:
        source = source.replace("Synthetic restaurant operations","Restaurant operations").replace("Historical sales | Balaji","Historical sales")
    st.caption(source)
    try:
        with st.spinner("Loading restaurant data..."):
            view()
    except api.APIError as exc:
        st.error(str(exc))
        if st.button("Refresh data"):
            st.rerun()
