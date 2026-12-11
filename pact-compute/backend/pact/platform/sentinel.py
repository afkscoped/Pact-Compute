"""Sentinel: Nagios Core state semantics for GPU nodes.

Implemented from the Nagios Core 4 documentation:
  * states OK, WARNING, CRITICAL, UNKNOWN with plugin output and performance data ('label=value;warn;crit;min;max');
  * a non-OK result first becomes a SOFT state and is retried every retry_interval; after max_check_attempts
    consecutive non-OK results it becomes HARD; notifications are sent on HARD changes and recoveries only;
  * flap detection over the last 21 results with weighted percent state change (recent results weigh more) and
    high/low thresholds; notifications are suppressed while flapping;
  * host dependencies: if the node's agent is down, its GPU services are UNREACHABLE and do not notify;
  * acknowledgements suppress repeat problem notifications until recovery; scheduled downtime suppresses all.
The checks themselves (evaluate_*) take a GPU's latest metrics and return (state, output, perfdata).
"""
from dataclasses import dataclass, field

OK, WARNING, CRITICAL, UNKNOWN = 'OK', 'WARNING', 'CRITICAL', 'UNKNOWN'
SEVERITY = {OK: 0, WARNING: 1, CRITICAL: 2, UNKNOWN: 3}
HISTORY = 21
FLAP_HIGH, FLAP_LOW = 20.0, 5.0  # Nagios default service flap thresholds
# NVIDIA XID codes (driver error log). Fatal ones usually need a reset or a node drain.
XID = {
    13: ('Graphics engine exception', WARNING), 31: ('GPU memory page fault', WARNING), 43: ('GPU stopped processing', CRITICAL),
    45: ('Preemptive cleanup', WARNING), 48: ('Double-bit ECC error', CRITICAL), 61: ('Internal micro-controller breakpoint', CRITICAL),
    62: ('Internal micro-controller halt', CRITICAL), 63: ('ECC page retirement or row remapping', WARNING),
    64: ('ECC row remapping failure', CRITICAL), 74: ('NVLink error', CRITICAL), 79: ('GPU has fallen off the bus', CRITICAL),
    92: ('High single-bit ECC error rate', WARNING), 94: ('Contained ECC error', WARNING), 95: ('Uncontained ECC error', CRITICAL),
    119: ('GSP RPC timeout', CRITICAL), 120: ('GSP error', CRITICAL),
}
DRAIN_XIDS = {43, 48, 64, 74, 79, 95, 119, 120}


@dataclass
class CheckState:
    state: str = 'PENDING'
    state_type: str = 'HARD'
    attempt: int = 1
    max_attempts: int = 3
    history: list = field(default_factory=list)
    flapping: bool = False
    percent_change: float = 0.0
    acknowledged: bool = False


@dataclass
class Outcome:
    hard_change: bool = False
    soft_change: bool = False
    notifications: list = field(default_factory=list)  # (kind, suppressed_reason or None)
    event_handler: bool = False


def percent_state_change(history):
    """Nagios curved percent state change over the last 21 results: walking from oldest to newest the weight grows
    from 0.80 by 0.02 per step, each state change adds its weight, and the sum is scaled to 20 transitions."""
    weight, changes = 0.80, 0.0
    for i in range(1, len(history)):
        if history[i] != history[i - 1]:
            changes += weight
        weight += 0.02
    return round(changes * 100 / (HISTORY - 1), 2)


def process(check: CheckState, result: str, unreachable=False, in_downtime=False):
    """Apply one check result to the state. Mutates `check` and returns what happened."""
    out = Outcome()
    previous, previous_type = check.state, check.state_type
    if result == OK:
        if previous not in (OK, 'PENDING'):
            out.soft_change = previous_type == 'SOFT'
            out.hard_change = previous_type == 'HARD'
            if out.hard_change:
                out.notifications.append('RECOVERY')
            out.event_handler = True
        check.state, check.state_type, check.attempt = OK, 'HARD', 1
        check.acknowledged = False
    else:
        if previous in (OK, 'PENDING'):
            check.state, check.attempt = result, 1
            if check.max_attempts <= 1:
                check.state_type = 'HARD'
                out.hard_change = True
                out.notifications.append('PROBLEM')
            else:
                check.state_type = 'SOFT'
                out.soft_change = True
            out.event_handler = True
        elif previous_type == 'SOFT':
            check.state = result
            check.attempt += 1
            if check.attempt >= check.max_attempts:
                check.state_type = 'HARD'
                out.hard_change = True
                out.notifications.append('PROBLEM')
            else:
                out.soft_change = result != previous
            out.event_handler = True
        else:  # HARD non-OK
            if result != previous:
                check.state = result
                out.hard_change = True
                out.notifications.append('PROBLEM')
                out.event_handler = True
    check.history = (check.history + [result])[-HISTORY:]
    check.percent_change = percent_state_change(check.history)
    if not check.flapping and check.percent_change >= FLAP_HIGH:
        check.flapping = True
        out.notifications.append('FLAPPINGSTART')
    elif check.flapping and check.percent_change < FLAP_LOW:
        check.flapping = False
        out.notifications.append('FLAPPINGSTOP')
    suppressed = []
    for kind in out.notifications:
        why = None
        if in_downtime:
            why = 'downtime'
        elif unreachable and kind in ('PROBLEM', 'RECOVERY'):
            why = 'unreachable'
        elif check.flapping and kind in ('PROBLEM', 'RECOVERY'):
            why = 'flapping'
        elif check.acknowledged and kind == 'PROBLEM':
            why = 'acknowledged'
        suppressed.append((kind, why))
    out.notifications = suppressed
    return out


