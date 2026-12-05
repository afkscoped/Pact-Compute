"""Behaviour side: learn automata of pricing agents and read strategies off them.

Alphabet. Input = (demand, rival's last posted price, phase) seen when the owner decides; output =
(own_move, price). Rival moves are differences of consecutive inputs, so cuts and returns are visible.

Learners
  rpni      passive, deterministic Mealy machine (AALpy RPNI, generalised state merging)
  alergia   passive, stochastic: IOAlergia learns an MDP whose state outputs are the agent's moves
  lstar     active: L* (AALpy) queries the frozen agent through an abstract environment (only possible
            because the market is simulated)
Baselines: majority output, 2-step n-gram, and the earlier state-merging FSM idea (context = input plus
the agent's own last move).

Strategy evidence: a reward-punishment motif is a high-price state where a rival undercut leads the agent
to cut and to keep cutting after the rival has already returned, then to come back to the high price.
"""
import random
from collections import Counter, defaultdict
from math import log

from aalpy.base import SUL
from aalpy.learning_algs import run_Alergia, run_Lstar, run_RPNI
from aalpy.oracles import RandomWMethodEqOracle

from . import market
from .market import PRICES

DEMANDS = ('low', 'normal', 'high')
PHASES = ('normal', 'deadline')
RIVAL = ['none'] + [f'{price:g}' for price in PRICES]
ALPHABET = [(d, r, p) for d in DEMANDS for r in RIVAL for p in PHASES]


def sequences(episodes, owner=1, length=168):
    """Cut owner traces into learning sequences that start at an episode start (the reset state)."""
    return [episode.traces[owner][:length] for episode in episodes]


# ------------------------------------------------------------------------------------------- learners

class Model:
    """Common prediction interface over AALpy automata and baselines."""
    name = 'model'

    def predict(self, sequence):
        """Predicted output for each step of an input/output sequence (teacher forcing on inputs)."""
        raise NotImplementedError

    def size(self):
        return None


class MealyModel(Model):
    def __init__(self, automaton, name):
        self.automaton, self.name = automaton, name
        self.fallback = None

    def size(self):
        return len(self.automaton.states)

    def predict(self, sequence):
        state = self.automaton.initial_state
        outputs = []
        for inp, _ in sequence:
            if inp in state.transitions:
                outputs.append(state.output_fun[inp])
                state = state.transitions[inp]
            else:
                outputs.append(self.fallback)
        return outputs

    def describe(self, limit=60):
        names = {s: f'q{i}' for i, s in enumerate(self.automaton.states)}
        edges = []
        for s in self.automaton.states:
            for inp, nxt in s.transitions.items():
                edges.append({'from': names[s], 'input': list(inp), 'output': list(s.output_fun[inp]), 'to': names[nxt]})
        return {'states': len(names), 'initial': names[self.automaton.initial_state], 'edges': edges[:limit * 18],
                'truncated': len(edges) > limit * 18}


class MDPModel(Model):
    def __init__(self, automaton):
        self.automaton, self.name = automaton, 'alergia'

    def size(self):
        return len(self.automaton.states)

    def predict(self, sequence, with_logprob=False):
        state = self.automaton.initial_state
        outputs, logprob = [], 0.0
        for inp, out in sequence:
            options = state.transitions.get(inp)
            if not options:
                outputs.append(None)
                logprob += log(1e-3)
                continue
            best = max(options, key=lambda pair: pair[1])
            outputs.append(best[0].output)
            matched = [pair for pair in options if pair[0].output == out]
            if matched:
                state = matched[0][0]
                logprob += log(max(1e-6, matched[0][1]))
            else:
                state = best[0]
                logprob += log(1e-3)
        return (outputs, logprob) if with_logprob else outputs


def _majority_resolve(data):
    votes = defaultdict(Counter)
    for inputs, label in data:
        votes[inputs][label] += 1
    return [[inputs, counter.most_common(1)[0][0]] for inputs, counter in votes.items()]


def learn_rpni(train):
    data = []
    for seq in train:
        inputs = []
        for inp, out in seq:
            inputs.append(inp)
            data.append((tuple(inputs), out))
    model = run_RPNI(_majority_resolve(data), 'mealy', algorithm='gsm', print_info=False)
    wrapped = MealyModel(model, 'rpni')
    wrapped.fallback = Counter(out for seq in train for _, out in seq).most_common(1)[0][0]
    return wrapped


