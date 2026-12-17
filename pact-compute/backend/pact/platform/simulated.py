"""Executor for simulated (KWOK-style) nodes in the live platform.

A simulated node has no agent. Each controller cycle this module plays the agent's part for workloads placed only on
simulated GPUs: admitted work starts, stop requests complete at once (after a modelled checkpoint), progress
advances at the GPU's performance factor, and 1 Hz telemetry is synthesised from the calibration fitted to real GPUs
(calibration.py, calibration.json): a zero-inflated AR(1) utilisation process per workload type, board power from the
fitted power-vs-utilisation line, SM clock from the fitted clock line and temperature from the fitted first-order
thermal model, integrated per GPU. Everything produced here is labelled provenance 'simulated' with source
'calibrated:<fit id>' and never mixes with real measurements in reports.
"""
import functools
import random
import time
import zlib

from sqlalchemy import select

from . import calibration, catalog, inventory
from .models import Gpu, Node, Workload
from .workloads import TEMPLATES



def simulated_only(workload, nodes):
    return bool(workload.placement) and all(nodes.get(p['node_id']) is not None and nodes[p['node_id']].kind == 'simulated'
                                            for p in workload.placement)


@functools.lru_cache(maxsize=1)
def _trace_lengths():
    """Real job lengths (seconds) by kind from the Alibaba openb GPU cluster trace, sorted; empty if it is missing."""
    from .twin import traces
    try:
        jobs = traces.openb_jobs()
    except OSError:
        return {}
    out = {}
    for j in jobs:
        out.setdefault(j.kind, []).append(j.duration)
    return {k: sorted(v) for k, v in out.items()}


def trace_length(workload):
    """Length of a simulated job when the request names none: a real openb job of the same kind (train, inference,
    batch) inside the template's range, picked by the workload id so it is stable across restarts. Returns
    (seconds, source) or None without the trace."""
    template = TEMPLATES.get(workload.template, {})
    lo, hi = template.get('minutes', (5, 30))
    lengths = _trace_lengths().get(template.get('kind') or workload.kind or 'batch') or []
    fit = [s for s in lengths if lo * 60 <= s <= hi * 60]
    if len(fit) < 20:
        return None
    pick = fit[zlib.crc32(workload.id.encode()) % len(fit)]
    return pick, f'Alibaba openb trace: one of {len(fit)} real {template.get("kind") or workload.kind} jobs of {lo}-{hi} min'


def planned_seconds(workload):
    """Planned work in reference-GPU seconds: the request's own length, else a real job length from the Alibaba openb
    trace (see trace_length), else the middle of the template's range."""
    params = workload.spec.get('params', {})
    if params.get('sim_seconds'):
        return float(params['sim_seconds'])
    lo, hi = TEMPLATES.get(workload.template, {}).get('minutes', (5, 30))
    traced = None if params.get('minutes') else trace_length(workload)
    seconds = traced[0] if traced else float(params.get('minutes') or (lo + hi) / 2) * 60
    return min(seconds, workload.spec.get('max_seconds') or seconds)


STATE = {}  # gpu id -> {'u': AR(1) state, 'temp': modelled board temperature, 't': time of the last reading}


def _template_for(model):
    if model is IDLE or model == IDLE:
        return None
    return next((name for name, tpl in TEMPLATES.items() if tpl.get('model') is model), 'trace-job')


def sample(model, spec, units, t, seed, template=False, state=None, catalog_id=None):
    """One 1 Hz telemetry sample for a GPU running a workload. Parameters come from the calibration: the template's
    utilisation profile (`template`; found from `model` when not given, None for an idle GPU), and the GPU's power,
    clock and thermal fit (its own when it was measured, else the pooled fit scaled by its spec sheet). `state`
    carries the AR(1) and thermal state between readings of one GPU; without it the temperature is the model's
    steady state for this power."""
    if template is False:
        template = _template_for(model)
    state = state if state is not None else {}
    rng = random.Random(f'{seed}:{t}') if 'rng' not in state else state['rng']
    params = calibration.gpu_params(catalog_id, spec)
    prof = calibration.profile(template)
    scale = 1.0 if template is None else min(1.0, units * 1.05)
    util = calibration.next_util(prof, state, rng, scale)
    pw = params['power']
    power = params['limit_w'] * max(0.02, min(1.0, pw['a'] + pw['b'] * util + rng.gauss(0, pw.get('resid_sd', 0.02))))
    th = params['thermal']
    target = th['t_amb_c'] + th['r_c_per_w'] * power
    if 'temp' in state and 't' in state:
        temp = calibration.thermal_step(state['temp'], power, max(0.0, t - state['t']), th['tau_s'], th['r_c_per_w'], th['t_amb_c'])
    else:
        temp = target
    state['temp'], state['t'] = temp, t
    ck = params['clock']
    clock = params['peak_clock_mhz'] * max(0.05, min(1.0, ck['a'] + ck['b'] * util + rng.gauss(0, ck.get('resid_sd', 0.02) / 2)))
    vram = spec.get('vram_gb', 16) * 1024
    used = min(vram, (prof.get('footprint_mib') or 0.0) * (units if template else 0) + 0.01 * vram)
    return {'util': round(util * 100, 1), 'power_w': round(power, 1), 'power_limit_w': params['limit_w'], 'temp_c': round(temp + rng.gauss(0, 0.3), 1),
            'sm_clock_mhz': round(clock), 'mem_used_mib': round(used), 'mem_free_mib': round(vram - used), 'provenance': 'simulated',
            'source': calibration.tag()}


