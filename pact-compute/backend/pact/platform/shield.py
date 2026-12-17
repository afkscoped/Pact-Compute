"""Policy shield: operator rules compiled to LTLf formulas and monitor automata that every scheduling action must pass.

This follows "safe reinforcement learning via shielding" (Alshiekh et al., AAAI 2018): before an action (admit,
place, extend) is committed it is stepped through every active rule's monitor; if any monitor would enter its
violating state the action is refused, and the run that leads there (the counterexample) is returned so the user
sees exactly why. The same monitors also run independently on the event stream (runtime verification), so a
violation caused by something other than the scheduler (an agent, a bug, a manual change) is still detected.

Each rule is one pattern with typed parameters. A rule written in plain English is matched against the pattern
grammar below; anything that does not match is rejected rather than guessed.
"""
import math
import re
import time
from dataclasses import dataclass

FRESH_S = 30  # oldest sensor reading a safety rule may rely on

PATTERNS = {
    'max_units_window': {
        'label': 'Per-user GPU cap in a time window', 'scope': 'member', 'family': 'invariant (counter)',
        'params': ('who', 'units', 'start_hour', 'end_hour'),
        'template': '{who} may hold at most {units} GPUs between {start_hour}:00 and {end_hour}:00',
        'ltlf': 'G((hour in [{start_hour},{end_hour})) -> held(user) <= {units})',
        'states': ['under_cap', 'at_cap', 'VIOLATED'],
    },
    'pool_only': {
        'label': 'Project restricted to a pool or site', 'scope': 'project', 'family': 'invariant',
        'params': ('project', 'where', 'value'),
        'template': 'project {project} runs only on {where} {value}',
        'ltlf': 'G(place(w) & project(w)={project} -> {where}(node)={value})',
        'states': ['ok', 'VIOLATED'],
    },
    'temperature_guard': {
        'label': 'No new work on hot GPUs', 'scope': 'gpu', 'family': 'invariant',
        'params': ('max_temp',),
        'template': 'no new work on GPUs hotter than {max_temp} C',
        'ltlf': 'G(place(w,g) -> temp(g) <= {max_temp})',
        'states': ['ok', 'VIOLATED'],
    },
    'reputation_floor': {
        'label': 'Minimum node reputation', 'scope': 'gpu', 'family': 'invariant',
        'params': ('kind', 'min_reputation'),
        'template': '{kind} workloads need GPUs with reputation at least {min_reputation}',
        'ltlf': 'G(place(w,g) & kind(w)={kind} -> rep(g) >= {min_reputation})',
        'states': ['ok', 'VIOLATED'],
    },
    'quiet_hours': {
        'label': 'No starts in quiet hours', 'scope': 'workload', 'family': 'invariant',
        'params': ('kind', 'start_hour', 'end_hour'),
        'template': 'no {kind} workloads start between {start_hour}:00 and {end_hour}:00',
        'ltlf': 'G(start(w) & kind(w)={kind} -> !(hour in [{start_hour},{end_hour})))',
        'states': ['ok', 'VIOLATED'],
    },
    'max_runtime': {
        'label': 'Maximum runtime', 'scope': 'workload', 'family': 'bounded response',
        'params': ('kind', 'hours'),
        'template': '{kind} workloads must finish within {hours} hours',
        'ltlf': 'G(start(w) & kind(w)={kind} -> F[<= {hours}h] end(w))',
        'states': ['idle', 'running(t)', 'VIOLATED'],
    },
    'max_gpus_per_workload': {
        'label': 'GPUs per workload', 'scope': 'workload', 'family': 'invariant',
        'params': ('units',),
        'template': 'a workload may use at most {units} GPUs',
        'ltlf': 'G(admit(w) -> units(w) <= {units})',
        'states': ['ok', 'VIOLATED'],
    },
    'borrow_bound': {
        'label': 'Bounded borrowing', 'scope': 'project', 'family': 'bounded response',
        'params': ('percent', 'hours'),
        'template': 'no project may borrow more than {percent}% above its quota for longer than {hours} hours',
        'ltlf': 'G(over(p) > {percent}% -> F[<= {hours}h] over(p) <= {percent}%)',
        'states': ['within', 'over(t)', 'VIOLATED'],
    },
}
KINDS = ('train', 'batch', 'interactive', 'inference', 'distributed', 'any')
WHO = {'students': 'consumer', 'consumers': 'consumer', 'users': 'any', 'each user': 'any', 'researchers': 'researcher', 'everyone': 'any'}


