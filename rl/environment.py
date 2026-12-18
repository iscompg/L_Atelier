"""Scheduling environment over the Phase 6B simulator (Phase 7A).

At each decision point the agent names one of the four existing policies, and that policy's orders are started through
Simulator.apply, which enforces every stock, slot and staffing limit. Time then moves to the next decision point, so steps
last different numbers of minutes (a semi-Markov decision process). The agent does not see future arrivals, deliveries or
staffing changes, so the process is partially observable.
"""
from decimal import Decimal
from typing import NamedTuple

from app.simulation import POLICIES, Simulator, report, verify

ACTIONS = ("fifo", "feasible_first", "collaborative", "collaborative_protect_stock")
RECENT = 30  # minutes of past arrivals used as the workload signal


class Weights(NamedTuple):
    """Reward per unit. An episode's reward is a function of the order log alone, see `accrued`."""
    completed: float = 1.0
    unfinished: float = 1.0  # cost of each order not completed at the end
    waiting: float = 1 / 60  # cost of one order waiting one minute
    overdue: float = 1 / 60  # further cost of each minute an order waits beyond `patience`
    patience: float = 30  # assumed; the restaurant records no waiting target
    utilization: float = 0.0  # per busy slot-hour; off, because it would pay for choosing slow dishes


class ObservableSimulator(Simulator):
    """FIFO normally keeps its place for an order that a scheduled delivery will rescue. A learner cannot see
    deliveries, so here an order is set aside when current stock cannot serve it."""

    def hopeless(self, item, reserved):
        return (bool(item.unknown) or any(q > self.stock[g] - reserved.get(g, 0) for g, q in item.uses.items())
                or any(not self.capacity[x] for x in item.stations))


def accrued(orders, clock, w):
    """Reward earned up to `clock` (seconds), from arrival, start and finish times only."""
    total = 0.0
    for r in orders.values():
        if r["arrived"] is None or r["arrived"] > clock:
            continue  # work already running in the snapshot is not the agent's
        begun = r["started"] if r["started"] is not None and r["started"] <= clock else None
        waited = ((clock if begun is None else begun) - r["arrived"]) / 60
        total -= w.waiting * waited + w.overdue * max(waited - w.patience, 0)
        done = r["finished"] is not None and r["finished"] <= clock
        total += w.completed * done
        if w.utilization and begun is not None:
            total += w.utilization * len(r["item"].stations) * ((r["finished"] if done else clock) - begun) / 3600
    return total


def closing(orders, w):
    """Cost of unfinished orders, charged once when the period ends."""
    return -w.unfinished * sum(r["arrived"] is not None and r["finished"] is None for r in orders.values())


def audit(sim):
    """Limits broken in a finished run: the simulator's own recheck, and staffing recomputed from the scenario."""
    found, changes = verify(sim), sorted(sim.scenario.staff, key=lambda c: c.minute)
    for r in sim.orders.values():
        if r["arrived"] is not None and r["started"] is not None:
            count = dict(sim.base["available"])
            for c in changes:
                if round(c.minute * 60) <= r["started"]:
                    count[c.role] = c.available
            if any(count.get(role, 0) < least for role, least in sim.base["minimums"].items()):
                found.append(f"{r['item'].subject} started below a staffing minimum")
    return found


def part(x, scale=1):
    return min(max(float(x) / scale, 0.0), 1.0)


# Every feature is clipped to 0..1 after division by the scale given here.
FEATURES = (
    "time_left",         # share of the period remaining
    "waiting",           # orders waiting / 20
    "preparing",         # orders in preparation / all slots
    "oldest_wait",       # minutes / 60
    "mean_wait",         # minutes / 60
    "recent_arrivals",   # orders received in the last 30 minutes / 20
    "utilization",       # busy slots / all slots
    "busiest_station",   # highest busy share of one station
    "full_stations",     # share of stations with no free slot
    "queue_pressure",    # waiting orders needing the most demanded station / its slots / 5
    "stock_covered",     # share of waiting orders whose ingredients are on hand
    "stock_cover",       # lowest (stock / amount the whole queue needs) over ingredients / 2
    "below_reorder",     # share of ingredients below their reorder level
    "staff_ratio",       # lowest available / minimum over roles / 2; 1 when there is no minimum
    "staffed",           # 1 when every staffing minimum is met
    *(f"starts_{a}" for a in ACTIONS),  # orders each policy would start now / 5
)
INDEX = {name: i for i, name in enumerate(FEATURES)}


