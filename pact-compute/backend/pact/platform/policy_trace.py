"""One rule, shown from its sentence to its decision: typed slots with their place in the text, the automaton as a table, the
decision on one action with the value it used, a counterexample, and a repair that a person still has to approve.

Everything is computed by the code that enforces rules (shield.compile_rule, shield.check, shield.RuntimeMonitor) and by the
automata in campus.dfa, so the picture cannot drift from the enforcement: `consistent` compares the two on every call.
"""
import time

from sqlalchemy import select

from ..campus import dfa
from . import shield

# pattern: (guard, field of the action it reads, where the value comes from)
GUARDS = {
    'max_units_window': ('held + requested <= {units:g} while the hour is in [{start_hour}, {end_hour})', ('held_by_member', 'workload.units', 'hour'),
                         'active holdings of this person and the server clock'),
    'pool_only': ('{where} = {value} when project = {project}', ('gpu.{where}', 'workload.project'), 'node record'),
    'temperature_guard': ('temperature <= {max_temp:g} C, read in the last 30 s', ('gpu.temp_c', 'gpu.temp_age_s'), 'latest GPU sensor sample'),
    'reputation_floor': ('reputation >= {min_reputation:g} when kind = {kind}', ('gpu.reputation', 'workload.kind'), 'reputation record of the GPU'),
    'quiet_hours': ('hour not in [{start_hour}, {end_hour}) when kind = {kind}', ('hour', 'workload.kind'), 'server clock'),
    'max_runtime': ('planned run time <= {hours:g} h when kind = {kind}', ('workload.max_seconds', 'workload.kind'), 'the request, then start and end events'),
    'max_gpus_per_workload': ('requested GPUs <= {units:g}', ('workload.units',), 'the request'),
    'borrow_bound': ('over quota by more than {percent:g}% for at most {hours:g} h', ('usage.used', 'usage.quota'), 'usage samples of the project queue'),
}
# Who can apply a repair of each kind.
OWNER_OF_CHANGE = {'request': 'the person who submits the job', 'placement': 'the scheduler, on its next cycle', 'wait': 'nobody; it passes with time'}


def slots(source):
    """Typed slots of one sentence with their character positions in the text the person wrote."""
    text, where, gap = [], [], False
    for i, ch in enumerate(source):
        if ch.isspace():
            gap = bool(text)
            continue
        if gap:
            text.append(' ')
            where.append(i - 1)
            gap = False
        low = ch.lower()
        text.append(low if len(low) == 1 else ch)
        where.append(i)
    while text and text[-1] == '.':
        text.pop()
        where.pop()
    flat = ''.join(text)
    for pattern, regex, build in shield.GRAMMAR:
        m = regex.match(flat)
        if m:
            values = build(m)
            return [{'name': name, 'value': values[name], 'start': where[m.start(i + 1)], 'end': where[m.end(i + 1) - 1] + 1,
                     'text': source[where[m.start(i + 1)]:where[m.end(i + 1) - 1] + 1]} for i, name in enumerate(shield.PATTERNS[pattern]['params'])]
    return None


def segments(source):
    """Sentences with their spans; the unsupported ones keep their exact text and the reason, and nothing is guessed."""
    out, start = [], 0
    for i, ch in enumerate(source + '\n'):
        end_of_sentence = ch in ';\n' or (ch == '.' and (i + 1 >= len(source) or source[i + 1].isspace()))
        if not end_of_sentence:
            continue
        raw = source[start:i]
        left = start + len(raw) - len(raw.lstrip())
        piece = raw.strip()
        start = i + 1
        if not piece:
            continue
        item = {'start': left, 'end': left + len(piece), 'text': piece}
        try:
            rule = shield.compile_rule(piece)
            item |= {'supported': True, 'pattern': rule.pattern, 'slots': [{**s, 'start': s['start'] + left, 'end': s['end'] + left} for s in slots(piece)]}
        except shield.RuleError as error:
            item |= {'supported': False, 'reason': str(error), 'nearest': nearest(piece)}
        out.append(item)
    return out


def nearest(piece):
    """The supported form that shares most words, offered as a hint and never applied."""
    words = set(piece.lower().split())
    best = max(shield.PATTERNS, key=lambda k: len(words & set(shield.PATTERNS[k]['template'].split())))
    common = words & set(shield.PATTERNS[best]['template'].split()) - {'a', 'at', 'no', 'and', 'the', 'than', 'may', 'on'}
    return shield.PATTERNS[best]['template'] if len(common) >= 2 else None


