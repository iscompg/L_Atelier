"""A fast copy of the digital twin's state, and search over schedules (Phase 7B.1).

The state, the events and their times are read from app.simulation.Simulator; only starting an order and moving time are
repeated here, on whole numbers, because search needs many thousands of copies. Schedules found here count only after
`replay` has run them through the Simulator and it has given the same reward.

Search is told every future event. Its results are bounds on what is possible, not policies that could be used.
"""
import heapq
from bisect import bisect_right
from typing import NamedTuple

from app.llm.planning import work_item
from app.simulation import ARRIVE, COMPLETE, DELIVER, STAFF
from rl.environment import ObservableSimulator, Weights, accrued, closing

LIMIT = 15 * 60  # seconds an order that could start may be held back on purpose


class Order(NamedTuple):
    id: str
    arrived: int
    stations: tuple
    length: int
    uses: tuple  # (ingredient, whole thousandths)
    known: bool


def thousandths(amount):
    value = amount * 1000
    if value != int(value):
        raise ValueError("Quantities finer than a thousandth are not supported.")
    return int(value)


def read(sim, key, lines, arrived, item):
    return Order(key, arrived, tuple(item.stations), sim._length(lines) if not item.unknown else 0,
                 tuple((g, thousandths(q)) for g, q in item.uses.items()), not item.unknown)


class Kitchen:
    """Visible state of one kitchen. `events` holds the future and is empty when the state is made for a policy."""
    __slots__ = ("end", "capacity", "weights", "orders", "events", "arrivals", "clock", "next", "free", "stock", "staffed", "waiting",
                 "running", "held", "total", "log")

    @classmethod
    def of(cls, sim, weights=Weights(), future=False, held=None):
        k = cls()
        k.end, k.capacity, k.weights, k.clock, k.next, k.total, k.log = sim.end, sim.capacity, weights, sim.clock, 0, 0.0, None
        k.orders = {key: read(sim, key, r["lines"], r["arrived"], r["item"]) for key, r in sim.orders.items() if r["arrived"] is not None}
        k.waiting = list(sim.waiting)
        k.free = {s: c - sim.busy[s] for s, c in sim.capacity.items()}
        k.stock = {g: thousandths(q) for g, q in sim.stock.items()}
        k.staffed, k.held, k.events, k.running = sim.staffed(), dict(held or {}), [], []
        for key in sim.preparing:  # Finish times follow from the recorded preparation times.
            r = sim.orders[key]
            share = sim.scenario.running_share_left
            if r["started"] is not None or share is not None:
                finish = r["started"] + sim._length(r["lines"]) if r["started"] is not None else round(sim._length(r["lines"]) * share)
                k.running.append((finish, key, tuple(r["item"].stations)))
        heapq.heapify(k.running)
        if future:
            count = dict(sim.headcount)
            for at, kind, _, data in sorted(sim.events, key=lambda e: e[:3]):
                if at >= sim.end or kind == COMPLETE:
                    continue
                if kind == ARRIVE:
                    key, subject, lines = data
                    k.orders[key] = read(sim, key, lines, at, work_item(sim.base, key, subject, lines))
                    k.events.append((at, ARRIVE, key))
                elif kind == DELIVER:
                    k.events.append((at, DELIVER, (data[0], thousandths(data[1]))))
                elif kind == STAFF:
                    count.update(data)
                    k.events.append((at, STAFF, all(count.get(r, 0) >= m for r, m in sim.base["minimums"].items())))
        k.arrivals = sorted(o.arrived for o in k.orders.values() if o.arrived > 0)
        return k

    def copy(self):
        k = Kitchen()
        for name in ("end", "capacity", "weights", "orders", "events", "arrivals", "clock", "next", "staffed", "total", "log"):
            setattr(k, name, getattr(self, name))
        k.free, k.stock, k.waiting, k.running, k.held = dict(self.free), dict(self.stock), self.waiting[:], self.running[:], dict(self.held)
        return k

    def value(self, order, start):
        """What the episode reward gains from one order; start is None when it never starts."""
        w, waited = self.weights, ((self.end if start is None else start) - order.arrived) / 60
        done = start is not None and start + order.length <= self.end
        return (w.completed if done else -w.unfinished) - w.waiting * waited - w.overdue * max(waited - w.patience, 0)

    def fits(self, order):
        return (self.staffed and order.known and all(self.free[s] > 0 for s in order.stations)
                and all(self.stock[g] >= q for g, q in order.uses))

    def startable(self):
        return [self.orders[i] for i in self.waiting if self.fits(self.orders[i])] if self.staffed else []

    def start(self, order):
        for s in order.stations:
            self.free[s] -= 1
        for g, q in order.uses:
            self.stock[g] -= q
        self.waiting.remove(order.id)
        heapq.heappush(self.running, (self.clock + order.length, order.id, order.stations))
        self.total += self.value(order, self.clock)
        self.log = (self.log, (self.clock, order.id))

    def advance(self, until=None):
        """To the next event, or to `until` when nothing happens before it. False when the period is over."""
        at = min(self.events[self.next][0] if self.next < len(self.events) else self.end, self.running[0][0] if self.running else self.end, self.end)
        if until is not None and until < at:
            self.clock = until
            return True
        self.clock = at
        while self.running and self.running[0][0] <= at:
            for s in heapq.heappop(self.running)[2]:
                self.free[s] += 1
        if at >= self.end:
            self.total += sum(self.value(self.orders[i], None) for i in self.waiting)
            return False
        while self.next < len(self.events) and self.events[self.next][0] <= at:
            _, kind, data = self.events[self.next]
            self.next += 1
            if kind == ARRIVE:
                self.waiting.append(data)
            elif kind == DELIVER:
                self.stock[data[0]] += data[1]
            else:
                self.staffed = data
        return True

    def hold(self, startable):
        """Wait although work could start: up to the next event, and never past LIMIT for any of these orders."""
        before = self.clock
        more = self.advance(before + min(LIMIT - self.held.get(o.id, 0) for o in startable) if startable else None)
        for o in startable:
            self.held[o.id] = self.held.get(o.id, 0) + self.clock - before
        return more

    def may_hold(self, startable):
        return all(self.held.get(o.id, 0) < LIMIT for o in startable)

    def recent(self, seconds=1800):
        return bisect_right(self.arrivals, self.clock) - bisect_right(self.arrivals, self.clock - seconds)

    def key(self):
        return self.clock, frozenset(self.waiting), tuple(sorted((f, s) for f, _, s in self.running)), tuple(self.stock.values())

    def schedule(self):
        out, log = [], self.log
        while log:
            log, entry = log
            out.append(entry)
        return out[::-1]


