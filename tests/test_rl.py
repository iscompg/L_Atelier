"""Phase 7: the scheduling environment, its reward, what the agent may see, and tabular Q-learning. No database, no model."""
import copy
import subprocess
import sys
from pathlib import Path

import pytest

from app.simulation import POLICIES, Arrival, Delivery, Scenario, StaffChange, simulate
from rl.environment import ACTIONS, FEATURES, INDEX, SchedulingEnv, Weights, accrued, audit, closing, play
from rl.qlearning import FALLBACK, STATES, Config, QAgent, discretize, train
from rl.scenarios import FAMILIES, FIRST_SEED, UNSEEN, batch, make
from tests.test_simulation import restaurant

ROOT = Path(__file__).parent.parent
ALL = (*FAMILIES, *UNSEEN)


def fixed(action):
    return lambda _: action


def busy(**extra):
    """One grill slot, taken first by order 1; order 2 waits for it while order 3 could use the range."""
    return restaurant({1: {1: 1}, 2: {1: 1}, 3: {2: 1}}, **extra)


@pytest.mark.parametrize("family", ALL)
def test_a_fixed_action_reproduces_the_existing_simulator(family):
    env = SchedulingEnv()
    for seed in range(4):
        case = make(family, 5_000_000 + seed)
        for number, policy in enumerate(ACTIONS):
            if policy == "fifo" and case[1].deliveries:
                continue  # the one intended difference, tested below
            play(env, fixed(number), *case, seed)
            mine, theirs = env.report(policy), simulate(*case, policy, seed)
            assert mine.metrics == theirs.metrics and mine.stock == theirs.stock and mine.stations == theirs.stations
            assert sorted((e.minute, e.kind, e.subject) for e in mine.timeline) == sorted((e.minute, e.kind, e.subject) for e in theirs.timeline)


def test_reset_is_deterministic_and_leaves_the_records_alone():
    case = make("combined", 3)
    before, env = copy.deepcopy(case), SchedulingEnv()

    def run():
        state, seen = env.reset(*case, 7), []
        while not env.done:
            seen.append((state, env.proposals))
            state, *rest = env.step(len(seen) % 4)
            seen.append(rest)
        return seen
    assert run() == run()
    assert case == before
    assert make("combined", 3) == before and make("combined", 4) != before


def test_hand_calculated_observation_transition_and_reward():
    env = SchedulingEnv()
    state = env.reset(busy(), Scenario(minutes=60))
    # FIFO stops behind order 2; the others also start order 3.
    assert env.proposals == [["order:1"], ["order:1", "order:3"], ["order:1", "order:3"], ["order:1", "order:3"]]
    assert env.equivalent(1) == [1, 2, 3] and env.equivalent(0) == [0] and env.opening == 0
    assert len(state) == len(FEATURES) and all(0 <= x <= 1 for x in state)
    assert (state[INDEX["time_left"]], state[INDEX["waiting"]], state[INDEX["utilization"]], state[INDEX["stock_covered"]]) == (1, 3 / 20, 0, 1)
    # After feasible-first nothing is left to decide, so the step runs to the end: order 2 waits 10 minutes, all three finish.
    _, reward, done, minutes = env.step(1)
    assert done and minutes == 60 and reward == pytest.approx(3 - 10 / 60)
    # FIFO starts order 2 at 10 and then order 3: both wait 10 minutes.
    assert play(env, fixed(0), busy(), Scenario(minutes=60)) == pytest.approx(3 - 20 / 60)
    assert env.decisions == 1


def test_unfinished_and_overdue_orders_cost_more():
    # One slot and three 10-minute orders in 15 minutes: one finishes, one is cooking, one never starts. Waits 0, 10, 15.
    env, queue = SchedulingEnv(Weights(patience=12)), restaurant({1: {1: 1}, 2: {1: 1}, 3: {1: 1}})
    assert play(env, fixed(0), queue, Scenario(minutes=15)) == pytest.approx(1 - 2 - 25 / 60 - 3 / 60)
    # Used slot time is counted only when its weight is set.
    env = SchedulingEnv(Weights(utilization=1))
    assert play(env, fixed(0), queue, Scenario(minutes=15)) == pytest.approx(1 - 2 - 25 / 60 + 15 / 60)


