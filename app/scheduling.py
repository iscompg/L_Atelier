"""Order scheduling strategies for the digital twin (Phase 7C). No database, no model, no training code.

Each strategy is a function of the running Simulator and returns the waiting orders to start now, like the policies in
app.simulation. It reads only what the kitchen can see at that moment: the waiting orders with their recorded preparation
minutes, the orders in preparation, free slots, stock and staffing. It never reads future arrivals, deliveries or staff
changes, and it never learns the true duration of a running order before it finishes. Every start is still checked by
Simulator.apply.

Replanning searches the visible queue for a good order, as if no more orders were coming. It is a port of the Phase 7B.1
research planner, made work-conserving: it never leaves a slot empty on purpose. It plans at most the PLANNED oldest waiting
orders, and its search has a fixed budget counted in feasibility checks, so a run repeats exactly whatever the computer. Past the
budget it falls back to shortest first for that decision.
"""
import heapq

from app.llm.planning import fits


AGE_MINUTES = 30  # waiting after which an order goes ahead of shorter ones; assumed, nothing is recorded
WIDTH = 3  # plans kept at each step of the search
BUDGET = 20_000  # orders checked for a free slot and stock, over every plan the search tries, before falling back
PLANNED = 40  # oldest waiting orders a plan covers, the same as DECISION_QUEUE in app.simulation
# The plan's objective, per order: +1 if it finishes within the period, -1 if not; minus 1/60 for each minute waiting and a further
# 1/60 for each minute beyond AGE_MINUTES. The same assumed weights as the Phase 7 research.
OVERDUE = AGE_MINUTES * 60


def _fill(sim, keys):
    """Each listed order that still fits next to those already chosen, in the order listed. Only chosen orders use resources, so
    each check needs only them."""
    records, picked = sim.records(), {}
    for key in keys:
        item = sim.waiting[key]
        if key not in picked and not item.unknown and fits(records, [*picked.values(), item], {**dict.fromkeys(picked, 1), key: 1}):
            picked[key] = item
    return list(picked)


def _greedy(sim, key):
    """Start orders in `key` order, each one that still fits next to those already chosen."""
    if not sim.staffed():
        return []
    return _fill(sim, [item.id for item in sorted(sim.waiting.values(), key=key)])


def _ranked(sim):
    """(estimated seconds, arrival) for every waiting order."""
    rank = {}
    for n, (key, item) in enumerate(sim.waiting.items()):
        rank[key] = (sim._length(sim.orders[key]["lines"]) if not item.unknown else 0, n)
    return rank


def shortest_first(sim):
    rank = _ranked(sim)
    return _greedy(sim, lambda item: rank[item.id])


def shortest_first_aging(sim):
    """Shortest first, except that orders waiting AGE_MINUTES or more go first, oldest first."""
    rank, clock = _ranked(sim), sim.clock

    def key(item):
        waited = clock - sim.orders[item.id]["arrived"]
        return (0, rank[item.id][1]) if waited >= OVERDUE else (1, *rank[item.id])
    return _greedy(sim, key)


