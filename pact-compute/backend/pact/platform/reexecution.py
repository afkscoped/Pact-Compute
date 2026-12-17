"""L6 sampling on the existing scheduler and signed agent-report transport."""
import copy
import random
import time

from sqlalchemy import select

from . import metering, settings, verification
from .models import Dispute, Gpu, Node, Workload

ELIGIBLE = ('gemm-burn', 'embeddings')
TIMEOUT = 86400


def _record(db, original, **data):
    from .allocation import set_json, event
    set_json(original, 'verification', 'reexecution', {**original.verification.get('reexecution', {}), **data})
    event(db, original, 'Reexecution', f'L6: {data.get("status", "updated")}.', **data)


def _create(db, original, excluded):
    from .allocation import event
    spec = copy.deepcopy(original.spec)
    for key in ('stop_target', 'stop_requested_at', 'node_id'):
        spec.pop(key, None)
    target = spec.pop('verify_on', None)
    if target and target not in excluded:
        spec['node_id'] = target
    if original.provenance in ('real', 'simulated'):
        spec['replay_source'] = original.provenance
    spec.update(reexecution_of=original.id, exclude_nodes=sorted(excluded))
    run = Workload(org_id=original.org_id, project_id=original.project_id, member_id=original.member_id,
                   queue_id=original.queue_id, grant_id=original.grant_id, name=f'verify-{original.id}',
                   template=original.template, kind='verification', priority_class='verification', preemptible=True,
                   spec=spec, status='pending', deadline_at=time.time() + TIMEOUT, backend=original.backend,
                   pending_reason={'code': 'REEXECUTION_CAPACITY',
                                   'message': f'Needs a different node with at least {spec.get("min_vram_mib", 0)} MiB.'})
    db.add(run)
    db.flush()
    event(db, run, 'Submitted', 'Platform verification; no researcher hold or charge.')
    return run


def _reputation(db, workload, passed):
    for placement in workload.placement:
        gpu = db.get(Gpu, placement['gpu_id'])
        if gpu:
            gpu.rep_alpha, gpu.rep_beta = verification.update_reputation(gpu.rep_alpha, gpu.rep_beta, passed, 1 if passed else 3)


def _open_dispute(db, original):
    return db.scalar(select(Dispute).where(Dispute.workload_id == original.id, Dispute.status == 'open',
                                           Dispute.reason.like(metering.L6_DISPUTE + '%')))


def _dispute(db, original, comparison):
    """Its own dispute row, apart from any dispute about unverified time: this one covers credits already charged,
    which an admin keeps ('charge') or refunds ('waive', see metering.resolve_dispute)."""
    from .allocation import set_json
    from .integrity import finding
    reason = (f'{metering.L6_DISPUTE} re-execution result mismatch; the charged credits await admin review (waive refunds them). '
              'No blame without a third-node majority.')
    existing = _open_dispute(db, original)
    if existing:
        existing.cents = original.charged_cents
    else:
        db.add(Dispute(org_id=original.org_id, workload_id=original.id,
                       node_id=original.placement[0]['node_id'] if original.placement else None,
                       cents=original.charged_cents, reason=reason))
    set_json(original, 'verification', 'reexecution_finding', finding(
        'reexecution_mismatch', 'critical', f'workload {original.id}', reason, comparison=comparison))


