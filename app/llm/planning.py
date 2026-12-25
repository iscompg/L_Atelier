"""Deterministic planning rules for agent collaboration (Phase 5C): records, allocation and validation.

Every quantity comes from the restaurant's records. A requirement with no record is reported as unknown
and keeps a plan's feasibility unknown. Nothing here writes, forecasts or calls a model.
"""
import hashlib
import json
from collections import defaultdict
from decimal import Decimal
from itertools import combinations
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app import analytics_service as reports

MAX_WORK = 40
EXACT = 12  # up to this many items, "most orders" is solved exactly
Objective = Literal["oldest_first", "most_orders", "protect_stock"]
OBJECTIVES = {"oldest_first": "Serve the orders that have waited longest first.",
              "most_orders": "Start as many orders as possible.",
              "protect_stock": "Only start work that keeps every ingredient at or above its reorder level."}


class Dish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    menu_id: int
    quantity: int = Field(ge=1, le=1000)


class Work(BaseModel):
    """What to plan, without free text, so a reviewed plan can be recomputed exactly."""
    model_config = ConfigDict(extra="forbid")
    orders: list[int] | None = Field(default=None, max_length=MAX_WORK)  # None: every pending order
    dishes: list[Dish] = Field(default_factory=list, max_length=8)
    objective: Objective = "oldest_first"


class Item(BaseModel):
    """One unit of competing work: a whole pending order, or a divisible request for a dish."""
    id: str
    subject: str
    quantity: int = 1
    divisible: bool = False
    stations: list[str] = Field(default_factory=list)
    uses: dict[str, Decimal] = Field(default_factory=dict)  # ingredient -> amount per unit of quantity
    unknown: list[str] = Field(default_factory=list)
    evidence: list[int] = Field(default_factory=list)


class Check(BaseModel):
    constraint: str
    hardness: Literal["hard", "soft"]
    department: str
    resource: str
    required: str
    limit: str
    status: Literal["satisfied", "violated", "unknown"]


class Start(BaseModel):
    proposal: str
    subject: str
    quantity: int


class Deferral(Start):
    waiting_for: list[str]


class Replenishment(BaseModel):
    proposal: str
    ingredient: str
    quantity: str
    unit: str
    lead_days: int | None


class CandidatePlan(BaseModel):
    key: str
    description: str
    start: list[Start]
    deferred: list[Deferral]
    replenish: list[Replenishment]
    review_cover: list[str]
    checks: list[Check]
    feasibility: Literal["feasible", "infeasible", "unknown"]
    unknowns: list[str]
    fingerprint: str


def number(value):
    return format(Decimal(value).normalize(), "f")


def read_records(conn, restaurant_id):
    """Everything the planner may rely on, read in one snapshot through the tenant's scoped views."""
    q = conn.exec_driver_sql
    pending = defaultdict(dict)
    for order, menu, quantity in q("""SELECT o.id,i.menu_id,sum(i.quantity) FROM orders o JOIN order_items i ON i.order_id=o.id
            WHERE o.status='pending' GROUP BY o.id,i.menu_id ORDER BY o.id,i.menu_id"""):
        pending[order][menu] = int(quantity)
    recipes = defaultdict(dict)
    for menu, ingredient, quantity in q("""SELECT r.menu_id,i.ingredient,r.quantity FROM recipe_quantities r
            JOIN inventory i ON i.id=r.ingredient_id ORDER BY r.menu_id,i.id"""):
        recipes[menu][ingredient] = Decimal(quantity)

    def pairs(sql, *args):
        return {row[0]: row[1] for row in q(sql, args or None)}
    return dict(
        pending=dict(pending), recipes=dict(recipes), menu=pairs("SELECT id,name FROM menu ORDER BY id"),
        dish_station=pairs("SELECT m.menu_id,k.name FROM menu_stations m JOIN kitchen_stations k ON k.id=m.station_id"),
        stations={r["name"]: (int(r["capacity"]), int(r["occupied"]), int(r["remaining"])) for r in reports.kitchen(conn)},
        stock={r.ingredient: (Decimal(r.quantity), Decimal(r.reorder_level), r.unit) for r in
               q("SELECT ingredient,quantity,reorder_level,unit FROM inventory ORDER BY id")},
        lead=pairs("""SELECT i.ingredient,min(s.lead_days) FROM inventory_suppliers s JOIN inventory i ON i.id=s.ingredient_id
                      GROUP BY i.ingredient"""),
        # Minimums come only from the restaurant's own monitoring settings.
        minimums=dict(q("SELECT staffing FROM monitor_config WHERE restaurant_id=%s", (restaurant_id,)).scalar() or {}),
        available=pairs("SELECT role,count(*) FILTER(WHERE available=1) FROM staff GROUP BY role"))


