"""Synthetic kitchens for order-level scheduling (Phase 7B.1). Every figure is assumed; none is a restaurant record.

Two changes from rl/scenarios.py, which stays as it was because Phase 7B is frozen on it:
- Stock is planned from ordinary expected demand. There it was a multiple of what the scenario's own orders would use, so the
  starting stock said something about orders that had not arrived yet.
- Load is the expected use of the busiest station as a share of its slots, so "moderate" means the same in every kitchen.
"""
import random
from decimal import Decimal

from app.simulation import Scenario, StaffChange
from rl.scenarios import GOODS, kg

LOAD = {"light": .5, "moderate": .7, "busy": .9, "overloaded": 1.3, "stock_short": .8, "staff_short": .8}
FAMILIES = tuple(LOAD)
REALISTIC = ("light", "moderate", "busy")  # within capacity, nothing short
UNSEEN = ("larger_kitchen", "per_portion_time", "demand_surge")  # never used in training
PLANNED = .75  # load the stock is planned for, whatever the real load
FIRST_SEED = {"train": 0, "development": 40_000_000, "validation": 50_000_000, "test": 60_000_000, "unseen": 70_000_000}


def make(family, seed, small=False, period_minutes=None):
    """(snapshot, scenario). `small` gives kitchens that exact search can finish. `period_minutes` sets a longer period (Phase 7C); the
    other figures are drawn exactly as without it."""
    rng = random.Random(f"orders:{family}:{seed}:{small}")
    large = family == "larger_kitchen"
    stations = [f"Station {i}" for i in range(1, (2 if small else rng.randint(5, 7) if large else rng.randint(2, 4)) + 1)]
    goods = GOODS[:rng.randint(3, 6)]
    dishes = range(1, (rng.randint(9, 12) if large else rng.randint(4, 8)) + 1)
    capacity = {s: rng.randint(1, 2 if small else 3) for s in stations}
    recipes = {d: {g: kg(rng.randint(50, 400)) for g in rng.sample(goods, rng.randint(1, 3))} for d in dishes}
    place = {d: rng.choice(stations) for d in dishes}
    minutes = {d: rng.randint(5, 25) for d in dishes}

    def order(r=rng):
        return {d: r.randint(1, 3) for d in r.sample(list(dishes), r.choice([1, 1, 2, 3]))}
    period = 60 if small else rng.choice([90, 120, 150])
    period = period_minutes or period

    # What an average order needs, from orders that are not part of the scenario.
    other = random.Random(f"typical:{family}:{seed}:{small}")
    typical = [order(other) for _ in range(300)]
    per_portion = family == "per_portion_time"
    held, use = dict.fromkeys(stations, 0), dict.fromkeys(goods, Decimal(0))
    for lines in typical:
        length = max(minutes[d] * (n if per_portion else 1) for d, n in lines.items())
        for s in {place[d] for d in lines}:
            held[s] += length / len(typical)
        for d, n in lines.items():
            for g, a in recipes[d].items():
                use[g] += a * n / len(typical)
    per_minute = 1 / max(held[s] / capacity[s] for s in stations)  # orders a minute at load 1

    load = LOAD.get(family, .9) * rng.uniform(.9, 1.1)
    arrivals, at = [], 0.0
    while len(arrivals) < (150 if period_minutes is None else 200):
        surge = family == "demand_surge" and at > period / 2
        at += rng.expovariate(per_minute * load * (2 if surge else .6 if family == "demand_surge" else 1))
        if at >= period:
            break
        arrivals.append(dict(minute=round(at, 2), dishes=order()))
    pending = {i: order() for i in range(10, 10 + rng.randint(0, 3 if small else 5))}
    preparing = {i: order() for i in range(1, 1 + rng.randint(0, 1 if small else 2))}
    expected = Decimal(str(round(per_minute * PLANNED * period + 2.5, 3)))  # orders, with the usual queue at the start
    low, high = (.3, .9) if family == "stock_short" else (1.3, 2.5)
    stock = {g: (max(round(u * expected * Decimal(str(round(rng.uniform(low, high), 2))), 3), kg(500)),
                 round(u * expected * Decimal(str(round(rng.uniform(0, .3), 2))), 3), "kg") for g, u in use.items()}
    chefs, extra = rng.randint(2, 5), {}
    if family == "staff_short":
        begin = rng.randint(0, period // 3)
        extra["staff"] = [StaffChange(role="chef", available=chefs - 1, minute=begin),
                          StaffChange(role="chef", available=chefs, minute=begin + rng.randint(15, 45))]
    if per_portion:
        extra["preparation_time"] = "per_portion"
    snapshot = dict(pending=pending, preparing=preparing, menu={d: f"Dish {d}" for d in dishes}, recipes=recipes, dish_station=place,
                    minutes=minutes, stations={s: (c, 0, c) for s, c in capacity.items()}, stock=stock, lead={},
                    minimums={"chef": chefs}, available={"chef": chefs}, shifts=[])
    return snapshot, Scenario(minutes=period, arrivals=arrivals, **extra)


def batch(split, per_family, families=FAMILIES):
    return [(f, FIRST_SEED[split] + n) for n in range(per_family) for f in families]
