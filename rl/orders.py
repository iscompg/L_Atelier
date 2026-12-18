"""Choosing individual orders (Phase 7B.1): what the agent sees, the environment over the Simulator, and the learner.

At a decision point some waiting order can start. The agent starts one of up to CANDIDATES orders, and is asked again at the
same moment, or it waits for the next event. Waiting on purpose is limited to LIMIT seconds for each order that could start.

The number of choices changes from moment to moment, so one small network scores each choice from its own features. It is
trained by approximate policy iteration: at sampled moments every choice is tried on the same simulated future, the current
policy finishes the episode, and the network learns how much better or worse each choice did than the current policy's own.
"""
import json
import random
import warnings
from typing import NamedTuple

import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.neural_network import MLPRegressor

from rl.environment import ObservableSimulator, Weights, accrued, closing
from rl.kitchen import LIMIT, RULES, Kitchen, beam, opening
from rl.order_scenarios import FAMILIES, FIRST_SEED, make

CANDIDATES = 12  # the six oldest and the six shortest orders that can start
WAIT = None
VERSION = 1
# Each is clipped to -1..2 after the division given. The first block describes the choice and is zero for waiting.
FEATURES = (
    "is_wait", "waited",        # minutes / 60
    "length",                   # recorded preparation minutes / 30
    "stations",                 # stations held / 4
    "finishes",                 # 1 when it can finish before the period ends
    "slack",                    # minutes between its finish and the end / 60
    "stock_share",              # largest share of one ingredient's stock it would take
    "stock_pressure",           # largest (amount the queue needs / stock) over its ingredients / 2
    "contention",               # waiting orders per slot at its most wanted station / 5
    "displaced",                # orders that could start now but not after it / 5
    "shorter_rivals",           # waiting orders sharing a station that are shorter / 5
    "longer_by",                # minutes longer than the shortest order it displaces / 30
    "displaced_wait",           # longest wait among the orders it displaces / 60
    "free_slots",               # fewest free slots at its stations / 3
    "held_back",                # minutes it was already held back on purpose / 15
    # The moment, the same for every choice.
    "time_left", "waiting", "startable", "blocked", "utilization", "recent_arrivals", "next_finish", "longest_held")