def completed(db, w, base=None):
    """Called once by finish; final state plus persisted marker makes duplicate reports harmless."""
    if w.kind == 'verification':
        original = db.get(Workload, w.spec.get('reexecution_of'))
        if not original or original.org_id != w.org_id:
            return
        current = original.verification.get('reexecution', {})
        if current.get('workload_id') != w.id:
            return
        if w.status != 'succeeded':
            _record(db, original, status='incomplete', reason=f'Re-execution {w.status}')
            return
        if original.template == 'embeddings' and original.provenance == 'real':
            for job in (original, w):
                result = job.verification.get('result') or {}
                manifest = result.get('manifest') or {}
                params = original.spec.get('params', {})
                if (not isinstance(manifest, dict) or manifest.get('version') != 1
                        or manifest.get('template') != original.template or manifest.get('precision') != 'fp16'
                        or manifest.get('batch') != params.get('batch_size')
                        or result.get('rows') != params.get('images') or result.get('seed') != params.get('seed')
                        or not job.verification.get('receipts_ok') or not manifest.get('inputs') or not manifest.get('model')
                        or not result.get('output_sha256')):
                    _record(db, original, status='incomplete', reason='Missing signed embedding manifest or incomplete batch.')
                    return
        comparison = verification.compare_results(original.verification.get('result'), w.verification.get('result'))
        node = w.placement[0]['node_id'] if w.placement else None
        if current.get('first_run'):
            first = db.get(Workload, current['first_run'])
            other = verification.compare_results(first.verification.get('result'), w.verification.get('result'))
            if 'incomplete' in (comparison['status'], other['status']):
                _record(db, original, status='inconclusive', node=node, blame_assigned=False,
                        reason='Replay evidence incomplete. Manual review required.')
                return
            agrees_original = comparison['status'] in ('identical', 'equivalent')
            agrees_first = other['status'] in ('identical', 'equivalent')
            # Tolerance is not transitive; an ambiguous third result cannot identify a liar.
            if agrees_original and not agrees_first:
                _reputation(db, original, True)
                _reputation(db, first, False)
                dispute = _open_dispute(db, original)
                if dispute:  # the majority cleared the producer: the charge stands
                    dispute.status, dispute.resolved_by, dispute.resolved_at = 'charged', 'L6 majority', time.time()
                # ... and the integrity finding moves to the re-executor the majority outvoted
                from .allocation import set_json
                from .integrity import finding
                original.verification = {k: v for k, v in original.verification.items() if k != 'reexecution_finding'}
                dissenter = first.placement[0]['node_id'] if first.placement else None
                set_json(first, 'verification', 'reexecution_finding', finding(
                    'reexecution_mismatch', 'critical', f'node {dissenter}',
                    f'Re-execution {first.id} disagreed with the original {original.id} and a third node.', comparison=other))
                _record(db, original, **comparison, node=node, majority='original', blame_assigned=True)
            elif agrees_first and not agrees_original:
                _reputation(db, original, False)
                _record(db, original, **comparison, node=node, majority='reexecutors', blame_assigned=True)
            else:
                _record(db, original, status='inconclusive', node=node, blame_assigned=False)
            return
        if comparison['status'] in ('identical', 'equivalent'):
            _reputation(db, original, True)
            _record(db, original, **comparison, node=node)
        elif comparison['status'] == 'mismatch':
            _dispute(db, original, comparison)
            excluded = {p['node_id'] for p in original.placement + w.placement}
            where = [Node.org_id == w.org_id, Node.lifecycle == 'ready', Node.id.notin_(excluded), Node.provenance == original.provenance]
            if w.spec.get('pool'):  # no pool: the scheduler may place it on any pool, so any node counts
                where.append(Node.pool == w.spec['pool'])
            candidates = list(db.scalars(select(Node).where(*where)))
            fits = any(g.vram_mib >= w.spec.get('min_vram_mib', 0) for n in candidates
                       for g in db.scalars(select(Gpu).where(Gpu.node_id == n.id)))
            if fits:
                third = _create(db, original, excluded)
                _record(db, original, status='pending', first_run=w.id, workload_id=third.id, blame_assigned=False,
                        reason='Results disagree; awaiting a third-node tie-break.')
            else:
                _record(db, original, **comparison, node=node, blame_assigned=False, reason='No third node; neither producer is blamed.')
        else:
            _record(db, original, **comparison, node=node)
        return
    if w.status != 'succeeded' or w.template not in ELIGIBLE or w.backend != 'embedded' or 'reexecution' in w.verification:
        return
    if verification.compare_results(w.verification.get('result'), w.verification.get('result'))['status'] == 'incomplete':
        _record(db, w, status='incomplete', reason='No signed comparable result.')
        return
    base = settings.get(db, w.org_id, 'verification')['reexecution_base_rate'] if base is None else base
    gpus = [db.get(Gpu, p['gpu_id']) for p in w.placement]
    probability = 1.0 if base >= 1 else max((verification.sampling_rate(g.rep_alpha, g.rep_beta, base=base) for g in gpus if g), default=base)
    if w.spec.get('verify_on'):
        probability = 1.0
    if random.Random(w.id).random() >= probability:
        _record(db, w, status='not_sampled', probability=probability)
        return
    run = _create(db, w, {p['node_id'] for p in w.placement})
    _record(db, w, status='pending', workload_id=run.id, probability=probability)


def expire(db, org_id, now):
    from .allocation import finish
    for run in db.scalars(select(Workload).where(Workload.org_id == org_id, Workload.kind == 'verification', Workload.status == 'pending')):
        if now - run.created_at >= TIMEOUT:
            finish(db, run, 'expired', 'Skipped: no second suitable node within 24 hours.')
            original = db.get(Workload, run.spec['reexecution_of'])
            if original and original.verification.get('reexecution', {}).get('workload_id') == run.id:
                _record(db, original, status='skipped', reason=run.message)
