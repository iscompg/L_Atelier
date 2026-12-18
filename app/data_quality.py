"""Which operational facts are recorded, which records look wrong, and what they can support (Phase 8). Read-only."""
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app import observed
from app.forecasting import MIN_DATES, TIMEZONE, Check, daily, label, sufficiency

router = APIRouter(prefix="/data", tags=["Data quality"])
UNITS = {"kg", "g", "litre", "ml", "piece", "dozen", "packet", "bottle", "bunch", "can", "box"}


class Field(BaseModel):
    field: str
    status: Literal["recorded", "partial", "missing"]
    records: int
    expected: int | None = None  # records that should have it; None when that is unknown
    needed_for: list[str]
    note: str


class Issue(BaseModel):
    check: str
    severity: Literal["error", "warning"]
    count: int
    examples: list[str]
    fix: str


class Source(BaseModel):
    source: str
    label: str
    first_date: date | None
    last_date: date | None
    dates: int
    next_day: list[Check]
    seven_day: list[Check]
    next_day_ready: bool
    seven_day_ready: bool


class Import(BaseModel):
    dataset: str
    row_count: int
    status: str
    created_at: datetime


class Report(BaseModel):
    restaurant_id: int
    synthetic: bool  # the demo restaurant's operations are invented
    fields: list[Field]
    checks_run: int
    issues: list[Issue]
    forecasting: list[Source]
    calibration: observed.Calibration
    imports: list[Import]


def matrix(conn):
    F, S, M = "forecasting", "scheduling calibration", "multi-agent learning"
    n = conn.exec_driver_sql(f"""WITH o AS ({observed.ORDERS}) SELECT
        (SELECT count(*) FROM orders)+(SELECT count(DISTINCT order_ref) FROM order_log) AS orders,
        (SELECT count(*) FROM o) AS received,
        (SELECT count(*) FROM o WHERE started IS NOT NULL) AS started,
        (SELECT count(*) FROM o WHERE completed IS NOT NULL) AS completed,
        (SELECT count(*) FROM o WHERE {observed.USABLE}) AS timed,
        (SELECT count(*) FROM orders WHERE status IN ('preparing','completed'))+(SELECT count(DISTINCT order_ref) FROM order_log WHERE cancelled_at IS NULL) AS begun,
        (SELECT count(*) FROM orders WHERE status='completed')+(SELECT count(DISTINCT order_ref) FROM order_log WHERE cancelled_at IS NULL) AS done,
        (SELECT count(*) FROM orders WHERE status='cancelled')+(SELECT count(DISTINCT order_ref) FROM order_log WHERE cancelled_at IS NOT NULL) AS cancelled,
        (SELECT count(*) FROM order_events WHERE reason IS NOT NULL) AS reasons,
        (SELECT count(*) FROM order_items)+(SELECT count(*) FROM order_log) AS lines,(SELECT count(*) FROM order_items) AS priced,
        (SELECT count(*) FROM balaji_sales) AS sales,(SELECT count(*) FROM inventory_usage) AS used,
        (SELECT count(DISTINCT order_id) FROM inventory_usage) AS charged,
        (SELECT count(*) FROM inventory_movements WHERE kind='delivery') AS deliveries,
        (SELECT count(*) FROM inventory_movements WHERE kind='delivery' AND ordered_at IS NOT NULL) AS leads,
        (SELECT count(*) FROM inventory_movements WHERE kind='delivery' AND cost_paise IS NOT NULL) AS costs,
        (SELECT count(*) FROM inventory_movements WHERE kind='waste') AS waste,
        (SELECT count(*) FROM inventory) AS ingredients,(SELECT count(*) FROM staff) AS staff,(SELECT count(DISTINCT staff_id) FROM staff_shifts) AS shifts,
        (SELECT count(*) FROM kitchen_stations) AS stations,(SELECT count(*) FROM menu) AS dishes,(SELECT count(DISTINCT menu_id) FROM recipe_quantities) AS recipes""").one()
    out = []

    def add(name, records, expected, needed, note):
        status = "missing" if not records else "partial" if expected is not None and records < expected else "recorded"
        out.append(Field(field=name, status=status, records=records, expected=expected, needed_for=needed, note=note))
    add("Order received time", n.received, n.orders, [F, S, M], "Saved when an order is entered, or imported.")
    add("Preparation start time", n.started, n.begun, [S, M], "Saved from Phase 8 onwards when an order is marked preparing. Earlier orders have none.")
    add("Preparation finish time", n.completed, n.done, [S, M], "Saved from Phase 8 onwards when an order is marked completed. Earlier orders have none.")
    add("Actual preparation duration", n.timed, n.done, [S, M], "Finish minus start. As accurate as the moment staff press the button.")
    add("Cancellation reason", n.reasons, n.cancelled, [F, M], "Optional when cancelling. Failed orders have no separate status.")
    add("Dish and quantity", n.lines + n.sales, None, [F, S, M], "Order lines, imported order logs and sales history.")
    add("Historical selling price", n.priced + n.sales, None, [F, M], "Order lines keep the price charged. Order logs have none.")
    add("Ingredient consumption", n.charged, n.begun, [F, M], "Calculated from recipes when an order starts. Not a measurement.")
    add("Deliveries and stock received", n.deliveries, None, [S, M], "Entered by a person on the Inventory page.")
    add("Purchase cost", n.costs, n.deliveries or None, [M], "Optional on a delivery.")
    add("Actual supplier lead time", n.leads, n.deliveries or None, [S, M], "Delivery time minus order time, when both are entered. The supplier list holds only promised days.")
    add("Waste and spoilage", n.waste, None, [M], "Entered by a person on the Inventory page. Unreported waste is invisible.")
    add("Planned shifts", n.shifts, n.staff, [S, M], "Plans, not attendance.")
    add("Actual staff attendance", 0, n.staff, [S, M], "Not captured. The available flag shows only the present moment.")
    add("Kitchen station slots", n.stations, None, [S, M], "Set by the restaurant. Past changes are not kept.")
    add("Station use over time", n.timed, n.done, [S, M], "Follows from preparation times and each dish's station.")
    add("Dish recipes", n.recipes, n.dishes, [S, M], "Needed for stock limits.")
    return out


