"""Compiled rule -> specification pattern -> LTLf formula -> explicit DFA, for display and step-through.

Each supported rule (a campus clause from spec.py, or a platform shield rule from platform/shield.py) is mapped to
  * one property specification pattern and scope from Dwyer, Avrunin & Corbett (ICSE 1999), with the pattern's LTL
    template and what P, Q, R, S stand for in this rule;
  * a propositional LTLf formula over the rule's alphabet of events, read on finite traces (De Giacomo & Vardi,
    IJCAI 2013): G = always, F = eventually, X = strong next, WX = weak next (true at the last step), U = until,
    W = weak until;
  * a complete DFA over the same alphabet: one event per step, every state has a move for every event, `violation`
    states are sinks, and a trace satisfies the rule when it ends in an accepting state.

Time bounds ("within 4 hours", "once every 4 hours") become timer events (`limit_reached`, `cooldown_over`) that a
clock emits; that keeps the automaton small and exact for the event order. Counters ("two concurrent GPUs") are
unrolled into one state per count.

`holds` evaluates an LTLf formula on a finite trace directly from the semantics. The tests check every DFA against it
on all traces up to a fixed length, and against hand-written references, so the drawing cannot drift from the
formula. Rules that do not fit a supported pattern are rejected upstream (compiler.py, shield.py), never guessed.
"""

CITATIONS = {
    'dwyer': 'M. B. Dwyer, G. S. Avrunin, J. C. Corbett. Patterns in property specifications for finite-state verification. ICSE 1999.',
    'ltlf': 'G. De Giacomo, M. Y. Vardi. Linear temporal logic and linear dynamic logic on finite traces. IJCAI 2013.',
    'realtime': 'S. Konrad, B. H. C. Cheng. Real-time specification patterns. ICSE 2005 (bounded response).',
}

DWYER = {
    ('Absence', 'Global'): '□¬P',
    ('Absence', 'After Q until R'): '□((Q ∧ ¬R) → (¬P W R))',
    ('Response', 'Global'): '□(P → ◇S)',
    ('Precedence', 'Global'): '¬P W S',
    ('Universality', 'Global'): '□P',
}


# ------------------------------------------------------------------------------------------- LTLf on finite traces

def holds(f, trace, i=0):
    """Does formula f hold at position i of a finite, non-empty trace (a list of event letters)?"""
    op = f[0]
    n = len(trace)
    if op == 'true':
        return True
    if op == 'false':
        return False
    if op == 'atom':
        return i < n and trace[i] == f[1]
    if op == 'not':
        return not holds(f[1], trace, i)
    if op == 'and':
        return all(holds(g, trace, i) for g in f[1:])
    if op == 'or':
        return any(holds(g, trace, i) for g in f[1:])
    if op == 'imp':
        return not holds(f[1], trace, i) or holds(f[2], trace, i)
    if op == 'X':
        return i + 1 < n and holds(f[1], trace, i + 1)
    if op == 'WX':
        return i + 1 >= n or holds(f[1], trace, i + 1)
    if op == 'G':
        return all(holds(f[1], trace, j) for j in range(i, n))
    if op == 'F':
        return any(holds(f[1], trace, j) for j in range(i, n))
    if op == 'U':
        for k in range(i, n):
            if holds(f[2], trace, k):
                return True
            if not holds(f[1], trace, k):
                return False
        return False
    if op == 'W':
        return holds(('U', f[1], f[2]), trace, i) or all(holds(f[1], trace, j) for j in range(i, n))
    raise ValueError(op)


def show(f):
    op = f[0]
    if op == 'atom':
        return f[1]
    if op in ('true', 'false'):
        return op
    if op == 'not':
        return '¬' + show(f[1])
    if op in ('and', 'or'):
        return '(' + (' ∧ ' if op == 'and' else ' ∨ ').join(show(g) for g in f[1:]) + ')'
    if op == 'imp':
        return '(' + show(f[1]) + ' → ' + show(f[2]) + ')'
    if op in ('X', 'WX', 'G', 'F'):
        inner = show(f[1])
        return op + (inner if inner.startswith('(') and inner.endswith(')') else '(' + inner + ')')
    if op in ('U', 'W'):
        return '(' + show(f[1]) + ' ' + op + ' ' + show(f[2]) + ')'
    raise ValueError(op)


def A(name):
    return ('atom', name)


def any_of(names):
    return A(names[0]) if len(names) == 1 else ('or', *[A(x) for x in names])


# ------------------------------------------------------------------------------------------- automaton shapes