class RuleError(ValueError):
    pass


@dataclass
class Rule:
    id: str
    pattern: str
    params: dict
    source: str = ''

    @property
    def ltlf(self):
        return PATTERNS[self.pattern]['ltlf'].format(**self.params)

    @property
    def text(self):
        return PATTERNS[self.pattern]['template'].format(**self.params)


def _hour(token):
    token = token.strip().lower().replace('.', ':')
    m = re.fullmatch(r'(\d{1,2})(?::(\d{2}))?\s*(am|pm)?', token)
    if not m:
        raise RuleError(f'Cannot read the time "{token}".')
    hour = int(m.group(1)) % 24
    if m.group(3) == 'pm' and hour < 12:
        hour += 12
    if m.group(3) == 'am' and hour == 12:
        hour = 0
    return hour


def _kind(token):
    token = (token or 'any').lower().rstrip('s')
    token = {'training': 'train', 'job': 'any', 'workload': 'any', 'all': 'any'}.get(token, token)
    if token not in KINDS:
        raise RuleError(f'Unknown workload kind "{token}". Use one of {", ".join(KINDS)}.')
    return token


TIME = r'(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)'
GRAMMAR = [
    ('max_units_window', re.compile(rf'^(students|consumers|users|each user|researchers|everyone) (?:may|can) (?:hold|use) at most (\d+(?:\.\d+)?) gpus? (?:between|from) {TIME} (?:and|to) {TIME}$'),
     lambda m: {'who': WHO[m[1]], 'units': float(m[2]), 'start_hour': _hour(m[3]), 'end_hour': _hour(m[4])}),
    ('pool_only', re.compile(r'^project ([a-z][a-z0-9-]+) (?:may )?runs? only (?:on|at) (pool|site) ([a-z0-9-]+)$'),
     lambda m: {'project': m[1], 'where': m[2], 'value': m[3]}),
    ('temperature_guard', re.compile(r'^no new work on gpus? (?:hotter than|above) (\d+)\s*(?:c|°c|degrees(?: c)?)?$'),
     lambda m: {'max_temp': float(m[1])}),
    ('reputation_floor', re.compile(r'^(\w+) workloads? (?:need|require) gpus? with reputation (?:at least|of at least|>=) (0?\.\d+|1(?:\.0+)?)$'),
     lambda m: {'kind': _kind(m[1]), 'min_reputation': float(m[2])}),
    ('quiet_hours', re.compile(rf'^no (\w+) workloads? (?:may )?starts? (?:between|from) {TIME} (?:and|to) {TIME}$'),
     lambda m: {'kind': _kind(m[1]), 'start_hour': _hour(m[2]), 'end_hour': _hour(m[3])}),
    ('max_runtime', re.compile(r'^(\w+) workloads? must (?:finish|end|stop) within (\d+(?:\.\d+)?) hours?$'),
     lambda m: {'kind': _kind(m[1]), 'hours': float(m[2])}),
    ('max_gpus_per_workload', re.compile(r'^(?:a|each) workload (?:may|can) use at most (\d+(?:\.\d+)?) gpus?$'),
     lambda m: {'units': float(m[1])}),
    ('borrow_bound', re.compile(r'^no project may borrow more than (\d+)\s*% (?:above|over) its quota for (?:longer|more) than (\d+(?:\.\d+)?) hours?$'),
     lambda m: {'percent': float(m[1]), 'hours': float(m[2])}),
]


def compile_rule(source, rule_id='draft'):
    text = re.sub(r'\s+', ' ', source.strip().lower()).rstrip('.')
    for pattern, regex, build in GRAMMAR:
        m = regex.match(text)
        if m:
            return Rule(rule_id, pattern, build(m), source.strip())
    examples = '; '.join(p['template'] for p in list(PATTERNS.values())[:4])
    raise RuleError(f'This sentence does not match a supported rule pattern. Examples: {examples}.')


def from_params(pattern, params, rule_id='draft'):
    if pattern not in PATTERNS:
        raise RuleError('Unknown pattern.')
    missing = [p for p in PATTERNS[pattern]['params'] if p not in params]
    if missing:
        raise RuleError(f'Missing parameters: {", ".join(missing)}.')
    rule = Rule(rule_id, pattern, {k: params[k] for k in PATTERNS[pattern]['params']})
    rule.source = rule.text
    return rule