def candidates(k):
    """Choices at this moment: orders, then WAIT when it is still allowed."""
    ready = k.startable()
    allowed = k.may_hold(ready)
    if len(ready) > CANDIDATES:
        keep = {o.id for o in ready[:CANDIDATES // 2]}
        keep |= {o.id for o in sorted((o for o in ready if o.id not in keep), key=RULES["shortest"])[:CANDIDATES - len(keep)]}
        if not allowed:  # an order at its limit must stay selectable
            keep |= {o.id for o in ready if k.held.get(o.id, 0) >= LIMIT}
        ready = [o for o in ready if o.id in keep][:CANDIDATES] if allowed else sorted(
            (o for o in ready if o.id in keep), key=lambda o: -k.held.get(o.id, 0))[:CANDIDATES]
    return ready + ([WAIT] if allowed else [])


def describe(k, choices):
    """One row of features per choice, from the visible state only."""
    ready = k.startable()
    queue = [k.orders[i] for i in k.waiting]
    demand, need = dict.fromkeys(k.capacity, 0), dict.fromkeys(k.stock, 0)
    for o in queue:
        for s in o.stations:
            demand[s] += 1
        for g, q in o.uses:
            need[g] += q
    slots = sum(k.capacity.values()) or 1
    moment = [(k.end - k.clock) / 9000, len(queue) / 20, len(ready) / 5, (len(queue) - len(ready)) / 10,
              1 - sum(max(f, 0) for f in k.free.values()) / slots, k.recent() / 20,
              (k.running[0][0] - k.clock) / 1800 if k.running else 1.0, max((k.held.get(o.id, 0) for o in ready), default=0) / LIMIT]
    rows = []
    for o in choices:
        if o is WAIT:
            rows.append([1.0] + [0.0] * 14 + moment)
            continue
        uses, mine = dict(o.uses), set(o.stations)
        displaced = [r for r in ready if r.id != o.id and (any(s in mine and k.free[s] < 2 for s in r.stations)
                                                           or any(k.stock[g] - uses.get(g, 0) < q for g, q in r.uses))]
        rows.append([0.0, (k.clock - o.arrived) / 3600, o.length / 1800, len(mine) / 4, float(k.clock + o.length <= k.end),
                     (k.end - k.clock - o.length) / 3600, max((q / max(k.stock[g], 1) for g, q in o.uses), default=0),
                     max((need[g] / max(k.stock[g], 1) for g, _ in o.uses), default=0) / 2,
                     max(((demand[s] - 1) / max(k.capacity[s], 1) for s in mine), default=0) / 5, len(displaced) / 5,
                     sum(r.length < o.length and not mine.isdisjoint(r.stations) for r in queue) / 5,
                     (o.length - min(r.length for r in displaced)) / 1800 if displaced else 0.0,
                     max((k.clock - r.arrived for r in displaced), default=0) / 3600,
                     min((k.free[s] for s in mine), default=0) / 3, k.held.get(o.id, 0) / LIMIT] + moment)
    return np.clip(np.array(rows), -1, 2)


class OrderEnv:
    """The environment over the Simulator. Observation: (features padded to CANDIDATES + 1 rows, mask). Action: a row number."""

    simulator = ObservableSimulator  # Phase 7C swaps in one with uncertain preparation times

    def __init__(self, weights=Weights()):
        self.weights = weights

    def reset(self, snapshot, scenario, seed=0):
        self.sim, self.seed, self.held = self.simulator(snapshot, scenario), seed, {}
        self.sim.reset(seed)
        self.done, self.decisions, self.waits = False, 0, 0
        self._seek()
        self.paid = accrued(self.sim.orders, self.sim.clock, self.weights)
        self.opening = self.paid + (closing(self.sim.orders, self.weights) if self.done else 0)
        return self.observe()

    def observe(self):
        rows, mask = np.zeros((CANDIDATES + 1, len(FEATURES))), np.zeros(CANDIDATES + 1, bool)
        if not self.done:
            rows[:len(self.choices)], mask[:len(self.choices)] = describe(self.view, self.choices), True
        return rows, mask

    def step(self, action):
        """Returns (observation, reward, done, minutes passed)."""
        if self.done:
            raise RuntimeError("The episode is over. Call reset().")
        if isinstance(action, bool) or not isinstance(action, (int, np.integer)) or not 0 <= action < len(self.choices):
            raise ValueError(f"Not a valid choice now: {action!r}")
        before, choice = self.sim.clock, self.choices[action]
        self.decisions += 1
        if choice is WAIT:
            self.waits += 1
            ready = self.view.startable()
            self.done = not self._until(before + min(LIMIT - self.held.get(o.id, 0) for o in ready))
            for o in ready:
                self.held[o.id] = self.held.get(o.id, 0) + self.sim.clock - before
        else:
            self.sim.apply(choice.id)  # raises Infeasible rather than breaking a limit
        self._seek()
        now = accrued(self.sim.orders, self.sim.clock, self.weights)
        reward, self.paid = now - self.paid + (closing(self.sim.orders, self.weights) if self.done else 0), now
        return self.observe(), reward, self.done, (self.sim.clock - before) / 60

    def _until(self, limit):
        """advance(), stopping at `limit` when no event comes first. The agent is not told which of the two ended the wait."""
        sim = self.sim
        if limit < min(sim.events[0][0] if sim.events else sim.end, sim.end):
            for station in sim.capacity:
                sim.busy_time[station] += sim.busy[station] * (limit - sim.clock)
            sim.clock = limit
            return True
        return sim.advance()

    def _seek(self):
        """Run on until some order can start."""
        while not self.done:
            self.view = Kitchen.of(self.sim, self.weights, held=self.held)
            if self.view.startable():
                self.choices = candidates(self.view)
                return
            self.done = not self.sim.advance()
        self.choices = []


def play(env, choose, snapshot, scenario, seed=0):
    """One episode. choose(kitchen, choices) returns a row number. Returns the episode's reward."""
    env.reset(snapshot, scenario, seed)
    total = env.opening
    while not env.done:
        total += env.step(choose(env.view, env.choices))[1]
    return total


def follow(rule):
    """A simple rule as a policy. It never waits while something can start."""
    def choose(_, choices):
        return min((i for i, o in enumerate(choices) if o is not WAIT), key=lambda i: rule(choices[i]))
    return choose


def replanner(width=3):
    """Plans the visible queue by search at every decision, as if nothing more would happen. Needs no training and no future."""
    def choose(k, choices):
        visible = k.copy()
        visible.events, visible.next, visible.total, visible.log = [], 0, 0.0, None
        plan = beam(visible, width).schedule()
        now = {i for at, i in plan if at == k.clock}
        return next((n for n, o in enumerate(choices) if o is not WAIT and o.id in now), len(choices) - 1)
    return choose


class Config(NamedTuple):
    seed: int = 1
    base: str = "shortest"  # the policy that learning starts from
    rounds: int = 2         # policy iterations
    episodes: int = 9000    # new scenarios in each round
    moments: int = 6        # decisions examined in each scenario
    explore: float = 0.2    # random choices while collecting
    hidden: int = 32
    penalty: float = 1e-3
    margin: float = 0.2     # predicted gain needed before leaving the previous policy's choice


class Scorer:
    """The trained policy: the base rule, then one network for each round, each changing the choice only for a predicted gain
    above the margin. Deterministic; ties go to the earlier choice."""

    def __init__(self, config=Config(), weights=Weights(), rounds=()):
        self.config, self.weights, self.rounds, self.base = config, weights, list(rounds), follow(RULES[config.base])

    def __call__(self, k, choices):
        if len(choices) < 2:
            return 0
        own, rows = self.base(k, choices), describe(k, choices) if self.rounds else None
        for mean, scale, w1, b1, w2, b2 in self.rounds:
            gains = (np.maximum((rows - mean) / scale @ w1 + b1, 0) @ w2 + b2)[:, 0]
            best = int(gains.argmax())
            if gains[best] - gains[own] > self.config.margin:
                own = best
        return own

    def save(self, path, **extra):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(dict(version=VERSION, features=FEATURES, config=self.config._asdict(), weights=self.weights._asdict(),
                           rounds=[[a.tolist() for a in r] for r in self.rounds], **extra), f)

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if d["version"] != VERSION or tuple(d["features"]) != FEATURES:
            raise ValueError("The checkpoint was made for different features.")
        return cls(Config(**d["config"]), Weights(**d["weights"]), [[np.array(a) for a in r] for r in d["rounds"]])


def take(k, choice):
    """Apply a choice in the fast kitchen. False when the period is over."""
    if choice is WAIT:
        return k.hold(k.startable())
    k.start(choice)
    return True


def ready(k):
    while not k.startable():
        if not k.advance():
            return False
    return True


def complete(k, policy, more=True):
    while more and ready(k):
        choices = candidates(k)
        more = take(k, choices[policy(k, choices)])
    return k.total


def collect(policy, config, weights, first):
    """(features, gain over the policy's own choice) at sampled decisions of new training scenarios."""
    x, y, rng = [], [], random.Random(f"{config.seed}:{first}")
    for n in range(config.episodes):
        k, seen = opening(*make(FAMILIES[n % len(FAMILIES)], first + n), n, weights), []
        more = True
        while more and ready(k):
            choices = candidates(k)
            own = policy(k, choices)
            if len(choices) > 1:
                seen.append((k.copy(), choices, own))
            more = take(k, choices[rng.randrange(len(choices)) if rng.random() < config.explore else own])
        for k, choices, own in rng.sample(seen, min(config.moments, len(seen))):
            totals = []
            for choice in choices:
                trial = k.copy()
                totals.append(complete(trial, policy, take(trial, choice)))
            x.append(describe(k, choices))
            y += [t - totals[own] for t in totals]
    return np.concatenate(x), np.array(y)


def train(config=Config(), weights=Weights(), progress=None):
    """Returns (policy, metrics)."""
    rounds, metrics = [], []
    for turn in range(config.rounds):
        first = FIRST_SEED["train"] + config.seed * 1_000_000 + turn * config.episodes
        x, y = collect(Scorer(config, weights, rounds), config, weights, first)
        mean, scale = x.mean(axis=0), x.std(axis=0)
        scale[scale < 1e-9] = 1
        net = MLPRegressor(hidden_layer_sizes=(config.hidden,), alpha=config.penalty, random_state=config.seed, early_stopping=True, max_iter=300)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ConvergenceWarning)
            net.fit((x - mean) / scale, y)
        rounds.append([mean, scale, net.coefs_[0], net.intercepts_[0], net.coefs_[1], net.intercepts_[1]])
        metrics.append(dict(round=turn + 1, choices=len(y), fit=round(net.best_validation_score_, 3),
                            **(progress(Scorer(config, weights, rounds)) if progress else {})))
    return Scorer(config, weights, rounds), metrics
