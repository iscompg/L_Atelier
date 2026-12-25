"""Discrete-event simulation of one restaurant's kitchen (Phase 6B). Works on a copied snapshot and never opens a database.

Simulator is the reusable environment: reset, observe, startable, apply (start one order), advance (next event time).
Policies only choose which pending orders to start. Every start is validated here with the rules in planning.py.

Rules taken from the live system: an order holds one slot at each station it needs until the whole order is completed, and
its ingredients are deducted when preparation starts. Everything the restaurant does not record is a Scenario field.
"""
import heapq
import math
import random
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from itertools import count
from time import monotonic
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.llm.planning import allocate, blockers, fits, number, usage, work_item
from app.scheduling import replanning

MAX_MINUTES = 2880
MAX_ORDERS = 500
MAX_EVENTS = 5000
DECISION_QUEUE = 40  # oldest waiting orders a planning policy compares at once, as in agent collaboration
# Events at the same second are processed in this order, then in order of creation; decisions follow all of them.
COMPLETE, DELIVER, STAFF, ARRIVE = range(4)
Name = Annotated[str, Field(min_length=1, max_length=200)]
Amount = Annotated[Decimal, Field(ge=0, le=10 ** 9)]
Policy = Literal["fifo", "feasible_first", "collaborative", "collaborative_protect_stock", "replanning"]


class LimitReached(Exception):
    """The run needs more events or time than allowed."""


class Infeasible(Exception):
    """An order cannot start now; the message gives the reasons."""


class ScenarioError(ValueError):
    """The scenario names something the restaurant does not have, or is too large."""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Arrival(Strict):
    minute: float = Field(ge=0, le=MAX_MINUTES)
    dishes: dict[int, Annotated[int, Field(ge=1, le=100)]] = Field(min_length=1, max_length=20)


class Delivery(Strict):
    ingredient: Name
    quantity: Decimal = Field(gt=0, le=10 ** 9)
    minute: float | None = Field(default=None, ge=0, le=10 ** 6)  # None: the shortest supplier lead time on record


class StaffChange(Strict):
    role: Name
    available: int = Field(ge=0, le=1000)
    minute: float = Field(default=0, ge=0, le=MAX_MINUTES)


class Scenario(Strict):
    """Assumptions. Defaults add nothing to the recorded state except the two timing rules."""
    minutes: int = Field(default=120, ge=1, le=MAX_MINUTES)
    arrivals: list[Arrival] = Field(default_factory=list, max_length=200)
    # Poisson; nothing on record supports a rate. None is "not given", so a preset fills in its own; 0 is "no new orders" and is kept.
    arrivals_per_hour: float | None = Field(default=None, ge=0, le=240)
    dish_mix: dict[int, Annotated[float, Field(gt=0, le=1000)]] = Field(default_factory=dict, max_length=200)  # empty: equal shares
    max_quantity: int = Field(default=1, ge=1, le=20)  # portions per arriving order, uniform from 1
    preparation_time: Literal["per_order", "per_portion"] = "per_order"
    running_share_left: float | None = Field(default=1, ge=0, le=1)  # None: running orders never finish
    deliveries: list[Delivery] = Field(default_factory=list, max_length=20)
    stock: dict[Name, Amount] = Field(default_factory=dict, max_length=200)
    stock_factor: Decimal = Field(default=Decimal(1), ge=0, le=100)
    capacity: dict[Name, Annotated[int, Field(ge=0, le=100)]] = Field(default_factory=dict, max_length=100)
    staff: list[StaffChange] = Field(default_factory=list, max_length=50)
    follow_shifts: bool = False  # count available staff only while a recorded shift covers the clock
    start_at: AwareDatetime | None = None


class Assumption(BaseModel):
    name: str
    value: str
    origin: Literal["recorded", "assumed"]


class Event(BaseModel):
    minute: float
    kind: Literal["arrival", "start", "complete", "delivery", "staff"]
    subject: str
    detail: str = ""


class QueuePoint(BaseModel):
    minute: float
    waiting: int
    preparing: int


class StationUse(BaseModel):
    station: str
    capacity: int
    utilization_percent: float | None


class StockUse(BaseModel):
    ingredient: str
    unit: str
    start: str
    delivered: str
    used: str
    end: str
    reorder_level: str
    below_reorder_level: bool


class Unserved(BaseModel):
    order: str
    waiting_for: list[str]
    blocked: bool  # by stock, staffing or a missing record rather than by a busy station


