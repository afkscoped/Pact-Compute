"""Twin runs as background jobs. A run is one base configuration plus optional named variants (what-if overrides);
each variant is simulated with the same seed and trace so differences come from the change alone. Results are JSON
files under STATE/twin, which keeps them out of the transactional database and easy to hand to a notebook."""
import json
import os
import secrets
import threading
import time
from dataclasses import asdict, fields

from ...config import STATE
from . import engine, traces

DIR = STATE / 'twin'
TIMELINES = DIR / 'timelines'  # one file per result: the event log the 3D view replays (kept apart so listing stays cheap)
MAX_TIMELINE_EVENTS = 400_000
LOCK = threading.Lock()
ACTIVE = {}
MAX_CONCURRENT = 2
LIMITS = {'nodes': (1, 400), 'hours': (0.5, 24 * 14), 'tenants': (1, 32), 'cycle_s': (5, 600), 'max_jobs': (1, 50_000),
          'carbon_defer_hours': (0, 48)}
FIELDS = {f.name for f in fields(engine.TwinConfig)}


class TwinError(ValueError):
    pass


def make_config(data):
    unknown = set(data) - FIELDS
    if unknown:
        raise TwinError(f'Unknown twin settings: {", ".join(sorted(unknown))}.')
    config = engine.TwinConfig(**data)
    for name, (low, high) in LIMITS.items():
        value = getattr(config, name)
        if not low <= value <= high:
            raise TwinError(f'{name} must be between {low} and {high}.')
    if config.trace not in ('openb', 'synthetic'):
        raise TwinError('trace must be openb or synthetic.')
    if config.carbon not in ('recorded', 'live'):
        raise TwinError('carbon must be recorded or live.')
    if config.carbon_policy not in ('median', 'window'):
        raise TwinError('carbon_policy must be median or window.')
    if not 0 <= config.carbon_offset_slots <= 100_000:
        raise TwinError('carbon_offset_slots is out of range.')
    if config.strategy not in ('binpack', 'spread'):
        raise TwinError('strategy must be binpack or spread.')
    if not 0 <= config.dishonest_fraction <= 1 or not 0 < config.quota_fraction <= 2 or not 0 < config.synthetic_load <= 3:
        raise TwinError('dishonest_fraction, quota_fraction or synthetic_load is out of range.')
    return config


def fleet_from_db(db, org_id):
    """The organisation's schedulable inventory as twin nodes (real and simulated GPUs alike)."""
    from sqlalchemy import select

    from ..models import Gpu, Node
    out = []
    for node in db.scalars(select(Node).where(Node.org_id == org_id, Node.lifecycle.in_(('ready', 'burn-in', 'draining')))):
        gpus = list(db.scalars(select(Gpu).where(Gpu.node_id == node.id)))
        known = [g for g in gpus if g.catalog_id]
        if known:
            out.append(traces.TraceNode(node.id, known[0].catalog_id, len(known), node.kind))
    return out


def _path(run_id):
    if not run_id.isalnum():
        raise TwinError('Bad run id.')
    return DIR / f'{run_id}.json'


def _write(doc):
    DIR.mkdir(parents=True, exist_ok=True)
    path = _path(doc['id'])
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(doc), encoding='utf-8')
    os.replace(tmp, path)


def start(org_id, actor, base, variants=(), fleet=None, wait=False):
    config = make_config(base)
    named = []
    for v in variants or []:
        name = str(v.get('name') or '').strip()[:60] or f'variant {len(named) + 1}'
        named.append((name, make_config({**asdict(config), **(v.get('overrides') or {})})))
    if len(named) > 6:
        raise TwinError('At most six variants per run.')
    with LOCK:
        if sum(1 for t in ACTIVE.values() if t.is_alive()) >= MAX_CONCURRENT:
            raise TwinError('Two twin runs are already in progress; wait for one to finish.')
        run_id = secrets.token_hex(8)
        doc = {'id': run_id, 'org_id': org_id, 'status': 'running', 'created_at': time.time(), 'created_by': actor, 'base': asdict(config),
               'variants': [{'name': n, 'overrides': {k: val for k, val in asdict(c).items() if asdict(config)[k] != val}} for n, c in named],
               'fleet': bool(fleet), 'results': [], 'provenance': 'simulated'}
        _write(doc)
        thread = threading.Thread(target=_execute, args=(doc, config, named, fleet), name=f'twin-{run_id}', daemon=True)
        ACTIVE[run_id] = thread
        thread.start()
    if wait:
        thread.join()
        return get(org_id, run_id)
    return doc