# (check, severity, query returning one text column per offending record, how to fix it). Database constraints already reject negative
# stock, prices and quantities, missing references and another restaurant's identifiers, so those cannot be stored.
CHECKS = [
    ("Order time is not a full timestamp with an offset", "error", f"SELECT 'order '||o.id FROM orders o WHERE NOT {observed.VALID}", "These orders are left out of every figure. Correct the record."),
    ("Order time is in the future", "error", f"SELECT ref FROM ({observed.ORDERS}) o WHERE received>now()+interval '5 minutes'", "Check the clock of the computer that saved it."),
    ("Order without any dish", "error", "SELECT 'order '||o.id FROM orders o WHERE NOT EXISTS(SELECT FROM order_items i WHERE i.order_id=o.id)", "Cancel the order and enter it again."),
    ("Order events out of sequence", "error", f"SELECT ref FROM ({observed.ORDERS}) o WHERE started<received OR completed<started OR cancelled<received", "These orders are left out of calibration."),
    ("Order finished within one minute of starting", "warning", f"SELECT ref FROM ({observed.ORDERS}) o WHERE completed>=started AND completed-started<interval '1 minute'", "Mark an order preparing when cooking starts, not when it ends."),
    ("Order open for more than 12 hours", "warning", f"SELECT ref FROM ({observed.ORDERS}) o WHERE coalesce(completed,cancelled,now())-received>interval '12 hours' AND (completed IS NOT NULL OR cancelled IS NOT NULL OR ref IN (SELECT 'order '||id FROM orders WHERE status IN ('pending','preparing')))", "Complete or cancel it on the Orders page."),
    ("Rows of one logged order disagree on times", "error", "SELECT order_ref FROM order_log GROUP BY order_ref HAVING count(DISTINCT (received_at,started_at,completed_at,cancelled_at))>1", "Correct the source file. Stored rows are never overwritten."),
    ("Sale total is not price times quantity", "error", "SELECT 'sale '||order_id FROM balaji_sales WHERE transaction_amount<>item_price*quantity", "Correct the source file."),
    ("Sale date is in the future", "error", f"SELECT 'sale '||order_id FROM balaji_sales WHERE sale_date>(now() AT TIME ZONE '{TIMEZONE}')::date", "Correct the source file."),
    ("Sales identical except for their number", "warning", "SELECT 'sale '||order_id FROM (SELECT order_id,row_number() OVER (PARTITION BY sale_date,item_name,item_price,quantity,transaction_type,received_by,time_of_sale ORDER BY order_id) AS n FROM balaji_sales) s WHERE n>1", "They may be real repeat sales. Check that the file was not exported twice."),
    ("Item sold at more than one price on one day", "warning", "SELECT item_name||' on '||sale_date FROM balaji_sales GROUP BY item_name,sale_date HAVING count(DISTINCT item_price)>1", "Check for discounts or typing errors."),
    ("Menu price is zero", "warning", "SELECT name FROM menu WHERE price_paise=0", "Check the menu."),
    ("Dish without a recipe", "warning", "SELECT name FROM menu m WHERE NOT EXISTS(SELECT FROM recipe_quantities r WHERE r.menu_id=m.id)", "Import its recipe. Orders for it cannot start."),
    ("Dish without a kitchen station", "warning", "SELECT name FROM menu m WHERE NOT EXISTS(SELECT FROM menu_stations s WHERE s.menu_id=m.id)", "Import its station. Orders for it cannot start."),
    ("Ingredient without a supplier lead time", "warning", "SELECT ingredient FROM inventory i WHERE NOT EXISTS(SELECT FROM inventory_suppliers s WHERE s.ingredient_id=i.id)", "Import suppliers and supplier items."),
    ("Negative stock", "error", "SELECT ingredient FROM inventory WHERE quantity<0", "Count the stock and correct it."),
    ("Unit is written in an unusual way", "warning", "SELECT ingredient||': '||unit FROM inventory WHERE NOT lower(unit)=ANY(%(units)s) OR unit<>lower(unit)", "Use one spelling, such as kg, g, litre, ml or piece."),
    ("Same ingredient listed twice", "warning", "SELECT min(ingredient) FROM inventory GROUP BY lower(btrim(ingredient)) HAVING count(*)>1", "Keep one record for each ingredient."),
]


