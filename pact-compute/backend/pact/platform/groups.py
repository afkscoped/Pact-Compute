"""Atomic admission for disjoint shards of a seeded synthetic embedding workload."""
import hashlib
import json
import time

from sqlalchemy import select

from . import allocation, inventory, orgtree
from .models import Gpu, Node, Workload


def eligibility(db, node, now):
    if inventory.node_state(node, now) != 'ready':
        return 'Worker unavailable or reclaimed'
    if node.kind == 'simulated':
        return None if node.provenance == 'simulated' else 'Inconsistent provenance'
    if node.provenance != 'real' or not node.labels.get('guarded_embeddings'):
        return 'Owner has not enabled guarded batch work'
    if not 0 <= now - (node.last_seen or 0) <= 5:
        return 'Heartbeat outside five seconds'
    devices = list(db.scalars(select(Gpu).where(Gpu.node_id == node.id)))
    if len(devices) != 1 or not devices[0].uuid:
        return 'One stable physical parent required'
    gpu = devices[0]
    if '1650' in gpu.model or gpu.sharing != 'whole' or gpu.health == 'failed':
        return 'Restricted device or incompatible sharing mode'
    if inventory.gpu_claims(db).get(gpu.id, {}).get('blocked'):
        return 'Duplicate device'
    sample = inventory.HUB.latest(gpu.id)
    if not sample or not 0 <= now - sample[0] <= 3:
        return 'Temperature outside three seconds'
    metrics = sample[1]
    temp = metrics.get('temp_c')
    if (type(temp) not in (float, int) or not 0 <= temp < node.labels['guarded_embeddings']
            or not isinstance(metrics.get('throttle'), list)
            or metrics.get('throttle_available') is False
            or any(not isinstance(x, str) or 'thermal' in x.lower() or 'slowdown' in x.lower()
                   for x in metrics['throttle'])):
        return 'Thermal limit or unavailable telemetry'
    if (metrics.get('mem_free_mib') or 0) < 2048:
        return 'Need 2048 MiB of free memory including reserve'
    return None


def distribute(db, actor, project, body, commit=False):
    queue = orgtree.project_queue(db, project.id)
    if actor.role != 'admin' and orgtree.membership(db, actor.id, project.id) not in ('member', 'lead'):
        raise allocation.AllocationError(403, 'Project membership required.')
    if queue.pool and queue.pool != body.pool:
        raise allocation.AllocationError(400, 'Select the project pool.')
    if body.mode == 'real' and body.profile != 'whole':
        raise allocation.AllocationError(400, 'Physical sharing is disabled.')
    if body.rows < body.workers or allocation._backend_for(db, actor.org_id, body.pool) != 'embedded':
        raise allocation.AllocationError(400, 'Each embedded worker requires at least one row.')
    if queue.gpu_limit >= 0 and body.workers * (1 if body.profile == 'whole' else 0.5) > queue.gpu_limit:
        raise allocation.AllocationError(409, 'Group exceeds the project GPU limit.')
    now = time.time()
    choices, exclusions = [], []
    nodes = db.scalars(select(Node).where(Node.org_id == actor.org_id, Node.pool == body.pool,
                                          Node.provenance == body.mode).order_by(Node.id))
    for node in nodes:
        why = eligibility(db, node, now)
        if not why:
            quote = allocation.estimate(db, actor, project.id, 'embeddings', profile=body.profile, pool=body.pool,
                                        node_id=node.id, max_seconds=60, now=now)
            if quote['outlook'] == 'no_capacity' or (body.mode == 'real' and quote['outlook'] != 'now'):
                why = quote['message']
            else:
                choices.append((quote['outlook'] != 'now', -quote['free_units'], node.id, quote))
        if why:
            exclusions.append({'node': node.id, 'reason': why})
    selected = sorted(choices)[:body.workers]
    if len(selected) != body.workers:
        raise allocation.AllocationError(409, f'Only {len(selected)} eligible workers for {body.workers} requested. '
                                         + ' '.join(sorted({e['reason'] for e in exclusions})))
    shards = []
    for i, (_, _, node, quote) in enumerate(selected):
        start, end = i*body.rows//body.workers, (i+1)*body.rows//body.workers
        shards.append(dict(node=node, start=start, end=end, hold=quote['max_cost_cents'], outlook=quote['outlook']))
    total = sum(s['hold'] for s in shards)
    if total > selected[0][3]['available_cents']:
        raise allocation.AllocationError(402, 'Combined holds exceed available credits.')
    payload = [actor.id, project.id, body.pool, body.mode, body.profile, body.request_id, shards]
    token = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    result = dict(shards=shards, hold=total, digest=token, exclusions=exclusions, mode=body.mode)
    if not commit:
        return result
    if token != body.digest:
        raise allocation.AllocationError(409, 'Plan or price changed. Preview again.')
    existing = db.scalars(select(Workload).where(Workload.project_id == project.id, Workload.member_id == actor.id,
                                                 Workload.spec['group_id'].as_string() == body.request_id))
    if existing.first():
        raise allocation.AllocationError(409, 'Already submitted. Check Workloads before retrying.')
    for shard in shards:
        params = dict(images=shard['end']-shard['start'], batch_size=4, seed=int(token[:8],16),
                      row_start=shard['start'], group_version=1)
        if body.mode == 'simulated':
            params['sim_seconds'] = 30
        w = allocation.submit(db, actor, project.id, 'embeddings', name=f"Batch {body.request_id[:8]} rows {shard['start']}-{shard['end']-1}",
                              pool=body.pool, profile=body.profile, max_seconds=60, params=params, node_id=shard['node'])
        if w.hold_cents != shard['hold']:
            raise allocation.AllocationError(409, 'Hold changed. Preview again.')
        w.spec = {**w.spec, 'group_id': body.request_id, 'group_digest': token, 'group_mode': body.mode,
                  'group_workers': body.workers, 'group_rows': body.rows}
        shard['job'] = w.id
    return result


