"""Snapshots, scenario presets and endpoints for the digital twin (Phase 6B). Reads records; writes nothing."""
import hashlib
import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from time import monotonic, perf_counter
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.llm.planning import number, read_records
from app.simulation import (DESCRIPTIONS, MAX_ORDERS, Assumption, LimitReached, Metrics, Policy, Run, Scenario, ScenarioError, StaffChange,
                            simulate)

RUN_SECONDS = 20
MAX_SEEDS = 10
MAX_ROWS = 2000
Preset = Literal["current", "normal", "low_demand", "peak_demand", "ingredient_out", "supplier_delay", "inventory_shortage", "kitchen_bottleneck", "staffing_shortage", "combined"]
NORMAL_RATE = 10  # new orders an hour in an ordinary period: an assumption, because no arrival rate is recorded
PRESETS = {"current": "The recorded queue only, with no new orders.",
           "normal": "Synthetic: 10 new orders an hour.",
           "low_demand": "Synthetic: 5 new orders an hour, half of the assumed normal 10.", "peak_demand": "Synthetic: 30 new orders an hour.",
           "ingredient_out": "Synthetic: 10 new orders an hour and none of one ingredient; the ingredient lowest against its reorder level when none is named.",
           "supplier_delay": "Synthetic: 10 new orders an hour and no delivery during the period, so recorded stock has to last.",
           "inventory_shortage": "Synthetic: 10 new orders an hour and a quarter of recorded stock.",
           "kitchen_bottleneck": "Synthetic: 15 new orders an hour and half the recorded slots, at least one per station, or the slots given for a named station.",
           "staffing_shortage": "Synthetic: 10 new orders an hour; every role with a minimum is one person short for 45 minutes.",
           "combined": "Synthetic: 30 new orders an hour, half the slots, 40% of stock and the staffing gap."}