class Metrics(BaseModel):
    orders: int
    completed: int
    started: int
    running_completed: int  # orders already in preparation in the snapshot
    throughput_per_hour: float
    mean_wait: float | None  # minutes; an order that never started counts its wait up to the end
    p50_wait: float | None
    p90_wait: float | None
    mean_completion: float | None  # minutes from arrival, completed orders only
    max_wait: float | None = None  # the longest wait of any order, minutes
    waiting_at_end: int
    blocked_at_end: int
    shortage_ingredients: int  # ingredients that stopped a start at any time
    below_reorder: int
    kitchen_utilization: float | None
    hard_violations: int
    fallback_decisions: int = 0  # replanning decisions that ran out of search budget and used shortest first


class Run(BaseModel):
    policy: str
    seed: int
    metrics: Metrics
    timeline: list[Event]
    queue: list[QueuePoint]
    stations: list[StationUse]
    stock: list[StockUse]
    unserved: list[Unserved]
    violations: list[str]


def seconds(minutes):
    return round(minutes * 60)


def check(snapshot, s):
    """Reject names that are not in the snapshot and sizes beyond the limits."""
    for label, names, known in (("ingredient", [*s.stock, *(d.ingredient for d in s.deliveries)], snapshot["stock"]),
                                ("station", s.capacity, snapshot["stations"]), ("role", [c.role for c in s.staff], snapshot["available"]),
                                ("dish", [*s.dish_mix, *(m for a in s.arrivals for m in a.dishes)], snapshot["menu"])):
        unknown = [str(n) for n in names if n not in known]
        if unknown:
            raise ScenarioError(f"Unknown {label}: {', '.join(unknown[:5])}.")
    for d in s.deliveries:
        if d.minute is None and snapshot["lead"].get(d.ingredient) is None:
            raise ScenarioError(f"No supplier lead time is recorded for {d.ingredient}. Give a delivery time.")
    if len(snapshot["pending"]) + len(s.arrivals) + (s.arrivals_per_hour or 0) * s.minutes / 60 > MAX_ORDERS:
        raise ScenarioError(f"The scenario exceeds {MAX_ORDERS} orders.")
    if s.follow_shifts and s.start_at is None:
        raise ScenarioError("Following shifts needs a start time.")


