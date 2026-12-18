"""Orders as they really happened (Phase 8): calibration readiness and read-only replay of a past day.

Times come from order_events (saved when staff change an order's status) and order_log (imported). They are never estimated:
an order without a recorded start or finish is left out of every figure that needs one, and counted as left out.
"""
import statistics
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from time import monotonic
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel

from app.forecasting import TIMEZONE
from app.scheduling import shortest_first
from app.simulation import MAX_ORDERS, POLICIES, Arrival, Simulator, LimitReached, Scenario, percentile, simulate
from app.simulation_api import read_snapshot

# Assumed minimums: enough for a median and a spread, not for fine detail. Change them here only.
MIN_TIMED = 30       # timed orders of one dish, or at one station
MIN_DAYS = 14        # different dates with orders, so each weekday appears twice
MIN_DELIVERIES = 10  # deliveries with an order date
MIN_REPLAY = 10      # timed orders in one replayed day
MIN_SHARE = 0.9      # share of the day's uncancelled orders that must be timed
MAX_REPLAY = 200     # the simulator's limit on listed arrivals
REPLAY_SECONDS = 20
STRATEGIES = {"fifo": POLICIES["fifo"], "collaborative": POLICIES["collaborative"], "shortest_first": shortest_first, "replanning": POLICIES["replanning"]}

# created_at is text. A value that is not a full timestamp with an offset is reported by the quality checks and left out here.
VALID = r"(pg_input_is_valid(o.created_at,'timestamptz') AND o.created_at ~ '[0-9](Z|[+-][0-9]{2}(:?[0-9]{2})?)$')"
ORDERS = f"""SELECT 'order '||o.id AS ref,'this system' AS source,o.created_at::timestamptz AS received,
        max(e.occurred_at) FILTER(WHERE e.status='preparing') AS started,max(e.occurred_at) FILTER(WHERE e.status='completed') AS completed,
        max(e.occurred_at) FILTER(WHERE e.status='cancelled') AS cancelled,o.status='cancelled' AS dropped
    FROM orders o LEFT JOIN order_events e ON e.order_id=o.id WHERE {VALID} GROUP BY o.id,o.created_at,o.status
    UNION ALL SELECT 'log '||order_ref,'imported log',min(received_at),min(started_at),min(completed_at),min(cancelled_at),bool_or(cancelled_at IS NOT NULL)
    FROM order_log GROUP BY order_ref"""
LINES = "SELECT 'order '||order_id AS ref,menu_id,quantity FROM order_items UNION ALL SELECT 'log '||order_ref,menu_id,quantity FROM order_log"
USABLE = "started>=received AND completed>started AND NOT dropped"


class Duration(BaseModel):
    """Observed preparation of orders holding only this dish, next to the menu's recorded minutes."""
    dish: str
    timed_orders: int
    recorded_minutes: int
    median_minutes: float | None = None
    p10_minutes: float | None = None
    p90_minutes: float | None = None
    usable: bool


class Need(BaseModel):
    name: str
    status: Literal["available", "partial", "blocked"]
    found: str
    needed: str
    how: str  # what would supply it


class Calibration(BaseModel):
    ready: bool
    summary: str
    needs: list[Need]
    durations: list[Duration]
    orders_by_hour: dict[int, float]  # mean received orders in each local hour, over dates with orders; empty below MIN_DAYS
    lead_days: list[dict]