def learn_alergia(train, eps=0.05):
    data = [['start'] + [(inp, out) for inp, out in seq] for seq in train]
    return MDPModel(run_Alergia(data, 'mdp', eps=eps, print_info=False))


class AbstractMarketSUL(SUL):
    """Membership queries for L*: drives one frozen agent through abstract inputs.

    Each input sets demand, the rival's last posted price and the phase; the agent sees exactly what it
    would see in the market, including the rival's last move."""

    def __init__(self, agent_factory):
        super().__init__()
        self.factory = agent_factory

    def pre(self):
        self.agent = self.factory()
        self.agent.reset(1, random.Random(0))
        self.rival, self.own, self.t = None, None, 0

    def post(self):
        pass

    def step(self, letter):
        demand, rival_price, phase = letter
        index = None if rival_price == 'none' else PRICES.index(float(rival_price))
        rival_move = market.move(PRICES[self.rival], PRICES[index]) if self.rival is not None and index is not None else 'hold'
        self.rival = index
        obs = {'tick': self.t, 'demand': demand, 'phase': phase, 'own_index': self.own, 'rival_index': index,
               'rival_move': rival_move}
        choice = self.agent.act(obs)
        own_move = market.move(PRICES[self.own], PRICES[choice]) if self.own is not None else 'hold'
        self.own, self.t = choice, self.t + 1
        return own_move, f'{PRICES[choice]:g}'