def read_snapshot(conn, restaurant_id):
    """Copy everything a run needs through the tenant's scoped views, in the caller's read-only transaction."""
    q = conn.exec_driver_sql
    size = q("SELECT (SELECT count(*) FROM orders WHERE status IN ('pending','preparing')),(SELECT count(*) FROM menu),"
             "(SELECT count(*) FROM inventory),(SELECT count(*) FROM staff)").one()
    if size[0] > MAX_ORDERS or max(size[1:]) > MAX_ROWS:
        raise HTTPException(422, "This restaurant has more active records than the simulator supports.")
    records = read_records(conn, restaurant_id)
    preparing = defaultdict(dict)
    for order, menu, quantity in q("""SELECT o.id,i.menu_id,sum(i.quantity) FROM orders o JOIN order_items i ON i.order_id=o.id
            WHERE o.status='preparing' GROUP BY o.id,i.menu_id ORDER BY o.id,i.menu_id"""):
        preparing[order][menu] = int(quantity)
    return {**records, "preparing": dict(preparing), "minutes": {r[0]: r[1] for r in q("SELECT id,prep_minutes FROM menu ORDER BY id")},
            "shifts": [(r.role, r.starts_at.astimezone(timezone.utc).isoformat(), r.ends_at.astimezone(timezone.utc).isoformat()) for r in q(
                """SELECT s.role,h.starts_at,h.ends_at FROM staff s JOIN staff_shifts h ON h.staff_id=s.id WHERE s.available=1
                   ORDER BY h.starts_at,s.id""")]}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def apply_preset(snapshot, preset, base=None):
    """Fixed synthetic assumptions, scaled from the recorded state. An order rate given in the scenario is kept, including zero."""
    s = base or Scenario()
    if preset == "current":  # no new orders either way, so both spellings are the same run
        return s if s.arrivals_per_hour else s.model_copy(update={"arrivals_per_hour": None})
    rate = {"low_demand": NORMAL_RATE / 2, "peak_demand": 30, "combined": 30, "kitchen_bottleneck": 15}.get(preset, NORMAL_RATE)
    change = dict(arrivals_per_hour=rate if s.arrivals_per_hour is None else s.arrivals_per_hour, max_quantity=s.max_quantity if s.max_quantity > 1 else 3)
    if preset == "ingredient_out" and not s.stock and snapshot["stock"]:
        lowest = min(snapshot["stock"], key=lambda g: (snapshot["stock"][g][0] / snapshot["stock"][g][1] if snapshot["stock"][g][1] else Decimal(10 ** 9), g))
        change["stock"] = {lowest: Decimal(0)}
    if preset in ("inventory_shortage", "combined"):
        change["stock_factor"] = Decimal("0.4" if preset == "combined" else "0.25")
    if preset in ("kitchen_bottleneck", "combined"):
        change["capacity"] = s.capacity if preset == "kitchen_bottleneck" and s.capacity else {n: max(c[0] // 2, 1) for n, c in snapshot["stations"].items()}
    if preset in ("staffing_shortage", "combined"):
        if not snapshot["minimums"] and preset == "staffing_shortage":
            raise ScenarioError("No staffing minimum is configured, so a staffing shortage cannot be simulated. Set one on the Alerts & Approvals page.")
        known = {r: m for r, m in snapshot["minimums"].items() if r in snapshot["available"]}
        change["staff"] = [x for r, m in known.items() for x in (StaffChange(role=r, available=min(m - 1, snapshot["available"][r])),
                           StaffChange(role=r, available=max(m, snapshot["available"][r]), minute=45))]
    return s.model_copy(update=change)


def assumptions(snapshot, s):
    """What the run took from records and what it assumed."""
    out = []

    def add(origin, name, value):
        out.append(Assumption(name=name, value=value, origin=origin))
    add("recorded", "Waiting orders", str(len(snapshot["pending"])))
    add("recorded", "Orders in preparation", str(len(snapshot["preparing"])))
    add("recorded", "Stock, slots, recipes and preparation minutes", f"{len(snapshot['recipes'])} of {len(snapshot['menu'])} dishes have a recipe")
    add("assumed", "Preparation time", "an order takes as long as its slowest dish" + (
        ", whatever the number of portions" if s.preparation_time == "per_order" else ", counting every portion"))
    add("assumed", "Simulated period", f"{s.minutes} minutes; opening hours are not applied")
    if snapshot["preparing"]:
        add("assumed", "Orders already in preparation", "start times are not recorded; these orders " + (
            "keep their slots for the whole run" if s.running_share_left is None
            else f"need {s.running_share_left:.0%} of their recorded preparation time") + " and use no further stock")
    new = [f"{len(s.arrivals)} listed"] if s.arrivals else []
    if s.arrivals_per_hour:
        new.append(f"{s.arrivals_per_hour:g} an hour at random, one dish each, 1 to {s.max_quantity} portions, "
                   + ("with the given dish shares" if s.dish_mix else "all dishes equally likely"))
    add("assumed", "New orders", "; ".join(new) or "none")
    if s.stock_factor != 1:
        add("assumed", "Starting stock", f"{number(s.stock_factor * 100)}% of the recorded amount")
    for g, q in s.stock.items():
        add("assumed", f"Starting stock of {g}", f"{number(q)} {snapshot['stock'][g][2]}")
    for n, c in s.capacity.items():
        add("assumed", f"Slots at {n}", f"{c}; {snapshot['stations'][n][0]} recorded")
    for d in s.deliveries:
        when = f"after {d.minute:g} minutes" if d.minute is not None else f"after the recorded lead time of {snapshot['lead'][d.ingredient]} days"
        add("assumed", f"Delivery of {d.ingredient}", f"{number(d.quantity)} {snapshot['stock'][d.ingredient][2]} {when}")
    if snapshot["minimums"]:
        add("recorded", "Staffing minimums", ", ".join(f"{r} {m}" for r, m in snapshot["minimums"].items()) + "; no order starts below them")
        add("assumed", "Staff on duty", f"recorded shifts from {s.start_at}" if s.follow_shifts else "recorded availability holds for the whole run")
    for c in s.staff:
        add("assumed", f"Available {c.role}", f"{c.available} from minute {c.minute:g}")
    return out


def unsupported(snapshot):
    """Parts of a real kitchen the records cannot describe."""
    out = ["Staff speed, skills, travel and breaks are not modelled.", "Cancellations and changes to orders are not modelled.",
           "Waiting time before the snapshot is not counted."]
    if not snapshot["minimums"]:
        out.insert(0, "No staffing minimum is configured, so staffing does not limit the run.")
    missing = [n for m, n in snapshot["menu"].items() if m not in snapshot["recipes"] or m not in snapshot["dish_station"]]
    if missing:
        out.insert(0, "Orders for these dishes cannot start because a recipe or station is not recorded: " + ", ".join(missing) + ".")
    return out


class Spread(BaseModel):
    mean: float
    sd: float
    low: float
    high: float


def spread(values):
    return Spread(mean=round(statistics.mean(values), 2), sd=round(statistics.stdev(values), 2) if len(values) > 1 else 0,
                  low=min(values), high=max(values))


def summary(runs):
    """Mean and variability of each metric over the seeds that produced it."""
    out = {}
    for name in Metrics.model_fields:
        values = [v for r in runs if (v := getattr(r.metrics, name)) is not None]
        out[name] = spread(values) if values else None
    return out


class PolicyResult(BaseModel):
    policy: Policy
    description: str
    summary: dict[str, Spread | None]
    runs: list[Metrics]


Seeds = Annotated[list[Annotated[int, Field(ge=0, le=2 ** 31)]], Field(min_length=1, max_length=MAX_SEEDS)]


class SimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preset: Preset = "current"
    scenario: Scenario = Field(default_factory=Scenario)  # a preset replaces the stock, slot and staff fields it sets
    policies: list[Policy] = Field(default_factory=lambda: list(DESCRIPTIONS), min_length=1, max_length=len(DESCRIPTIONS))
    seeds: Seeds = [1, 2, 3, 4, 5]


class SimulationAnswer(BaseModel):
    preset: Preset
    synthetic: bool
    snapshot_fingerprint: str
    scenario: Scenario
    scenario_hash: str
    seeds: list[int]
    assumptions: list[Assumption]
    unsupported: list[str]
    results: list[PolicyResult]
    examples: list[Run]  # each policy's full run for the first seed
    elapsed_ms: float


def plan_seeds(scenario, seeds):
    """Without random arrivals every seed gives the same run."""
    return list(dict.fromkeys(seeds)) if scenario.arrivals_per_hour else seeds[:1]


router = APIRouter(prefix="/simulation", tags=["Digital twin"])


class SnapshotView(BaseModel):
    fingerprint: str
    read_at: datetime
    source: str
    pending: dict[int, dict[str, int]]
    preparing: dict[int, dict[str, int]]
    stations: list[dict]
    stock: list[dict]
    dishes: list[dict]
    staffing: list[dict]
    unsupported: list[str]
    presets: dict[str, str]


@router.get("/snapshot", response_model=SnapshotView)
def snapshot_view(request: Request):
    r = read_snapshot(request.state.conn, request.state.restaurant_id)

    def named(orders):
        return {o: {r["menu"][m]: q for m, q in lines.items()} for o, lines in orders.items()}
    return SnapshotView(fingerprint=digest(r), read_at=datetime.now(timezone.utc), pending=named(r["pending"]), preparing=named(r["preparing"]),
        source="Synthetic demo" if request.state.restaurant_id == 1 else "Restaurant operations",
        stations=[dict(station=n, capacity=c, occupied=o) for n, (c, o, _) in r["stations"].items()],
        stock=[dict(ingredient=g, quantity=number(q), unit=u, reorder_level=number(level), lead_days=r["lead"].get(g)) for g, (q, level, u) in r["stock"].items()],
        dishes=[dict(id=m, dish=n, preparation_minutes=r["minutes"][m], station=r["dish_station"].get(m), recipe_recorded=m in r["recipes"])
                for m, n in r["menu"].items()],
        staffing=[dict(role=role, available=n, minimum=r["minimums"].get(role)) for role, n in r["available"].items()],
        unsupported=unsupported(r), presets=PRESETS)


RATES = (5, 10, 15, 20, 30, 45)  # new orders an hour tried by the capacity check


class CapacityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minutes: int = Field(default=120, ge=30, le=480)
    policy: Policy = "fifo"
    full_team: bool = True  # assume the minimum team the restaurant set, because below it no order starts at any rate


class Load(BaseModel):
    rate: int
    orders: float
    completed: float
    mean_wait: float | None
    copes: bool


class Capacity(BaseModel):
    """How many orders an hour the kitchen keeps up with, from the same simulator as /run, one run set per rate."""
    minutes: int
    policy: Policy
    runs: int
    snapshot_fingerprint: str
    loads: list[Load]
    keeps_up_to: int | None  # the highest tried rate at which it, and every lower one, copes
    falls_behind_at: int | None
    held_by: list[str]  # what the orders that never started at that rate were waiting for, most frequent first
    assumed_team: list[str]
    assumptions: list[str]


def copes(orders, completed, wait):
    """A plain reading of the averages, not a target the restaurant set: three quarters finished and a short wait. The web app uses the same one."""
    return completed >= .75 * orders and (wait or 0) < 15


@router.post("/capacity", response_model=Capacity)
def capacity(body: CapacityRequest, request: Request):
    deadline, seeds = monotonic() + RUN_SECONDS, [1, 2, 3, 4, 5]
    snapshot = read_snapshot(request.state.conn, request.state.restaurant_id)
    short = {r: m for r, m in snapshot["minimums"].items() if snapshot["available"].get(r, 0) < m} if body.full_team else {}
    loads, held = [], Counter()
    try:
        for rate in RATES:
            # The same "normal" assumptions as a run from the Restaurant Simulator page, so both give one answer for one rate.
            scenario = apply_preset(snapshot, "normal", Scenario(minutes=body.minutes, arrivals_per_hour=rate, staff=[StaffChange(role=r, available=m) for r, m in short.items()]))
            runs = [simulate(snapshot, scenario, body.policy, seed, deadline) for seed in seeds]
            s = summary(runs)
            orders, done, wait = s["orders"].mean, s["completed"].mean, s["mean_wait"].mean if s["mean_wait"] else None
            loads.append(Load(rate=rate, orders=orders, completed=done, mean_wait=wait, copes=copes(orders, done, wait)))
            if not loads[-1].copes and not held:
                held = Counter(w for r in runs for u in r.unserved for w in u.waiting_for if not w.startswith("the policy"))
    except (ScenarioError, LimitReached) as exc:
        raise HTTPException(422, str(exc)) from None
    first = next((n for n, x in enumerate(loads) if not x.copes), None)
    return Capacity(minutes=body.minutes, policy=body.policy, runs=len(seeds), snapshot_fingerprint=digest(snapshot), loads=loads,
        keeps_up_to=loads[-1].rate if first is None else loads[first - 1].rate if first else None, falls_behind_at=None if first is None else loads[first].rate,
        held_by=[w for w, _ in held.most_common(3)], assumed_team=[f"{r}: {m}" for r, m in short.items()],
        assumptions=["Orders arrive at random, each for one to three portions of one dish, and every dish is equally likely.", "The orders that are open now are included.",
                     "No delivery arrives during the service.", "Keeping up means that at least three quarters of the orders are finished and the average wait to start stays under 15 minutes."])


@router.post("/run", response_model=SimulationAnswer)
def run(body: SimulationRequest, request: Request):
    began, deadline = perf_counter(), monotonic() + RUN_SECONDS
    snapshot = read_snapshot(request.state.conn, request.state.restaurant_id)
    try:
        scenario = apply_preset(snapshot, body.preset, body.scenario)
        if scenario.follow_shifts and scenario.start_at is None:
            scenario = scenario.model_copy(update={"start_at": datetime.now(timezone.utc)})
        seeds, results, examples = plan_seeds(scenario, body.seeds), [], []
        for policy in dict.fromkeys(body.policies):
            runs = [simulate(snapshot, scenario, policy, seed, deadline) for seed in seeds]
            examples.append(runs[0])
            results.append(PolicyResult(policy=policy, description=DESCRIPTIONS[policy], summary=summary(runs), runs=[r.metrics for r in runs]))
    except (ScenarioError, LimitReached) as exc:
        raise HTTPException(422, str(exc)) from None
    return SimulationAnswer(preset=body.preset, synthetic=scenario != Scenario(minutes=scenario.minutes), snapshot_fingerprint=digest(snapshot),
        scenario=scenario, scenario_hash=digest(scenario.model_dump(mode="json")), seeds=seeds, assumptions=assumptions(snapshot, scenario),
        unsupported=unsupported(snapshot), results=results, examples=examples, elapsed_ms=round((perf_counter() - began) * 1000, 1))