class Simulator:
    def __init__(self, snapshot, scenario, deadline=None):
        check(snapshot, scenario)
        self.base, self.scenario, self.deadline = snapshot, scenario, deadline
        self.end = seconds(scenario.minutes)

    # Environment interface

    def reset(self, seed=0):
        base, s = self.base, self.scenario
        self.clock, self.events, self.sequence, self.handled = 0, [], count(), 0
        self.capacity = {n: s.capacity.get(n, c[0]) for n, c in base["stations"].items()}
        self.busy = defaultdict(int)
        self.stock = {g: s.stock.get(g, v[0] * s.stock_factor) for g, v in base["stock"].items()}
        self.start_stock = dict(self.stock)
        self.delivered, self.used, self.due = defaultdict(Decimal), defaultdict(Decimal), defaultdict(Decimal)
        self.orders, self.waiting, self.preparing = {}, {}, set()
        self.timeline, self.queue, self.busy_time, self.shortages = [], [], defaultdict(int), set()
        self.headcount = dict(base["available"])
        self._staff()
        for order, lines in base["preparing"].items():  # Already charged for stock when they started.
            item = work_item(base, f"order:{order}", f"Order {order}", lines)
            self.orders[item.id] = dict(item=item, lines=lines, arrived=None, started=None, finished=None)
            self.preparing.add(item.id)
            for station in item.stations:
                self.busy[station] += 1
            if s.running_share_left is not None:
                self._push(round(self._length(lines) * s.running_share_left), COMPLETE, item.id)
        for order, lines in sorted(base["pending"].items()):  # Order numbers follow arrival.
            self._arrive(f"order:{order}", f"Order {order}", lines, 0, log=False)
        for n, (at, lines) in enumerate(self._arrivals(seed), 1):
            self._push(at, ARRIVE, (f"new:{n}", f"New order {n}", lines))
        for d in s.deliveries:
            at = seconds(d.minute if d.minute is not None else base["lead"][d.ingredient] * 1440)
            if at < self.end:
                self.due[d.ingredient] += d.quantity
                self._push(at, DELIVER, (d.ingredient, d.quantity))
        self._drain()  # events at the start, such as a staffing change at minute 0
        self._mark()
        return self.observe()

    def observe(self):
        """Plain state for a policy or a learning agent. Contains nothing about future arrivals."""
        return dict(minute=self.clock / 60, minutes_left=(self.end - self.clock) / 60, staffed=self.staffed(),
            stations={n: dict(capacity=c, busy=self.busy[n]) for n, c in self.capacity.items()},
            stock={g: str(q) for g, q in self.stock.items()}, preparing=sorted(self.preparing),
            waiting=[dict(id=i.id, stations=list(i.stations), uses={g: str(q) for g, q in i.uses.items()}, recorded=not i.unknown,
                          waited=(self.clock - self.orders[i.id]["arrived"]) / 60) for i in self.waiting.values()])

    def startable(self):
        """Valid actions now."""
        return [i for i in self.waiting if not self.obstacles(i)]

    def apply(self, order):
        """Start one waiting order: check every limit, take its slots and deduct its stock."""
        if order not in self.waiting:
            raise Infeasible(f"{order}: not waiting")
        reasons = self.obstacles(order)
        if reasons:
            raise Infeasible(f"{order}: {', '.join(reasons)}")
        item, record = self.waiting.pop(order), self.orders[order]
        for station in item.stations:
            self.busy[station] += 1
        for ingredient, quantity in item.uses.items():
            self.stock[ingredient] -= quantity
            self.used[ingredient] += quantity
        record["started"] = self.clock
        self.preparing.add(order)
        self._push(self.clock + self._duration(order), COMPLETE, order)
        self._log("start", item.subject, ", ".join(item.stations))
        self._mark()

    def advance(self):
        """Move to the next event time and process everything due then. False when the run is over."""
        step = min(self.events[0][0] if self.events else self.end, self.end)
        for station in self.capacity:
            self.busy_time[station] += self.busy[station] * (step - self.clock)
        self.clock = step
        over = step >= self.end
        if over:  # Work finishing exactly at the end counts; nothing else happens then.
            self.events = sorted(e for e in self.events if e[1] == COMPLETE)
        self._drain()
        self._mark()
        return not over

    # Rules

    def records(self):
        """Current state in the form the planning rules use."""
        return {**self.base, "stations": {n: (c, self.busy[n], max(c - self.busy[n], 0)) for n, c in self.capacity.items()},
                "stock": {g: (q, *self.base["stock"][g][1:]) for g, q in self.stock.items()}}

    def staffed(self):
        return all(self.headcount.get(r, 0) >= m for r, m in self.base["minimums"].items())

    def obstacles(self, order):
        item = self.waiting[order]
        if item.unknown:
            return [f"a record of {u}" for u in item.unknown]
        stations, stock = blockers(self.records(), [item], {}, item)
        return ([f"a free slot at {x}" for x in stations] + [f"stock of {g}" for g in stock]
                + ([] if self.staffed() else ["the staffing minimum"]))

    def hopeless(self, item, reserved):
        """True when no remaining event can let this order start, given the stock already reserved at this moment."""
        return (bool(item.unknown) or any(q > self.stock[g] - reserved.get(g, 0) + self.due[g] for g, q in item.uses.items())
                or any(not self.capacity[x] for x in item.stations))

    def _length(self, lines):
        portions = self.scenario.preparation_time == "per_portion"
        return max(60 * self.base["minutes"][m] * (q if portions else 1) for m, q in lines.items())

    def _duration(self, order):
        """Seconds a started order really takes. Equal to the estimate here; a replay of past orders uses what was recorded."""
        return self._length(self.orders[order]["lines"])

    def _arrivals(self, seed):
        """Generated before the run from the seed alone, so every policy and alternative meets the same customers."""
        s, rng = self.scenario, random.Random(seed)
        out = [(seconds(a.minute), dict(a.dishes)) for a in s.arrivals]
        mix = s.dish_mix or {m: 1 for m in self.base["menu"] if m in self.base["recipes"] and m in self.base["dish_station"]}
        dishes, at = sorted(mix), 0.0
        while s.arrivals_per_hour and mix and len(out) + len(self.base["pending"]) < MAX_ORDERS:
            at += rng.expovariate(s.arrivals_per_hour / 3600)
            if at >= self.end:
                break
            out.append((round(at), {rng.choices(dishes, [mix[m] for m in dishes])[0]: rng.randint(1, s.max_quantity)}))
        return sorted(out, key=lambda a: a[0])

    def _staff(self):
        s = self.scenario
        if s.follow_shifts:
            shifts = [(role, *((datetime.fromisoformat(x) - s.start_at).total_seconds() for x in (a, b))) for role, a, b in self.base["shifts"]]

            def on_shift(at):
                roles = dict.fromkeys(self.base["available"], 0)
                for role, begin, finish in shifts:
                    roles[role] += begin <= at < finish
                return roles
            self.headcount = on_shift(0)
            for at in sorted({e for _, a, b in shifts for x in (a, b) if 0 < (e := math.ceil(x)) < self.end}):
                self._push(at, STAFF, on_shift(at))
        for change in s.staff:  # An explicit change holds until a later change or shift edge.
            self._push(seconds(change.minute), STAFF, {change.role: change.available})

    def _push(self, at, kind, data):
        heapq.heappush(self.events, (at, kind, next(self.sequence), data))

    def _arrive(self, key, subject, lines, at, log=True):
        item = work_item(self.base, key, subject, lines)
        self.orders[key] = dict(item=item, lines=lines, arrived=at, started=None, finished=None)
        self.waiting[key] = item
        if log:
            self._log("arrival", subject, ", ".join(f"{q} x {self.base['menu'][m]}" for m, q in lines.items()))

    def _drain(self):
        while self.events and self.events[0][0] <= self.clock:
            _, kind, _, data = heapq.heappop(self.events)
            self.handled += 1
            if self.handled > MAX_EVENTS:
                raise LimitReached("The simulation reached its event limit. Use a shorter or smaller scenario.")
            if kind == COMPLETE:
                record = self.orders[data]
                record["finished"] = self.clock
                self.preparing.discard(data)
                for station in record["item"].stations:
                    self.busy[station] -= 1
                self._log("complete", record["item"].subject)
            elif kind == DELIVER:
                ingredient, quantity = data
                self.stock[ingredient] += quantity
                self.delivered[ingredient] += quantity
                self.due[ingredient] -= quantity
                self._log("delivery", ingredient, f"{number(quantity)} {self.base['stock'][ingredient][2]}")
            elif kind == STAFF:
                self.headcount.update(data)
                self._log("staff", ", ".join(f"{r}: {n} available" for r, n in data.items()))
            else:
                self._arrive(*data, at=self.clock)

    def _log(self, kind, subject, detail=""):
        self.timeline.append(Event(minute=round(self.clock / 60, 2), kind=kind, subject=subject, detail=detail))

    def _mark(self):
        point = QueuePoint(minute=round(self.clock / 60, 2), waiting=len(self.waiting), preparing=len(self.preparing))
        if self.queue and self.queue[-1].minute == point.minute:
            self.queue[-1] = point
        else:
            self.queue.append(point)