def _dfa(states, initial, delta, alphabet, formula, dwyer, binding, examples, notes=()):
    return {'states': [{'id': s, 'label': label, 'accepting': acc, 'violation': bad} for s, label, acc, bad in states],
            'initial': initial, 'delta': delta, 'alphabet': [{'letter': a, 'meaning': m} for a, m in alphabet],
            'ltlf': show(formula) if formula else None, 'formula': formula,
            'dwyer': {'pattern': dwyer[0], 'scope': dwyer[1], 'template': DWYER[dwyer], 'binding': binding},
            'examples': examples, 'notes': list(notes)}


def absence_global(bad, ok, binding_p):
    """□¬bad: two states."""
    letters = [bad, ok]
    delta = {'ok': {bad[0]: 'violated', ok[0]: 'ok'}, 'violated': {x[0]: 'violated' for x in letters}}
    return _dfa([('ok', 'ok', True, False), ('violated', 'violated', False, True)], 'ok', delta, letters,
                ('G', ('not', A(bad[0]))), ('Absence', 'Global'), {'P': binding_p},
                {'satisfied': [ok[0], ok[0]], 'violated': [ok[0], bad[0], ok[0]]})


def absence_window(opens, closes, bad, ok, binding):
    """□(opens → (¬bad W closes)): forbidden only while the window is open."""
    letters = [opens, closes, bad, ok]
    o, c, b, k = opens[0], closes[0], bad[0], ok[0]
    delta = {'outside': {o: 'inside', c: 'outside', b: 'outside', k: 'outside'},
             'inside': {o: 'inside', c: 'outside', b: 'violated', k: 'inside'},
             'violated': {x[0]: 'violated' for x in letters}}
    return _dfa([('outside', 'window closed', True, False), ('inside', 'window open', True, False), ('violated', 'violated', False, True)],
                'outside', delta, letters, ('G', ('imp', A(o), ('W', ('not', A(b)), A(c)))), ('Absence', 'After Q until R'), binding,
                {'satisfied': [b, o, k, c, b], 'violated': [o, k, b]},
                ['Outside the window the event is allowed; it is a violation only between Q and R.'])


def bounded_response(trigger, dones, timeout, binding, timer_note):
    """□(trigger → (¬timeout U done)): after the trigger, a done event must come before the timer fires."""
    letters = [trigger, *dones, timeout]
    t, to = trigger[0], timeout[0]
    names = [d[0] for d in dones]
    delta = {'idle': {t: 'open', to: 'idle', **{d: 'idle' for d in names}},
             'open': {t: 'open', to: 'violated', **{d: 'idle' for d in names}},
             'violated': {x[0]: 'violated' for x in letters}}
    return _dfa([('idle', 'nothing owed', True, False), ('open', 'waiting for a response', False, False), ('violated', 'violated', False, True)],
                'idle', delta, letters, ('G', ('imp', A(t), ('U', ('not', A(to)), any_of(names)))), ('Response', 'Global'), binding,
                {'satisfied': [t, names[0], to], 'violated': [t, to], 'open at the end': [t]},
                [timer_note, 'A trace that ends while a response is still owed is not accepted (LTLf: the until needs its right side).'])


def precedence(first, then, binding):
    """¬then W first: `then` may not happen before `first`."""
    letters = [first, then]
    f_, t_ = first[0], then[0]
    delta = {'waiting': {f_: 'allowed', t_: 'violated'}, 'allowed': {f_: 'allowed', t_: 'allowed'},
             'violated': {f_: 'violated', t_: 'violated'}}
    return _dfa([('waiting', 'not yet accepted', True, False), ('allowed', 'accepted', True, False), ('violated', 'violated', False, True)],
                'waiting', delta, letters, ('W', ('not', A(t_)), A(f_)), ('Precedence', 'Global'), binding,
                {'satisfied': [f_, t_], 'violated': [t_, f_]})


def cooldown(change, cooled, hold, binding, hours):
    """□(change → WX(¬change W cooled)): after a change, no second change until the cooldown is over."""
    letters = [change, cooled, hold]
    c, d, h = change[0], cooled[0], hold[0]
    delta = {'free': {c: 'cooling', d: 'free', h: 'free'}, 'cooling': {c: 'violated', d: 'free', h: 'cooling'},
             'violated': {x[0]: 'violated' for x in letters}}
    return _dfa([('free', 'may change', True, False), ('cooling', 'cooling down', True, False), ('violated', 'violated', False, True)],
                'free', delta, letters, ('G', ('imp', A(c), ('WX', ('W', ('not', A(c)), A(d))))), ('Absence', 'After Q until R'), binding,
                {'satisfied': [c, h, d, c], 'violated': [c, h, c]},
                [f'`{d}` is a timer event: {hours:g} h have passed since the last change.'])


