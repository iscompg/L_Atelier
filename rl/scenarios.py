"""Synthetic kitchens and conditions for training and testing. Every figure here is assumed; none is a restaurant record.

A scenario is a pure function of (family, seed). The seed ranges of the splits do not overlap.
"""
import random
from decimal import Decimal

from app.simulation import Delivery, Scenario, StaffChange

FAMILIES = ("normal", "peak_demand", "kitchen_bottleneck", "inventory_shortage", "staffing_shortage", "combined")
# Conditions never used in training: more stations and dishes, time per portion, and unannounced deliveries.
UNSEEN = ("larger_kitchen", "per_portion_time", "surprise_delivery")
FIRST_SEED = {"train": 0, "validation": 10_000_000, "test": 20_000_000, "unseen": 30_000_000}
GOODS = ("Rice", "Oil", "Paneer", "Chicken", "Lentils", "Flour")


def kg(grams):
    return Decimal(grams) / 1000


def make(family, seed):
    """(snapshot, scenario) in the forms app.simulation reads."""
    rng = random.Random(f"{family}:{seed}")
    large = family == "larger_kitchen"
    stations = [f"Station {i}" for i in range(1, (rng.randint(5, 7) if large else rng.randint(2, 4)) + 1)]
    goods = GOODS[:rng.randint(3, 6)]
    dishes = range(1, (rng.randint(9, 12) if large else rng.randint(4, 8)) + 1)
    capacity = {s: rng.randint(1, 3) for s in stations}
    menu = {d: f"Dish {d}" for d in dishes}
    recipes = {d: {g: kg(rng.randint(50, 400)) for g in rng.sample(goods, rng.randint(1, 3))} for d in dishes}
    place = {d: rng.choice(stations) for d in dishes}
    minutes = {d: rng.randint(5, 25) for d in dishes}

    def order(most=3):
        return {d: rng.randint(1, most) for d in rng.sample(list(dishes), rng.choice([1, 1, 2, 3]))}
    period = rng.choice([90, 120, 150])
    # Arrivals of one to three dishes, generated here so that large and small orders compete.
    slots = sum(capacity.values())
    load = {"normal": .7, "peak_demand": 1.6, "kitchen_bottleneck": .9, "combined": 1.3}.get(family, rng.uniform(.8, 1.4)) * rng.uniform(.8, 1.2)
    rate = load * slots * 60 / (sum(minutes.values()) / len(minutes)) / 1.75  # orders an hour; an order holds about 1.75 slots
    arrivals, at = [], 0.0
    while (at := at + rng.expovariate(rate / 60)) < period and len(arrivals) < 150:
        arrivals.append(dict(minute=round(at, 2), dishes=order()))
    pending = {i: order() for i in range(10, 10 + rng.randint(0, 5))}
    preparing = {i: order() for i in range(1, 1 + rng.randint(0, 2))}

    # Stock is set from what this demand would use: ample, or a fraction of it when stock is the shortage.
    use = dict.fromkeys(goods, Decimal(0))
    for lines in [*pending.values(), *(a["dishes"] for a in arrivals)]:
        for d, n in lines.items():
            for g, a in recipes[d].items():
                use[g] += a * n
    scarce = family in ("inventory_shortage", "combined", "surprise_delivery")
    stock = {g: (max(round(u * Decimal(str(round(rng.uniform(.3, .9) if scarce else rng.uniform(1.2, 2.5), 2))), 3), kg(500)),
                 round(u * Decimal(str(round(rng.uniform(0, .3), 2))), 3), "kg") for g, u in use.items()}
    chefs = rng.randint(2, 5)
    extra = {}
    if family in ("kitchen_bottleneck", "combined"):
        extra["capacity"] = {s: max(c // 2, 1) for s, c in capacity.items()}
    if family in ("staffing_shortage", "combined"):
        begin = rng.randint(0, period // 3)
        extra["staff"] = [StaffChange(role="chef", available=chefs - 1, minute=begin),
                          StaffChange(role="chef", available=chefs, minute=begin + rng.randint(15, 45))]
    if family == "surprise_delivery":
        extra["deliveries"] = [Delivery(ingredient=g, quantity=max(use[g], Decimal(1)), minute=rng.randint(20, 2 * period // 3))
                               for g in rng.sample(goods, 2)]
    if family == "per_portion_time":
        extra["preparation_time"] = "per_portion"
    snapshot = dict(pending=pending, preparing=preparing, menu=menu, recipes=recipes, dish_station=place, minutes=minutes,
                    stations={s: (c, 0, c) for s, c in capacity.items()}, stock=stock, lead={}, minimums={"chef": chefs},
                    available={"chef": chefs}, shifts=[])
    return snapshot, Scenario(minutes=period, arrivals=arrivals, **extra)


def batch(split, per_family, families=FAMILIES):
    """[(family, seed)] with the families interleaved."""
    first = FIRST_SEED[split]
    return [(f, first + n) for n in range(per_family) for f in families]