def perf(label, value, warn=None, crit=None, lo=None, hi=None, unit=''):
    def f(v):
        return '' if v is None else (f'{v:g}' if isinstance(v, (int, float)) else str(v))
    return f"{label}={f(value)}{unit};{f(warn)};{f(crit)};{f(lo)};{f(hi)}"


def parse_plugin_output(text, exit_code):
    """Accept a classic Nagios plugin result ('OK - text | perf') pushed by an agent as a passive check."""
    state = {0: OK, 1: WARNING, 2: CRITICAL}.get(int(exit_code), UNKNOWN)
    output, _, perfdata = (text or '').partition('|')
    return state, output.strip()[:400], perfdata.strip()[:400]


# ---------------------------------------------------------------- GPU checks

def evaluate_temp(m, warn=83, crit=90, owner_max=None):
    t = m.get('temp_c')
    if t is None:
        return UNKNOWN, 'No temperature reading.', ''
    crit_at = min(crit, owner_max) if owner_max else crit
    state = CRITICAL if t >= crit_at else WARNING if t >= warn else OK
    extra = f' (owner limit {owner_max:g} C)' if owner_max and t >= owner_max else ''
    return state, f'GPU temperature {t:.0f} C{extra}', perf('temp', round(t, 1), warn, crit_at, 0, 110, 'C')


def evaluate_xid(m):
    code = int(m.get('xid') or 0)
    if not code:
        return OK, 'No XID errors reported.', perf('xid', 0)
    text, state = XID.get(code, (f'XID {code}', WARNING))
    return state, f'XID {code}: {text}', perf('xid', code)


def evaluate_ecc(m):
    dbe = m.get('ecc_dbe')
    if dbe is None:
        return OK, 'ECC not reported by this GPU (consumer GPUs usually have no ECC).', ''
    return (CRITICAL if dbe else OK), f'{int(dbe)} uncorrectable (double-bit) ECC errors', perf('ecc_dbe', int(dbe), 0, 1)


def evaluate_throttle(m):
    reasons = set(m.get('throttle') or [])
    if not reasons:
        return OK, 'No clock throttling.', ''
    if {'hw_slowdown', 'hw_power_brake', 'hw_thermal_slowdown'} & reasons:
        return CRITICAL, 'Hardware slowdown: ' + ', '.join(sorted(reasons)), ''
    if {'sw_thermal_slowdown', 'sw_power_cap'} & reasons:
        return WARNING, 'Throttling: ' + ', '.join(sorted(reasons)), ''
    return OK, 'Clocks limited by: ' + ', '.join(sorted(reasons)), ''


def evaluate_heartbeat(age_seconds, warn=15, crit=30):
    if age_seconds is None:
        return UNKNOWN, 'Agent has never reported.', ''
    state = CRITICAL if age_seconds >= crit else WARNING if age_seconds >= warn else OK
    return state, f'Last heartbeat {age_seconds:.0f} s ago', perf('age', round(age_seconds, 1), warn, crit, 0, None, 's')


def evaluate_idle_allocation(util_window, minutes, warn_minutes=15, crit_minutes=45, threshold=5.0):
    """util_window: utilisation samples (percent) of a GPU that holds a running workload over the last `minutes`."""
    if not util_window:
        return OK, 'No allocated workload on this GPU.', ''
    mean = sum(util_window) / len(util_window)
    if mean >= threshold:
        return OK, f'Allocated GPU busy ({mean:.0f}% average).', perf('util', round(mean, 1), threshold)
    state = CRITICAL if minutes >= crit_minutes else WARNING if minutes >= warn_minutes else OK
    return state, f'Allocated but idle: {mean:.1f}% average utilisation for {minutes:.0f} min', perf('util', round(mean, 1), threshold)


def evaluate_power(m):
    p, limit = m.get('power_w'), m.get('power_limit_w')
    if p is None:
        return UNKNOWN, 'No power reading.', ''
    if limit:
        state = WARNING if p >= 0.98 * limit else OK
        return state, f'Board power {p:.0f} W of {limit:.0f} W limit', perf('power', round(p, 1), round(0.98 * limit, 1), None, 0, limit, 'W')
    return OK, f'Board power {p:.0f} W', perf('power', round(p, 1), unit='W')


def evaluate_passport_drift(measured_factor, passport_factor, warn=0.2, crit=0.4):
    if not passport_factor or not measured_factor:
        return OK, 'No benchmark drift data yet.', ''
    drift = 1 - measured_factor / passport_factor
    state = CRITICAL if drift >= crit else WARNING if drift >= warn else OK
    return state, f'Benchmark at {measured_factor / passport_factor:.0%} of its passport', perf('drift', round(drift * 100, 1), warn * 100, crit * 100, None, None, '%')
