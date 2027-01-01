"""Typed read-only reports for the conversational Manager (Phase 6.1).

Each report returns evidence lines plus Fact records: the same figures with a kind, a subject and typed values. The
Manager checks and words its answer from facts, so it never has to parse a sentence. Rules choose these reports; the
model is never offered them.
"""
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app import analytics_service as reports, forecasting
from app.llm.answers import Answer, Evidence, Fact, Recommendation, synthesize
from app.observed import VALID
from app.llm.planning import allocate, build_plan, number, read_records, to_order, work_item

OPS = ("Synthetic demo", "Restaurant operations")
SALES = ("Historical Balaji sales (all dates)", "Restaurant sales (all dates)")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
TREND_ROWS = 12
GAP_DAYS = 3
LOCAL_DAY = f"(o.created_at::timestamptz AT TIME ZONE '{forecasting.TIMEZONE}')::date"
WASTE_DAYS = 30


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Named(Args):
    names: list[str] = Field(default_factory=list, max_length=50)  # empty: every record


class Window(Args):
    label: str = Field(default="all records", max_length=60)
    start: date | None = None
    end: date | None = None


class Trend(Window):
    period: Literal["day", "week", "month", "weekday"] = "month"


class Ranking(Window):
    by: Literal["units", "revenue"] = "units"
    order: Literal["top", "bottom"] = "top"
    size: int = Field(default=3, ge=1, le=20)
    names: list[str] = Field(default_factory=list, max_length=50)


class Outlook(Args):
    start: date
    end: date
    item: str | None = Field(default=None, max_length=200)


class Cover(Named):
    day: date | None = None  # shifts are checked from this date to `end`
    end: date | None = None


def clock(value):
    """4 pm, 4:30 pm"""
    return f"{value.hour % 12 or 12}{f':{value:%M}' if value.minute else ''} {'am' if value.hour < 12 else 'pm'}"


def named_day(value):
    return f"{value.day} {value:%B %Y}"


class OneDay(Args):
    day: date | None = None


class Report:
    """Collects evidence and the facts that cite it."""

    def __init__(self, state, sources):
        self.source = sources[0 if state.restaurant_id == 1 else 1]
        self.evidence, self.facts, self.advice = [], [], []

    def add(self, kind, subject, detail, action=None, source=None, **values):
        self.evidence.append(Evidence(source=source or self.source, detail=detail))
        self.facts.append(Fact(kind=kind, subject=subject, evidence=len(self.evidence) - 1,
                               values={k: float(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, date) else v for k, v in values.items()}))
        if action:
            self.advice.append(Recommendation(action=action, evidence_index=len(self.evidence) - 1))

    def answer(self, found=True):
        return Answer(status="answered" if found else "missing_data", reply=synthesize(self.evidence, self.advice), evidence=self.evidence,
                      recommendations=self.advice, facts=self.facts)


def span(conn):
    return conn.exec_driver_sql("SELECT min(sale_date),max(sale_date),count(DISTINCT sale_date) FROM balaji_sales").one()


# Inventory

def stock(state, args):
    out = Report(state, OPS)
    rows = state.conn.exec_driver_sql("SELECT ingredient,unit,quantity,reorder_level FROM inventory ORDER BY id").all()
    records = read_records(state.conn, state.restaurant_id)
    waiting = {}
    for order, lines in records["pending"].items():
        for menu, count in lines.items():
            for ingredient, each in records["recipes"].get(menu, {}).items():
                need = waiting.setdefault(ingredient, [Decimal(0), []])
                need[0] += each * count
                need[1].append(order)
    short = [r for r in rows if r.quantity < r.reorder_level]
    if rows and not args.names:
        out.add("stock_summary", "all", f"{len(short)} of {len(rows)} ingredients are below their reorder level.", short=len(short), total=len(rows))
    for r in rows:
        if args.names and r.ingredient not in args.names:
            continue
        gap = r.reorder_level - r.quantity
        need, orders = waiting.get(r.ingredient, (Decimal(0), []))
        order = to_order(r.quantity, r.reorder_level, need)  # the same amount as the order of work
        out.add("stock", r.ingredient, f"{r.ingredient} has {number(r.quantity)} {r.unit} on hand against a reorder level of {number(r.reorder_level)} {r.unit}.",
                action=f"Order {number(order)} {r.unit} of {r.ingredient} to {'cover pending orders and ' if need else ''}reach its reorder level." if order else None,
                quantity=r.quantity, level=r.reorder_level, unit=r.unit, gap=max(gap, Decimal(0)), order=order, low=gap > 0)
        if orders:
            listed = ", ".join(map(str, dict.fromkeys(orders)))
            out.add("stock_need", r.ingredient, f"Pending orders ({listed}) need {number(need)} {r.unit} of {r.ingredient}.",
                    needed=need, unit=r.unit, orders=listed, short=need > r.quantity)
    return out.answer(bool(out.facts))