def calibration(conn, restaurant_id):
    """What the recorded events can support. Every figure is measured; nothing is filled in."""
    q = conn.exec_driver_sql
    demo = restaurant_id == 1
    timed = defaultdict(list)
    for menu, minutes in q(f"""WITH o AS ({ORDERS}),l AS ({LINES}) SELECT min(l.menu_id),extract(epoch FROM o.completed-o.started)::float/60
            FROM o JOIN l USING(ref) WHERE {USABLE} GROUP BY o.ref,o.started,o.completed HAVING count(*)=1"""):
        timed[menu].append(minutes)
    durations, dishes = [], q("SELECT id,name,prep_minutes FROM menu ORDER BY id").all()
    for menu, name, recorded in dishes:
        seen = timed[menu]
        enough = len(seen) >= MIN_TIMED
        durations.append(Duration(dish=name, timed_orders=len(seen), recorded_minutes=recorded, usable=enough, **(dict(
            median_minutes=round(statistics.median(seen), 1), p10_minutes=round(percentile(seen, .1), 1), p90_minutes=round(percentile(seen, .9), 1)) if enough else {})))
    good = sum(d.usable for d in durations)
    days, received = q(f"WITH o AS ({ORDERS}) SELECT count(DISTINCT (received AT TIME ZONE '{TIMEZONE}')::date),count(*) FROM o").one()
    hours = {}
    if days >= MIN_DAYS:
        hours = {int(h): round(n / days, 2) for h, n in q(f"WITH o AS ({ORDERS}) SELECT extract(hour FROM received AT TIME ZONE '{TIMEZONE}'),count(*) FROM o GROUP BY 1 ORDER BY 1")}
    stations = q(f"""WITH o AS ({ORDERS}),l AS ({LINES}) SELECT k.name,count(DISTINCT o.ref) FILTER(WHERE {USABLE}) AS n FROM kitchen_stations k
        LEFT JOIN menu_stations m ON m.station_id=k.id LEFT JOIN l ON l.menu_id=m.menu_id LEFT JOIN o ON o.ref=l.ref GROUP BY k.id,k.name ORDER BY k.id""").all()
    busy = sum(s.n >= MIN_TIMED for s in stations)
    leads = q("""SELECT i.ingredient,count(*) AS deliveries,round(avg(extract(epoch FROM m.occurred_at-m.ordered_at)/86400)::numeric,1)::float AS actual_days,
        (SELECT min(lead_days) FROM inventory_suppliers s WHERE s.ingredient_id=i.id) AS recorded_days
        FROM inventory_movements m JOIN inventory i ON i.id=m.ingredient_id WHERE m.kind='delivery' AND m.ordered_at IS NOT NULL GROUP BY i.id,i.ingredient ORDER BY i.id""").mappings().all()
    delivered = sum(r["deliveries"] for r in leads)

    def status(done, wanted, any_found):
        return "available" if wanted and done >= wanted else "partial" if any_found else "blocked"
    needs = [
        Need(name="Preparation times", status=status(good, len(dishes), any(timed.values())), found=f"{good} of {len(dishes)} dishes have enough timed orders",
             needed=f"{MIN_TIMED} timed single-dish orders for each dish", how="Mark each order preparing when cooking starts and completed when it is ready, or import an order log."),
        Need(name="Order arrivals", status=status(days, MIN_DAYS, received), found=f"{received} orders on {days} dates", needed=f"orders on {MIN_DAYS} different dates",
             how="Enter orders when they are taken, or import an order log."),
        Need(name="Station congestion", status=status(busy, len(stations), any(s.n for s in stations)), found=f"{busy} of {len(stations)} stations have enough timed orders",
             needed=f"{MIN_TIMED} timed orders at each station", how="As for preparation times; every dish also needs a station."),
        Need(name="Supplier delays", status=status(delivered, MIN_DELIVERIES, delivered), found=f"{delivered} deliveries with an order date", needed=f"{MIN_DELIVERIES} deliveries with an order date",
             how="Record deliveries on the Inventory page, with the date they were ordered."),
        Need(name="Staff attendance", status="blocked", found="planned shifts and a current yes/no flag only", needed="who actually worked, by shift",
             how="Not captured by this system. Keep the restaurant's own attendance sheet during a pilot."),
        Need(name="Ingredient shortages over time", status="blocked", found="current stock, recipe use and recorded deliveries and waste", needed="regular stock counts",
             how="Not captured by this system. Note stockouts in the pilot log."),
    ]
    ready = not demo and all(n.status == "available" for n in needs[:3])
    return Calibration(ready=ready, needs=needs, durations=durations, orders_by_hour=hours, lead_days=[dict(r) for r in leads], summary=(
        "Demo restaurant: its orders are synthetic, so they can test the method but cannot calibrate anything real." if demo else
        "Preparation times, arrivals and station use can be calibrated from recorded orders." if ready else
        "Blocked: there are not enough recorded order times to calibrate scheduling. Simulated gains are not evidence about this kitchen."))