def opening(snapshot, scenario, seed=0, weights=Weights()):
    sim = ObservableSimulator(snapshot, scenario)
    sim.reset(seed)
    return Kitchen.of(sim, weights, future=True)


# Simple rules: start the order with the lowest key, and repeat while anything fits.
RULES = {"oldest_feasible": lambda o: (o.arrived,), "shortest": lambda o: (o.length, o.arrived),
         "least_slot_time": lambda o: (o.length * len(o.stations), o.arrived)}


def finish(k, rule):
    """Follow one rule to the end of the period."""
    while True:
        while ready := k.startable():
            k.start(min(ready, key=rule))
        if not k.advance():
            return k


def beam(root, width=8, rules=("shortest", "least_slot_time", "oldest_feasible")):
    """Best schedule found by keeping `width` partial schedules at a time. Each is judged by finishing it with one simple rule.
    Approximate: the result can be reached, but a better one may exist."""
    best = max((finish(root.copy(), RULES[r]) for r in rules), key=lambda k: round(k.total, 9))
    rule = RULES[max(rules[:2], key=lambda r: round(finish(root.copy(), RULES[r]).total, 9))]
    frontier = [root]
    while frontier:
        seen = {}
        for k in frontier:
            following = []
            for o in k.startable():
                n = k.copy()
                n.start(o)
                following.append(n)
            n, more = k.copy(), True
            while (more := n.advance()) and not n.startable():
                pass
            if more:
                following.append(n)
            elif n.total > best.total + 1e-9:
                best = n
            for n in following:
                key = n.key()
                if key not in seen:
                    done = finish(n.copy(), rule)
                    seen[key] = (done.total, len(seen), n)
                    if done.total > best.total + 1e-9:
                        best = done
        frontier = [n for _, _, n in sorted(seen.values(), key=lambda x: (-round(x[0], 9), x[1]))[:width]]
    return best


def exact(root, best, nodes=300_000):
    """(schedule, proven). Every choice at every event, skipping only states that cannot beat the best so far. Starting work between
    events never helps, because the reward never gains from a later start. Not proven when `nodes` runs out."""
    reached, left = {}, nodes
    stack = [(root, "")]
    everyone = list(root.orders.values())
    while stack:
        k, last = stack.pop()
        left -= 1
        if left < 0:
            return best, False
        waiting = [k.orders[i] for i in k.waiting]
        # Every order that is left starts as early as it could if it had the kitchen to itself.
        soon = min(k.running[0][0] if k.running else k.end, k.events[k.next][0] if k.next < len(k.events) else k.end)
        bound = k.total
        for o in waiting:
            at = k.clock if k.fits(o) and o.id > last else soon
            bound += max(k.value(o, at), k.value(o, None)) if o.known else k.value(o, None)
        bound += sum(max(k.value(o, o.arrived), k.value(o, None)) for o in everyone if o.arrived > k.clock)
        if bound <= best.total + 1e-9:
            continue
        key = (k.key(), last)
        if reached.get(key, -1e9) >= k.total - 1e-12:
            continue
        reached[key] = k.total
        n = k.copy()
        if n.advance():
            stack.append((n, ""))
        elif n.total > best.total:
            best = n
        for o in k.startable():
            if o.id > last:  # one order of naming for work started at the same moment
                n = k.copy()
                n.start(o)
                stack.append((n, o.id))
    return best, True


def replay(snapshot, scenario, schedule, seed=0, weights=Weights()):
    """Run a schedule through the Simulator. Returns (simulator, reward); it raises Infeasible if any limit would be broken."""
    sim, queue = ObservableSimulator(snapshot, scenario), list(schedule)
    sim.reset(seed)
    while True:
        while queue and queue[0][0] == sim.clock:
            sim.apply(queue.pop(0)[1])
        if not sim.advance():
            break
    if queue:
        raise ValueError(f"{len(queue)} starts were not at an event time.")
    return sim, accrued(sim.orders, sim.end, weights) + closing(sim.orders, weights)