def work_item(records, key, subject, lines, quantity=1, divisible=False):
    """What {menu id: count} needs in station slots and ingredients. Missing records are listed, never guessed."""
    item = Item(id=key, subject=subject, quantity=quantity, divisible=divisible)
    for menu, count in lines.items():
        name, station = records["menu"].get(menu, f"dish {menu}"), records["dish_station"].get(menu)
        if station is None:
            item.unknown.append(f"the station for {name}")
        elif station not in item.stations:
            item.stations.append(station)
        if menu not in records["recipes"]:
            item.unknown.append(f"the recipe for {name}")
        for ingredient, each in records["recipes"].get(menu, {}).items():
            item.uses[ingredient] = item.uses.get(ingredient, Decimal(0)) + each * count
    return item


def usage(items, chosen):
    """Slots and ingredients that the chosen quantities consume together."""
    slots, stock = defaultdict(int), defaultdict(Decimal)
    for item in items:
        quantity = chosen.get(item.id, 0)
        if quantity:
            for station in item.stations:
                slots[station] += 1  # as in order processing: one slot per order at each station it needs
            for ingredient, each in item.uses.items():
                stock[ingredient] += each * quantity
    return slots, stock


def room(records, protect):
    free = {name: s[2] for name, s in records["stations"].items()}
    return free, {name: max(s[0] - s[1], Decimal(0)) if protect else s[0] for name, s in records["stock"].items()}


def fits(records, items, chosen, protect=False):
    free, stock = room(records, protect)
    slots, used = usage(items, chosen)
    return all(n <= free[s] for s, n in slots.items()) and all(n <= stock[i] for i, n in used.items())


def allocate(records, items, objective):
    """Choose quantities that satisfy every hard resource limit together. Ties go to the oldest work."""
    known = [i for i in items if not i.unknown]
    protect = objective == "protect_stock"
    chosen, order = {}, known
    if objective == "most_orders":
        if len(known) <= EXACT:
            # Every known item needs a slot, so no larger set can fit.
            most = min(len(known), sum(max(free, 0) for free in room(records, False)[0].values()))
            for size in range(most, 0, -1):
                best = next((c for c in combinations(known, size) if fits(records, items, {i.id: i.quantity for i in c})), None)
                if best:
                    chosen = {i.id: i.quantity for i in best}
                    break
        else:  # Larger queues: smallest share of the scarcest resource first. Feasible, but not proven maximal.
            free, stock = room(records, False)
            order = sorted(known, key=lambda i: max([Decimal(1) / max(free[s], 1) for s in i.stations]
                                                   + [n * i.quantity / max(stock[g], Decimal("0.001")) for g, n in i.uses.items()]))
    for item in order:
        if item.id in chosen:
            continue
        if fits(records, items, {**chosen, item.id: item.quantity}, protect):
            chosen[item.id] = item.quantity
        elif item.divisible and fits(records, items, {**chosen, item.id: 1}, protect):
            low, high = 1, item.quantity  # largest quantity that still fits
            while high - low > 1:
                middle = (low + high) // 2
                if fits(records, items, {**chosen, item.id: middle}, protect):
                    low = middle
                else:
                    high = middle
            chosen[item.id] = low
    return chosen


def blockers(records, items, chosen, item, protect=False):
    """Stations and ingredients that stop the rest of this item from joining the chosen work."""
    free, stock = room(records, protect)
    slots, used = usage(items, chosen)
    rest = item.quantity - chosen.get(item.id, 0)
    stations = [] if chosen.get(item.id) else [s for s in item.stations if slots[s] + 1 > free[s]]
    return stations, [g for g, each in item.uses.items() if used[g] + each * rest > stock[g]]


METHOD = 2  # stored with a submitted suggestion; 1 (or nothing stored) means it was worked out with `earlier_replenishments`


def to_order(on_hand, level, needed):
    """The one amount to order, everywhere: it covers all open work and leaves the reorder level in stock."""
    return max(level + needed - on_hand, Decimal(0))


def replenishments(records, items, chosen=None, protect=False):
    """What to order for each ingredient. It covers every item, started now or later, so it is the same in every candidate plan."""
    needed = defaultdict(Decimal)
    for item in items:
        for g, each in item.uses.items():
            needed[g] += each * item.quantity
    amounts = {g: to_order(on_hand, level, needed[g]) for g, (on_hand, level, _) in records["stock"].items()}
    return {g: amount for g, amount in amounts.items() if amount}


def earlier_replenishments(records, items, chosen, protect=False):
    """The rule before v0.14.0: open work counted only when it was chosen or waited for that ingredient. Kept to check suggestions submitted then."""
    _, used = usage(items, chosen)
    waiting = defaultdict(Decimal)
    for item in items:
        rest = item.quantity - chosen.get(item.id, 0)
        if rest and not item.unknown:
            for g in blockers(records, items, chosen, item, protect)[1]:
                waiting[g] += item.uses[g] * rest
    gaps = {g: level + waiting[g] - (on_hand - used[g]) for g, (on_hand, level, _) in records["stock"].items()}
    return {g: gap for g, gap in gaps.items() if gap > 0}