# Policies return the waiting orders to start now, in order.

def in_order(sim, stop_at_first):
    if not sim.staffed():
        return []
    records, items, chosen = sim.records(), list(sim.waiting.values()), {}
    for item in items:
        if not item.unknown and fits(records, items, {**chosen, item.id: 1}):
            chosen[item.id] = 1
        elif stop_at_first and not sim.hopeless(item, usage(items, chosen)[1]):
            break  # Later orders wait behind the oldest one that can still be served.
    return list(chosen)


def collaborative(objective):
    """The allocation rules that agent collaboration uses, applied again after every event."""
    def decide(sim):
        if not sim.staffed():
            return []
        records = sim.records()
        # An order that cannot start alone cannot be part of any set that starts now.
        items = [i for i in list(sim.waiting.values())[:DECISION_QUEUE] if not i.unknown and fits(records, [i], {i.id: 1})]
        chosen = allocate(records, items, objective)
        return [i.id for i in items if chosen.get(i.id)]
    return decide


POLICIES = {"fifo": lambda sim: in_order(sim, True), "feasible_first": lambda sim: in_order(sim, False),
            "collaborative": collaborative("most_orders"), "collaborative_protect_stock": collaborative("protect_stock"), "replanning": replanning}
DESCRIPTIONS = {"fifo": "Start orders strictly by arrival. Later orders wait behind the oldest order that can still be served.",
                "feasible_first": "Start the oldest order that fits, and let it pass orders that cannot start yet.",
                "collaborative": "Agent collaboration rules: start as many orders as possible at each moment.",
                "collaborative_protect_stock": "Agent collaboration rules: only start work that keeps stock at or above reorder levels.",
                "replanning": "At every event, plan the visible queue to shorten waiting overall, assuming no more orders arrive and recorded preparation "
                              "times are right. Short orders tend to go first, so a long order can wait longer than under the other policies."}


def percentile(values, share):
    return sorted(values)[max(math.ceil(share * len(values)) - 1, 0)] if values else None