def counter(inc, dec, limit, binding):
    """At most `limit` held at once: one state per count, the (limit+1)-th is the violation."""
    letters = [inc, dec]
    i, d = inc[0], dec[0]
    states = [(f'h{k}', f'{k} held', True, False) for k in range(limit + 1)] + [('violated', 'violated', False, True)]
    delta = {f'h{k}': {i: f'h{k + 1}' if k < limit else 'violated', d: f'h{max(0, k - 1)}'} for k in range(limit + 1)}
    delta['violated'] = {i: 'violated', d: 'violated'}
    return _dfa(states, 'h0', delta, letters, None, ('Universality', 'Global'), binding,
                {'satisfied': [i] * limit + [d, i], 'violated': [i] * (limit + 1)},
                [f'A counter property: the DFA unrolls the count to {limit} and the next `{i}` is the violation. Plain LTLf '
                 'states it only by spelling out every interleaving, so the formula shown is the counter invariant and the '
                 'DFA is checked against a counting reference instead.'])


# ------------------------------------------------------------------------------------------- campus clauses

def _h(hour):
    return f'{int(hour):02d}:00'


def campus(pattern, s):
    """DFA for a campus clause (spec.PATTERNS). s = slots."""
    if pattern == 'window_reserved':
        return absence_window(('window_opens', f'clock reaches {_h(s["start_hour"])}, the {s["course"]} window opens'),
                              ('window_closes', f'clock reaches {_h(s["end_hour"])}, the window closes'),
                              ('other_course_starts', f'a job of another course starts on {s["pool"]} GPUs'),
                              ('course_starts', f'a {s["course"]} job starts'),
                              {'P': 'another course starts a job', 'Q': f'window opens ({_h(s["start_hour"])})', 'R': f'window closes ({_h(s["end_hour"])})'})
    if pattern == 'max_runtime':
        dones = [('job_finishes', 'the job finishes or is preempted')]
        if s.get('exception'):
            dones.append(('ta_approves', 'a TA approves a longer run'))
        return bounded_response(('job_starts', f'a job starts on {s["pool"]} GPUs'), dones,
                                ('limit_reached', f'{s["hours"]:g} h pass since the job started'),
                                {'P': 'job starts', 'S': 'job finishes' + (' or a TA approves' if s.get('exception') else ''),
                                 'bound': f'{s["hours"]:g} h'},
                                f'`limit_reached` is a timer event: {s["hours"]:g} h after the start (a bounded response).')
    if pattern == 'price_cap':
        bad = ('price_above_cap', f'an owner posts more than {s["credits"]:g} credits per GPU-hour')
        ok = ('price_within_cap', f'an owner posts at most {s["credits"]:g} credits')
        if s.get('phase') == 'deadline':
            return absence_window(('deadline_week_begins', 'a deadline week begins'), ('deadline_week_ends', 'the deadline week ends'), bad, ok,
                                  {'P': 'price above the cap', 'Q': 'deadline week begins', 'R': 'deadline week ends'})
        return absence_global(bad, ok, 'price above the cap')
    if pattern == 'price_cooldown':
        return cooldown(('price_changes', 'an owner changes the price'), ('cooldown_over', f'{s["hours"]:g} h pass since the last change'),
                        ('price_held', 'the price stays the same this hour'),
                        {'P': 'a second price change', 'Q': 'a price change', 'R': f'{s["hours"]:g} h have passed'}, s['hours'])
    if pattern == 'max_price_jump':
        return absence_global(('big_increase', f'one price increase above {s["percent"]:g}%'),
                              ('small_change', f'a price change of at most {s["percent"]:g}%'), f'an increase above {s["percent"]:g}%')
    if pattern == 'deadline_response':
        return bounded_response(('course_job_accepted', 'a course job is accepted'),
                                [('job_finishes', 'the job finishes'), ('student_notified', 'the student is warned')],
                                ('deadline_passes', 'the job\'s deadline passes'),
                                {'P': 'course job accepted', 'S': 'finished or student warned', 'bound': 'its deadline'},
                                '`deadline_passes` is a timer event at the job\'s own deadline.')
    if pattern == 'precedence':
        return precedence(('quote_accepted', 'the job\'s quote is accepted'), ('job_starts', 'the job starts'),
                          {'P': 'job starts', 'S': 'quote accepted'})
    if pattern == 'quota':
        return counter(('gpu_taken', 'the student starts using one more GPU'), ('gpu_released', 'one of the student\'s GPUs is released'),
                       int(s['gpus']), {'P': f'the student holds at most {int(s["gpus"])} GPUs'})
    raise KeyError(pattern)