# Replay

class Day(BaseModel):
    day: date
    orders: int
    timed: int
    cancelled: int
    eligible: bool
    reason: str = ""


class Outcome(BaseModel):
    strategy: str
    basis: Literal["observed", "simulated"]
    orders: int
    started: int
    mean_wait: float
    p90_wait: float
    max_wait: float
    last_finish: float | None  # minutes after the first order
    hard_violations: int = 0
    fallback_decisions: int = 0


class Replay(BaseModel):
    day: Day
    source: str
    outcomes: list[Outcome]
    notes: list[str]


def replay_days(conn, limit=60):
    out = []
    for r in conn.exec_driver_sql(f"""WITH o AS ({ORDERS}) SELECT (received AT TIME ZONE '{TIMEZONE}')::date AS day,count(*) AS n,count(*) FILTER(WHERE {USABLE}) AS timed,
            count(*) FILTER(WHERE dropped) AS dropped FROM o GROUP BY 1 ORDER BY 1 DESC LIMIT %s""", (limit,)):
        kept = r.n - r.dropped
        reason = ("" if r.timed >= MIN_REPLAY and r.timed >= MIN_SHARE * kept and r.timed <= MAX_REPLAY else f"More than {MAX_REPLAY} orders." if r.timed > MAX_REPLAY
                  else f"{r.timed} of {kept} orders have start and finish times; at least {MIN_REPLAY} and {MIN_SHARE:.0%} are needed.")
        out.append(Day(day=r.day, orders=r.n, timed=r.timed, cancelled=r.dropped, eligible=not reason, reason=reason))
    return out


class Recorded(Simulator):
    """Each order takes the time it really took. Strategies still see only the menu's recorded minutes, as the kitchen does."""
    actual = {}

    def _duration(self, order):
        return self.actual[order]


