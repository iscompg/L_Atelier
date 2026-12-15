"""Tabular Q-learning over discretized observations (Phase 7B). Standard library only."""
import json
import random
from collections import defaultdict
from typing import NamedTuple

from rl.environment import ACTIONS, INDEX, SchedulingEnv, Weights, accrued, closing, play
from rl.scenarios import FAMILIES, FIRST_SEED, make

FALLBACK = ACTIONS.index("feasible_first")  # used in states never visited in training
VERSION = 1
# Feature cut points. A value falls in the first bin whose edge it is below.
BINS = {"time_left": (.2, .5), "waiting": (.15, .4), "oldest_wait": (.25, .5), "full_stations": (.34, .67),
        "stock_covered": (.999,), "stock_cover": (.5,)}
STATES = 3 ** 4 * 2 ** 4


class Config(NamedTuple):
    episodes: int = 10000
    seed: int = 1
    alpha: float = 0.5  # first learning rate; falls as alpha / visits ** alpha_power
    alpha_power: float = 0.7
    alpha_min: float = 0.002
    gamma: float = 0.995  # discount per simulated minute, so long steps are discounted more
    epsilon: float = 1.0  # exploration, falling linearly to epsilon_min over epsilon_share of the episodes
    epsilon_min: float = 0.05
    epsilon_share: float = 0.7
    reference: bool = True  # subtract feasible-first's reward on the same episode, see train()


def discretize(obs):
    key = tuple(sum(obs[INDEX[f]] >= edge for edge in edges) for f, edges in BINS.items())
    # Which policies would start the same number as feasible-first: whether FIFO is held back, and whether a larger set exists.
    first = obs[INDEX["starts_feasible_first"]]
    return key + (int(obs[INDEX["starts_fifo"]] < first), int(obs[INDEX["starts_collaborative"]] > first))


class QAgent:
    def __init__(self, config=Config(), weights=Weights()):
        self.config, self.weights = config, weights
        self.q = defaultdict(lambda: [0.0] * len(ACTIONS))
        self.visits = defaultdict(lambda: [0] * len(ACTIONS))

    def best(self, state):
        """Highest value among tried actions; ties go to feasible-first, then the listed order. Never creates entries."""
        if state not in self.q:
            return FALLBACK
        values, seen = self.q[state], self.visits[state]
        return max((a for a in range(len(ACTIONS)) if seen[a]), key=lambda a: (values[a], a == FALLBACK, -a), default=FALLBACK)

    def act(self, obs):
        """Deterministic choice without exploration."""
        return self.best(discretize(obs))

    def epsilon(self, episode):
        c = self.config
        return max(c.epsilon_min, c.epsilon - (c.epsilon - c.epsilon_min) * episode / max(c.episodes * c.epsilon_share, 1))

    def update(self, state, actions, reward, following, minutes):
        """One Q-learning step for every action that would have had this same outcome. `following` is None at the end."""
        c = self.config
        ahead = 0.0 if following is None or following not in self.q else self.q[following][self.best(following)]
        target, error = reward + c.gamma ** minutes * ahead, 0.0
        for a in actions:
            self.visits[state][a] += 1
            rate = max(c.alpha / self.visits[state][a] ** c.alpha_power, c.alpha_min)
            error = target - self.q[state][a]
            self.q[state][a] += rate * error
        return error

    def save(self, path, **extra):
        rows = [dict(state=list(s), q=self.q[s], visits=self.visits[s]) for s in sorted(self.q)]
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(dict(version=VERSION, actions=ACTIONS, bins=BINS, config=self.config._asdict(), weights=self.weights._asdict(),
                           table=rows, **extra), f)

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if (data["version"], tuple(data["actions"]), {k: tuple(v) for k, v in data["bins"].items()}) != (VERSION, ACTIONS, BINS):
            raise ValueError("The checkpoint was made for different actions or states.")
        agent = cls(Config(**data["config"]), Weights(**data["weights"]))
        for row in data["table"]:
            agent.q[tuple(row["state"])], agent.visits[tuple(row["state"])] = row["q"], row["visits"]
        return agent


def train(config=Config(), weights=Weights(), progress=None, every=500, families=FAMILIES):
    """Learn from synthetic episodes. Returns (agent, metrics).

    With `reference`, each step's reward has subtracted from it what feasible-first earned over the same minutes of the same
    episode. No action changes that amount, so over a whole episode it cancels exactly without discounting, and most of the noise
    from random arrivals goes with it. With discounting it is credited at step starts, which depend on the actions, so the
    ranking of actions can shift slightly. It affects the training signal only. The agent never observes it and evaluation
    does not use it.
    """
    agent, env, rng = QAgent(config, weights), SchedulingEnv(weights), random.Random(config.seed)
    base, metrics, window = SchedulingEnv(weights), [], []
    for episode in range(config.episodes):
        # Training seeds differ between runs and stay below the other splits.
        case = make(families[episode % len(families)], FIRST_SEED["train"] + config.seed * 1_000_000 + episode)
        seed, epsilon = episode, agent.epsilon(episode)
        obs, total, errors = env.reset(*case, seed), 0.0, []
        if config.reference:
            play(base, lambda _: FALLBACK, *case, seed)

        def expected(clock, over):
            if not config.reference:
                return 0.0
            return accrued(base.sim.orders, clock, weights) + (closing(base.sim.orders, weights) if over else 0)
        before = expected(env.sim.clock, False)
        while not env.done:
            state = discretize(obs)
            action = rng.randrange(len(ACTIONS)) if rng.random() < epsilon else agent.best(state)
            same = env.equivalent(action)
            obs, reward, done, minutes = env.step(action)
            after = expected(env.sim.clock, done)
            signal, before = reward - (after - before), after
            errors.append(abs(agent.update(state, same, signal, None if done else discretize(obs), minutes)))
            total += signal
        window.append((total, sum(errors) / len(errors) if errors else 0.0))
        if (episode + 1) % every == 0:
            metrics.append(dict(episode=episode + 1, epsilon=round(epsilon, 3), states=len(agent.q),
                                signal=round(sum(x for x, _ in window) / len(window), 3), error=round(sum(x for _, x in window) / len(window), 3)))
            if progress:
                metrics[-1].update(progress(agent))
            window = []
    return agent, metrics
