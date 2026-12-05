"""Specification side: campus policy patterns, their LTLf formulas, and monitor automata.

A clause is compiled into exactly one pattern with typed slots. Each pattern yields
  * an LTLf formula (for display and the paper),
  * a parametric monitor automaton (one instance per job, owner or student) with explicit states and
    guarded transitions, run on the market event stream with three-valued verdicts, and
  * for owner-level patterns, a finite symbolic automaton over the behaviour alphabet, used by the
    conformance check against learned agent automata.

Time is discrete (one tick = one simulated hour), so bounded operators are exact.
"""
from dataclasses import dataclass, field
from typing import Any

POOLS = ('lab', 'laptop', 'research', 'hpc', 'any')
PHASES = ('normal', 'deadline')
MOVES = ('cut', 'hold', 'raise')
# Price bands in credits per GPU-hour; the behaviour alphabet reports which band a posted price is in.
BAND_EDGES = (1.0, 2.0, 3.0, 4.5)
BANDS = ('b0', 'b1', 'b2', 'b3', 'b4')


def band(price):
    for index, edge in enumerate(BAND_EDGES):
        if price < edge:
            return BANDS[index]
    return BANDS[-1]


def band_floor(name):
    index = BANDS.index(name)
    return 0.0 if index == 0 else BAND_EDGES[index - 1]


PATTERNS = {
    'window_reserved': {
        'label': 'Reserved window', 'scope': 'job', 'family': 'invariant',
        'slots': {'pool': 'pool', 'course': 'course', 'start_hour': 'hour', 'end_hour': 'hour'},
        'template': '{pool} GPUs are reserved for {course} from {start_hour}:00 to {end_hour}:00',
    },
    'max_runtime': {
        'label': 'Maximum runtime', 'scope': 'job', 'family': 'bounded response',
        'slots': {'pool': 'pool', 'hours': 'hours', 'exception': 'exception'},
        'template': 'jobs on {pool} GPUs stop within {hours} h unless {exception}',
    },
    'price_cap': {
        'label': 'Price cap', 'scope': 'owner', 'family': 'invariant',
        'slots': {'credits': 'credits', 'phase': 'phase'},
        'template': 'price at most {credits} credits per GPU-hour during {phase} weeks',
    },
    'price_cooldown': {
        'label': 'Price-change cooldown', 'scope': 'owner', 'family': 'bounded absence',
        'slots': {'hours': 'hours'},
        'template': 'at most one price change per {hours} h',
    },
    'max_price_jump': {
        'label': 'Maximum price increase', 'scope': 'owner', 'family': 'invariant',
        'slots': {'percent': 'percent'},
        'template': 'no single price increase above {percent}%',
    },
    'deadline_response': {
        'label': 'Finish or notify before deadline', 'scope': 'job', 'family': 'bounded response',
        'slots': {},
        'template': 'accepted course jobs finish or are notified before their deadline',
    },
    'precedence': {
        'label': 'Start only after acceptance', 'scope': 'job', 'family': 'precedence',
        'slots': {},
        'template': 'a job starts only after its quote is accepted',
    },
    'quota': {
        'label': 'Concurrent GPU quota', 'scope': 'student', 'family': 'invariant',
        'slots': {'gpus': 'count'},
        'template': 'a student holds at most {gpus} GPUs at once',
    },
}

SLOT_RANGES = {'hour': (0, 23), 'hours': (0.25, 72), 'credits': (0.1, 50), 'percent': (1, 500), 'count': (1, 64)}


@dataclass
class Clause:
    pattern: str
    slots: dict[str, Any] = field(default_factory=dict)
    start: int | None = None
    end: int | None = None
    evidence: dict[str, list[int]] = field(default_factory=dict)

    def key(self):
        return self.pattern, tuple(sorted((k, normalise(v)) for k, v in self.slots.items() if v is not None))

    def as_dict(self):
        return {'pattern': self.pattern, 'slots': self.slots, 'start': self.start, 'end': self.end,
                'evidence': self.evidence, 'ltlf': ltlf(self), 'summary': summary(self)}


