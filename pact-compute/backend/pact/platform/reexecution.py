"""L6 sampling on the existing scheduler and signed agent-report transport."""
import copy
import random
import time

from sqlalchemy import select

from . import metering, settings, verification
from .models import Dispute, Gpu, Node, Workload

ELIGIBLE = ('gemm-burn', 'embeddings')
PRIVATE = 'image-batch'  # replayed only on a machine the uploader named, never on a sampled or tie-break machine
TIMEOUT = 86400


def _record(db, original, **data):
    from .allocation import set_json, event
    set_json(original, 'verification', 'reexecution', {**original.verification.get('reexecution', {}), **data})
    event(db, original, 'Reexecution', f'L6: {data.get("status", "updated")}.', **data)


def _create(db, original, excluded):
    from .allocation import event
    spec = copy.deepcopy(original.spec)
    for key in ('stop_target', 'stop_requested_at', 'node_id', 'dispatch_ready', 'dispatch_release'):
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


def independent_devices(db, jobs):
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    devices, keys, nodes = set(), set(), set()
    for job in jobs:
        placement = job.placement[0]
        gpu = db.get(Gpu, placement['gpu_id'])
        node = db.get(Node, placement['node_id'])
        if (not gpu or not node or gpu.node_id != node.id or node.org_id != job.org_id
                or not node.public_key or not (gpu.uuid or '').strip()):
            return False
        try:
            key = load_pem_public_key(node.public_key.encode())
        except (ValueError, TypeError):
            return False
        if not isinstance(key, Ed25519PublicKey):
            return False
        keys.add(key.public_bytes_raw())
        devices.add(gpu.uuid.strip().casefold())
        nodes.add(node.id)
    return len(keys) == len(devices) == len(nodes) == len(jobs)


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
        first = db.get(Workload, current['first_run']) if current.get('first_run') else None
        if current.get('first_run') and (not first or first.org_id != original.org_id
                                         or first.spec.get('reexecution_of') != original.id):
            _record(db, original, status='inconclusive', reason='Missing first replay.', blame_assigned=False)
            return
        if original.template == 'embeddings' and original.provenance == 'real':
            jobs = [original, w] + ([first] if first else [])
            for job in jobs:
                if (job.provenance != 'real' or job.status != 'succeeded' or len(job.placement) != 1
                        or job.verification.get('receipts_ok') is not True
                        or not verification.embedding_evidence(job.verification.get('result'), original.spec['params'])):
                    _record(db, original, status='incomplete', reason='Missing signed embedding manifest or incomplete batch.')
                    return
            if not independent_devices(db, jobs):
                _record(db, original, status='incomplete', reason='Independent physical workers required.')
                return
        if original.template == PRIVATE:
            from . import inputs
            if not independent_devices(db, [original, w]):
                _record(db, original, status='incomplete', reason='Independent physical workers required.')
                return
            comparison = inputs.compare(db, original, w)
        else:
            comparison = verification.compare_results(original.verification.get('result'), w.verification.get('result'))
        if original.template == 'embeddings' and original.provenance == 'real' and comparison['status'] in ('identical', 'equivalent'):
            comparison['full_output_match'] = True
        node = w.placement[0]['node_id'] if w.placement else None
        if current.get('first_run'):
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
            fits = original.template != PRIVATE and any(g.vram_mib >= w.spec.get('min_vram_mib', 0) for n in candidates
                       for g in db.scalars(select(Gpu).where(Gpu.node_id == n.id)))
            if fits:
                third = _create(db, original, excluded)
                _record(db, original, status='pending', first_run=w.id, workload_id=third.id, blame_assigned=False,
                        reason='Results disagree; awaiting a third-node tie-break.')
            else:
                _record(db, original, **comparison, node=node, blame_assigned=False, reason='No consent for a third machine; neither producer is blamed.' if original.template == PRIVATE
                        else 'No third node; neither producer is blamed.')
        else:
            _record(db, original, **comparison, node=node)
        return
    if w.status == 'succeeded' and w.template == PRIVATE and 'reexecution' not in w.verification and not w.spec.get('verify_on'):
        _record(db, w, status='not_sampled', probability=0.0, reason='The uploader named no second machine, so private images were not sent to one.')
        return
    if w.status != 'succeeded' or w.template not in (*ELIGIBLE, PRIVATE) or w.backend != 'embedded' or 'reexecution' in w.verification:
        return
    if verification.compare_results(w.verification.get('result'), w.verification.get('result'))['status'] == 'incomplete':
        _record(db, w, status='incomplete', reason='No signed comparable result.')
        return
    base = settings.get(db, w.org_id, 'verification')['reexecution_base_rate'] if base is None else base
    gpus = [db.get(Gpu, p['gpu_id']) for p in w.placement]
    probability = 1.0 if base >= 1 else max((verification.sampling_rate(g.rep_alpha, g.rep_beta, base=base) for g in gpus if g), default=base)
    if w.spec.get('verify_on') or w.spec.get('group_mode') == 'real':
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