def _in_window(hour, start, end):
    start, end = int(start), int(end)
    return start <= hour < end if start <= end else hour >= start or hour < end


def _applies(kind, wanted):
    return wanted == 'any' or kind == wanted


def check(rules, action):
    """Shield one action. `action` keys: type (admit|place|extend), hour, workload {id, member, role, project, kind,
    units, max_seconds}, gpu {id, node_id, pool, site, temp_c, reputation} (place only), held_by_member (units the
    member already holds). Returns None or a violation dict with the counterexample run."""
    w = action.get('workload', {})
    g = action.get('gpu') or {}
    hour = action.get('hour', 0)
    for rule in rules:
        p = rule.params
        verdict = None
        if rule.pattern == 'max_units_window' and action['type'] in ('admit', 'place') and (p['who'] == 'any' or w.get('role') == p['who']):
            if _in_window(hour, p['start_hour'], p['end_hour']):
                held = action.get('held_by_member', 0.0)
                after = held + w.get('units', 0)
                if after > p['units'] + 1e-9:
                    verdict = [f"q0 under_cap (holds {held:g} GPU)",
                               f"--{action['type']}({w.get('member')}, +{w.get('units', 0):g} GPU, {hour:02d}:00)-->",
                               f"q2 VIOLATED: would hold {after:g} GPU, cap {p['units']:g} in {p['start_hour']:02d}:00-{p['end_hour']:02d}:00"]
        elif rule.pattern == 'pool_only' and action['type'] == 'place' and w.get('project') == p['project']:
            actual = g.get(p['where'])
            if actual != p['value']:
                verdict = ['q0 ok', f"--place({w.get('id')}, {g.get('id')})-->", f"q1 VIOLATED: {p['where']} is {actual}, rule requires {p['value']}"]
        elif rule.pattern == 'temperature_guard' and action['type'] == 'place':
            temp, age = g.get('temp_c'), g.get('temp_age_s') or 0
            if temp is None or not math.isfinite(temp) or age > FRESH_S:  # a missing sensor is not a cool GPU
                return _found(rule, g, ['q0 ok', f"--place({w.get('id')}, {g.get('id')}, " + ('no temperature reading' if temp is None else f'last reading {age:.0f} s old') + ')-->',
                                        f'? UNKNOWN: waiting for a temperature reading from the last {FRESH_S} s'], 'unknown')
            if temp > p['max_temp']:
                verdict = ['q0 ok', f"--place({w.get('id')}, {g.get('id')} at {temp:.0f} C)-->", f"q1 VIOLATED: above {p['max_temp']:g} C"]
        elif rule.pattern == 'reputation_floor' and action['type'] == 'place' and _applies(w.get('kind'), p['kind']):
            rep = g.get('reputation', 1.0)
            if rep < p['min_reputation']:
                verdict = ['q0 ok', f"--place({w.get('id')}, {g.get('id')} rep {rep:.2f})-->", f"q1 VIOLATED: reputation below {p['min_reputation']:g}"]
        elif rule.pattern == 'quiet_hours' and action['type'] in ('admit', 'place') and _applies(w.get('kind'), p['kind']):
            if _in_window(hour, p['start_hour'], p['end_hour']):
                verdict = ['q0 ok', f"--start({w.get('id')}, {w.get('kind')}, {hour:02d}:00)-->",
                           f"q1 VIOLATED: starts are not allowed {p['start_hour']:02d}:00-{p['end_hour']:02d}:00"]
        elif rule.pattern == 'max_runtime' and action['type'] in ('admit', 'extend') and _applies(w.get('kind'), p['kind']):
            seconds = w.get('max_seconds') or 0
            if seconds > p['hours'] * 3600 + 1e-6:
                verdict = ['q0 idle', f"--start({w.get('id')}, planned {seconds / 3600:.2f} h)--> q1 running(0)",
                           f"... no end(w) within {p['hours']:g} h --> q2 VIOLATED"]
        elif rule.pattern == 'max_gpus_per_workload' and action['type'] == 'admit':
            if w.get('units', 0) > p['units'] + 1e-9:
                verdict = ['q0 ok', f"--admit({w.get('id')}, {w.get('units'):g} GPU)-->", f"q1 VIOLATED: cap {p['units']:g} GPU per workload"]
        if verdict:
            return _found(rule, g, verdict, 'denied')
    return None