def conflicts(rules):
    """Pairs of rules that cannot both allow anything, and pairs where the stricter one always decides."""
    out = []
    for i, a in enumerate(rules):
        for b in rules[i + 1:]:
            if a.pattern != b.pattern:
                continue
            if a.pattern == 'pool_only' and a.params['project'] == b.params['project'] and a.params['where'] == b.params['where'] and a.params['value'] != b.params['value']:
                out.append({'rules': [a.id, b.id], 'kind': 'conflict', 'message': f'Project {a.params["project"]} must run on {a.params["value"]} and on {b.params["value"]}. '
                                                                                  'No placement satisfies both, so every job of this project would wait.'})
            elif a.pattern in ('max_gpus_per_workload', 'temperature_guard') and a.params != b.params:
                out.append({'rules': [a.id, b.id], 'kind': 'stricter', 'message': f'Both rules apply, so the stricter one decides: "{min(a, b, key=lambda r: list(r.params.values())[0]).text}".'})
    return out


# ---------------------------------------------------------------- one decision

def read(action, path):
    value = action
    for key in path.split('.'):
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _letters(rule, action, verdict):
    """The events this action produces in the rule's automaton, or None when the rule does not look at it."""
    p, w, kind = rule.params, action.get('workload', {}), action.get('type')
    applies = p.get('kind') in (None, 'any', w.get('kind'))
    inside = 'hour' in action and 'start_hour' in p and shield._in_window(action['hour'], p['start_hour'], p['end_hour'])
    if rule.pattern == 'pool_only':
        return ['placed_outside' if verdict else 'placed_inside'] if kind == 'place' and w.get('project') == p['project'] else None
    if rule.pattern == 'temperature_guard':
        return ['placed_on_hot_gpu' if verdict else 'placed_on_cool_gpu'] if kind == 'place' else None
    if rule.pattern == 'reputation_floor':
        return ['placed_on_low_rep' if verdict else 'placed_on_trusted'] if kind == 'place' and applies else None
    if rule.pattern == 'max_gpus_per_workload':
        return ['admit_too_big' if verdict else 'admit_ok'] if kind == 'admit' else None
    if rule.pattern == 'quiet_hours':
        return (['quiet_hours_begin'] if inside else []) + ['kind_starts' if applies else 'other_starts'] if kind in ('admit', 'place') else None
    if rule.pattern == 'max_runtime':
        return ['workload_starts', 'limit_reached' if verdict else 'workload_ends'] if kind in ('admit', 'extend') and applies else None
    return None


def table(rule):
    """Every edge as a row: from, event, to, the guard behind it and where its evidence comes from. Counters are said to be counters."""
    guard, _, source = GUARDS[rule.pattern]
    guard, machine = guard.format(**rule.params), dfa.shield(rule.pattern, rule.params)
    if machine is None:
        cap = rule.params['units']
        rows = [('under_cap', 'take GPUs, total stays below the cap', 'under_cap'), ('under_cap', 'take GPUs, total equals the cap', 'at_cap'),
                ('under_cap', 'take GPUs, total passes the cap', 'VIOLATED'), ('at_cap', 'take any GPU', 'VIOLATED'), ('at_cap', 'release GPUs', 'under_cap'),
                ('under_cap', 'release GPUs', 'under_cap'), ('VIOLATED', 'any event', 'VIOLATED')]
        return {'machine': None, 'initial': 'under_cap', 'abstraction': f'A count has no fixed bound, so this is a three-state summary of a counter: below {cap:g}, exactly {cap:g}, above {cap:g}. '
                                                                       'The decision uses the exact count, not this summary.',
                'rows': [{'from': a, 'event': e, 'to': b, 'guard': guard, 'evidence': source, 'kind': 'denied' if b == 'VIOLATED' else 'allowed'} for a, e, b in rows]}
    public, names = dfa.public(machine), {s['id']: s for s in machine['states']}
    meaning = {x['letter']: x['meaning'] for x in machine['alphabet']}
    rows = [{'from': a, 'event': e, 'to': b, 'meaning': meaning.get(e, e), 'guard': guard, 'evidence': source,
             'kind': 'denied' if names[b]['violation'] else 'allowed' if names[b]['accepting'] else 'pending'}
            for a, edges in machine['delta'].items() for e, b in edges.items()]
    timed = rule.pattern in ('max_runtime', 'borrow_bound')
    return {'machine': public, 'initial': machine['initial'], 'abstraction': 'The timer is one event, limit_reached. The monitor keeps the real start time.' if timed else None, 'rows': rows}


