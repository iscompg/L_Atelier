"""Phase 7B.1: the fast kitchen against the Simulator, search, the order-level environment and its learner. No database, no model."""
import copy
import itertools
import statistics

import numpy as np
import pytest

from app.simulation import Arrival, Delivery, Scenario, StaffChange
from evaluations.rl_orders import stock_signal
from rl.environment import ACTIONS, SchedulingEnv, audit
from rl.environment import play as play_policy
from rl.kitchen import LIMIT, RULES, beam, exact, finish, opening, replay
from rl.order_scenarios import FAMILIES, FIRST_SEED, UNSEEN, batch, make
from rl.orders import CANDIDATES, FEATURES, WAIT, Config, OrderEnv, Scorer, candidates, complete, describe, follow, play, replanner, train
from rl.scenarios import make as earlier
from tests.test_simulation import restaurant

ALL = (*FAMILIES, *UNSEEN)
SEED = 95_000_000


def wild():
    """Picks anything, including waiting."""
    step = itertools.count()
    return lambda k, choices: next(step) * 7 % len(choices)


def patient(k, choices):
    """Waits whenever it may."""
    return len(choices) - 1


@pytest.mark.parametrize("family", ALL)
def test_the_fast_kitchen_and_the_environment_agree(family):
    env = OrderEnv()
    for seed in range(3):
        case = make(family, SEED + seed)
        for new in (lambda: follow(RULES["shortest"]), wild, replanner, lambda: patient):
            assert play(env, new(), *case, seed) == pytest.approx(complete(opening(*case, seed), new()))
            assert audit(env.sim) == [] and env.sim.clock == env.sim.end
        # The oldest order that fits is what the existing feasible-first policy starts.
        assert finish(opening(*case, seed), RULES["oldest_feasible"]).total == pytest.approx(
            play_policy(SchedulingEnv(), lambda _: ACTIONS.index("feasible_first"), *case, seed))


def test_deliveries_and_random_arrivals_match_too():
    queue = restaurant({1: {1: 4}, 2: {2: 1}}, stock=3)
    later = Scenario(minutes=90, arrivals_per_hour=8, deliveries=[Delivery(ingredient="Rice", quantity=9, minute=20)])
    for seed in range(5):
        env = OrderEnv()
        assert play(env, wild(), queue, later, seed) == pytest.approx(complete(opening(queue, later, seed), wild()))
        k = beam(opening(queue, later, seed), 4)
        assert replay(queue, later, k.schedule(), seed)[1] == pytest.approx(k.total)


def brute(k):
    """Every choice, no skipping."""
    values = []
    for o in k.startable():
        n = k.copy()
        n.start(o)
        values.append(brute(n))
    n = k.copy()
    values.append(brute(n) if n.advance() else n.total)
    return max(values)


def test_exact_search_is_optimal_and_the_simulator_confirms_it():
    checked = 0
    for seed in range(24):
        case = make(FAMILIES[seed % 6], SEED + seed, True)
        root = opening(*case)
        found = beam(root, 4)
        best, proven = exact(root, found, 50_000)
        sim, reward = replay(*case, best.schedule())
        assert reward == pytest.approx(best.total) and audit(sim) == []
        assert best.total >= found.total >= max(finish(root.copy(), r).total for r in RULES.values()) - 1e-9
        assert root.clock == 0 and root.log is None  # search leaves its start alone
        if proven and len(root.orders) <= 5:
            assert best.total == pytest.approx(brute(root))
            checked += 1
    assert checked >= 5


def test_holding_work_back_can_be_the_optimum():
    # One slot. The 30-minute order could start now, but a 10-minute order arrives in 2 minutes and the period is 45.
    queue = restaurant({1: {3: 1}})
    queue["minutes"][3] = 30
    case = (queue, Scenario(minutes=45, arrivals=[Arrival(minute=2, dishes={1: 1})]))
    queue["dish_station"][3], queue["recipes"][3] = "Grill", queue["recipes"][1]
    root = opening(*case)
    best, proven = exact(root, beam(root, 4))
    assert proven and [i for _, i in best.schedule()] == ["new:1", "order:1"] and best.schedule()[0][0] == 120


def test_search_stops_at_its_limit_and_says_so():
    root = opening(*make("overloaded", SEED))
    start = beam(root, 1)
    assert exact(root, start, 5) == (start, False)


def test_decisions_do_not_depend_on_the_future():
    queue = restaurant({1: {1: 1}, 2: {1: 1}, 3: {2: 1}, 4: {2: 2}}, available={"chef": 2}, minimums={"chef": 2}, stock=8)

    def seen(choose, **later):
        env, out = OrderEnv(), []
        env.reset(queue, Scenario(minutes=90, arrivals=[Arrival(minute=5, dishes={1: 1}), *later.pop("arrivals", [])], **later))
        while not env.done and env.sim.clock < 30 * 60:
            n = choose(env.view, env.choices)
            out.append((env.sim.clock, [o and o.id for o in env.choices], describe(env.view, env.choices).tolist(), n))
            assert env.view.events == []
            env.step(n)
        return out
    for new in (replanner, wild):
        plain = seen(new())
        assert plain and plain == seen(new(), arrivals=[Arrival(minute=40, dishes={2: 3})], staff=[StaffChange(role="chef", available=0, minute=45)],
                                       deliveries=[Delivery(ingredient="Rice", quantity=50, minute=31)])
    # Training runs on kitchens that do hold the future. Neither the features nor the planner may use it.
    for family in ALL:
        k = opening(*make(family, SEED + 5))
        while not k.startable():
            k.advance()
        blind = k.copy()
        blind.events, blind.next = [], 0
        blind.orders = {i: o for i, o in k.orders.items() if o.arrived <= k.clock}
        blind.arrivals = [a for a in k.arrivals if a <= k.clock]
        assert (describe(k, candidates(k)) == describe(blind, candidates(blind))).all()
        assert replanner()(k, candidates(k)) == replanner()(blind, candidates(blind))