def test_episode_reward_depends_only_on_what_happened_to_the_orders():
    for family in ALL:
        env, case = SchedulingEnv(), make(family, 11)
        total = play(env, lambda s: int(s[INDEX["waiting"]] * 97) % 4, *case)
        assert total == pytest.approx(accrued(env.sim.orders, env.sim.end, env.weights) + closing(env.sim.orders, env.weights))
        m = env.report().metrics
        waited = sum(((r["started"] if r["started"] is not None else env.sim.end) - r["arrived"]) / 60 for r in env.sim.orders.values() if r["arrived"] is not None)
        assert accrued(env.sim.orders, env.sim.end, Weights(overdue=0)) == pytest.approx(m.completed - waited / 60)


def test_delaying_or_starving_work_never_pays():
    env = SchedulingEnv()
    # Holding order 3 back is worse even though every order still finishes.
    assert play(env, fixed(0), busy(), Scenario(minutes=60)) < play(env, fixed(1), busy(), Scenario(minutes=60))
    # One order waiting 120 minutes costs more than four waiting 30 each, so one customer is not sacrificed for the rest.
    w = Weights()
    log = [dict(arrived=0, started=s * 60, finished=None) for s in (120, 30)]
    assert accrued({0: log[0]}, 7200, w) < 4 * accrued({0: log[1]}, 1800, w)


def test_no_action_can_end_an_episode_early_or_loop():
    env, case = SchedulingEnv(), make("inventory_shortage", 2)
    for number in range(4):
        play(env, fixed(number), *case)
        assert env.sim.clock == env.sim.end and env.done and env.mask() == [False] * 4
    with pytest.raises(RuntimeError):
        env.step(0)
    env.reset(*case)
    for wrong in (-1, 4, 1.5, "fifo", None, True):
        with pytest.raises(ValueError):
            env.step(wrong)


def test_the_future_is_not_visible():
    queue = busy(available={"chef": 2}, minimums={"chef": 2}, stock=3)

    def seen(**later):
        env, out = SchedulingEnv(), []
        state = env.reset(queue, Scenario(minutes=60, arrivals=[Arrival(minute=5, dishes={1: 1}), *later.pop("arrivals", [])], **later))
        while not env.done and env.sim.clock < 30 * 60:
            out.append((env.sim.clock, state, env.proposals))
            state, *_ = env.step(0)
        return out
    plain = seen()
    assert plain and plain == seen(arrivals=[Arrival(minute=40, dishes={2: 3})], staff=[StaffChange(role="chef", available=0, minute=45)],
                                  deliveries=[Delivery(ingredient="Rice", quantity=50, minute=31)])


def test_fifo_here_cannot_use_a_scheduled_delivery():
    # Order 1 needs 4 kg and 3 are in stock. The simulator's FIFO keeps its place because it knows 5 kg will arrive.
    queue, later = restaurant({1: {1: 4}, 2: {2: 1}}, stock=3), Scenario(minutes=60, deliveries=[Delivery(ingredient="Rice", quantity=5, minute=20)])
    assert [e.minute for e in simulate(queue, later, "fifo").timeline if e.kind == "start"] == [20, 20]
    env = SchedulingEnv()
    play(env, fixed(0), queue, later)
    assert [(e.subject, e.minute) for e in env.report().timeline if e.kind == "start"] == [("Order 2", 0), ("Order 1", 20)]


def test_limits_hold_whatever_the_agent_does():
    env = SchedulingEnv()
    for family in ALL:
        for seed in range(5):
            step = iter(range(10 ** 6))
            play(env, lambda _: (next(step) * 7 + seed) % 4, *make(family, 6_000_000 + seed))
            assert audit(env.sim) == []
    # The audit does notice a start below the minimum.
    env.reset(*make("staffing_shortage", 1))
    while not env.done:
        env.step(1)
    change = env.sim.scenario.staff[0]
    order = next(r for r in env.sim.orders.values() if r["arrived"] is not None)
    order["started"] = round(change.minute * 60) + 1
    assert any("staffing minimum" in x for x in audit(env.sim))