def decide(rule, action):
    """Run the enforcing check on one action and place the result in the automaton."""
    found = shield.check([rule], action)
    verdict = 'allowed' if found is None else found.get('verdict', 'denied')
    _, fields, source = GUARDS[rule.pattern]
    fields = [f.format(**rule.params) for f in fields]
    observed = [{'field': f, 'value': read(action, f), 'missing': read(action, f) is None} for f in fields]
    letters = None if verdict == 'unknown' else _letters(rule, action, found)
    machine = dfa.shield(rule.pattern, rule.params)
    steps, consistent = [], None
    if letters and machine:
        state = machine['initial']
        for step in dfa.run(machine, letters):
            steps.append({'from': state, **step})
            state = step['state']
        consistent = (steps[-1]['verdict'] == 'violated') == (verdict == 'denied')
    looks = letters is not None or rule.pattern == 'max_units_window' or verdict != 'allowed'
    return {'verdict': verdict if looks else 'not_applicable', 'observed': observed, 'evidence': source, 'steps': steps, 'consistent': consistent,
            'message': found['message'] if found else 'The guard holds, so this rule allows the action.' if looks else 'This rule does not look at this kind of action.',
            'counterexample': found['counterexample'] if found else None, 'repair': repair(rule, action) if found else None}


def repair(rule, action):
    """The smallest change of one input that makes the same check pass. It is a proposal: nothing is applied."""
    p, w = rule.params, action.get('workload', {})
    field, new, who = None, None, 'request'
    if rule.pattern == 'max_units_window':
        room = p['units'] - action.get('held_by_member', 0)
        field, new = ('workload.units', room) if room > 0 else ('hour', int(p['end_hour']) % 24)
        who = 'request' if room > 0 else 'wait'
    elif rule.pattern == 'pool_only':
        field, new, who = f'gpu.{p["where"]}', p['value'], 'placement'
    elif rule.pattern == 'temperature_guard':
        field, new, who = 'gpu.temp_c', p['max_temp'], 'wait'
    elif rule.pattern == 'reputation_floor':
        field, new, who = 'gpu.reputation', p['min_reputation'], 'placement'
    elif rule.pattern == 'quiet_hours':
        field, new, who = 'hour', int(p['end_hour']) % 24, 'wait'
    elif rule.pattern == 'max_runtime':
        field, new = 'workload.max_seconds', p['hours'] * 3600
    elif rule.pattern == 'max_gpus_per_workload':
        field, new = 'workload.units', p['units']
    if field is None:
        return None
    changed = {**action, 'workload': dict(w), 'gpu': dict(action.get('gpu') or {})}
    *path, last = field.split('.')
    target = changed[path[0]] if path else changed
    target[last] = new
    if rule.pattern == 'temperature_guard':
        target['temp_age_s'] = 0
    return {'field': field, 'from': read(action, field), 'to': new, 'works': shield.check([rule], changed) is None, 'by': OWNER_OF_CHANGE[who],
            'note': 'Proposal only. The rule and the request are unchanged until a person approves one of them.'}


def explain(source, action=None):
    parts = segments(source)
    rules = [shield.compile_rule(s['text'], f's{i + 1}') for i, s in enumerate(parts) if s['supported']]
    out = []
    for rule in rules:
        part = next(s for i, s in enumerate(parts) if f's{i + 1}' == rule.id)
        out.append({'id': rule.id, 'source': part['text'], 'pattern': rule.pattern, 'label': shield.PATTERNS[rule.pattern]['label'], 'params': rule.params,
                    'meaning': rule.text, 'ltlf': rule.ltlf, 'slots': part['slots'], 'automaton': table(rule), 'decision': decide(rule, action) if action else None})
    verdicts = [r['decision']['verdict'] for r in out if r['decision']]
    return {'segments': parts, 'rules': out, 'conflicts': conflicts(rules),
            'verdict': None if not action else 'denied' if 'denied' in verdicts else 'unknown' if 'unknown' in verdicts else 'allowed',
            'unsupported': [s for s in parts if not s['supported']]}


# ---------------------------------------------------------------- planning against the independent monitor

RANK = {'end': 0, 'tick': 2}  # at one instant an end counts before a deadline is judged, and a start comes between