def test_starting_stock_says_nothing_about_later_orders():
    old, new = stock_signal(earlier, ("normal", "peak_demand"), 10_900_000, 60), stock_signal(make, ("light", "overloaded"), SEED, 60)
    assert old[0] > .5 and old[1] > .2 and abs(new[0]) < .2 and abs(new[1]) < .2
    orders = [statistics.mean(len(make(f, SEED + n)[1].arrivals) for n in range(20)) for f in ("light", "busy", "overloaded")]
    assert orders == sorted(orders) and orders[0] < orders[2] / 2


def test_waiting_is_limited_and_never_loops():
    env = OrderEnv()
    play(env, patient, restaurant({1: {1: 1}}), Scenario(minutes=120))
    assert env.waits == 1 and env.sim.orders["order:1"]["started"] == LIMIT
    for family in ALL:
        play(env, patient, *make(family, SEED))
        assert env.done and all(h <= LIMIT for h in env.held.values()) and audit(env.sim) == []


def test_mask_padding_and_invalid_actions():
    env = OrderEnv()
    rows, mask = env.reset(*make("overloaded", SEED + 1))
    assert rows.shape == (CANDIDATES + 1, len(FEATURES)) and mask.sum() == len(env.choices) and not rows[~mask].any()
    for wrong in (-1, len(env.choices), CANDIDATES + 5, None, True, 1.0, "0"):
        with pytest.raises(ValueError):
            env.step(wrong)
    while not env.done:
        (rows, mask), *_ = env.step(0)
    assert not mask.any() and not rows.any()
    with pytest.raises(RuntimeError):
        env.step(0)


def test_candidates_stay_bounded_and_keep_orders_at_their_limit():
    k = opening(*make("larger_kitchen", SEED))
    order = next(iter(k.orders.values()))
    k.orders = {f"o{n:02}": order._replace(id=f"o{n:02}", length=600 + 60 * (n % 5), uses=()) for n in range(30)}
    k.waiting, k.free, k.staffed = list(k.orders), dict.fromkeys(k.free, 50), True
    assert len(candidates(k)) == CANDIDATES + 1 and candidates(k)[-1] is WAIT
    k.held["o29"] = LIMIT
    late = candidates(k)
    assert WAIT not in late and len(late) == CANDIDATES and late[0].id == "o29"


def test_records_are_untouched_and_runs_repeat():
    case = make("stock_short", SEED + 2)
    before, env = copy.deepcopy(case), OrderEnv()
    assert play(env, wild(), *case) == play(env, wild(), *case)
    assert case == before and make("stock_short", SEED + 2) == before


def test_splits_do_not_overlap():
    parts = [set(batch(s, 300)) for s in ("development", "validation", "test")]
    assert not parts[0] & parts[1] and not parts[0] & parts[2] and not parts[1] & parts[2] and not set(FAMILIES) & set(UNSEEN)
    c = Config()
    assert 5 * 1_000_000 + c.rounds * c.episodes < FIRST_SEED["development"] and c.rounds * c.episodes < 1_000_000


def test_training_repeats_and_checkpoints_restore_it(tmp_path):
    config = Config(episodes=60, margin=.05, seed=2)
    (first, metrics), (second, again) = train(config), train(config)
    assert metrics == again and all((a == b).all() for x, y in zip(first.rounds, second.rounds) for a, b in zip(x, y))
    first.save(tmp_path / "a.json", seconds=1)
    loaded, env = Scorer.load(tmp_path / "a.json"), OrderEnv()
    for case in batch("development", 2):
        assert play(env, loaded, *make(*case)) == play(env, first, *make(*case)) == pytest.approx(complete(opening(*make(*case)), first))
    (tmp_path / "b.json").write_text((tmp_path / "a.json").read_text().replace('"slack"', '"other"'))
    with pytest.raises(ValueError):
        Scorer.load(tmp_path / "b.json")


def test_the_network_leaves_the_base_choice_only_above_the_margin():
    size = len(FEATURES)
    w = np.zeros((size, 1))
    w[FEATURES.index("is_wait")] = 1  # predicts a gain of 1 for waiting
    stage = [np.zeros(size), np.ones(size), w, np.zeros(1), np.ones((1, 1)), np.zeros(1)]
    k = opening(*make("busy", SEED))
    while not k.startable():
        k.advance()
    choices = candidates(k)
    assert Scorer(Config(margin=.5), rounds=[stage])(k, choices) == len(choices) - 1
    assert Scorer(Config(margin=1.5), rounds=[stage])(k, choices) == follow(RULES["shortest"])(k, choices)