def _found(rule, gpu, run, verdict):
    return {'rule': rule.id, 'pattern': rule.pattern, 'ltlf': rule.ltlf, 'text': rule.text, 'counterexample': run, 'verdict': verdict,
            'message': f'{"Waiting on" if verdict == "unknown" else "Blocked by"} rule "{rule.text}": {run[-1].split(": ", 1)[-1]}', 'gpu_id': gpu.get('id')}


class RuntimeMonitor:
    """Independent runtime verification over the event stream for the bounded-response rules (max_runtime,
    borrow_bound) and the invariants. Feed events in time order; violations accumulate. `clock` turns an event time into the
    local hour, by default with this computer's time zone as the scheduler does. `state` continues after a restart."""

    def __init__(self, rules, clock=None, state=None):
        self.rules = rules
        self.clock = clock or (lambda at: time.localtime(at).tm_hour)
        state = state or {}
        self.running = {k: tuple(v) for k, v in state.get('running', {}).items()}  # workload id -> (start, kind, member, units)
        self.expired = set(state.get('expired', ()))  # (rule, workload) already reported as too long
        self.over_since = dict(state.get('over_since', {}))  # project -> time it went above the borrow threshold
        self.violations = []
        self.unknown = []  # guards that had no usable evidence: neither a pass nor a violation

    def state(self):
        return {'running': {k: list(v) for k, v in self.running.items()}, 'expired': sorted(self.expired), 'over_since': dict(self.over_since)}

    def event(self, name, at, **data):
        # Deadlines first: an end that arrives after the limit must not remove the job before it is judged.
        for rule in self.rules:
            if rule.pattern != 'max_runtime':
                continue
            for wid, (start, wkind, _, _) in list(self.running.items()):
                if f'{rule.id}/{wid}' not in self.expired and _applies(wkind, rule.params['kind']) and at - start > rule.params['hours'] * 3600:
                    self._violate(rule, at, f'workload {wid} ran longer than {rule.params["hours"]:g} h',
                                  ['q0 idle', f'--start({wid})--> q1 running(0)', f'... {(at - start) / 3600:.2f} h without end --> q2 VIOLATED'])
                    self.expired.add(f'{rule.id}/{wid}')  # reported once per rule; the job still holds its GPU
        if name == 'start':
            w = data.get('workload') or {}
            held = sum(units for wid, (_, _, member, units) in self.running.items() if wid != data['id'] and member and member == w.get('member'))
            self.running[data['id']] = (at, data.get('kind', 'any'), w.get('member'), w.get('units', 0))
            for rule in self.rules:
                if rule.pattern != 'max_runtime':
                    action = {'hour': self.clock(at), 'workload': data.get('workload', {'id': data['id'], 'kind': data.get('kind')}),
                              'gpu': data.get('gpu'), 'held_by_member': data.get('held_by_member', held)}
                    shielded = check([rule], {**action, 'type': 'admit'}) or ('gpu' in data and check([rule], {**action, 'type': 'place'}))
                    if shielded:
                        (self.unknown if shielded['verdict'] == 'unknown' else self.violations).append({'at': at, **shielded})
        elif name == 'end':
            self.running.pop(data['id'], None)
        elif name == 'usage':  # project usage sample: project, used, quota
            for rule in self.rules:
                if rule.pattern != 'borrow_bound':
                    continue
                q = data['quota']
                over = q > 0 and data['used'] > q * (1 + rule.params['percent'] / 100)
                project = data['project']
                if over:
                    self.over_since.setdefault(project, at)
                    if at - self.over_since[project] > rule.params['hours'] * 3600:
                        self._violate(rule, at, f"project {project} above {rule.params['percent']:g}% borrowing for more than {rule.params['hours']:g} h",
                                      ['q0 within', f'--usage({project}, {data["used"]:.2f}/{q:g})--> q1 over(0)', f'... {rule.params["hours"]:g} h later still over --> q2 VIOLATED'])
                        self.over_since[project] = at
                else:
                    self.over_since.pop(project, None)

    def _violate(self, rule, at, message, trace):
        self.violations.append({'at': at, 'rule': rule.id, 'pattern': rule.pattern, 'ltlf': rule.ltlf, 'text': rule.text,
                                'message': message, 'counterexample': trace})


def catalogue():
    return [{'pattern': key, **{k: v for k, v in value.items()}} for key, value in PATTERNS.items()]