def verify(sim):
    """Recheck the finished run from its order log, independently of the running counters."""
    found, base = [], sim.base
    new = [r for r in sim.orders.values() if r["arrived"] is not None and r["started"] is not None]
    for ingredient, start in sim.start_stock.items():
        used = sum((base["recipes"][m].get(ingredient, Decimal(0)) * q for r in new for m, q in r["lines"].items()), Decimal(0))
        if start + sim.delivered[ingredient] - used != sim.stock[ingredient]:
            found.append(f"{ingredient} is not conserved")
        if sim.stock[ingredient] < 0:
            found.append(f"{ingredient} is negative")
    for station, capacity in sim.capacity.items():
        held = [(r["started"] or 0, sim.end + 1 if r["finished"] is None else r["finished"], r["arrived"] is None)
                for r in sim.orders.values() if station in r["item"].stations and (r["started"] is not None or r["arrived"] is None)]
        # The snapshot itself may already hold more slots than a scenario leaves; only new starts must respect the limit.
        if any(sum(a <= start < b for a, b, _ in held) > capacity for start, _, running in held if not running):
            found.append(f"{station} exceeds its capacity")
    for r in new:
        due, subject = r["started"] + sim._duration(r["item"].id), r["item"].subject
        if r["started"] < r["arrived"]:
            found.append(f"{subject} started before it arrived")
        if r["finished"] != (due if due <= sim.end else None):
            found.append(f"{subject} has the wrong completion time")
    return found


def simulate(snapshot, scenario, policy, seed=0, deadline=None, kind=Simulator, decide=None):
    """Run one policy to the end of the scenario."""
    sim, decide = kind(snapshot, scenario), decide or POLICIES[policy]
    sim.reset(seed)
    while True:
        if deadline and monotonic() >= deadline:
            raise LimitReached("The simulation reached its time limit. Use a shorter or smaller scenario.")
        for order in decide(sim):
            sim.apply(order)
        for item in sim.waiting.values():  # Remember each ingredient that stopped an order, even if a delivery fixes it later.
            sim.shortages.update(g for g, q in item.uses.items() if not item.unknown and q > sim.stock[g])
        if not sim.advance():
            return report(sim, policy, seed)


def report(sim, policy, seed):
    new = [r for r in sim.orders.values() if r["arrived"] is not None]
    done = [r for r in new if r["finished"] is not None]
    waits = [((r["started"] if r["started"] is not None else sim.end) - r["arrived"]) / 60 for r in new]
    unserved = []
    for key, item in sim.waiting.items():
        reasons = sim.obstacles(key)
        unserved.append(Unserved(order=item.subject, waiting_for=reasons or ["the policy to choose it"],
                                 blocked=any(not x.startswith("a free slot") for x in reasons)))
    stations = [StationUse(station=n, capacity=c, utilization_percent=round(100 * sim.busy_time[n] / (c * sim.end), 1) if c else None)
                for n, c in sim.capacity.items()]
    slots, violations = sum(sim.capacity.values()), verify(sim)
    stock = [StockUse(ingredient=g, unit=unit, start=number(sim.start_stock[g]), delivered=number(sim.delivered[g]), used=number(sim.used[g]),
                      end=number(sim.stock[g]), reorder_level=number(level), below_reorder_level=sim.stock[g] < level)
             for g, (_, level, unit) in sim.base["stock"].items()]

    def rounded(x):
        return None if x is None else round(x, 2)
    metrics = Metrics(orders=len(new), completed=len(done), started=sum(r["started"] is not None for r in new),
        running_completed=sum(r["arrived"] is None and r["finished"] is not None for r in sim.orders.values()),
        throughput_per_hour=round(len(done) * 3600 / sim.end, 2), mean_wait=rounded(sum(waits) / len(waits) if waits else None),
        p50_wait=rounded(percentile(waits, .5)), p90_wait=rounded(percentile(waits, .9)),
        mean_completion=rounded(sum(r["finished"] - r["arrived"] for r in done) / 60 / len(done) if done else None), max_wait=rounded(max(waits, default=None)),
        waiting_at_end=len(sim.waiting), blocked_at_end=sum(u.blocked for u in unserved), shortage_ingredients=len(sim.shortages),
        below_reorder=sum(x.below_reorder_level for x in stock),
        kitchen_utilization=round(100 * sum(sim.busy_time.values()) / (slots * sim.end), 1) if slots else None, hard_violations=len(violations),
        fallback_decisions=getattr(sim, "fallbacks", 0))
    return Run(policy=policy, seed=seed, metrics=metrics, timeline=sim.timeline, queue=sim.queue, stations=stations, stock=stock,
               unserved=unserved, violations=violations)