class _Plan:
    """What the kitchen can see now, as numbers, for search. Never holds future events."""
    __slots__ = ("end", "clock", "orders", "free", "stock", "waiting", "running", "total", "log", "work")

    @classmethod
    def of(cls, sim):
        p = cls()
        p.end, p.clock, p.total, p.log, p.work = sim.end, sim.clock, 0.0, None, [0]
        p.orders, p.waiting = {}, []
        for key, item in list(sim.waiting.items())[:PLANNED]:
            if item.unknown:
                continue  # cannot start; it costs the same in every plan
            p.orders[key] = (sim.orders[key]["arrived"], tuple(item.stations), sim._length(sim.orders[key]["lines"]),
                             tuple((g, q) for g, q in item.uses.items()))
            p.waiting.append(key)
        p.free = {s: c - sim.busy[s] for s, c in sim.capacity.items()}
        p.stock, p.running = dict(sim.stock), []
        share = sim.scenario.running_share_left
        for key in sim.preparing:
            r = sim.orders[key]
            if r["started"] is None and share is None:
                continue  # never finishes; its slots stay taken
            finish = r["started"] + sim._length(r["lines"]) if r["started"] is not None else round(sim._length(r["lines"]) * share)
            # An order running past its recorded time is expected to finish soon; how soon is not known.
            p.running.append((max(finish, sim.clock + 60), key, tuple(r["item"].stations)))
        heapq.heapify(p.running)
        return p

    def copy(self):
        p = _Plan()
        p.end, p.clock, p.orders, p.total, p.log, p.work = self.end, self.clock, self.orders, self.total, self.log, self.work
        p.free, p.stock, p.waiting, p.running = dict(self.free), dict(self.stock), self.waiting[:], self.running[:]
        return p

    def value(self, key, start):
        arrived, _, length, _ = self.orders[key]
        waited = ((self.end if start is None else start) - arrived) / 60
        done = start is not None and start + length <= self.end
        return (1 if done else -1) - waited / 60 - max(waited - AGE_MINUTES, 0) / 60

    def startable(self):
        self.work[0] += len(self.waiting)
        out = []
        for key in self.waiting:
            _, stations, _, uses = self.orders[key]
            if all(self.free[s] > 0 for s in stations) and all(self.stock[g] >= q for g, q in uses):
                out.append(key)
        return out

    def start(self, key):
        _, stations, length, uses = self.orders[key]
        for s in stations:
            self.free[s] -= 1
        for g, q in uses:
            self.stock[g] -= q
        self.waiting.remove(key)
        heapq.heappush(self.running, (self.clock + length, key, stations))
        self.total += self.value(key, self.clock)
        self.log = (self.log, (self.clock, key))

    def advance(self):
        """To the next visible completion. False when the period is over."""
        self.clock = min(self.running[0][0] if self.running else self.end, self.end)
        while self.running and self.running[0][0] <= self.clock:
            for s in heapq.heappop(self.running)[2]:
                self.free[s] += 1
        if self.clock >= self.end:
            self.total += sum(self.value(k, None) for k in self.waiting)
            return False
        return True

    def finish(self):
        """Complete the plan by shortest first."""
        while True:
            while ready := self.startable():
                self.start(min(ready, key=lambda k: (self.orders[k][2], self.orders[k][0])))
            if not self.advance():
                return self

    def schedule(self):
        out, log = [], self.log
        while log:
            log, entry = log
            out.append(entry)
        return out[::-1]


def _search(root, width=WIDTH, budget=None):
    """Best plan found, or None when the budget runs out."""
    budget = budget or BUDGET
    best = root.copy().finish()
    frontier = [root]
    while frontier:
        seen = {}
        for p in frontier:
            following = []
            for key in p.startable():
                n = p.copy()
                n.start(key)
                following.append(n)
            n = p.copy()
            while (more := n.advance()) and not n.startable():
                pass
            if more:
                following.append(n)
            elif n.total > best.total + 1e-9:
                best = n
            for n in following:
                state = (n.clock, frozenset(n.waiting), tuple(sorted((f, s) for f, _, s in n.running)), tuple(n.stock.values()))
                if state not in seen:
                    if root.work[0] > budget:
                        return None
                    done = n.copy().finish()
                    seen[state] = (done.total, len(seen), n)
                    if done.total > best.total + 1e-9:
                        best = done
        frontier = [n for _, _, n in sorted(seen.values(), key=lambda x: (-round(x[0], 9), x[1]))[:width]]
    return best


def replanning(sim):
    if not sim.staffed():
        return []
    root = _Plan.of(sim)
    if not root.startable():
        return []
    plan = _search(root)
    if plan is None:
        sim.fallbacks = getattr(sim, "fallbacks", 0) + 1
        return shortest_first(sim)
    order = [key for _, key in plan.schedule()]
    now = [key for at, key in plan.schedule() if at == sim.clock]
    # Work-conserving: what the plan starts now, then whatever still fits in plan order, then the orders beyond the plan, shortest first.
    rank = _ranked(sim)
    return _fill(sim, [*now, *order, *sorted((k for k in sim.waiting if k not in root.orders), key=rank.get)])


STRATEGIES = {"shortest_first": shortest_first, "shortest_first_aging": shortest_first_aging, "replanning": replanning}
DESCRIPTIONS = {
    "shortest_first": "Start the order with the shortest recorded preparation time that fits, then the next shortest.",
    "shortest_first_aging": f"Shortest first, but an order waiting {AGE_MINUTES} minutes or more goes ahead, oldest first.",
    "replanning": "At every event, search the visible queue for the order that waits least overall, assuming no more orders arrive.",
}
