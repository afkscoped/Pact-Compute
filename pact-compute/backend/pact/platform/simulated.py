"""Executor for simulated (KWOK-style) nodes in the live platform.

A simulated node has no agent. Each controller cycle this module plays the agent's part for workloads placed only on
simulated GPUs: admitted work starts, stop requests complete at once (after a modelled checkpoint), progress
advances at the GPU's performance factor, and 1 Hz telemetry is synthesised from the template's utilisation and
power profile with sensor noise. Everything produced here is labelled provenance 'simulated' and never mixes with
real measurements in reports.
"""
import math
import random
import time
import zlib

from sqlalchemy import select

from . import catalog, inventory
from .models import Gpu, Node, Workload
from .workloads import TEMPLATES

RNG = random.Random(7)


def simulated_only(workload, nodes):
    return bool(workload.placement) and all(nodes.get(p['node_id']) is not None and nodes[p['node_id']].kind == 'simulated'
                                            for p in workload.placement)


def planned_seconds(workload):
    params = workload.spec.get('params', {})
    if params.get('sim_seconds'):
        return float(params['sim_seconds'])
    lo, hi = TEMPLATES.get(workload.template, {}).get('minutes', (5, 30))
    seconds = float(params.get('minutes') or (lo + hi) / 2) * 60
    return min(seconds, workload.spec.get('max_seconds') or seconds)


def sample(model, spec, units, t, seed):
    """One telemetry sample for a GPU running a workload described by `model` (util/power/mem ratios)."""
    wobble = math.sin(t / 7.0 + seed) * 0.03 + RNG.gauss(0, 0.015)
    util = max(0.0, min(1.0, model['util'] * min(1.0, units * 1.05) + wobble))
    tdp = spec.get('power_w', 300)
    idle_w = tdp * 0.12
    power = idle_w + (tdp - idle_w) * max(0.0, min(1.0, model['power'] * min(1.0, units * 1.05) + wobble * 0.8))
    vram = spec.get('vram_gb', 16) * 1024
    temp = 38 + 45 * power / tdp + RNG.gauss(0, 0.4)
    return {'util': round(util * 100, 1), 'power_w': round(power, 1), 'power_limit_w': tdp, 'temp_c': round(temp, 1),
            'sm_clock_mhz': round(1400 + 400 * util + RNG.gauss(0, 10)), 'mem_used_mib': round(vram * model['mem'] * units),
            'mem_free_mib': round(vram * (1 - model['mem'] * units)), 'provenance': 'simulated'}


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
        m = sample(IDLE, spec, 0, now, zlib.crc32(gpu.id.encode()) % 97)
        step = min(10.0, now - last[0]) if last else 1.0
        m['energy_mj'] = round(((last[1].get('energy_mj') or 0) if last else 0.0) + m['power_w'] * 1000 * step, 1)
        inventory.HUB.add(gpu.id, now, m, persist=False)
        gpu.last_metrics = {**m, 'at': now}


def _advance(w, now):
    """Modelled progress at the GPU's performance factor; True once the planned work is done."""
    total = planned_seconds(w)
    elapsed = (now - w.started_at) * w.spec.get('perf_estimate', 1.0)
    w.progress = {'fraction': round(min(1.0, elapsed / total), 4), 'simulated': True, 'at': now}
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
        while t <= now:
            m = sample(model, spec, p.get('units', 1), t, zlib.crc32(p['gpu_id'].encode()) % 97)
            energy += m['power_w'] * 1000
            m['energy_mj'] = round(energy, 1)
            inventory.HUB.add(p['gpu_id'], t, m, persist=False)
            t += 1
        if gpu and m:
            gpu.last_metrics = {**m, 'at': now}
