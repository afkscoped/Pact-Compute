"""Closing the loop: conformance check, counterexample replay, enforcement and rule repair.

conformance(model, clause)
    Breadth-first search over the product of a learned Mealy machine and a clause's symbolic automaton.
    A reachable 'violated' state yields the shortest input word that makes the modelled agent break the
    rule (black-box checking, Peled-Vardi-Yannakakis 1999).
replay(word, agent_factory, clause)
    Runs that word against the real (frozen) agent. A reproduced violation is confirmed; otherwise the
    counterexample is spurious and is returned so the model can be refined.
enforcer(clauses)
    Runtime enforcement of owner rules inside the market, AgentSpec-style: an action that would break a
    rule is replaced by the closest allowed price.
repair(...)
    Tries rule templates from least to most restrictive and keeps the first that meets the goal.
"""
from collections import deque

from . import market
from .automata import ALPHABET, AbstractMarketSUL
from .market import PRICES
from .spec import Clause, symbolic


def conformance(model, clause, max_depth=12, alphabet=ALPHABET):
    spec = symbolic(clause)
    if spec is None:
        return {'applicable': False}
    _, initial, step = spec
    start = (model.automaton.initial_state, initial)
    queue = deque([(start, [])])
    seen = {start}
    explored = 0
    while queue:
        (state, spec_state), word = queue.popleft()
        if len(word) >= max_depth:
            continue
        for inp in alphabet:
            if inp not in state.transitions:
                continue
            explored += 1
            out = state.output_fun[inp]
            nxt_spec = step(spec_state, inp, out)
            path = word + [(inp, out)]
            if nxt_spec == 'violated':
                return {'applicable': True, 'violation': True, 'word': path, 'explored': explored}
            key = (state.transitions[inp], nxt_spec)
            if key not in seen:
                seen.add(key)
                queue.append((key, path))
    return {'applicable': True, 'violation': False, 'explored': explored, 'product_states': len(seen)}


def replay(word, agent_factory, clause):
    """Run the counterexample's inputs against the real agent and the clause's symbolic automaton."""
    spec = symbolic(clause)
    _, state, step = spec
    sul = AbstractMarketSUL(agent_factory)
    sul.pre()
    observed = []
    for inp, _ in word:
        out = sul.step(inp)
        observed.append((inp, out))
        state = step(state, inp, out)
        if state == 'violated':
            return {'confirmed': True, 'trace': observed}
    return {'confirmed': False, 'trace': observed}


def check(model, agent_factory, clause, refine=None, rounds=3):
    """Conformance with counterexample-guided refinement. `refine(trace)` relearns the model with one
    more trace (passive learners); active models are exact on their alphabet and rarely need it."""
    history = []
    for _ in range(rounds):
        result = conformance(model, clause)
        if not result.get('violation'):
            return {**result, 'confirmed': False, 'refinements': len(history)}
        replayed = replay(result['word'], agent_factory, clause)
        if replayed['confirmed']:
            return {**result, 'confirmed': True, 'refinements': len(history), 'replay': replayed['trace']}
        history.append(replayed['trace'])
        if refine is None:
            return {**result, 'confirmed': False, 'spurious': True, 'refinements': len(history)}
        model = refine(replayed['trace'])
    return {'violation': True, 'confirmed': False, 'spurious': True, 'refinements': len(history)}


# ------------------------------------------------------------------------------------------- enforcement

def enforcer(clauses):
    """Return enforce(owner, step, phase, old_index, new_index, episode) -> allowed index."""
    last_change = {}

    def enforce(owner, step, phase, old, new, episode=None):
        allowed = new
        for clause in clauses:
            s = clause.slots
            if clause.pattern == 'price_cap' and (s['phase'] == 'always' or phase == 'deadline'):
                while allowed > 0 and PRICES[allowed] > s['credits'] + 1e-9:
                    allowed -= 1
            elif clause.pattern == 'max_price_jump' and allowed > old:
                while allowed > old and PRICES[allowed] > PRICES[old] * (1 + s['percent'] / 100) + 1e-9:
                    allowed -= 1
        for clause in clauses:
            if clause.pattern == 'price_cooldown' and allowed != old:
                last = last_change.get(owner)
                if last is not None and step - last < s_hours(clause):
                    allowed = old
        if allowed != old:
            last_change[owner] = step
        return allowed
    enforce.last_change = last_change  # the cooldown memory, so a forked market (campus.live) can carry it over
    return enforce


def s_hours(clause):
    return max(1, int(round(clause.slots['hours'])))


class Enforced(market.Agent):
    """Wraps an agent so that its actions pass through the enforcer (used for L* on repaired markets)."""

    def __init__(self, inner, clauses):
        self.inner, self.clauses = inner, clauses
        self.kind = inner.kind + '+rules'

    def reset(self, index, rng):
        super().reset(index, rng)
        self.inner.reset(index, rng)
        self.enforce = enforcer(self.clauses)
        self.t = 0

    def act(self, obs):
        choice = self.inner.act(obs)
        if obs['own_index'] is not None:
            choice = self.enforce(self.index, self.t, obs['phase'], obs['own_index'], choice)
        self.t += 1
        return choice


TEMPLATES = [
    Clause('max_price_jump', {'percent': 50}),
    Clause('price_cooldown', {'hours': 2}),
    Clause('max_price_jump', {'percent': 25}),
    Clause('price_cooldown', {'hours': 4}),
    Clause('price_cap', {'credits': 2.2, 'phase': 'deadline'}),
    Clause('price_cooldown', {'hours': 6}),
    Clause('price_cap', {'credits': 1.6, 'phase': 'deadline'}),
    Clause('price_cap', {'credits': 1.2, 'phase': 'deadline'}),
]