def issues(conn):
    out = []
    for name, severity, sql, fix in CHECKS:
        found = conn.exec_driver_sql(f"SELECT x.v,count(*) OVER () AS n FROM ({sql}) x(v) ORDER BY 1 LIMIT 5", {"units": sorted(UNITS)} if "%(units)s" in sql else None).all()
        if found:
            out.append(Issue(check=name, severity=severity, count=found[0].n, examples=[r.v for r in found], fix=fix))
    return sorted(out, key=lambda i: i.severity)


def sources(conn, restaurant_id):
    out = []
    for source in ("sales_history", "orders"):
        series = daily(conn, source)
        checks = {h: sufficiency(series, h) for h in MIN_DATES}
        out.append(Source(source=source, label=label(source, restaurant_id), first_date=series[0][0] if series else None, last_date=series[-1][0] if series else None,
                          dates=len(series), next_day=checks[1], seven_day=checks[7], next_day_ready=all(c.met for c in checks[1]), seven_day_ready=all(c.met for c in checks[7])))
    return out


@router.get("/quality", response_model=Report)
def quality(request: Request):
    conn, rid = request.state.conn, request.state.restaurant_id
    # An unreadable order time would stop the forecast query, so forecasting sources are skipped until it is corrected.
    broken = issues(conn)
    readable = not any(i.check == CHECKS[0][0] for i in broken)
    return Report(restaurant_id=rid, synthetic=rid == 1, fields=matrix(conn), checks_run=len(CHECKS), issues=broken, forecasting=sources(conn, rid) if readable else [],
                  calibration=observed.calibration(conn, rid), imports=conn.exec_driver_sql("""SELECT dataset,row_count,status,created_at FROM import_audit
                      WHERE restaurant_id=%s ORDER BY id DESC LIMIT 10""", (rid,)).mappings().all())


@router.get("/replay/days", response_model=list[observed.Day])
def days(request: Request):
    return observed.replay_days(request.state.conn)


@router.get("/replay", response_model=observed.Replay)
def replay(request: Request, day: date):
    """Simulate other ways of ordering one past day's work. Nothing is stored."""
    return observed.replay_recorded(request.state.conn, request.state.restaurant_id, day)