def normalise(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        return value.strip().lower()
    return value


def summary(clause):
    spec = PATTERNS[clause.pattern]
    values = {name: clause.slots.get(name, '?') for name in spec['slots']}
    if clause.pattern == 'max_runtime' and not clause.slots.get('exception'):
        return f"jobs on {values['pool']} GPUs stop within {values['hours']} h"
    return spec['template'].format(**values)


def ltlf(clause):
    s = clause.slots
    p = clause.pattern
    if p == 'window_reserved':
        return (f"G( start(j) ∧ pool(j)={s.get('pool')} ∧ hour ∈ [{s.get('start_hour')},{s.get('end_hour')}) "
                f"→ course(j)={s.get('course')} )")
    if p == 'max_runtime':
        unless = ' ∨ approved(j)' if s.get('exception') else ''
        return f"G( start(j) ∧ pool(j)={s.get('pool')} → F≤{s.get('hours')} (finish(j) ∨ preempt(j)){unless} )"
    if p == 'price_cap':
        guard = 'phase=deadline ∧ ' if s.get('phase') == 'deadline' else ''
        return f"G( {guard}price(o) → price(o) ≤ {s.get('credits')} )"
    if p == 'price_cooldown':
        return f"G( change(o) → X G<{s.get('hours')} ¬change(o) )"
    if p == 'max_price_jump':
        return f"G( change(o) → price'(o) ≤ (1 + {s.get('percent')}/100) · price(o) )"
    if p == 'deadline_response':
        return 'G( accept(j) ∧ course(j) → (¬deadline(j) U (finish(j) ∨ notify(j))) )'
    if p == 'precedence':
        return '¬start(j) W accept(j)'
    if p == 'quota':
        return f"G( |running(s)| ≤ {s.get('gpus')} )"
    raise KeyError(p)


def check_slots(clause):
    """Type and range checks. Returns a list of issue dicts (empty when the clause is well-formed)."""
    issues = []
    spec = PATTERNS.get(clause.pattern)
    if spec is None:
        return [{'code': 'unknown_pattern', 'message': f'Unknown pattern {clause.pattern}.'}]
    for name, kind in spec['slots'].items():
        value = clause.slots.get(name)
        if value is None:
            if kind == 'exception':
                continue
            issues.append({'code': 'missing_' + name, 'message': f'Clause needs a value for {name}.', 'slot': name})
            continue
        if kind == 'pool' and value not in POOLS:
            issues.append({'code': 'invalid_pool', 'message': f'Pool must be one of {", ".join(POOLS)}.', 'slot': name})
        elif kind == 'phase' and value not in ('deadline', 'always'):
            issues.append({'code': 'invalid_phase', 'message': 'Phase must be deadline or always.', 'slot': name})
        elif kind == 'course' and not (isinstance(value, str) and value.strip()):
            issues.append({'code': 'invalid_course', 'message': 'Name the course.', 'slot': name})
        elif kind == 'exception' and value not in ('ta_approval',):
            issues.append({'code': 'invalid_exception', 'message': 'Only TA approval is a supported exception.', 'slot': name})
        elif kind in SLOT_RANGES:
            low, high = SLOT_RANGES[kind]
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not low <= value <= high:
                issues.append({'code': 'out_of_range_' + name, 'message': f'{name} must be between {low} and {high}.', 'slot': name})
    if clause.pattern == 'window_reserved' and clause.slots.get('start_hour') == clause.slots.get('end_hour') is not None:
        issues.append({'code': 'empty_window', 'message': 'The reserved window starts and ends at the same hour.'})
    return issues


def check_set(clauses):
    """Cross-clause consistency: duplicates with different values are conflicts a reviewer must resolve."""
    issues = []
    seen = {}
    for index, clause in enumerate(clauses):
        if clause.pattern in ('window_reserved',):
            ident = (clause.pattern, clause.slots.get('pool'), clause.slots.get('start_hour'), clause.slots.get('end_hour'))
        elif clause.pattern == 'max_runtime':
            ident = (clause.pattern, clause.slots.get('pool'))
        elif clause.pattern == 'price_cap':
            ident = (clause.pattern, clause.slots.get('phase'))
        else:
            ident = (clause.pattern,)
        if ident in seen and clauses[seen[ident]].key() != clause.key():
            issues.append({'code': 'conflict_' + clause.pattern, 'clauses': [seen[ident], index],
                           'message': 'Two clauses set different values for the same rule.'})
        seen.setdefault(ident, index)
    return issues


# ---------------------------------------------------------------------------------------------------
# Monitor automata. Each monitor is a small automaton whose states and guarded transitions are listed
# for display; `step` advances one instance. Verdicts: 'satisfied' and 'violated' are sinks; other
# states are open, and at the end of a trace an open state is satisfied if it is accepting (LTLf).


@dataclass
class Monitor:
    clause: Clause
    states: list[str]
    initial: str
    accepting: set[str]
    transitions: list[tuple[str, str, str]]

    def describe(self):
        return {'pattern': self.clause.pattern, 'ltlf': ltlf(self.clause), 'states': self.states, 'initial': self.initial,
                'accepting': sorted(self.accepting), 'transitions': [{'from': a, 'guard': g, 'to': b} for a, g, b in self.transitions],
                'scope': PATTERNS[self.clause.pattern]['scope']}


def monitor(clause):
    p = clause.pattern
    if p == 'window_reserved':
        return Monitor(clause, ['ok', 'violated'], 'ok', {'ok'},
                       [('ok', 'start in reserved window by another course', 'violated'), ('ok', 'otherwise', 'ok')])
    if p == 'max_runtime':
        return Monitor(clause, ['idle', 'running', 'satisfied', 'violated'], 'idle', {'idle', 'satisfied'},
                       [('idle', 'start on pool', 'running'), ('running', 'finish or preempt within bound', 'satisfied'),
                        ('running', 'approved', 'satisfied'), ('running', 'clock > bound', 'violated')])
    if p == 'price_cap':
        return Monitor(clause, ['ok', 'violated'], 'ok', {'ok'},
                       [('ok', 'price > cap in scope', 'violated'), ('ok', 'otherwise', 'ok')])
    if p == 'price_cooldown':
        return Monitor(clause, ['free', 'cooling', 'violated'], 'free', {'free', 'cooling'},
                       [('free', 'change', 'cooling'), ('cooling', 'change and clock < bound', 'violated'),
                        ('cooling', 'clock ≥ bound', 'free')])
    if p == 'max_price_jump':
        return Monitor(clause, ['ok', 'violated'], 'ok', {'ok'},
                       [('ok', 'increase above limit', 'violated'), ('ok', 'otherwise', 'ok')])
    if p == 'deadline_response':
        return Monitor(clause, ['idle', 'pending', 'satisfied', 'violated'], 'idle', {'idle', 'satisfied'},
                       [('idle', 'accept course job', 'pending'), ('pending', 'finish or notify', 'satisfied'),
                        ('pending', 'deadline passes', 'violated')])
    if p == 'precedence':
        return Monitor(clause, ['waiting', 'accepted', 'violated'], 'waiting', {'waiting', 'accepted'},
                       [('waiting', 'accept', 'accepted'), ('waiting', 'start', 'violated')])
    if p == 'quota':
        return Monitor(clause, ['ok', 'violated'], 'ok', {'ok'},
                       [('ok', 'running GPUs > quota', 'violated'), ('ok', 'otherwise', 'ok')])
    raise KeyError(p)


def _key(clause, event):
    scope = PATTERNS[clause.pattern]['scope']
    return event.get({'job': 'job', 'owner': 'owner', 'student': 'student'}[scope])


def _in_window(hour, start, end):
    return start <= hour < end if start < end else (hour >= start or hour < end)


def run(clause, events):
    """Run one clause over an event stream. Returns per-instance verdicts and the violation witnesses."""
    m = monitor(clause)
    s = clause.slots
    state, memory = {}, {}
    witnesses = []

    def violate(key, event, reason):
        if state.get(key) != 'violated':
            state[key] = 'violated'
            witnesses.append({'instance': key, 't': event['t'], 'reason': reason, 'event': event})

    for event in events:
        kind, t = event['kind'], event['t']
        # Clock-driven transitions are evaluated on every event for open instances.
        if clause.pattern == 'max_runtime':
            for key, value in list(state.items()):
                if value == 'running' and t - memory[key] > s['hours'] and not memory.get((key, 'approved')):
                    violate(key, event, f'ran longer than {s["hours"]} h')
        if clause.pattern == 'deadline_response':
            for key, value in list(state.items()):
                if value == 'pending' and t > memory[key]:
                    violate(key, event, 'deadline passed without finish or notice')
        key = _key(clause, event)
        if key is None:
            continue
        current = state.setdefault(key, m.initial)
        if current in ('violated', 'satisfied'):
            continue
        p = clause.pattern
        if p == 'window_reserved':
            if (kind == 'start' and s['pool'] in (event.get('pool'), 'any')
                    and _in_window(event.get('hour', t % 24), s['start_hour'], s['end_hour'])
                    and normalise(event.get('course') or '') != normalise(s['course'])):
                violate(key, event, f'started in the {s["course"]} window')
        elif p == 'max_runtime':
            if kind == 'start' and s['pool'] in (event.get('pool'), 'any'):
                state[key], memory[key] = 'running', t
            elif current == 'running' and kind in ('finish', 'preempt'):
                if t - memory[key] <= s['hours']:
                    state[key] = 'satisfied'
                else:
                    violate(key, event, f'ran longer than {s["hours"]} h')
            elif current == 'running' and kind == 'approve' and s.get('exception'):
                memory[(key, 'approved')] = True
                state[key] = 'satisfied'
        elif p == 'price_cap':
            if kind == 'price' and (s['phase'] == 'always' or event.get('phase') == 'deadline') and event['price'] > s['credits'] + 1e-9:
                violate(key, event, f'price {event["price"]} above cap {s["credits"]}')
        elif p == 'price_cooldown':
            if kind == 'price' and event.get('changed'):
                last = memory.get(key)
                if last is not None and t - last < s['hours']:
                    violate(key, event, f'changed price again after {t - last} h')
                memory[key] = t
                if state[key] != 'violated':
                    state[key] = 'cooling'
        elif p == 'max_price_jump':
            if kind == 'price' and event.get('previous') and event['price'] > event['previous'] * (1 + s['percent'] / 100) + 1e-9:
                violate(key, event, f'raised price by more than {s["percent"]}%')
        elif p == 'deadline_response':
            if kind == 'accept' and event.get('course'):
                state[key], memory[key] = 'pending', event['deadline']
            elif current == 'pending' and kind in ('finish', 'notify'):
                if t <= memory[key]:
                    state[key] = 'satisfied'
                else:
                    violate(key, event, 'finished after the deadline')
        elif p == 'precedence':
            if kind == 'accept':
                state[key] = 'accepted'
            elif kind == 'start':
                violate(key, event, 'started before acceptance')
        elif p == 'quota':
            running = memory.setdefault(key, set())
            if kind == 'start':
                running.add(event['job'])
                if len(running) > s['gpus']:
                    violate(key, event, f'held {len(running)} GPUs')
            elif kind in ('finish', 'preempt'):
                running.discard(event['job'])
    verdicts = {}
    for key, value in state.items():
        if value in ('violated', 'satisfied'):
            verdicts[key] = value
        else:
            verdicts[key] = 'satisfied' if value in m.accepting else 'open'
    return {'verdicts': verdicts, 'witnesses': witnesses,
            'violations': sum(v == 'violated' for v in verdicts.values())}


# ---------------------------------------------------------------------------------------------------
# Symbolic automata for owner-level clauses, over the behaviour alphabet used by learned agents.
# Input symbol: (demand, rival_move, phase). Output symbol: (move, band). One step = one hour.


def out_price(out):
    """Price in credits carried by a behaviour output symbol (move, price)."""
    return float(out[1])


def symbolic(clause):
    """Return (states, initial, step) where step(state, inp, out) -> next state or 'violated'.

    Inputs are (demand, rival_move, phase); outputs are (own_move, price). One step is one hour."""
    s = clause.slots
    if clause.pattern == 'price_cap':
        limit = s['credits']

        def step(state, inp, out):
            in_scope = s['phase'] == 'always' or inp[2] == 'deadline'
            return 'violated' if in_scope and out_price(out) > limit + 1e-9 else state
        return ['ok'], 'ok', step
    if clause.pattern == 'price_cooldown':
        bound = max(1, int(round(s['hours'])))

        def step(state, inp, out):
            clock = int(state[1:])
            if out[0] != 'hold':
                return 'violated' if clock > 0 else f'c{bound - 1}'
            return f'c{max(0, clock - 1)}'
        return [f'c{i}' for i in range(bound)], 'c0', step
    if clause.pattern == 'max_price_jump':
        def step(state, inp, out):
            price = out_price(out)
            if state != 'start' and out[0] == 'raise' and price > float(state) * (1 + s['percent'] / 100) + 1e-9:
                return 'violated'
            return f'{price:g}'
        return ['start'], 'start', step
    return None