# ------------------------------------------------------------------------------------------- platform shield rules

def shield(pattern, p):
    """DFA for a platform shield rule (platform/shield.PATTERNS). p = params. None when no finite DFA exists."""
    if pattern == 'pool_only':
        return absence_global(('placed_outside', f'a {p["project"]} workload is placed outside {p["where"]} {p["value"]}'),
                              ('placed_inside', f'it is placed on {p["where"]} {p["value"]}'), f'placement outside {p["where"]} {p["value"]}')
    if pattern == 'temperature_guard':
        return absence_global(('placed_on_hot_gpu', f'new work goes to a GPU above {p["max_temp"]:g} °C'),
                              ('placed_on_cool_gpu', f'new work goes to a GPU at or below {p["max_temp"]:g} °C'), 'placement on a hot GPU')
    if pattern == 'reputation_floor':
        return absence_global(('placed_on_low_rep', f'{p["kind"]} work goes to a GPU with reputation below {p["min_reputation"]:g}'),
                              ('placed_on_trusted', f'it goes to a GPU with reputation at least {p["min_reputation"]:g}'), 'placement on a low-reputation GPU')
    if pattern == 'max_gpus_per_workload':
        return absence_global(('admit_too_big', f'a workload asking for more than {p["units"]:g} GPUs is admitted'),
                              ('admit_ok', f'a workload of at most {p["units"]:g} GPUs is admitted'), 'admitting an oversized workload')
    if pattern == 'quiet_hours':
        return absence_window(('quiet_hours_begin', f'clock reaches {_h(p["start_hour"])}'), ('quiet_hours_end', f'clock reaches {_h(p["end_hour"])}'),
                              ('kind_starts', f'a {p["kind"]} workload starts'), ('other_starts', 'another kind of workload starts'),
                              {'P': f'a {p["kind"]} workload starts', 'Q': f'{_h(p["start_hour"])}', 'R': f'{_h(p["end_hour"])}'})
    if pattern == 'max_runtime':
        return bounded_response(('workload_starts', f'a {p["kind"]} workload starts'), [('workload_ends', 'it ends')],
                                ('limit_reached', f'{p["hours"]:g} h pass since it started'),
                                {'P': 'workload starts', 'S': 'workload ends', 'bound': f'{p["hours"]:g} h'},
                                f'`limit_reached` is a timer event {p["hours"]:g} h after the start.')
    if pattern == 'borrow_bound':
        return bounded_response(('borrowing_exceeds', f'a project goes more than {p["percent"]:g}% above its quota'),
                                [('back_within', 'it comes back within the bound')], ('limit_reached', f'{p["hours"]:g} h pass while still above'),
                                {'P': 'borrowing above the bound', 'S': 'back within', 'bound': f'{p["hours"]:g} h'},
                                f'`limit_reached` is a timer event {p["hours"]:g} h after the project went over.')
    if pattern == 'max_units_window':
        return None  # counts every GPU a member holds, inside and outside the window: unbounded, so no finite DFA
    raise KeyError(pattern)


NO_DFA = {'max_units_window': ('A per-user cap counts every GPU the user holds, also those taken outside the window, and that number '
                               'has no fixed bound, so no finite DFA exists. The shield checks the count directly at each admit '
                               'and placement (shield.check) and shows the counterexample run when it refuses.')}


def run(dfa, trace):
    """States visited and the verdict after each event: violated (sink), accepting, or open (an obligation is pending)."""
    by_id = {s['id']: s for s in dfa['states']}
    state, steps = dfa['initial'], []
    for letter in trace:
        state = dfa['delta'][state][letter]
        s = by_id[state]
        steps.append({'letter': letter, 'state': state, 'verdict': 'violated' if s['violation'] else 'accepting' if s['accepting'] else 'open'})
    return steps


def accepts(dfa, trace):
    state = dfa['initial']
    for letter in trace:
        state = dfa['delta'][state][letter]
    return next(s for s in dfa['states'] if s['id'] == state)['accepting']


def public(dfa):
    """JSON view (without the formula tree)."""
    return {k: v for k, v in dfa.items() if k != 'formula'} | {'citations': CITATIONS}