def _state(gpu_id, seed):
    st = STATE.get(gpu_id)
    if st is None:
        st = STATE[gpu_id] = {'rng': random.Random(seed)}
    return st


def tick(db, org_id, now=None):
    now = now or time.time()
    nodes = {n.id: n for n in db.scalars(select(Node).where(Node.org_id == org_id, Node.kind == 'simulated'))}
    for node in nodes.values():
        node.last_seen = now
    if not nodes:
        return 0
    from .allocation import _complete_stop, event, finish
    changed = 0
    for w in list(db.scalars(select(Workload).where(Workload.org_id == org_id, Workload.status.in_(inventory.ACTIVE)))):
        if not simulated_only(w, nodes):
            continue
        changed += 1
        if w.backend == 'kubernetes':  # KAI places the pods on KWOK nodes; the platform models what they do
            if w.status == 'running':
                _telemetry(db, w, now)
                if _advance(w, now):  # the Job is deleted by the reconcile, then the workload finishes as succeeded
                    from .allocation import stop
                    stop(db, w, 'succeeded', 'Simulated run completed.')
            continue
        if w.status == 'admitted':
            w.status, w.started_at, w.metered_until = 'running', now, now
            event(db, w, 'Started', 'Running on simulated capacity.')
            continue
        if w.status in ('preempting', 'suspending', 'stopping'):
            _complete_stop(db, w, None)
            continue
        _telemetry(db, w, now)
        if _advance(w, now):
            finish(db, w, 'succeeded', 'Simulated run completed.')
    _idle_telemetry(db, nodes, now)
    return changed


IDLE = {'util': 0.0, 'power': 0.0, 'mem': 0.0}


def _idle_telemetry(db, nodes, now):
    """Idle readings for simulated GPUs with no work, like a real agent's sensors keep reporting. Without them a GPU kept
    the last sample of its finished job, so the fleet map, metrics and Grafana showed it busy after the job ended."""
    busy = {p['gpu_id'] for w in db.scalars(select(Workload).where(Workload.status.in_(inventory.ACTIVE)))
            for p in (w.placement or [])}
    for gpu in db.scalars(select(Gpu).where(Gpu.node_id.in_(list(nodes)))):
        if gpu.id in busy:
            continue
        last = inventory.HUB.latest(gpu.id)
        if last and now - last[0] < 1:
            continue
        spec = catalog.gpus().get(gpu.catalog_id, {})
        seed = zlib.crc32(gpu.id.encode()) % 97
        m = sample(IDLE, spec, 0, now, seed, template=None, state=_state(gpu.id, seed), catalog_id=gpu.catalog_id)
        step = min(10.0, now - last[0]) if last else 1.0
        m['energy_mj'] = round(((last[1].get('energy_mj') or 0) if last else 0.0) + m['power_w'] * 1000 * step, 1)
        inventory.HUB.add(gpu.id, now, m, persist=False)
        gpu.last_metrics = {**m, 'at': now}


def _advance(w, now):
    """Modelled progress at the GPU's performance factor; True once the planned work is done."""
    total = planned_seconds(w)
    elapsed = (now - w.started_at) * w.spec.get('perf_estimate', 1.0)
    params = w.spec.get('params', {})
    traced = None if params.get('sim_seconds') or params.get('minutes') else trace_length(w)
    w.progress = {'fraction': round(min(1.0, elapsed / total), 4), 'simulated': True, 'at': now, 'planned_reference_s': round(total),
                  'length_from': traced[1] if traced else 'the request' if params.get('sim_seconds') or params.get('minutes') else 'the template range'}
    return elapsed >= total


def _telemetry(db, w, now):
    model = TEMPLATES.get(w.template, {}).get('model', {'util': 0.8, 'power': 0.75, 'mem': 0.5})
    start = max(w.started_at, now - 60)
    for p in w.placement:
        gpu = db.get(Gpu, p['gpu_id'])
        spec = catalog.gpus().get(gpu.catalog_id, {}) if gpu else {}
        last = inventory.HUB.latest(p['gpu_id'])
        t = max(start, last[0] + 1 if last else start)
        energy = (last[1].get('energy_mj') or 0) if last else 0.0
        m = None
        seed = zlib.crc32(p['gpu_id'].encode()) % 97
        while t <= now:
            m = sample(model, spec, p.get('units', 1), t, seed, template=w.template if w.template in TEMPLATES else 'trace-job',
                       state=_state(p['gpu_id'], seed), catalog_id=gpu.catalog_id if gpu else None)
            energy += m['power_w'] * 1000
            m['energy_mj'] = round(energy, 1)
            inventory.HUB.add(p['gpu_id'], t, m, persist=False)
            t += 1
        if gpu and m:
            gpu.last_metrics = {**m, 'at': now}