def _execute(doc, config, named, fleet):
    try:
        for index, (name, cfg) in enumerate([('base', config)] + named):
            result = engine.run(cfg, fleet=fleet, record=True)
            result['name'] = name
            result['timeline'] = _write_timeline(doc['id'], index, name, result.pop('timeline'))
            doc['results'].append(result)
            _write(doc)
        doc['status'] = 'succeeded'
        if len(doc['results']) > 1:
            doc['comparison'] = compare(doc['results'])
    except Exception as error:  # a failed simulation is reported on the run, never raised into the server
        doc['status'], doc['error'] = 'failed', f'{type(error).__name__}: {error}'[:500]
    doc['finished_at'] = time.time()
    _write(doc)
    with LOCK:
        ACTIVE.pop(doc['id'], None)


KEYS = ['allocation_rate', 'busy_rate', 'mean_fragmentation', 'preemptions', 'lost_gpu_hours', 'energy_kwh', 'carbon_kg',
        'mean_carbon_g_kwh', 'carbon_deferred_jobs', 'jain_fairness', 'jobs_completed', 'jobs_waiting_at_end']


def compare(results):
    base = results[0]['summary']
    rows = []
    for r in results:
        s = r['summary']
        row = {'name': r['name']}
        for k in KEYS:
            row[k] = s.get(k)
            if r is not results[0] and isinstance(s.get(k), (int, float)) and isinstance(base.get(k), (int, float)):
                row[f'{k}_delta'] = round(s[k] - base[k], 4)
        for kind, w in r.get('wait_seconds', {}).items():
            row[f'wait_p95_{kind}'] = w['p95']
        if 'integrity' in r:
            row['fake_share_of_billing'] = r['integrity']['fake_share_of_billing']
        rows.append(row)
    return rows


def _write_timeline(run_id, index, name, timeline):
    """Stores the result's event log; returns its size, or None when it is too long to replay in a browser."""
    if len(timeline['events']) > MAX_TIMELINE_EVENTS:
        return None
    TIMELINES.mkdir(parents=True, exist_ok=True)
    path = TIMELINES / f'{run_id}-{index}.json'
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps({**timeline, 'run_id': run_id, 'result': index, 'name': name}, separators=(',', ':')), encoding='utf-8')
    os.replace(tmp, path)
    return {'events': len(timeline['events']), 'jobs': len(timeline['jobs'])}


def timeline(org_id, run_id, index):
    """A result's event log, for the organisation that started the run. None when the run or the log does not exist
    (runs made before logs were recorded, or logs too long to store)."""
    doc = get(org_id, run_id)
    if not doc or not 0 <= index < len(doc.get('results') or []):
        return None
    try:
        data = json.loads((TIMELINES / f'{run_id}-{int(index)}.json').read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    result = doc['results'][index]
    data['config'], data['summary'], data['provenance'] = result['config'], result['summary'], 'simulated'
    data['trace'] = result['trace']
    return data


def get(org_id, run_id):
    """A run is visible only to the organisation that started it."""
    try:
        doc = json.loads(_path(run_id).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    return doc if doc.get('org_id') == org_id else None


def listing(org_id, limit=50):
    if not DIR.exists():
        return []
    out = []
    for path in sorted(DIR.glob('*.json'), key=lambda p: p.stat().st_mtime, reverse=True):
        if len(out) >= limit:
            break
        try:
            doc = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if doc.get('org_id') != org_id:
            continue
        out.append({k: doc.get(k) for k in ('id', 'status', 'created_at', 'finished_at', 'created_by', 'base', 'variants', 'fleet', 'error')}
                   | {'completed': len(doc.get('results') or [])})
    return out