def cohort(db, original):
    """Read one admission cohort. Exclude verifier replicas and never infer output from time."""
    spec = original.spec
    jobs = list(db.scalars(select(Workload).where(
        Workload.org_id == original.org_id, Workload.project_id == original.project_id,
        Workload.member_id == original.member_id, Workload.kind != 'verification',
        Workload.spec['group_digest'].as_string() == spec['group_digest'])))
    return jobs


def summary(db, original):
    return aggregate(original.spec, cohort(db, original))


def batch_ready(db, job, now):
    """Release original physical shards together only after every pinned agent has polled."""
    if job.kind == 'verification' or job.spec.get('group_mode') != 'real':
        return True
    release = job.spec.get('dispatch_release')
    if release:
        if release['fence'] != job.fence or not 0 <= now-release['at'] <= 8:
            allocation.stop(db, job, 'cancelled', 'Batch launch window expired. Preview a fresh batch.')
            return False
        return True
    peers = cohort(db, job)
    failure = None
    if len(peers) != job.spec.get('group_workers') or any(p.status not in ('pending','admitted') for p in peers):
        failure = 'Batch membership changed before release.'
    elif now - min(p.created_at for p in peers) > 30:
        failure = 'Batch admission timed out before all workers were ready.'
    elif any(p.status == 'pending' for p in peers):
        return False
    else:
        allocation.set_json(job, 'spec', 'dispatch_ready', {'fence':job.fence, 'at':now})
        if any(p.spec.get('dispatch_ready', {}).get('fence') != p.fence
               or not 0 <= now-p.spec['dispatch_ready']['at'] <= 5 for p in peers):
            return False
        devices = set()
        for p in peers:
            node = db.get(Node, p.spec.get('node_id'))
            if (not node or node.org_id != job.org_id or node.provenance != 'real'
                    or len(p.placement) != 1 or p.placement[0]['node_id'] != node.id or node.id in devices):
                failure = 'Batch placement changed before release.'
                break
            devices.add(node.id)
            failure = eligibility(db, node, now)
            if failure:
                break
    if failure:
        for p in peers:
            if p.status in ('pending', 'admitted'):
                allocation.stop(db, p, 'cancelled', failure)
        return False
    for p in peers:
        allocation.set_json(p, 'spec', 'dispatch_release', {'fence':p.fence, 'at':now})
        allocation.event(db, p, 'BatchReady', 'All physical workers admitted and responsive.', released_at=now)
    return True


def aggregate(spec, jobs):
    import re
    mode = spec['group_mode']
    rows = spec.get('group_rows')
    valid = len(jobs) == spec.get('group_workers')
    end = 0
    parts = []
    models = set()
    for w in sorted(jobs, key=lambda j: j.spec['params']['row_start']):
        params = w.spec['params']
        start, count = params['row_start'], params['images']
        valid &= start == end and count > 0 and w.spec['group_mode'] == mode
        end = start + count
        done = w.status == 'succeeded' and w.provenance == mode
        sha = None
        if done and mode == 'real':
            r = w.verification.get('result') or {}
            m = r.get('manifest')
            if (w.verification.get('receipts_ok') is True and isinstance(m, dict)
                    and m.get('version') == 1 and m.get('template') == 'embeddings'
                    and m.get('precision') == 'fp16' and m.get('batch') == params['batch_size']
                    and m.get('preprocessing') == 'synthetic-f32-chw-224-v1'
                    and m.get('row_start') == start and r.get('rows') == count
                    and r.get('seed') == params['seed']
                    and all(re.fullmatch('[0-9a-f]{64}', str(h)) for h in
                            (m.get('model'), m.get('inputs'), r.get('output_sha256')))):
                sha = r['output_sha256']
                models.add(m['model'])
            done = bool(sha)
        parts.append(dict(job=w.id, start=start, end=end, status=w.status, complete=done, sha256=sha))
    valid &= end == rows and len(models) <= 1
    complete = valid and all(p['complete'] for p in parts)
    digest = None
    if complete and mode == 'real':
        digest = hashlib.sha256(json.dumps([spec['group_digest'], parts], sort_keys=True).encode()).hexdigest()
    return dict(mode=mode, rows=rows, complete=complete, coverage_valid=valid, parts=parts,
                charged=sum(w.charged_cents for w in jobs), disputed=sum(w.disputed_cents for w in jobs),
                manifest_sha256=digest)