def suppliers(state, args):
    out = Report(state, OPS)
    for r in state.conn.exec_driver_sql("""SELECT i.ingredient,s.name,x.lead_days FROM inventory_suppliers x JOIN inventory i ON i.id=x.ingredient_id
            JOIN suppliers s ON s.id=x.supplier_id ORDER BY i.id,x.lead_days,s.name"""):
        if not args.names or r.ingredient in args.names:
            days = f"{r.lead_days} day{'s' if r.lead_days != 1 else ''}"
            out.add("supplier", r.ingredient, f"{r.name} supplies {r.ingredient} with a lead time of {days}.", supplier=r.name, lead=days, days=r.lead_days)
    return out.answer(bool(out.facts))


def recipes(state, args):
    out, records = Report(state, OPS), read_records(state.conn, state.restaurant_id)
    minutes = {r[0]: r[1] for r in state.conn.exec_driver_sql("SELECT id,prep_minutes FROM menu")}
    for menu, name in records["menu"].items():
        uses = records["recipes"].get(menu)
        if (args.names and name not in args.names) or not uses:
            continue
        listed = ", ".join(f"{number(q)} {records['stock'][g][2]} {g}" for g, q in uses.items())
        out.add("recipe", name, f"One portion of {name} uses {listed}.", uses=listed)
        portions = {g: int(records["stock"][g][0] // q) for g, q in uses.items() if q}
        if portions:
            first = min(portions, key=portions.get)
            out.add("portions", name, f"Current stock covers {portions[first]} portions of {name}; {first} runs out first.", portions=portions[first], limit=first)
        if minutes.get(menu) is not None:
            out.add("preparation", name, f"The recorded preparation time of {name} is {minutes[menu]} minutes.", minutes=minutes[menu])
    return out.answer(bool(out.facts))


# Kitchen

def stations(state, args):
    out, rows = Report(state, OPS), reports.kitchen(state.conn)
    if rows and not args.names:
        free, total = sum(r["remaining"] for r in rows), sum(r["capacity"] for r in rows)
        out.add("slots", "all", f"{free} of {total} slots are free across {len(rows)} stations.", free=free, total=total, stations=len(rows))
    for r in rows:
        if not args.names or r["name"] in args.names:
            out.add("station", r["name"], f"{r['name']} is using {r['occupied']} of {r['capacity']} slots, with {r['remaining']} free.",
                    used=r["occupied"], capacity=r["capacity"], free=r["remaining"])
    return out.answer(bool(out.facts))


def order_queue(state, args):
    out, conn = Report(state, OPS), state.conn
    records, counts = read_records(conn, state.restaurant_id), reports.order_status(conn)
    out.add("orders", "all", "Order counts by status are " + ", ".join(f"{counts.get(s, 0)} {s}" for s in ("pending", "preparing", "completed", "cancelled")) + ".",
            **{s: counts.get(s, 0) for s in ("pending", "preparing", "completed", "cancelled")})
    blocked = reports.blocked_orders(conn)
    for r in blocked:
        reason = r["reason"].replace("_", " ")
        out.add("blocked", str(r["order_id"]), f"Order {r['order_id']} is blocked ({reason}): {r['resource']}.", reason=r["reason"], resource=r["resource"])
    if not blocked:
        out.add("no_blocked", "all", "No pending orders are currently flagged as blocked.")
    if first := conn.exec_driver_sql(f"""SELECT o.id,o.created_at::timestamptz AT TIME ZONE '{forecasting.TIMEZONE}' AS at,extract(epoch FROM now()-o.created_at::timestamptz)/60 AS minutes
            FROM orders o WHERE o.status='pending' AND {VALID} ORDER BY o.created_at::timestamptz,o.id LIMIT 1""").first():
        waited, since = max(int(first.minutes), 0), f"{clock(first.at)} on {named_day(first.at)}"
        long = f"{waited} minutes" if waited < 120 else f"{waited // 60} hours" if waited < 2880 else f"{waited // 1440} days"
        out.add("oldest", str(first.id), f"Order {first.id} has waited the longest: it came in at {since}, {long} ago.", since=since, long=long, minutes=waited)
    items = [work_item(records, f"order:{o}", f"Order {o}", lines) for o, lines in sorted(records["pending"].items())]
    if items:
        plan = build_plan(records, items, allocate(records, items, "most_orders"), "queue", "")
        start = [x.subject.removeprefix("Order ") for x in plan.start]
        # An order open for a day or more is usually one that nobody closed, so it is never the one to start next without a look.
        stale = conn.exec_driver_sql(f"SELECT o.id FROM orders o WHERE o.status='pending' AND {VALID} AND o.created_at::timestamptz < now() - interval '1 day'").scalars().all()
        # Stock and slots only; the staffing minimum is reported by the Staff Agent.
        out.add("startable", "all", (f"With current stock and free slots, {len(start)} of {len(items)} pending orders can start now: "
                f"{', '.join(start)}." if start else f"With current stock and free slots, none of the {len(items)} pending orders can start now."),
                count=len(start), pending=len(items), orders=", ".join(start), stale=", ".join(x for x in start if int(x) in stale))
        for d in plan.deferred:
            out.add("deferred", d.subject.removeprefix("Order "), f"{d.subject} has to wait for {', '.join(d.waiting_for)}.", waiting_for=", ".join(d.waiting_for))
    return out.answer()


# Staff

def staff_cover(state, args):
    out, conn = Report(state, OPS), state.conn
    today = forecasting.local_today()
    rows = conn.exec_driver_sql("SELECT role,count(*) AS total,count(*) FILTER(WHERE available=1) AS free FROM staff GROUP BY role ORDER BY role").all()
    minimums = read_records(conn, state.restaurant_id)["minimums"]
    for r in rows:
        if not args.names or r.role in args.names:
            out.add("role", r.role, f"{r.free} of {r.total} {r.role} staff are marked available.", available=r.free, total=r.total)
            if r.role in minimums:
                out.add("minimum", r.role, f"The configured minimum for {r.role} is {minimums[r.role]}; {r.free} {'is' if r.free == 1 else 'are'} available.",
                        minimum=minimums[r.role], available=r.free, met=r.free >= minimums[r.role])
    if rows and not any(f.kind == "minimum" for f in out.facts):
        out.add("no_minimum", "all", "No staffing minimum is configured" + (" for " + ", ".join(args.names) if args.names else "") + ".")
    day = args.day or today
    end = args.end or day
    shifts = conn.exec_driver_sql(f"""SELECT (h.starts_at AT TIME ZONE '{forecasting.TIMEZONE}') AS a,(h.ends_at AT TIME ZONE '{forecasting.TIMEZONE}') AS b,s.role,count(*) AS n
        FROM staff_shifts h JOIN staff s ON s.id=h.staff_id GROUP BY 1,2,3 ORDER BY 1,3""").all()
    shifts = [x for x in shifts if not args.names or x.role in args.names]
    on_day = [x for x in shifts if x.a.date() <= end and day <= x.b.date()]
    if not on_day and rows:
        last = max((x.b for x in shifts), default=None)
        out.add("no_shift", "all", f"No shift is recorded for {day}{'' if end == day else f' to {end}'}." + (f" The last recorded shift ended on {last.date()}." if last and last.date() < day else ""),
                day=day, end=end, last=last.date() if last else None)
    for x in on_day:  # only the days asked about: shifts of other days say nothing about who is available then
        out.add("shift", x.role, f"On {named_day(x.a)} from {clock(x.a)} to {clock(x.b)}: {x.n} {x.role} rostered.", day=x.a.date(), start=clock(x.a), end=clock(x.b), count=x.n)
    return out.answer(bool(rows))


def opening_hours(state, args):
    out = Report(state, OPS)
    if hours := state.conn.exec_driver_sql("SELECT operating_hours FROM restaurants WHERE id=%s", (state.restaurant_id,)).scalar():
        out.add("hours", "all", f"The restaurant profile gives the opening hours as {hours}.", hours=hours)
    return out.answer(bool(out.facts))


# Sales

def period_sales(state, args):
    out = Report(state, SALES)
    first, last, _ = span(state.conn)
    if first is None:
        out.add("no_sales", "all", "There are no historical sales records in this snapshot.")
        # Without imported sales, the orders taken in the app are still a true answer. They are named as orders, never as sales history.
        r = state.conn.exec_driver_sql(f"""SELECT count(DISTINCT o.id) AS n,count(DISTINCT o.id) FILTER(WHERE o.status='completed') AS done,coalesce(sum(i.quantity*i.unit_price_paise),0)/100.0 AS value
            FROM orders o LEFT JOIN order_items i ON i.order_id=o.id WHERE {VALID} AND o.status<>'cancelled' AND {LOCAL_DAY} BETWEEN coalesce(%s::date,'-infinity') AND coalesce(%s::date,'infinity')""", (args.start, args.end)).one()
        if r.n or state.conn.exec_driver_sql("SELECT 1 FROM orders LIMIT 1").first():
            out.add("taken", args.label, f"{args.label}: {r.n} orders were taken in L'Atelier, worth INR {number(r.value)}; {r.done} finished.", orders=r.n, done=r.done, value=r.value)
        return out.answer(False)
    r = state.conn.exec_driver_sql("""SELECT count(*) AS n,coalesce(sum(quantity),0) AS units,coalesce(sum(transaction_amount),0) AS revenue,count(DISTINCT sale_date) AS days
        FROM balaji_sales WHERE sale_date BETWEEN %s AND %s""", (args.start or first, args.end or last)).one()
    if not r.n:
        out.add("no_period", args.label, f"There are no sales records for {args.label} ({args.start} to {args.end}). Records run from {first} to {last}.",
                start=args.start, end=args.end, first=first, last=last)
        month = last.replace(day=1)
        r = state.conn.exec_driver_sql("SELECT count(*) AS n,sum(quantity) AS units,sum(transaction_amount) AS revenue FROM balaji_sales WHERE sale_date>=%s", (month,)).one()
        out.add("latest_month", f"{month:%B %Y}", f"The latest recorded month, {month:%B %Y}, had {r.n} transactions, {r.units} units and INR {number(r.revenue)} revenue.",
                transactions=r.n, units=r.units, revenue=r.revenue)
        return out.answer()
    # Not every date has a sale, so a gap of a few days at the end of the records does not make a period incomplete.
    short = bool(args.end and (args.end - last).days > GAP_DAYS or args.start and (first - args.start).days > GAP_DAYS)
    out.add("period", args.label, f"From {args.start or first} to {args.end or last} there were {r.n} transactions, {r.units} units and INR {number(r.revenue)} revenue "
            f"on {r.days} dates with records." + (f" Records run from {first} to {last}." if short else ""), transactions=r.n, units=r.units, revenue=r.revenue, days=r.days, start=args.start or first, end=args.end or last,
            partial=short, first=first, last=last)
    return out.answer()


def sales_trend(state, args):
    out, conn = Report(state, SALES), state.conn
    if args.period == "weekday":  # always over all records: one period holds too few of each weekday
        rows = conn.exec_driver_sql("""SELECT extract(isodow FROM d)::int AS k,count(*) AS days,avg(u) AS units,avg(r) AS revenue FROM
            (SELECT sale_date d,sum(quantity) u,sum(transaction_amount) r FROM balaji_sales GROUP BY 1) s GROUP BY 1 ORDER BY 1""").all()
        for r in rows:
            out.add("weekday", WEEKDAYS[r.k - 1], f"{WEEKDAYS[r.k - 1]}s averaged {r.units:.1f} units and INR {r.revenue:.0f} on {r.days} dates with records.",
                    units=round(r.units, 1), revenue=round(r.revenue), days=r.days)
        if not rows:
            return period_sales(state, args)
        if len(out.facts) > 1:
            share = forecasting.audit(conn, state.restaurant_id).weekday_permutation_p
            if share is not None and share > 0.05:
                out.add("weekday_noise", "all", "The differences between weekdays are no larger than chance would produce.")
        return out.answer(bool(rows))
    rows = reports.demand(conn, {"start_date": args.start, "end_date": args.end}, args.period)[-TREND_ROWS:]
    if not rows:
        return period_sales(state, args)  # says that the period has no records and where they end
    first, last, _ = span(conn)
    today, whole = forecasting.local_today(), []
    for r in rows:
        start = r["period_start"]
        end = {"day": start, "week": start + timedelta(days=6), "month": (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)}[args.period]
        # A month that is still running, or that the records only partly cover, must not be compared with a whole one.
        partial = args.period != "day" and (end >= today or (end - last).days > GAP_DAYS or (first - start).days > GAP_DAYS)
        whole += [] if partial else [r]
        out.add("trend", start.isoformat(), f"The {args.period} starting {start} had {r['transactions']} transactions, {r['units']} units and "
                f"INR {number(r['revenue_inr'])} revenue." + (f" It is not complete: records run from {max(first, start)} to {min(last, end)}." if partial else ""),
                period=args.period, transactions=r["transactions"], units=r["units"], revenue=r["revenue_inr"], partial=partial, until=min(last, end))
    if len(whole) > 1 and whole[-2]["revenue_inr"]:
        a, b = whole[-2], whole[-1]
        change = round(100 * float(b["revenue_inr"] - a["revenue_inr"]) / float(a["revenue_inr"]), 1)
        out.add("trend_change", b["period_start"].isoformat(), f"Revenue in the {args.period} starting {b['period_start']} was {abs(change)}% "
                f"{'higher' if change > 0 else 'lower' if change < 0 else 'different'} than in the {args.period} before.", change=change, period=args.period)
    return out.answer(bool(rows))


def product_ranking(state, args):
    out, rows = Report(state, SALES), reports.popular(state.conn, {"start_date": args.start, "end_date": args.end})
    if not rows:
        return period_sales(state, args)
    when = f"from {args.start} to {args.end}" if args.start and args.end else "across all records"
    key = "revenue_inr" if args.by == "revenue" else "units"
    total = sum(r[key] for r in rows) or 1
    rows = sorted(rows, key=lambda r: ((1 if args.order == "bottom" else -1) * r[key], r["item_name"]))
    for place, r in enumerate(rows, 1):
        if (r["item_name"] in args.names) if args.names else place <= args.size:
            share = round(100 * float(r[key]) / float(total), 1)
            out.add("product", r["item_name"], f"{r['item_name']} sold {r['units']} units for INR {number(r['revenue_inr'])} {when}, {share}% of {args.by}.",
                    units=r["units"], revenue=r["revenue_inr"], share=share, place=place)
    return out.answer(bool(out.facts))


def too_few(checks, what):
    """Why there is no forecast, in everyday words."""
    days = checks[0]
    if not days.met:
        return f"A forecast needs {what} on {days.required} days, and {days.actual if days.actual != '0' else 'none'} {'is' if days.actual == '1' else 'are'} recorded so far."
    return "The records have too many days without sales, or the same amount every day, so they show no pattern to forecast from."


def sales_outlook(state, args):
    """Forecast for the dates asked about, or a clear statement that there is none and what the records do show."""
    conn = state.conn
    out, today = Report(state, SALES), forecasting.local_today()
    source = "sales_history" if conn.exec_driver_sql("SELECT 1 FROM balaji_sales LIMIT 1").first() else "orders"
    items = forecasting.items(conn, source)
    item = args.item if args.item in items else None
    result = forecasting.forecast(conn, state.restaurant_id, 7, source, item, today=today)
    if result.status != "supported":
        shorter = forecasting.forecast(conn, state.restaurant_id, 1, source, item, today=today)
        result = shorter if shorter.status == "supported" else result
    origin = "Forecast from " + result.source_label[0].lower() + result.source_label[1:]
    subject = item or "all items"
    shown = [p for p in result.forecasts if args.start <= p.date <= args.end] if result.status == "supported" else []
    if result.status != "supported":
        out.add("no_forecast", subject, f"For {subject}: {result.limitations[0]}", source=origin, reason="insufficient", last=result.training_cutoff,
                text=too_few(result.checks, "sales" if source == "sales_history" else "finished orders"))
    elif not shown:
        ago = f"{result.days_since_cutoff} day{'' if result.days_since_cutoff == 1 else 's'} ago"
        out.add("no_forecast", subject, f"The sales records end on {result.training_cutoff}, {ago}. A forecast covers at most 7 days after the last "
                f"record, so it cannot describe {args.start}{'' if args.start == args.end else f' to {args.end}'}.", source=origin, reason="stale", last=result.training_cutoff,
                age=result.days_since_cutoff)
    if series := forecasting.daily(conn, source, item):
        average = result.status == "supported" and result.model in forecasting.AVERAGES
        out.add("forecast_basis", subject, f"The {'forecast uses' if shown else 'usable'} sales records of {subject}{'' if shown else ' run'} from {series[0][0]} to {series[-1][0]}: "
                f"{len(series)} dates have records." + (" The forecast is an average, so it cannot tell which days will be busy." if average and shown else ""),
                source=origin, first=series[0][0], last=series[-1][0], dates=len(series), average=average)
    for p in shown:
        low, high = (round(p.lower), round(p.upper)) if p.lower is not None else (None, None)  # whole units: a tenth of a dish means nothing
        band = f" (80% interval {low} to {high})" if low is not None else ""
        out.add("forecast", p.date.isoformat(), f"Forecast for {p.date}: {round(p.units)} units of {subject}{band}, from the {result.model.replace('_', ' ')} model and records up to "
                f"{result.training_cutoff}.", source=origin, units=round(p.units), low=low, high=high, item=item)
    if len(shown) > 1:
        out.add("forecast_total", subject, f"The forecasts for these {len(shown)} days add up to {sum(p.units for p in shown):.0f} units.", source=origin,
                units=round(sum(p.units for p in shown)), days=len(shown))
    if shown:
        test = next(m for m in result.test if m.model == result.model)
        out.add("forecast_error", subject, f"On {test.forecasts} past test forecasts this model was off by {test.mae:.1f} units on average; its 80% intervals held "
                f"{test.interval_coverage_percent}% of the time.", source=origin, mae=round(test.mae, 1), held=test.interval_coverage_percent)
        if shown[-1].date < args.end:
            out.add("forecast_limit", subject, f"The forecast ends on {shown[-1].date}: it covers at most 7 days after the last record.", source=origin, end=shown[-1].date)
    if source == "sales_history":
        where, values = ("WHERE item_name=%s", (item,)) if item else ("", None)
        r = conn.exec_driver_sql(f"""SELECT count(*) AS days,avg(u) AS units,avg(r) AS revenue,percentile_cont(0.1) WITHIN GROUP (ORDER BY u) AS low,
            percentile_cont(0.9) WITHIN GROUP (ORDER BY u) AS high FROM (SELECT sum(quantity) u,sum(transaction_amount) r FROM balaji_sales {where} GROUP BY sale_date) s""",
            values).one()
        if r.days:
            out.add("typical_day", subject, f"Past records: on {r.days} dates with sales of {subject}, the average day had {r.units:.1f} units and INR {r.revenue:.0f} revenue, and "
                    f"most days had {r.low:.0f} to {r.high:.0f} units.", units=round(r.units, 1), revenue=round(r.revenue), low=round(r.low), high=round(r.high), days=r.days)
    return out.answer(bool(out.facts))


def today_sales(state, args):
    """Orders taken through the app on one day (today unless given), valued at the prices saved with each order. Cancelled orders are counted apart."""
    out, today = Report(state, OPS), args.day or forecasting.local_today()
    local = LOCAL_DAY
    r = state.conn.exec_driver_sql(f"""SELECT count(DISTINCT o.id) FILTER(WHERE o.status<>'cancelled') AS n,count(DISTINCT o.id) FILTER(WHERE o.status='completed') AS done,
        count(DISTINCT o.id) FILTER(WHERE o.status='cancelled') AS cancelled,coalesce(sum(i.quantity*i.unit_price_paise) FILTER(WHERE o.status<>'cancelled'),0)/100.0 AS value
        FROM orders o LEFT JOIN order_items i ON i.order_id=o.id WHERE {VALID} AND {local}=%s""", (today,)).one()
    last = state.conn.exec_driver_sql(f"SELECT max({local}) FROM orders o WHERE {VALID}").scalar()
    if r.n or r.cancelled:
        out.add("today", "all", f"On {named_day(today)}, {r.n} order{'' if r.n == 1 else 's'} came in, worth INR {number(r.value)}; {r.done} finished and {r.cancelled} cancelled.",
                day=today, orders=r.n, done=r.done, cancelled=r.cancelled, value=r.value)
    else:
        out.add("no_today", "all", f"No orders have been taken on {named_day(today)}." + (f" The last order was on {named_day(last)}." if last else ""), day=today, last=last)
    return out.answer()


def waste(state, args):
    """Stock recorded as thrown away in the last 30 days, and what is held well above its reorder level."""
    out = Report(state, OPS)
    rows = state.conn.exec_driver_sql("""SELECT i.ingredient,i.unit,sum(m.quantity) AS total,string_agg(DISTINCT m.reason,', ') AS reasons FROM inventory_movements m JOIN inventory i ON i.id=m.ingredient_id
        WHERE m.kind='waste' AND m.occurred_at>=now()-interval '30 days' GROUP BY 1,2 ORDER BY 3 DESC,1""").all()
    for r in rows:
        why = (r.reasons or "").replace("_", " ")
        out.add("waste", r.ingredient, f"In the last {WASTE_DAYS} days {number(r.total)} {r.unit} of {r.ingredient} was recorded as thrown away" + (f" ({why})." if why else "."),
                quantity=r.total, unit=r.unit, reasons=why, days=WASTE_DAYS)
    if not rows:
        out.add("no_waste", "all", f"No waste has been recorded in the last {WASTE_DAYS} days.", days=WASTE_DAYS)
    return out.answer()


# tool name: (description, arguments, run); registered in tools.py
REPORTS = {
    "stock": ("Stock on hand for all or named ingredients.", Named, stock),
    "suppliers": ("Recorded suppliers and lead times.", Named, suppliers),
    "recipes": ("Recipe use, portions in stock and recorded preparation time.", Named, recipes),
    "stations": ("Station slots in use and free.", Named, stations),
    "order_queue": ("Order counts, blocked orders and what can start now.", Args, order_queue),
    "staff_cover": ("Availability, configured minimums and recorded shifts.", Cover, staff_cover),
    "opening_hours": ("Opening hours from the restaurant profile.", Args, opening_hours),
    "period_sales": ("Sales totals for a period.", Window, period_sales),
    "sales_trend": ("Sales by day, week, month or weekday.", Trend, sales_trend),
    "product_ranking": ("Best or worst selling products.", Ranking, product_ranking),
    "today_sales": ("Orders and sales taken today, or on one past day.", OneDay, today_sales),
    "waste": ("Stock recorded as thrown away in the last 30 days.", Args, waste),
    "sales_outlook": ("Forecast for coming dates, or why there is none.", Outlook, sales_outlook),
}