def replay(rules, events, until=None, clock=None, state=None):
    """Feed committed events to the monitor in time order. Late, repeated and contradictory events are counted, not hidden."""
    seen, clean, notes = set(), [], {'repeated': 0, 'out_of_order': 0, 'end_without_start': 0}
    last = float('-inf')
    for i, e in enumerate(events):
        key = e.get('event_id', ('row', i))
        if key in seen:
            notes['repeated'] += 1
            continue
        seen.add(key)
        notes['out_of_order'] += e['at'] < last
        last = max(last, e['at'])
        clean.append(e)
    monitor = shield.RuntimeMonitor(rules, clock=clock, state=state)
    clean.sort(key=lambda e: (e['at'], RANK.get(e['name'], 1)))
    first = None
    for n, e in enumerate(clean, 1):
        if e['name'] == 'end' and e.get('id') not in monitor.running:
            notes['end_without_start'] += 1
        monitor.event(e['name'], e['at'], **{k: v for k, v in e.items() if k not in ('name', 'at', 'event_id')})
        if monitor.violations and first is None:
            first = n
    if until is not None:
        monitor.event('tick', until)
        if monitor.violations and first is None:
            first = len(clean) + 1
    return {'violations': monitor.violations, 'unknown': monitor.unknown, 'still_running': sorted(monitor.running), 'notes': notes, 'state': monitor.state(),
            'shortest_violating_prefix': None if first is None else clean[:first], 'events': len(clean)}


def compare(rules, attempts, until=None, clock=None):
    """Check every attempt before it commits, then give the monitor only what was committed. The monitor also sees the unfiltered
    attempts once, to show what would have happened without prevention."""
    clock = clock or (lambda at: time.localtime(at).tm_hour)
    planned, committed, refused, held = [], [], set(), {}
    for e in sorted(attempts, key=lambda e: e['at']):
        if e['name'] != 'start':
            if e.get('id') not in refused:
                committed.append(e)
            if e['name'] == 'end':
                held.pop(e.get('id'), None)
            continue
        w = e.get('workload') or {'id': e['id'], 'kind': e.get('kind')}
        before = sum(u for who, u in held.values() if who == w.get('member'))
        found = None
        for kind in ('admit', 'place') if e.get('gpu') else ('admit',):
            found = found or shield.check(rules, {'type': kind, 'hour': clock(e['at']), 'workload': w, 'gpu': e.get('gpu'), 'held_by_member': before})
        planned.append({'at': e['at'], 'id': e['id'], 'verdict': 'allowed' if not found else found.get('verdict', 'denied'), 'rule': found and found['rule'], 'message': found and found['message']})
        if found:
            refused.add(e['id'])
        else:
            held[e['id']] = (w.get('member'), w.get('units', 0))
            committed.append(e)
    return {'planned': planned, 'committed': replay(rules, committed, until, clock), 'without_prevention': replay(rules, attempts, until, clock),
            'note': 'The two event lists differ because a refused start never happens. A violation in the committed list means something other than '
                    'the scheduler broke a rule, for example a job that ran past its end time.'}


def committed_events(db, org_id, since):
    """Start and end events of real and simulated jobs from the database, with the last GPU reading before each start."""
    from ..db import Member
    from .models import Gpu, Node, Project, TelemetrySample, Workload
    from .verification import reputation
    people = dict(db.execute(select(Member.id, Member.username).where(Member.org_id == org_id)).all())
    projects = dict(db.execute(select(Project.id, Project.slug).where(Project.org_id == org_id)).all())
    out = []
    for w in db.scalars(select(Workload).where(Workload.org_id == org_id, Workload.started_at.is_not(None), Workload.started_at >= since).order_by(Workload.started_at)):
        gpu = db.get(Gpu, w.placement[0]['gpu_id']) if w.placement else None
        node = db.get(Node, gpu.node_id) if gpu else None
        sample = db.scalar(select(TelemetrySample).where(TelemetrySample.gpu_id == gpu.id, TelemetrySample.at <= w.started_at + 10, TelemetrySample.at >= w.started_at - 30)
                           .order_by(TelemetrySample.at.desc()).limit(1)) if gpu else None
        reading = {'id': gpu.id, 'pool': node.pool, 'site': node.site, 'reputation': reputation(gpu.rep_alpha, gpu.rep_beta),
                   'temp_c': sample.metrics.get('temp_c') if sample else None} if gpu else None
        units = sum(p.get('units', 1) for p in w.placement or [])
        out.append({'name': 'start', 'at': w.started_at, 'id': w.id, 'kind': w.kind, 'event_id': f'{w.id}:{w.fence}:start', 'gpu': reading,
                    'workload': {'id': w.id, 'kind': w.kind, 'units': units, 'member': people.get(w.member_id), 'project': projects.get(w.project_id)}})
        if w.finished_at:
            out.append({'name': 'end', 'at': w.finished_at, 'id': w.id, 'event_id': f'{w.id}:{w.fence}:end'})
    return out