def test_splits_do_not_overlap():
    parts = [set(batch(s, 200)) for s in ("train", "validation", "test")]
    assert not parts[0] & parts[1] and not parts[0] & parts[2] and not parts[1] & parts[2]
    assert FIRST_SEED["train"] + 6 * 1_000_000 < FIRST_SEED["validation"] and not set(FAMILIES) & set(UNSEEN)


def test_q_update_matches_the_formula():
    agent = QAgent(Config(episodes=6000, alpha=.5, alpha_power=1, alpha_min=0, gamma=.9))
    agent.update("b", [2], 4.0, None, 1)
    assert agent.q["b"][2] == 2 and agent.best("b") == 2  # untried actions are not preferred over a tried one
    agent.update("a", [0, 1], 1.0, "b", 2)
    assert agent.q["a"] == [pytest.approx(.5 * (1 + .9 ** 2 * 2))] * 2 + [0, 0] and agent.visits["a"] == [1, 1, 0, 0]
    agent.update("a", [0], 0.0, None, 1)
    assert agent.q["a"][0] == pytest.approx(1.31 * .75)  # second visit: rate .25
    assert agent.best("never seen") == FALLBACK and "never seen" not in agent.q
    assert [agent.epsilon(e) for e in (0, 2100, 4200, 5999)] == pytest.approx([1, .525, .05, .05])


def test_learning_finds_a_better_action():
    """From a wrong starting belief, learning must stop holding order 3 back."""
    agent, env = QAgent(Config(alpha=.5)), SchedulingEnv()
    state = discretize(env.reset(busy(), Scenario(minutes=60)))
    agent.q[state], agent.visits[state] = [5.0, 0, 0, 0], [1, 1, 1, 1]
    assert agent.best(state) == 0
    for episode in range(1200):  # the difference is only 10 minutes of waiting
        env.reset(busy(), Scenario(minutes=60))
        action = episode % 4
        same = env.equivalent(action)
        _, reward, _, minutes = env.step(action)
        agent.update(state, same, reward, None, minutes)
    assert agent.best(state) == 1


def test_training_is_reproducible_and_checkpoints_restore_it(tmp_path):
    config = Config(episodes=24, seed=3)
    (first, metrics), (second, again) = train(config, every=12), train(config, every=12)
    assert dict(first.q) == dict(second.q) and metrics == again and len(metrics) == 2 and 0 < len(first.q) <= STATES
    assert dict(train(config._replace(seed=4), every=12)[0].q) != dict(first.q)
    first.save(tmp_path / "a.json")
    loaded, env, size = QAgent.load(tmp_path / "a.json"), SchedulingEnv(), len(first.q)
    for case in batch("validation", 2):
        assert play(env, loaded.act, *make(*case)) == play(env, first.act, *make(*case)) == play(env, first.act, *make(*case))
    assert len(first.q) == size and loaded.config == config and loaded.weights == first.weights
    text = (tmp_path / "a.json").read_text().replace('"fifo"', '"other"')
    (tmp_path / "b.json").write_text(text)
    with pytest.raises(ValueError):
        QAgent.load(tmp_path / "b.json")


def test_learning_code_is_separate_from_the_application():
    """The API never loads it, it never loads the database layer, and the learned policy is not selectable."""
    for source in (ROOT / "app").rglob("*.py"):
        text = source.read_text(encoding="utf-8")
        assert "import rl" not in text and "from rl" not in text, source
    code = "import sys, rl.train; bad = [m for m in ('app.db', 'app.main', 'app.llm.ollama') if m in sys.modules]; print(bad)"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    assert out == "[]"
    assert set(POLICIES) == {*ACTIONS, "replanning"}  # replanning is a search over the visible queue, not a learned policy (Phase 7C)