def replay(snapshot, orders, day, source="recorded orders", until=None):
    """Same orders, arrival times and real durations under each strategy. orders: [(received, started, completed, {menu id: quantity})]."""
    orders = sorted(orders, key=lambda o: o[0])
    first = orders[0][0]

    def after(moment):
        return (moment - first).total_seconds() / 60
    missing = sorted({snapshot["menu"].get(m, str(m)) for *_, lines in orders for m in lines if m not in snapshot["dish_station"]})
    if missing:
        raise HTTPException(409, "Replay needs a kitchen station for: " + ", ".join(missing[:10]) + ".")
    if max(after(o[2]) for o in orders) > 1440 or len(orders) > min(MAX_ORDERS, MAX_REPLAY):
        raise HTTPException(409, "This day is longer or larger than the replay supports.")
    # Time for every order to finish even if one strategy works through them one by one at the end.
    minutes = min(2880, int(max(after(o[2]) for o in orders) + sum((o[2] - o[1]).total_seconds() for o in orders) / 60) + 1)
    scenario = Scenario(minutes=minutes, arrivals=[Arrival(minute=after(o[0]), dishes=o[3]) for o in orders])
    # Past stock levels and attendance are not recorded, so neither limits the replay. Slots are today's recorded slots.
    base = {**snapshot, "pending": {}, "preparing": {}, "minimums": {}, "recipes": {m: {} for m in snapshot["menu"]}}
    # Arrivals are numbered in time order, and the sort is stable, so number n is the n-th order here.
    kind = type("Recorded", (Recorded,), dict(actual={f"new:{n}": max(1, round((o[2] - o[1]).total_seconds())) for n, o in enumerate(orders, 1)}))
    waits = [after(o[1]) - after(o[0]) for o in orders]
    out = [Outcome(strategy="what happened", basis="observed", orders=len(orders), started=len(orders), mean_wait=round(statistics.mean(waits), 2),
                   p90_wait=round(percentile(waits, .9), 2), max_wait=round(max(waits), 2), last_finish=round(max(after(o[2]) for o in orders), 1))]
    for name, decide in STRATEGIES.items():
        run = simulate(base, scenario, name, deadline=until, kind=kind, decide=decide)
        m = run.metrics
        out.append(Outcome(strategy=name, basis="simulated", orders=m.orders, started=m.started, mean_wait=m.mean_wait, p90_wait=m.p90_wait, max_wait=m.max_wait,
                           last_finish=max((e.minute for e in run.timeline if e.kind == "complete"), default=None), hard_violations=m.hard_violations,
                           fallback_decisions=m.fallback_decisions))
    over = peak_over(orders, snapshot)
    return Replay(day=Day(day=day, orders=len(orders), timed=len(orders), cancelled=0, eligible=True), source=source, outcomes=out, notes=[
        "Only the first row was observed. The others are simulated: nobody worked in those orders on that day.",
        "Compare simulated rows with each other. The observed row also contains delays the simulator does not model, such as breaks, missing stock and late status updates.",
        "Strategies see an order when it arrived and the menu's recorded minutes, never its real duration or later orders.",
        "Past stock and attendance are not recorded, so neither limits the simulation. Station slots are today's.",
        *([f"The recorded times overlap more than today's slots allow at {', '.join(over)}. Slots may have changed, or statuses were updated late."] if over else [])])


def peak_over(orders, snapshot):
    """Stations where the observed overlap exceeds the recorded slots."""
    found = []
    for station, (capacity, *_) in snapshot["stations"].items():
        spans = [(s, c) for _, s, c, lines in orders if any(snapshot["dish_station"].get(m) == station for m in lines)]
        if any(sum(a <= s < b for a, b in spans) > capacity for s, _ in spans):
            found.append(station)
    return found


def replay_recorded(conn, restaurant_id, day):
    chosen = next((d for d in replay_days(conn, 5000) if d.day == day), None)
    if chosen is None:
        raise HTTPException(404, "No orders were recorded on that date.")
    if not chosen.eligible:
        raise HTTPException(409, chosen.reason)
    begin = datetime.combine(day, time(), ZoneInfo(TIMEZONE))
    rows = conn.exec_driver_sql(f"""WITH o AS ({ORDERS}),l AS ({LINES}) SELECT o.ref,o.received,o.started,o.completed,jsonb_object_agg(l.menu_id,l.quantity) AS lines
        FROM o JOIN l USING(ref) WHERE {USABLE} AND received>=%s AND received<%s GROUP BY 1,2,3,4 ORDER BY 2,1""", (begin, begin + timedelta(days=1))).all()
    try:
        out = replay(read_snapshot(conn, restaurant_id), [(r.received, r.started, r.completed, {int(m): int(n) for m, n in r.lines.items()}) for r in rows], day,
                     "Synthetic demo orders" if restaurant_id == 1 else "Recorded restaurant orders", monotonic() + REPLAY_SECONDS)
    except LimitReached as exc:
        raise HTTPException(422, str(exc)) from None
    out.day = chosen
    if chosen.timed < chosen.orders - chosen.cancelled:
        out.notes.append(f"{chosen.orders - chosen.cancelled - chosen.timed} orders without full times are left out, so the replayed kitchen is slightly less busy than the real one.")
    if chosen.cancelled:
        out.notes.append(f"{chosen.cancelled} cancelled orders are left out.")
    return out