def runtime(db, org_id, since, now=None):
    from .allocation import active_rules
    rules = active_rules(db, org_id)
    found = replay(rules, committed_events(db, org_id, since), now or time.time())
    return {**{k: found[k] for k in ('violations', 'unknown', 'still_running', 'notes', 'events')}, 'rules': [{'id': r.id, 'text': r.text} for r in rules], 'since': since,
            'limits': 'Built from the last start and end of each job. Earlier attempts of a requeued job, and borrowing history, are not stored and are not judged here.'}


# ---------------------------------------------------------------- fixed examples (T05)

def scenarios():
    """Accepted, refused and unknown variants of the rules the roadmap names, computed now by the enforcing code."""
    gpu = {'id': 'lab-1:0', 'pool': 'campus', 'site': 'campus', 'temp_c': 61, 'temp_age_s': 2, 'reputation': 0.9}
    job = {'id': 'job-1', 'member': 'asha', 'role': 'consumer', 'project': 'vision', 'kind': 'train', 'units': 1, 'max_seconds': 3600}
    cases = [
        ('Pool restriction', 'project vision runs only on pool campus', [('right pool', {'type': 'place', 'hour': 11, 'workload': job, 'gpu': gpu}),
                                                                       ('wrong pool', {'type': 'place', 'hour': 11, 'workload': job, 'gpu': {**gpu, 'pool': 'twin'}})]),
        ('Daytime cap', 'Students can hold at most 2 GPUs between 9:00 and 18:00',
         [('1.5 held, asks for 0.5', {'type': 'admit', 'hour': 17, 'held_by_member': 1.5, 'workload': {**job, 'units': 0.5}}),
          ('1.5 held, asks for 1', {'type': 'admit', 'hour': 17, 'held_by_member': 1.5, 'workload': job}),
          ('same request at 18:00', {'type': 'admit', 'hour': 18, 'held_by_member': 1.5, 'workload': job})]),
        ('Run time limit', 'train workloads must finish within 2 hours', [('one hour planned', {'type': 'admit', 'hour': 11, 'workload': job}),
                                                                          ('three hours planned', {'type': 'admit', 'hour': 11, 'workload': {**job, 'max_seconds': 10800}})]),
        ('Hot GPU', 'no new work on GPUs hotter than 80 C', [('61 C', {'type': 'place', 'hour': 11, 'workload': job, 'gpu': gpu}),
                                                            ('86 C', {'type': 'place', 'hour': 11, 'workload': job, 'gpu': {**gpu, 'temp_c': 86}}),
                                                            ('no reading', {'type': 'place', 'hour': 11, 'workload': job, 'gpu': {**gpu, 'temp_c': None}})]),
    ]
    out = [{'title': title, 'source': source, **{k: v for k, v in explain(source)['rules'][0].items() if k in ('pattern', 'slots', 'ltlf', 'meaning', 'automaton')},
            'cases': [{'name': name, 'action': action, **decide(shield.compile_rule(source, 'demo'), action)} for name, action in actions]} for title, source, actions in cases]
    runtime_rule = shield.compile_rule('train workloads must finish within 2 hours', 'limit')
    borrow = shield.compile_rule('no project may borrow more than 50% above its quota for longer than 1 hour', 'borrow')
    h = 3600
    late = [{'name': 'start', 'at': 0, 'id': 'on-time', 'kind': 'train', 'workload': job}, {'name': 'end', 'at': 2 * h, 'id': 'on-time'},
            {'name': 'start', 'at': 10, 'id': 'late', 'kind': 'train', 'workload': {**job, 'id': 'late'}}, {'name': 'end', 'at': 10 + 2.5 * h, 'id': 'late'}]
    use = [{'name': 'usage', 'at': at, 'project': 'vision', 'used': used, 'quota': 2} for at, used in ((0, 2), (600, 4), (2400, 4), (4100, 4), (4300, 4), (4400, 2))]
    hour = lambda at: int(at // 3600) % 24  # noqa: E731  fixed clock so the example never depends on this computer
    return {'decisions': out, 'runtime': [
        {'title': 'A job that ran past its limit', 'rule': runtime_rule.text, **compare([runtime_rule], late, 3 * h, hour)},
        {'title': 'Borrowing that was not returned in time', 'rule': borrow.text, **compare([borrow], use, 4400, hour)}],
        'conflict': explain('project vision runs only on pool campus. project vision runs only on pool twin')['conflicts'],
        'refused_text': explain('Students should usually be nice about GPUs; a workload may use at most 2 GPUs')['segments']}