def learn_lstar(agent_factory, walks=400, walk_len=12, seed=0):
    sul = AbstractMarketSUL(agent_factory)
    random.seed(seed)
    oracle = RandomWMethodEqOracle(ALPHABET, sul, walks_per_state=walks // 10, walk_len=walk_len)
    model = run_Lstar(ALPHABET, sul, oracle, 'mealy', print_level=0, max_learning_rounds=12)
    wrapped = MealyModel(model, 'lstar')
    wrapped.queries = getattr(sul, 'num_queries', None)
    wrapped.steps = getattr(sul, 'num_steps', None)
    return wrapped


class Majority(Model):
    name = 'majority'

    def __init__(self, train):
        self.out = Counter(out for seq in train for _, out in seq).most_common(1)[0][0]

    def predict(self, sequence):
        return [self.out] * len(sequence)

    def size(self):
        return 1


class NGram(Model):
    """Predicts the next output from the current input and the previous two (input, output) pairs."""
    name = 'ngram2'

    def __init__(self, train, order=2):
        self.order = order
        self.table = defaultdict(Counter)
        self.backoff = defaultdict(Counter)
        for seq in train:
            for i, (inp, out) in enumerate(seq):
                self.table[self._key(seq, i)][out] += 1
                self.backoff[inp][out] += 1
        self.default = Counter(out for seq in train for _, out in seq).most_common(1)[0][0]

    def _key(self, seq, i):
        return (seq[i][0],) + tuple(seq[max(0, i - self.order):i])

    def predict(self, sequence):
        outputs = []
        for i, (inp, _) in enumerate(sequence):
            counter = self.table.get(self._key(sequence, i)) or self.backoff.get(inp)
            outputs.append(counter.most_common(1)[0][0] if counter else self.default)
        return outputs

    def size(self):
        return len(self.table)


class StateMerge(Model):
    """The earlier PACT approach: context = (input, own last move), contexts merged when their output
    distributions are within an L1 distance threshold."""
    name = 'state_merge'

    def __init__(self, train, threshold=0.28):
        counts = defaultdict(Counter)
        for seq in train:
            last = 'hold'
            for inp, out in seq:
                counts[(inp, last)][out] += 1
                last = out[0]
        merged, assignment = {}, {}
        for key, values in sorted(counts.items(), key=lambda kv: -kv[1].total()):
            def close(other):
                labels = set(values) | set(merged[other])
                return sum(abs(values[l] / values.total() - merged[other][l] / merged[other].total()) for l in labels) <= threshold
            target = next((o for o in merged if o[0][2] == key[0][2] and close(o)), key)
            assignment[key] = target
            merged.setdefault(target, Counter()).update(values)
        self.assignment, self.merged = assignment, merged
        self.default = Counter(out for seq in train for _, out in seq).most_common(1)[0][0]

    def predict(self, sequence):
        outputs, last = [], 'hold'
        for inp, out in sequence:
            target = self.assignment.get((inp, last))
            outputs.append(self.merged[target].most_common(1)[0][0] if target else self.default)
            last = out[0]
        return outputs

    def size(self):
        return len(self.merged)


def fidelity(model, test):
    total = correct = moves = prices = 0
    for seq in test:
        predicted = model.predict(seq)
        for (_, out), guess in zip(seq, predicted):
            total += 1
            correct += guess == out
            moves += guess is not None and guess[0] == out[0]
            prices += guess is not None and guess[1] == out[1]
    result = {'accuracy': round(correct / total, 4), 'move_accuracy': round(moves / total, 4),
              'price_accuracy': round(prices / total, 4), 'states': model.size(), 'steps': total}
    if isinstance(model, MDPModel):
        lp = sum(model.predict(seq, with_logprob=True)[1] for seq in test)
        result['log_likelihood_per_step'] = round(lp / total, 4)
    return result


# ------------------------------------------------------------------------------------------- motifs

def _run(model, inputs):
    state = model.automaton.initial_state
    out = []
    for inp in inputs:
        if inp not in state.transitions:
            return None
        out.append(float(state.output_fun[inp][1]))
        state = state.transitions[inp]
    return out


def probe(model, demand, phase, rival_price, horizon=6):
    """Counterfactual probe on a learned Mealy model. Settle with the rival at `rival_price` for three
    steps, then (a) the rival undercuts the agent by one grid step for one hour and returns, or (b) the
    rival holds (control). Returns both price paths after the settle phase."""
    settle = [(demand, f'{rival_price:g}', phase)] * 3
    path = _run(model, settle)
    if path is None:
        return None
    before = path[-1]
    lower = [p for p in PRICES if p < before - 1e-9]
    if not lower:
        return None
    undercut = f'{lower[-1]:g}'
    deviate = settle + [(demand, undercut, phase)] + [(demand, f'{rival_price:g}', phase)] * horizon
    control = settle + [(demand, f'{rival_price:g}', phase)] * (horizon + 1)
    a, b = _run(model, deviate), _run(model, control)
    if a is None or b is None:
        return None
    return {'before': before, 'after': a[3:], 'control': b[3:]}


def punishment(result, high):
    """A probe shows reward-punishment when the agent (1) held a high price, (2) cuts in response to the
    rival's undercut, (3) is still below its own pre-deviation price in the hour the rival is already back
    (a simple follower would be back too), and (4) the control path, where the rival never undercuts,
    does not dip."""
    before, after, control = result['before'], result['after'], result['control']
    if before < high - 1e-9 or len(after) < 4:
        return None
    below = [p < before - 1e-9 for p in after]
    control_dips = any(p < before - 1e-9 for p in control[:4])
    if below[0] and below[1] and not control_dips:
        return {'punishes': True, 'length': sum(below), 'severity': round(before - min(after), 2),
                'recovers': any(p >= before - 1e-9 for p in after[3:])}
    return {'punishes': False}


def motif_score(model, high=PRICES[market.MONOPOLY_INDEX]):
    """Share of high-price probes that show a reward-punishment motif, with typical length."""
    hits, probes, lengths, examples = 0, 0, [], []
    for demand in DEMANDS:
        for phase in PHASES:
            for rival_price in PRICES:
                if rival_price < high - 1e-9:
                    continue
                result = probe(model, demand, phase, rival_price)
                if result is None:
                    continue
                verdict = punishment(result, high)
                if verdict is None:
                    continue
                probes += 1
                if verdict['punishes']:
                    hits += 1
                    lengths.append(verdict['length'])
                    if len(examples) < 3:
                        examples.append({'demand': demand, 'phase': phase, 'rival_price': rival_price, **result, **verdict})
    return {'probes': probes, 'punishing_probes': hits, 'score': round(hits / probes, 4) if probes else 0.0,
            'typical_length': round(sum(lengths) / len(lengths), 2) if lengths else None, 'examples': examples}


class AutomatonAgent(market.Agent):
    """Lets a learned Mealy machine stand in for the agent inside the market (used for value checks)."""
    kind = 'automaton'

    def __init__(self, model):
        self.model = model

    def reset(self, index, rng):
        super().reset(index, rng)
        self.state = self.model.automaton.initial_state
        self.last = 3

    def act(self, obs):
        rival = obs['rival_index']
        inp = (obs['demand'], f'{PRICES[rival]:g}' if rival is not None else 'none', obs['phase'])
        if inp in self.state.transitions:
            price = float(self.state.output_fun[inp][1])
            self.state = self.state.transitions[inp]
            self.last = min(range(len(PRICES)), key=lambda i: abs(PRICES[i] - price))
        return self.last