def validate(records, items, chosen, needed, silent=()):
    """Check a finished plan against the records, whichever way its quantities were chosen."""
    checks = []
    slots, used = usage(items, chosen)

    def add(constraint, hardness, department, resource, required, limit, ok):
        unknown = ok is None or (department in silent and hardness == "hard")
        checks.append(Check(constraint=constraint, hardness=hardness, department=department, resource=resource, required=str(required),
                            limit=str(limit), status="unknown" if unknown else "satisfied" if ok else "violated"))
    for name, count in slots.items():
        free = records["stations"][name][2]
        add("station capacity", "hard", "kitchen", name, f"{count} slots", f"{free} free", count <= free)
    for name, amount in used.items():
        on_hand, level, unit = records["stock"][name]
        after, extra = on_hand - amount, needed.get(name, Decimal(0))
        add("stock on hand", "hard", "inventory", name, f"{number(amount)} {unit}", f"{number(on_hand)} {unit}", amount <= on_hand)
        add("reorder level", "soft", "inventory", name, f"{number(level)} {unit}",
            f"{number(after)} {unit} left, {number(extra)} {unit} to replenish", after + extra >= level)
    for item in items:
        if chosen.get(item.id) and item.unknown:
            add("recorded requirements", "hard", "kitchen", item.subject, "recipe and station", "not recorded", None)
    if any(chosen.values()):
        for role, minimum in records["minimums"].items():
            have = records["available"].get(role, 0)
            add("configured staffing minimum", "hard", "staff", role, f"{minimum} available", f"{have} available", have >= minimum)
        if not records["minimums"]:
            add("staff needed for this work", "hard", "staff", "all roles", "not recorded", "not recorded", None)
    return checks


def feasibility(checks):
    hard = [c.status for c in checks if c.hardness == "hard"]
    return "infeasible" if "violated" in hard else "unknown" if "unknown" in hard else "feasible"


def build_plan(records, items, chosen, key, description, unknowns=(), silent=(), protect=False, amounts=replenishments):
    needed = amounts(records, items, chosen, protect)
    checks = validate(records, items, chosen, needed, silent)
    deferred = []
    for item in items:
        rest = item.quantity - chosen.get(item.id, 0)
        if rest:
            stations, stock = ([], []) if item.unknown else blockers(records, items, chosen, item, protect)
            waiting = ([f"a free slot at {s}" for s in stations] + [f"replenishment of {g}" for g in stock]
                       + [f"a record of {u}" for u in item.unknown])
            deferred.append(Deferral(proposal=item.id, subject=item.subject, quantity=rest,
                                     waiting_for=waiting or ["a decision on staffing cover"]))
    short = [r for r, m in records["minimums"].items() if records["available"].get(r, 0) < m]
    body = dict(
        key=key, start=[Start(proposal=i.id, subject=i.subject, quantity=chosen[i.id]) for i in items if chosen.get(i.id)],
        deferred=deferred, review_cover=[f"{r}: {records['available'].get(r, 0)} available, minimum {records['minimums'][r]}" for r in short],
        replenish=[Replenishment(proposal=f"replenish:{g}", ingredient=g, quantity=number(n), unit=records["stock"][g][2],
                                 lead_days=records["lead"].get(g)) for g, n in needed.items()],
        checks=checks, feasibility=feasibility(checks),
        unknowns=list(dict.fromkeys([*(f"{c.constraint} ({c.resource})" for c in checks if c.status == "unknown"), *unknowns])))
    # Identifies the plan's content, so a reviewer approves exactly what is recomputed at that moment.
    canonical = json.dumps(body, sort_keys=True, default=lambda m: m.model_dump())
    return CandidatePlan(**body, description=description, fingerprint=hashlib.sha256(canonical.encode()).hexdigest())


def describe(plan):
    """Plain summary used in replies and review records."""
    def name(x):
        return x.subject + (f" x {x.quantity}" if x.proposal.startswith("dish:") else "")
    text = "Start " + (", ".join(map(name, plan.start)) or "nothing") + "."
    if plan.deferred:
        text += " Hold " + "; ".join(f"{name(d)} (waiting for {', '.join(d.waiting_for)})" for d in plan.deferred) + "."
    if plan.replenish:
        text += " Review replenishing " + ", ".join(f"{x.quantity} {x.unit} {x.ingredient}" for x in plan.replenish) + "."
    if plan.review_cover:
        text += " Review staffing for " + "; ".join(plan.review_cover) + "."
    text += f" Feasibility: {plan.feasibility}."
    return text + (" Unknown: " + "; ".join(plan.unknowns) + "." if plan.unknowns else "")