def observation(sim, proposals):
    """Numbers computed from Simulator.observe(), recorded limits and what each policy would do now."""
    seen, base = sim.observe(), sim.base
    waiting, stations = seen["waiting"], seen["stations"]
    slots = sum(s["capacity"] for s in stations.values()) or 1
    stock = {g: Decimal(q) for g, q in seen["stock"].items()}
    uses = [{g: Decimal(q) for g, q in o["uses"].items()} for o in waiting]
    need = {}
    for u in uses:
        for g, q in u.items():
            need[g] = need.get(g, 0) + q
    waits = [o["waited"] for o in waiting]
    ratios = [sim.headcount.get(r, 0) / m for r, m in base["minimums"].items() if m]
    recent = sum(r["arrived"] is not None and r["arrived"] > 0 and sim.clock - r["arrived"] <= RECENT * 60 for r in sim.orders.values())
    return (
        part(seen["minutes_left"], sim.end / 60), part(len(waiting), 20), part(len(seen["preparing"]), slots),
        part(max(waits, default=0), 60), part(sum(waits) / len(waits) if waits else 0, 60), part(recent, 20),
        part(sum(s["busy"] for s in stations.values()), slots),
        part(max((s["busy"] / max(s["capacity"], 1) for s in stations.values()), default=0)),
        part(sum(s["busy"] >= s["capacity"] for s in stations.values()), len(stations) or 1),
        part(max((sum(n in o["stations"] for o in waiting) / max(s["capacity"], 1) for n, s in stations.items()), default=0), 5),
        part(sum(all(q <= stock[g] for g, q in u.items()) for u in uses), len(uses) or 1),
        part(min((stock[g] / q for g, q in need.items() if q), default=2), 2),
        part(sum(stock[g] < level for g, (_, level, _) in base["stock"].items()), len(stock) or 1),
        part(min(ratios, default=2), 2), float(seen["staffed"]),
        *(part(len(p), 5) for p in proposals))


class SchedulingEnv:
    """reset() and step() in the usual form. Episodes always last the whole scenario; no action can end one early."""

    def __init__(self, weights=Weights()):
        self.weights = weights

    def reset(self, snapshot, scenario, seed=0):
        self.sim, self.seed = ObservableSimulator(snapshot, scenario), seed
        self.sim.reset(seed)
        self.done, self.decisions = False, 0
        self._seek()
        # Earned before the first decision. It belongs to the episode's total but to no action.
        self.paid = accrued(self.sim.orders, self.sim.clock, self.weights)
        self.opening = self.paid + (closing(self.sim.orders, self.weights) if self.done else 0)
        return self.state

    def mask(self):
        """Every policy is safe to choose at a decision point; none is valid after the end."""
        return [not self.done] * len(ACTIONS)

    def equivalent(self, action):
        """Actions that would start exactly the same orders now, and so have the same outcome."""
        chosen = set(self.proposals[action])
        return [a for a, p in enumerate(self.proposals) if set(p) == chosen]

    def step(self, action):
        """Returns (observation, reward, done, minutes passed)."""
        if self.done:
            raise RuntimeError("The episode is over. Call reset().")
        if isinstance(action, bool) or action not in range(len(ACTIONS)):
            raise ValueError(f"Unknown action: {action!r}")
        before = self.sim.clock
        self.decisions += 1
        self._start(self.proposals[action])
        self._next()
        self._seek()
        now = accrued(self.sim.orders, self.sim.clock, self.weights)
        reward, self.paid = now - self.paid + (closing(self.sim.orders, self.weights) if self.done else 0), now
        return self.state, reward, self.done, (self.sim.clock - before) / 60

    def report(self, name="learned"):
        return report(self.sim, name, self.seed)

    def _start(self, orders):
        for order in orders:
            self.sim.apply(order)  # raises Infeasible rather than breaking a limit

    def _next(self):
        for item in self.sim.waiting.values():  # as in app.simulation.simulate
            self.sim.shortages.update(g for g, q in item.uses.items() if not item.unknown and q > self.sim.stock[g])
        self.done = not self.sim.advance()

    def _seek(self):
        """Run on until the policies disagree. Where they agree there is nothing to decide, and that work is started."""
        while True:
            self.proposals = [[] for _ in ACTIONS] if self.done else [POLICIES[a](self.sim) for a in ACTIONS]
            if self.done or len({frozenset(p) for p in self.proposals}) > 1:
                break
            self._start(self.proposals[0])
            self._next()
        self.state = observation(self.sim, self.proposals)


def play(env, choose, snapshot, scenario, seed=0):
    """One episode without learning. choose(observation) returns an action number. Returns the episode's reward."""
    state = env.reset(snapshot, scenario, seed)
    total = env.opening
    while not env.done:
        state, reward, _, _ = env.step(choose(state))
        total += reward
    return total
