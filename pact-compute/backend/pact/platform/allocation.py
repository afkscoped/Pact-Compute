"""Grants, workloads, the controller cycle and the agent protocol.

Workload states:
    pending -> admitted (placed, waiting for the node) -> running -> succeeded | failed
    running -> preempting (KAI-style reclaim; checkpoint then stop) -> pending (requeued)
    running -> suspending (budget) -> suspended -> pending (when credits return)
    running -> stopping (cancel, grant expiry, max runtime, owner reclaim) -> cancelled | expired
Every dispatch increments the workload's fence. Reports carrying an older fence are rejected, so a node that comes
back after being declared lost cannot double-run or double-charge a workload.
"""
import math
import random
import time

from sqlalchemy import or_, select
from sqlalchemy.orm.attributes import flag_modified

from ..db import Member, Wallet
from . import audit_chain, catalog, feed, inventory, metering, orgtree, settings, shield, verification
from .models import (Challenge, Department, Gpu, Grant, Node, PlatformRule, Project, ProjectMember, Queue, Receipt,
                     UserProfile, Workload, WorkloadEvent)
from .scheduler import GpuState, QueueState, Request, Running, schedule
from .workloads import PRIORITY, probe_duration, template as get_template

ACTIVE = inventory.ACTIVE
FINAL = ('succeeded', 'failed', 'cancelled', 'expired')
STOPPING = ('preempting', 'suspending', 'stopping')


class AllocationError(Exception):
    def __init__(self, status, message, code='allocation', details=None):
        super().__init__(message)
        self.status, self.message, self.code, self.details = status, message, code, details or {}


def event(db, workload, kind, message, **details):
    db.add(WorkloadEvent(workload_id=workload.id, kind=kind, message=message[:500], details=details))
    feed.workload(db, workload, kind)


def set_json(row, column, key, value):
    data = dict(getattr(row, column) or {})
    data[key] = value
    setattr(row, column, data)
    flag_modified(row, column)


# ---------------------------------------------------------------- grants

def pool_capacity_units(db, org_id, pool):
    nodes = list(db.scalars(select(Node).where(Node.org_id == org_id, Node.pool == pool, Node.lifecycle.in_(('ready', 'draining', 'burn-in')))))
    blocked = inventory.blocked_gpus(db)  # a GPU claimed twice (sybil) counts once, for its first claim
    return float(sum(1 for n in nodes for gid in db.scalars(select(Gpu.id).where(Gpu.node_id == n.id)) if gid not in blocked))


def overlapping_grants(db, org_id, pool, starts, ends, exclude=None):
    rows = db.scalars(select(Grant).where(Grant.org_id == org_id, Grant.status.in_(('scheduled', 'active')), Grant.preemptible.is_(False),
                                          Grant.starts_at < ends, Grant.ends_at > starts))
    return [g for g in rows if g.pool == pool and g.id != exclude]


def peak_reserved(grants, starts, ends):
    """Highest total of reserved units at any instant in [starts, ends)."""
    points = sorted({starts} | {g.starts_at for g in grants if starts <= g.starts_at < ends})
    return max((sum(g.gpu_units for g in grants if g.starts_at <= t < g.ends_at) for t in points), default=0.0)


def create_grant(db, actor, project_id, pool, profile, count, starts_at, ends_at, member_id=None, preemptible=False,
                 budget_cents=None, reason='', status=None, now=None):
    now = now or time.time()
    project = db.get(Project, project_id)
    if not project or project.org_id != actor.org_id:
        raise AllocationError(404, 'Project not found.')
    try:
        units = catalog.profile_units(None, profile) * count
    except ValueError as error:
        raise AllocationError(400, str(error)) from error
    if count < 1 or count > 64:
        raise AllocationError(400, 'Count must be between 1 and 64.')
    if ends_at <= starts_at or ends_at <= now:
        raise AllocationError(400, 'The grant must end after it starts and in the future.')
    if ends_at - starts_at > 180 * 86400:
        raise AllocationError(400, 'Grants can last at most 180 days; use a project quota for standing capacity.')
    if member_id and orgtree.membership(db, member_id, project_id) is None:
        raise AllocationError(400, 'That user is not a member of the project.')
    if not preemptible and status != 'requested':
        capacity = pool_capacity_units(db, actor.org_id, pool)
        others = overlapping_grants(db, actor.org_id, pool, starts_at, ends_at)
        reserved = peak_reserved(others, starts_at, ends_at)
        if reserved + units > capacity + 1e-9:
            raise AllocationError(409, f'Pool {pool} has {capacity:g} GPU; {reserved:g} are already reserved in that window, so {units:g} more do not fit.',
                                  'grant_conflict', {'capacity': capacity, 'reserved': reserved,
                                                     'conflicts': [{'id': g.id, 'units': g.gpu_units, 'starts_at': g.starts_at, 'ends_at': g.ends_at} for g in others]})
    grant = Grant(org_id=actor.org_id, project_id=project_id, member_id=member_id, pool=pool, profile=profile, count=count, gpu_units=units,
                  starts_at=starts_at, ends_at=ends_at, preemptible=preemptible, budget_cents=budget_cents, reason=reason,
                  created_by=actor.id, status=status or ('active' if starts_at <= now else 'scheduled'))
    db.add(grant)
    db.flush()
    parent = orgtree.department_queue(db, project.department_id)
    active = grant.status == 'active'
    db.add(Queue(org_id=actor.org_id, name=f'grant-{grant.id[:10]}', kind='grant', parent_id=parent.id, department_id=project.department_id,
                 project_id=project.id, grant_id=grant.id, pool=pool, priority=100, gpu_quota=units if active else 0,
                 gpu_limit=units if active else 0, over_quota_weight=0, active=grant.status in ('active', 'scheduled')))
    audit_chain.append(db, actor.org_id, actor, 'grant.create' if status != 'requested' else 'grant.request', 'grant', grant.id, project=project.slug,
                       pool=pool, profile=profile, count=count, starts_at=starts_at, ends_at=ends_at, member_id=member_id)
    return grant


def approve_grant(db, actor, grant_id, now=None):
    grant = db.get(Grant, grant_id)
    if not grant or grant.org_id != actor.org_id or grant.status != 'requested':
        raise AllocationError(404, 'Requested grant not found.')
    if not grant.preemptible:
        capacity = pool_capacity_units(db, actor.org_id, grant.pool)
        reserved = peak_reserved(overlapping_grants(db, actor.org_id, grant.pool, grant.starts_at, grant.ends_at, grant.id), grant.starts_at, grant.ends_at)
        if reserved + grant.gpu_units > capacity + 1e-9:
            raise AllocationError(409, 'Not enough unreserved capacity in that window any more.', 'grant_conflict')
    grant.status = 'active' if grant.starts_at <= (now or time.time()) else 'scheduled'
    queue = grant_queue(db, grant.id)
    queue.active, queue.synced_at = True, None
    audit_chain.append(db, actor.org_id, actor, 'grant.approve', 'grant', grant.id)
    return grant


def grant_queue(db, grant_id):
    return db.scalar(select(Queue).where(Queue.grant_id == grant_id))


def extend_grant(db, actor, grant_id, seconds):
    grant = db.get(Grant, grant_id)
    if not grant or grant.org_id != actor.org_id or grant.status not in ('active', 'scheduled'):
        raise AllocationError(404, 'Active grant not found.')
    if seconds <= 0 or seconds > 30 * 86400:
        raise AllocationError(400, 'Extend by between one second and 30 days.')
    new_end = grant.ends_at + seconds
    if not grant.preemptible:
        capacity = pool_capacity_units(db, actor.org_id, grant.pool)
        reserved = peak_reserved(overlapping_grants(db, actor.org_id, grant.pool, grant.ends_at, new_end, grant.id), grant.ends_at, new_end)
        if reserved + grant.gpu_units > capacity + 1e-9:
            raise AllocationError(409, 'The extension overlaps other reservations that use the remaining capacity.', 'grant_conflict')
    grant.ends_at, grant.extensions, grant.warned = new_end, grant.extensions + 1, False
    audit_chain.append(db, actor.org_id, actor, 'grant.extend', 'grant', grant.id, seconds=seconds, ends_at=new_end)
    return grant


def revoke_grant(db, actor, grant_id, reason=''):
    grant = db.get(Grant, grant_id)
    if not grant or grant.org_id != actor.org_id or grant.status in ('expired', 'revoked'):
        raise AllocationError(404, 'Grant not found.')
    grant.status = 'revoked'
    _close_grant_queue(db, grant, f'Grant revoked by {actor.username}. {reason}'.strip())
    audit_chain.append(db, actor.org_id, actor, 'grant.revoke', 'grant', grant.id, reason=reason)
    return grant


def _close_grant_queue(db, grant, message):
    queue = grant_queue(db, grant.id)
    if queue:
        queue.gpu_quota, queue.gpu_limit, queue.active, queue.synced_at = 0, 0, False, None
        for w in db.scalars(select(Workload).where(Workload.queue_id == queue.id, Workload.status.notin_(FINAL))):
            if w.status in ('pending', 'suspended'):
                finish(db, w, 'expired', message)
            elif w.status not in STOPPING:
                stop(db, w, 'expired', message)


def grant_view(db, g, now=None):
    now = now or time.time()
    project = db.get(Project, g.project_id)
    member = db.get(Member, g.member_id) if g.member_id else None
    queue = grant_queue(db, g.id)
    return {'id': g.id, 'project': project.slug if project else None, 'project_id': g.project_id, 'member': member.username if member else None,
            'pool': g.pool, 'profile': g.profile, 'count': g.count, 'gpu_units': g.gpu_units, 'starts_at': g.starts_at, 'ends_at': g.ends_at,
            'preemptible': g.preemptible, 'status': g.status, 'reason': g.reason, 'extensions': g.extensions,
            'queue': queue.name if queue else None, 'seconds_left': max(0, g.ends_at - now) if g.status == 'active' else None,
            'budget_cents': g.budget_cents}


def grants_tick(db, org_id, now):
    for g in db.scalars(select(Grant).where(Grant.org_id == org_id, Grant.status.in_(('scheduled', 'active')))):
        queue = grant_queue(db, g.id)
        if g.status == 'scheduled' and now >= g.starts_at:
            g.status = 'active'
            if queue:
                queue.gpu_quota, queue.gpu_limit, queue.synced_at = g.gpu_units, g.gpu_units, None
            audit_chain.append(db, org_id, 'controller', 'grant.activate', 'grant', g.id)
        if g.status == 'active' and not g.warned and g.ends_at - now <= 600:
            g.warned = True
            for w in db.scalars(select(Workload).where(Workload.queue_id == queue.id, Workload.status.in_(ACTIVE))) if queue else []:
                event(db, w, 'GrantExpiring', f'The grant ends in {max(0, (g.ends_at - now) / 60):.0f} minutes. Save work or ask an administrator to extend it.')
        if g.status == 'active' and now >= g.ends_at:
            g.status = 'expired'
            _close_grant_queue(db, g, 'The time-bound grant ended.')
            audit_chain.append(db, org_id, 'controller', 'grant.expire', 'grant', g.id)


# ---------------------------------------------------------------- workloads

def active_rules(db, org_id):
    return [shield.Rule(r.id, r.pattern, r.params, r.source) for r in
            db.scalars(select(PlatformRule).where(PlatformRule.org_id == org_id, PlatformRule.status == 'active'))]


def member_units(db, member_id):
    return sum(p.get('units', 1) for w in db.scalars(select(Workload).where(Workload.member_id == member_id, Workload.status.in_(ACTIVE)))
               for p in w.placement)


def _validate_pin(db, org_id, pool, node_id):
    if node_id is None:
        return
    node = db.get(Node, node_id)
    if not node or node.org_id != org_id or (pool and node.pool != pool):
        raise AllocationError(400, 'Choose a node in the selected pool.', 'invalid_node')
    if _backend_for(db, org_id, node.pool) != 'embedded':
        raise AllocationError(400, 'Pinned placement requires an embedded pool.', 'invalid_node')


def submit(db, principal, project_id, template_name, name=None, profile=None, count=1, pool=None, grant_id=None,
           max_seconds=None, params=None, kind=None, preemptible=None, now=None, node_id=None, verify_on=None, finish_within_s=None, private_files=False):
    now = now or time.time()
    if template_name == 'image-batch' and not private_files:  # inputs.submit is the only way in: it records consent first
        raise AllocationError(400, 'Choose the images and the machines on the Private images page.', 'private_files')
    project = db.get(Project, project_id)
    if not project or project.org_id != principal.org_id:
        raise AllocationError(404, 'Project not found.')
    role = orgtree.membership(db, principal.id, project.id)
    if principal.role not in ('admin',) and role not in ('lead', 'member'):
        raise AllocationError(403, 'You are not a member of this project.', 'not_member')
    prof = db.get(UserProfile, principal.id)
    if prof and prof.status != 'active':
        raise AllocationError(403, f'Your account is {prof.status}.')
    try:
        tpl = get_template(template_name)
    except KeyError as error:
        raise AllocationError(400, str(error)) from error
    kind = kind or tpl['kind']
    if kind not in PRIORITY or kind == 'verification':
        raise AllocationError(400, f'Kind must be one of {", ".join(PRIORITY)}.')
    priority, default_preemptible = PRIORITY[kind]
    profile = profile or 'whole'
    try:
        units = catalog.profile_units(None, profile) * count
    except ValueError as error:
        raise AllocationError(400, str(error)) from error
    if not 1 <= count <= 64:
        raise AllocationError(400, 'Count must be between 1 and 64.')
    queue = orgtree.project_queue(db, project.id)
    grant = None
    if grant_id:
        grant = db.get(Grant, grant_id)
        if not grant or grant.project_id != project.id or grant.status not in ('active', 'scheduled'):
            raise AllocationError(400, 'That grant is not active for this project.')
        if grant.member_id and grant.member_id != principal.id and principal.role != 'admin':
            raise AllocationError(403, 'That grant belongs to another user.')
        if units > grant.gpu_units + 1e-9:
            raise AllocationError(400, f'The grant covers {grant.gpu_units:g} GPU; this workload asks for {units:g}.')
        queue = grant_queue(db, grant.id)
        pool = pool or grant.pool
        profile_ok = grant.profile == profile or grant.profile == 'whole'
        if not profile_ok:
            raise AllocationError(400, f'The grant is for {grant.profile} slices.')
        preemptible = grant.preemptible if preemptible is None else preemptible
    preemptible = default_preemptible if preemptible is None else preemptible
    if template_name == 'trace-job' and principal.role != 'admin':
        raise AllocationError(400, 'Trace jobs only run in the digital twin.')
    max_seconds = int(max_seconds or tpl['minutes'][1] * 60)
    if template_name in ('memory-stream', 'idle-hold'):
        params = dict(params or {})
        if params.get('mode', tpl['params']['mode']) != tpl['params']['mode']:
            raise AllocationError(400, 'Probe mode must match the template.')
        try:
            params['duration_s'] = probe_duration(params, max_seconds)
        except ValueError as error:
            raise AllocationError(400, str(error)) from error
    spec = {'profile': profile, 'count': count, 'pool': pool or queue.pool, 'max_seconds': max_seconds,
            'params': {**tpl['params'], **(params or {})}, 'min_vram_mib': tpl['min_vram_mib'], 'perf_estimate': 1.0}
    if finish_within_s:  # carbon-aware: a flexible job may start later, in a cleaner half hour, and still finish by then
        from .carbon_aware import FLEXIBLE_KINDS
        if kind not in FLEXIBLE_KINDS:
            raise AllocationError(400, 'Only batch and training jobs can wait for a cleaner grid; interactive and inference work never waits.')
        spec['carbon'] = {'deadline_at': now + float(finish_within_s), 'flexible': True}
    if node_id is not None:
        _validate_pin(db, principal.org_id, spec['pool'], node_id)
        if grant and grant.pool and grant.pool != spec['pool']:
            raise AllocationError(400, 'Pinned node must belong to the grant pool.')
        spec['node_id'] = node_id
    if verify_on is not None:
        from .reexecution import ELIGIBLE
        if principal.role != 'admin':
            raise AllocationError(403, 'Only an administrator may force an independent replay.')
        if not node_id or node_id == verify_on or template_name not in ELIGIBLE or count != 1:
            raise AllocationError(400, 'Choose two distinct physical nodes and one GPU for GEMM or embeddings.')
        _validate_pin(db, principal.org_id, spec['pool'], verify_on)
        source, target = db.get(Node, node_id), db.get(Node, verify_on)
        if source.pool != target.pool or any(n.provenance != 'real' for n in (source, target)):
            raise AllocationError(400, 'Both replay nodes must be real and in the same pool.')
        spec['verify_on'] = verify_on
    workload = Workload(org_id=principal.org_id, project_id=project.id, member_id=principal.id, queue_id=queue.id, grant_id=grant.id if grant else None,
                        name=(name or f'{template_name}-{int(now) % 100000}')[:63], template=template_name, kind=kind, priority_class=kind,
                        preemptible=preemptible, spec=spec, status='pending', deadline_at=now + max_seconds,
                        backend=_backend_for(db, principal.org_id, pool or queue.pool))
    db.add(workload)
    db.flush()
    if template_name in ('gemm-burn', 'embeddings'):
        import hashlib
        seeded = dict(workload.spec)
        seeded['params'] = dict(seeded['params'])
        seeded['params'].setdefault('seed', int(hashlib.sha256(workload.id.encode()).hexdigest()[:8], 16))
        workload.spec = seeded
    from . import agreements
    scoped = agreements.rules_for_grant(db, grant.id) if grant else []  # clauses of the agreement behind the grant
    violation = shield.check(active_rules(db, principal.org_id) + scoped, {
        'type': 'admit', 'hour': time.localtime(now).tm_hour, 'held_by_member': member_units(db, principal.id),
        'workload': {'id': workload.id, 'member': principal.username, 'role': principal.role, 'project': project.slug, 'kind': kind,
                     'units': units, 'max_seconds': max_seconds}})
    if violation:
        _count_block(db, violation)
        raise AllocationError(403, violation['message'], 'shield_blocked', violation)
    if grant:
        agreements.admit_budget(db, grant.id, metering.hold_amount(db, workload))
    try:
        metering.place_hold(db, workload)
    except metering.BudgetError as error:
        raise AllocationError(error.status, error.message, error.code) from error
    event(db, workload, 'Submitted', f'{principal.username} submitted {tpl["title"]} ({units:g} GPU, {profile}) to {queue.name}.')
    return workload


def estimate(db, principal, project_id, template_name, profile=None, count=1, pool=None, max_seconds=None, now=None, node_id=None, params=None):
    """A quote for the request wizard: what a submission would hold and cost, and whether it could start now.
    Read-only (nothing is held or written). The wait outlook is a snapshot of the pool, not a promise: the scheduler
    decides at admission, and other people's work may arrive or finish first."""
    now = now or time.time()
    project = db.get(Project, project_id)
    if not project or project.org_id != principal.org_id:
        raise AllocationError(404, 'Project not found.')
    if principal.role != 'admin' and orgtree.membership(db, principal.id, project.id) not in ('lead', 'member'):
        raise AllocationError(403, 'You are not a member of this project.', 'not_member')
    try:
        tpl = get_template(template_name)
    except KeyError as error:
        raise AllocationError(400, str(error)) from error
    profile = profile or 'whole'
    try:
        unit = catalog.profile_units(None, profile)
    except ValueError as error:
        raise AllocationError(400, str(error)) from error
    if not 1 <= count <= 64:
        raise AllocationError(400, 'Count must be between 1 and 64.')
    units = unit * count
    queue = orgtree.project_queue(db, project.id)
    pool = pool or queue.pool
    _validate_pin(db, principal.org_id, pool, node_id)
    max_seconds = int(max_seconds or tpl['minutes'][1] * 60)
    if template_name in ('memory-stream', 'idle-hold'):
        params = dict(params or {})
        if params.get('mode', tpl['params']['mode']) != tpl['params']['mode']:
            raise AllocationError(400, 'Probe mode must match the template.')
        try:
            params['duration_s'] = probe_duration(params, max_seconds)
        except ValueError as error:
            raise AllocationError(400, str(error)) from error
    rates = settings.get(db, principal.org_id, 'rate_card')
    rate = metering.rate_cents_hour(rates, tpl['kind'], units, 1.0, False)
    wallet = db.scalar(select(Wallet).where(Wallet.owner_key == f'{principal.org_id}:project:{project.id}'))  # no row yet = no credits
    available = (wallet.balance - wallet.held) if wallet else 0
    qstates, gstates, running, pending, _ = build_state(db, principal.org_id, now)
    cluster_cfg = settings.get(db, principal.org_id, 'cluster')
    elsewhere = sorted({g.pool for g in gstates if pool is None and _on_kubernetes(cluster_cfg, g.pool)})  # KAI's GPUs: only for jobs that name the pool
    in_pool = [g for g in gstates if g.schedulable and (not node_id or g.node_id == node_id) and (pool is None or g.pool == pool) and g.pool not in elsewhere]
    used = {}
    for r in running:
        for gpu_id, _start in r.placement:
            share = 1.0 if r.profile == 'whole' else catalog.profile_units(None, r.profile)
            used[gpu_id] = min(1.0, used.get(gpu_id, 0.0) + share)
    sharing = ('fraction', 'timeslice') if profile.startswith('fraction-') else ('mig',) if profile.startswith('mig-') else None
    big_enough = [g for g in in_pool if (not g.vram_mib or g.vram_mib >= tpl['min_vram_mib'] * min(1.0, unit))
                  and (sharing is None or g.sharing in sharing)]
    free_units = sum(max(0.0, 1.0 - used.get(g.id, 0.0)) for g in big_enough)
    if profile == 'whole':
        fits_now = sum(1 for g in big_enough if used.get(g.id, 0.0) <= 1e-9) >= count
    else:
        fits_now = sum(1 for g in big_enough if 1.0 - used.get(g.id, 0.0) >= unit - 1e-9) >= count
    ahead = sum(1 for r in pending if r.pool in (None, pool) and r.priority >= PRIORITY[tpl['kind']][0])
    from .scheduler import usage as queue_usage
    in_use = queue_usage(qstates, running).get(queue.name, 0.0)
    borrowed = queue.gpu_quota >= 0 and in_use + units > queue.gpu_quota + 1e-9
    if not in_pool and elsewhere:
        outlook, message = 'no_capacity', f'No pool is chosen. {_kubernetes_hint(elsewhere)}'
    elif not big_enough and sharing and in_pool:
        kind_of = 'MIG slices' if sharing == ('mig',) else 'sharing (fractions)'
        outlook, message = 'no_capacity', f'No ready GPU in pool {pool} is set up for {kind_of}. Request a whole GPU, or ask an operator to enable it.'
    elif not big_enough:
        outlook, message = 'no_capacity', f'No ready GPU in pool {pool} has the {tpl["min_vram_mib"] // 1024} GB this workload needs.'
    elif len(big_enough) < count and profile == 'whole':
        outlook, message = 'no_capacity', f'Pool {pool} has {len(big_enough)} suitable GPU(s); this asks for {count}.'
    elif fits_now and not ahead:
        outlook, message = 'now', 'Free capacity is available: it should start within a few seconds.'
    else:
        outlook, message = 'queued', (f'{ahead} request(s) of equal or higher priority are waiting in this pool.' if ahead
                                      else 'The pool is busy: it waits for capacity to free up, or for borrowed work to be reclaimed.')
    max_cost = int(math.ceil(rate * max_seconds / 3600))
    return {'template': template_name, 'kind': tpl['kind'], 'profile': profile, 'count': count, 'units': round(units, 4), 'pool': pool,
            'max_seconds': max_seconds, 'rate_cents_hour': round(rate, 2),
            'borrowed_rate_cents_hour': round(metering.rate_cents_hour(rates, tpl['kind'], units, 1.0, True), 2),
            'max_cost_cents': max_cost, 'available_cents': available, 'affordable': available >= max_cost,
            'node_id': node_id, 'pool_gpus': len(in_pool), 'suitable_gpus': len(big_enough), 'free_units': round(free_units, 3), 'waiting_ahead': ahead,
            'queue': {'name': queue.name, 'quota': queue.gpu_quota, 'used': round(in_use, 3)}, 'borrowed': borrowed,
            'outlook': outlook, 'message': message}


def _backend_for(db, org_id, pool):
    """Hybrid operation: pools listed in settings.cluster.kubernetes_pools are scheduled by KAI on the cluster; every
    other pool (bridge nodes on team laptops, simulated twin pools) by the embedded scheduler."""
    return 'kubernetes' if _on_kubernetes(settings.get(db, org_id, 'cluster'), pool) else 'embedded'


def _on_kubernetes(cfg, pool):
    pools = cfg.get('kubernetes_pools') or []
    return pool in pools or (cfg['backend'] == 'kubernetes' and not pools)


def _kubernetes_hint(pools):
    return f'Choose a pool to use the GPUs that Kubernetes schedules ({", ".join(pools)}).'


def _explain_kubernetes(why, req, cfg, kept):
    """Pending reason of a job the platform schedules itself, when the GPUs it could have used belong to Kubernetes."""
    if why['code'] not in ('NO_POOL_CAPACITY', 'NO_CAPACITY'):
        return why
    if req.pool:
        if not _on_kubernetes(cfg, req.pool):
            return why
        return {'code': 'POOL_MOVED_TO_KUBERNETES', 'message': f'Pool {req.pool} was handed to Kubernetes after this job was submitted. '
                'Cancel the job and submit it again.', 'pool': req.pool}
    if why['code'] == 'NO_POOL_CAPACITY':
        return {'code': 'POOL_REQUIRED', 'message': f'This job names no pool, and only Kubernetes pools have GPUs. {_kubernetes_hint(kept)} '
                'Cancel the job and submit it again with a pool.', 'pools': kept}
    return {**why, 'message': f'{why["message"]} {_kubernetes_hint(kept)}'}


def _count_block(db, violation):
    rule = db.get(PlatformRule, violation.get('rule'))
    if rule:
        rule.blocked_count += 1


def cancel(db, principal, workload_id):
    w = db.get(Workload, workload_id)
    if not w or w.org_id != principal.org_id:
        raise AllocationError(404, 'Workload not found.')
    project = db.get(Project, w.project_id)
    if w.member_id != principal.id and not orgtree.can_manage_project(db, principal, project) and principal.role != 'operator':
        raise AllocationError(403, 'Only the owner, a project lead or an administrator can cancel this workload.')
    if w.status in FINAL:
        return w
    if w.status in ('pending', 'suspended'):
        finish(db, w, 'cancelled', f'Cancelled by {principal.username}.')
    else:
        stop(db, w, 'cancelled', f'Cancelled by {principal.username}.')
    return w


def resume(db, principal, workload_id):
    w = db.get(Workload, workload_id)
    if not w or w.org_id != principal.org_id or w.status != 'suspended':
        raise AllocationError(404, 'Suspended workload not found.')
    try:
        metering.check_budgets(db, w)
    except metering.BudgetError as error:
        raise AllocationError(error.status, error.message, error.code) from error
    w.status, w.message = 'pending', 'Resumed; waiting for capacity.'
    event(db, w, 'Resumed', f'Resumed by {principal.username}.')
    return w


def stop(db, w, target, message):
    """Ask the node to checkpoint and stop. `target`: pending (preempted), suspended, cancelled, expired."""
    if w.status in FINAL:
        return
    if (w.status == 'admitted' and not w.started_at) or not w.placement:
        if target == 'pending':
            requeue(db, w, message)
        elif target == 'suspended':
            w.status, w.message = 'suspended', message
        else:
            finish(db, w, target, message)
        return
    w.status = {'pending': 'preempting', 'suspended': 'suspending'}.get(target, 'stopping')
    set_json(w, 'spec', 'stop_target', target)
    set_json(w, 'spec', 'stop_requested_at', time.time())
    w.message = message
    event(db, w, 'StopRequested', message, target=target)


def requeue(db, w, message):
    w.status, w.placement, w.message, w.pending_reason = 'pending', [], message, None
    w.admitted_at = None
    w.started_at = None
    w.metered_until = None
    event(db, w, 'Requeued', message, checkpoint=w.last_checkpoint)


def finish(db, w, status, message):
    if w.status in FINAL:
        return
    now = time.time()
    if w.started_at and w.placement:
        metering.meter(db, w, now, samples_for=_samples_for(db))
    w.status, w.message, w.finished_at = status, message, now
    from .work_ledger import canary_contract
    if not canary_contract(db, w.id):  # a per-unit contract keeps its hold until it settles (work_ledger.canary_settle)
        metering.release_hold(db, w)
    event(db, w, status.capitalize(), message)
    from . import reexecution
    reexecution.completed(db, w)


def _samples_for(db):
    def fetch(gpu_id, start, end):
        rows = [{**m, 'at': t} for t, m in inventory.HUB.series(gpu_id, start) if t < end]
        if rows:
            return rows
        from .models import TelemetrySample
        return [{**s.metrics, 'at': s.at} for s in db.scalars(select(TelemetrySample).where(
            TelemetrySample.gpu_id == gpu_id, TelemetrySample.at >= start - 10, TelemetrySample.at < end))]
    return fetch


def finite_metrics(value):
    """Keep legacy non-finite metrics readable without changing signed receipt payloads."""
    import math
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: finite_metrics(v) for k, v in value.items()}
    if isinstance(value, list):
        return [finite_metrics(v) for v in value]
    return value


def workload_view(db, w, now=None, detail=False):
    now = now or time.time()
    project = db.get(Project, w.project_id)
    member = db.get(Member, w.member_id)
    queue = db.get(Queue, w.queue_id)
    units = sum(p.get('units', 1) for p in w.placement) if w.placement else catalog.profile_units(None, w.spec.get('profile', 'whole')) * w.spec.get('count', 1)
    out = {'id': w.id, 'name': w.name, 'template': w.template, 'kind': w.kind, 'status': w.status, 'project': project.slug if project else None,
           'member': member.username if member else None, 'queue': queue.name if queue else None, 'grant_id': w.grant_id,
           'profile': w.spec.get('profile'), 'count': w.spec.get('count'), 'units': round(units, 4), 'preemptible': w.preemptible,
           'placement': w.placement, 'pending_reason': w.pending_reason, 'provenance': w.provenance, 'backend': w.backend,
           'created_at': w.created_at, 'started_at': w.started_at, 'finished_at': w.finished_at, 'deadline_at': w.deadline_at,
           'runtime_s': ((w.finished_at or now) - w.started_at) if w.started_at else 0, 'progress': finite_metrics(w.progress),
           'hold_cents': w.hold_cents, 'charged_cents': w.charged_cents, 'disputed_cents': w.disputed_cents, 'over_quota': w.over_quota,
           'attempts': w.attempts, 'fence': w.fence, 'message': w.message, 'verification': w.verification, 'last_checkpoint': w.last_checkpoint}
    if w.spec.get('group_digest') and w.kind != 'verification':
        out['batch_id'] = w.spec['group_digest']
    if detail:
        out['spec'] = w.spec
        if w.spec.get('group_digest') and w.kind != 'verification':
            from .groups import summary
            out['batch'] = summary(db, w)
        out['events'] = [{'at': e.at, 'kind': e.kind, 'message': e.message, 'details': e.details}
                         for e in db.scalars(select(WorkloadEvent).where(WorkloadEvent.workload_id == w.id).order_by(WorkloadEvent.at.desc()).limit(100))]
    return out


# ---------------------------------------------------------------- controller cycle

def build_state(db, org_id, now):
    queues = list(db.scalars(select(Queue).where(Queue.org_id == org_id)))
    by_id = {q.id: q for q in queues}
    qstates = []
    for q in queues:
        if not q.active and q.kind == 'grant':
            continue
        parent = by_id[q.parent_id].name if q.parent_id in by_id else None
        qstates.append(QueueState(q.name, parent, q.gpu_quota, q.gpu_limit, q.over_quota_weight, q.priority, leaf=q.kind != 'department'))
    nodes = {n.id: n for n in db.scalars(select(Node).where(Node.org_id == org_id))}
    gpu_rows = list(db.scalars(select(Gpu).where(Gpu.node_id.in_(list(nodes))))) if nodes else []
    gstates = []
    blocked = inventory.blocked_gpus(db) if gpu_rows else set()
    for g in gpu_rows:
        node = nodes[g.node_id]
        latest = inventory.HUB.latest(g.id)
        metrics = latest[1] if latest else (g.last_metrics or {})
        gstates.append(GpuState(g.id, g.node_id, node.pool, g.catalog_id, g.sharing, g.vram_mib, inventory.schedulable(node, g, now) and g.id not in blocked,
                                labels={'site': node.site, 'temp_c': metrics.get('temp_c'), 'temp_at': latest[0] if latest else metrics.get('at'), 'reputation': verification.reputation(g.rep_alpha, g.rep_beta),
                                        'provenance': node.provenance, 'mig_allowed': list(g.mig_layout or [])}))
    running, pending = [], []
    cluster_cfg = settings.get(db, org_id, 'cluster')
    for w in db.scalars(select(Workload).where(Workload.org_id == org_id, Workload.status.in_(ACTIVE + ('pending',)))):
        queue = by_id.get(w.queue_id)
        if not queue:
            continue
        if w.status == 'pending':
            if w.backend != 'embedded':
                continue
            pending.append(Request(w.id, queue.name, w.spec.get('profile', 'whole'), w.spec.get('count', 1), w.spec.get('pool'),
                                   w.preemptible, PRIORITY[w.kind][0], w.created_at,
                                   exclude_nodes=frozenset(w.spec.get('exclude_nodes', [])),
                                   node_id=w.spec.get('node_id'), replay_source=w.spec.get('replay_source')))
        elif w.placement:
            running.append(Running(w.id, queue.name, w.spec.get('profile', 'whole'), [(p['gpu_id'], p.get('mig_start')) for p in w.placement],
                                   w.preemptible and w.status not in STOPPING, PRIORITY[w.kind][0], w.started_at or w.admitted_at or now,
                                   (w.started_at or now) + cluster_cfg['min_runtime_s'], over_quota=bool(w.over_quota)))
    return qstates, gstates, running, pending, nodes


def tick(db, org_id, now=None, cluster=None):
    """One controller cycle for an organisation. Safe to run every few seconds. `cluster` is what k8s.backend.observe
    found just before this transaction; without it, Kubernetes pools wait for the next cycle."""
    now = now or time.time()
    cfg = settings.get(db, org_id, 'cluster')
    summary = {'placed': 0, 'preempted': 0, 'requeued': 0, 'stopped': 0, 'metered': 0}
    grants_tick(db, org_id, now)
    from . import agreements
    agreements.tick(db, org_id, now)
    from . import reexecution
    reexecution.expire(db, org_id, now)
    from . import inputs
    inputs.expire(db, org_id, now)
    from . import simulated
    summary['simulated'] = simulated.tick(db, org_id, now)
    nodes = {n.id: n for n in db.scalars(select(Node).where(Node.org_id == org_id))}
    # A fully pending group may never receive an agent poll. Release its holds on timeout.
    for w in db.scalars(select(Workload).where(Workload.org_id == org_id,
            Workload.status.in_(('pending','admitted')), Workload.kind != 'verification',
            Workload.created_at < now-30, Workload.spec['group_mode'].as_string() == 'real')):
        if not w.spec.get('dispatch_release') or w.spec['dispatch_release']['fence'] != w.fence:
            stop(db, w, 'cancelled', 'Batch timed out waiting for worker readiness.')
    # Node loss, owner reclaim, stuck stops, runtime limits.
    for w in list(db.scalars(select(Workload).where(Workload.org_id == org_id, Workload.status.in_(ACTIVE)))):
        node_ids = {p['node_id'] for p in w.placement}
        lost = [nid for nid in node_ids if nid in nodes and nodes[nid].kind != 'simulated' and now - (nodes[nid].last_seen or 0) > cfg['node_lost_grace_s']]
        if lost:
            requeue(db, w, f'Node {lost[0]} stopped reporting for {cfg["node_lost_grace_s"]} s; requeued from the last checkpoint.')
            summary['requeued'] += 1
            continue
        if any(nodes.get(nid) and nodes[nid].reclaimed for nid in node_ids) and w.status not in STOPPING:
            stop(db, w, 'pending', 'The node owner reclaimed their GPU; checkpointing and moving elsewhere.')
            summary['stopped'] += 1
        elif w.status in STOPPING and now - (w.spec.get('stop_requested_at') or now) > cfg['preempt_grace_s'] + 30:
            _complete_stop(db, w, 'The node did not confirm the stop in time; treated as stopped.')
        elif w.status == 'running' and w.started_at and now - w.started_at > w.spec.get('max_seconds', 1e12):
            stop(db, w, 'expired', f'Reached its maximum runtime of {w.spec["max_seconds"] / 3600:.2f} h.')
            summary['stopped'] += 1
    summary.update(_schedule(db, org_id, now, cfg))
    if cluster and (cfg['backend'] == 'kubernetes' or cfg.get('kubernetes_pools')):
        from .k8s import backend as kube
        summary['kubernetes'] = kube.reconcile(db, org_id, now, observed=cluster)
    for w in db.scalars(select(Workload).where(Workload.org_id == org_id, Workload.status == 'running')):
        summary['metered'] += len(metering.meter(db, w, now, samples_for=_samples_for(db),
                                                 challenge_failed_at=_challenge_failed(db, w)))
    metering.enforce_budgets(db, org_id, now)
    for w in db.scalars(select(Workload).where(Workload.org_id == org_id, Workload.status == 'suspending')):
        if not w.spec.get('stop_target'):
            stop(db, w, 'suspended', w.message)
    schedule_challenges(db, org_id, now)
    return summary


def _challenge_failed(db, w):
    gpu_ids = [p['gpu_id'] for p in w.placement]

    def failed(start, end):
        return bool(db.scalar(select(Challenge.id).where(Challenge.gpu_id.in_(gpu_ids), Challenge.status == 'failed',
                                                          Challenge.issued_at >= start - 60, Challenge.issued_at < end)))
    return failed


def _carbon_hold(db, workloads, pending, gpus, now):
    """Carbon-aware deferral: flexible jobs with a finish-by deadline wait for the half hour carbon_aware.plan chose.
    The decision is taken once (first cycle the job is pending) and recorded on the workload with an event; the job
    is held until its chosen start, then scheduled like any other. Interactive and inference work is never held."""
    from . import carbon_aware
    held, series = set(), None
    for req in pending:
        w = workloads.get(req.id)
        if not w or not carbon_aware.deadline_of(w):
            continue
        record = dict(w.spec.get('carbon') or {})
        decision = record.get('decision')
        if decision is None:
            if series is None:
                series, source, _ = carbon_aware.gb_series(now)
            ids = [g.catalog_id for g in gpus if g.catalog_id and (not req.pool or g.pool == req.pool)]
            decision = carbon_aware.decide(w, ids, now, series)
            decision['intensity_source'] = source
            record['decision'] = decision
            set_json(w, 'spec', 'carbon', record)
            event(db, w, 'CarbonDeferred' if decision['defer'] else 'CarbonChecked', decision['reason'],
                  intensity_now=decision.get('intensity_now'), chosen_intensity=decision.get('chosen_intensity'),
                  chosen_start=decision.get('chosen_start'), co2_saved_g=decision.get('co2_saved_g'))
        if decision.get('defer') and now < decision['chosen_start']:
            held.add(req.id)
            why = {'code': 'CARBON_DEFERRED', 'message': decision['reason'], 'chosen_start': decision['chosen_start'],
                   'intensity_now': decision.get('intensity_now'), 'chosen_intensity': decision.get('chosen_intensity')}
            if w.pending_reason != why:
                w.pending_reason = why
    return held


def _schedule(db, org_id, now, cfg):
    queues, gpus, running, pending, nodes = build_state(db, org_id, now)
    if not pending:
        return {'placed': 0, 'preempted': 0}
    kept = sorted({g.pool for g in gpus if _on_kubernetes(cfg, g.pool)})
    gpus = [g for g in gpus if g.pool not in kept]  # KAI places work there and would not know about ours
    requests = {r.id: r for r in pending}
    from . import agreements
    rules = active_rules(db, org_id)
    workloads = {w.id: w for w in db.scalars(select(Workload).where(Workload.id.in_([r.id for r in pending])))}
    held = _carbon_hold(db, workloads, pending, gpus, now)
    if held:
        pending = [r for r in pending if r.id not in held]
        if not pending:
            return {'placed': 0, 'preempted': 0, 'carbon_deferred': len(held)}
    scoped = {}  # grant id -> shield rules of the agreement behind it
    projects = {p.id: p.slug for p in db.scalars(select(Project).where(Project.org_id == org_id))}
    members = {}
    hour = time.localtime(now).tm_hour

    def veto(req, chosen):
        w = workloads.get(req.id)
        if not w:
            return None
        for gpu, _ in chosen:
            allowed = gpu.labels.get('mig_allowed') or []
            if gpu.sharing == 'mig' and allowed and req.profile.removeprefix('mig-') not in allowed:
                return {'gpu_id': gpu.id, 'rule': 'mig_layout', 'message': f'{gpu.id} is partitioned as {", ".join(allowed)}.'}
        if w.spec.get('min_vram_mib'):
            for gpu, _ in chosen:
                if gpu.vram_mib and catalog.profile_units(None, req.profile) * gpu.vram_mib < w.spec['min_vram_mib'] * 0.95:
                    return {'gpu_id': gpu.id, 'rule': 'vram', 'message': f'{w.template} needs {w.spec["min_vram_mib"]} MiB of GPU memory.'}
        if w.grant_id and w.grant_id not in scoped:
            scoped[w.grant_id] = agreements.rules_for_grant(db, w.grant_id)
        wrules = rules + scoped.get(w.grant_id, [])
        if not wrules:
            return None
        if w.member_id not in members:
            members[w.member_id] = (member_units(db, w.member_id), db.get(Member, w.member_id))
        held, member = members[w.member_id]
        for gpu, _ in chosen:
            v = shield.check(wrules, {'type': 'place', 'hour': hour, 'held_by_member': held,
                                     'workload': {'id': w.id, 'member': member.username if member else None, 'role': member.role if member else None,
                                                  'project': projects.get(w.project_id), 'kind': w.kind, 'units': req.units},
                                     'gpu': {'id': gpu.id, 'node_id': gpu.node_id, 'pool': gpu.pool, 'site': gpu.labels.get('site'),
                                             'temp_c': gpu.labels.get('temp_c'), 'temp_age_s': now - (gpu.labels.get('temp_at') or now), 'reputation': gpu.labels.get('reputation', 1.0)}})
            if v:
                return {**v, 'gpu_id': gpu.id}
        return None

    def score(gpu):
        return 2.0 * gpu.labels.get('reputation', 0.5)

    decision = schedule(queues, gpus, running, pending, now, cfg['strategy'], score, veto)
    from .scheduler import usage
    used_before = usage(queues, running)
    quota = {q.name: q.quota for q in queues}
    for victim, why in decision.preemptions.items():
        w = db.get(Workload, victim)
        if w:
            stop(db, w, 'pending', why['message'])
            set_json(w, 'verification', 'last_preemption', why)
    freeing = {p['gpu_id'] for victim in decision.preemptions for p in (db.get(Workload, victim).placement or [])}
    placed = 0
    deferred = set()
    for wid, placement in decision.placements.items():
        w = workloads[wid]
        if freeing & {gid for gid, _ in placement}:
            # KAI semantics: evict first, bind when the victims have released the GPUs (after their checkpoint).
            w.pending_reason = {'code': 'WAITING_FOR_RECLAIM', 'message': 'Capacity is being reclaimed from over-quota work; '
                                'this workload starts as soon as those workloads have checkpointed and stopped.'}
            deferred.add(wid)
            continue
        queue_name = next(r.queue for r in pending if r.id == wid)
        per = catalog.profile_units(None, w.spec.get('profile', 'whole'))
        gpu_nodes = {g.id: g.node_id for g in gpus}
        w.placement = [{'gpu_id': gid, 'node_id': gpu_nodes[gid], 'profile': w.spec.get('profile', 'whole'), 'units': per, 'mig_start': start}
                       for gid, start in placement]
        q = quota.get(queue_name, 0)
        w.over_quota = q >= 0 and used_before.get(queue_name, 0) + per * len(placement) > q + 1e-9
        used_before[queue_name] = used_before.get(queue_name, 0) + per * len(placement)
        w.status, w.admitted_at, w.pending_reason = 'admitted', now, None
        w.fence += 1
        w.attempts += 1
        factors = [db.get(Gpu, gid).perf_factor for gid, _ in placement]
        set_json(w, 'spec', 'perf_estimate', sum(factors) / len(factors))
        provenances = {nodes[n].provenance for n in {p['node_id'] for p in w.placement}}
        w.provenance = 'simulated' if provenances == {'simulated'} else 'real' if provenances == {'real'} else 'mixed'
        event(db, w, 'Scheduled', f'Placed on {", ".join(p["gpu_id"] for p in w.placement)}' + (' (borrowed, over quota)' if w.over_quota else ''),
              placement=w.placement)
        placed += 1
    for wid, why in decision.pending.items():
        w = workloads.get(wid)
        if kept:
            why = _explain_kubernetes(why, requests[wid], cfg, kept)
        if w and w.pending_reason != why:
            w.pending_reason = why
            if why['code'] == 'SHIELD_BLOCKED':
                _count_block(db, why)
    from . import cyclelog
    names = {wid: w.name for wid, w in workloads.items()}
    names.update({vid: v.name for vid in decision.preemptions if (v := db.get(Workload, vid))})
    actions = [{**a, 'name': names.get(a['workload']),
                **({'deferred': True, 'message': a['message'] + ' It binds once the reclaimed work has checkpointed and stopped.'}
                   if a['kind'] in ('allocate', 'backfill') and a['workload'] in deferred else {})} for a in decision.actions]
    cyclelog.record(org_id, now, actions, {'placed': placed, 'preempted': len(decision.preemptions), 'waiting': len(decision.pending),
                                           'strategy': cfg['strategy']})
    return {'placed': placed, 'preempted': len(decision.preemptions)}


def _complete_stop(db, w, message):
    target = w.spec.get('stop_target') or 'cancelled'
    spec = dict(w.spec)
    spec.pop('stop_target', None)
    spec.pop('stop_requested_at', None)
    w.spec = spec
    if w.started_at and w.placement:
        metering.meter(db, w, time.time(), samples_for=_samples_for(db))
    if target == 'pending':
        requeue(db, w, message or w.message)
    elif target == 'suspended':
        w.status, w.placement, w.message = 'suspended', [], message or w.message
        w.started_at, w.metered_until = None, None
        event(db, w, 'Suspended', w.message)
    else:
        finish(db, w, target, message or w.message)


# ---------------------------------------------------------------- agent protocol

def agent_sync(db, node, payload, now=None):
    """Handle one agent heartbeat: clock, telemetry, passive checks, workload reports. Returns commands."""
    now = now or time.time()
    node.last_seen = now
    if payload.get('clock'):
        node.clock_offset_s = round(float(payload['clock']) - now, 3)
    if payload.get('rtt_ms') is not None:
        node.rtt_ms = float(payload['rtt_ms'])
    if payload.get('inventory'):
        inventory.update_inventory(db, node, payload['inventory'])
    if payload.get('passport'):
        apply_passport(db, node, payload['passport'])
    inventory.ingest(db, node, payload.get('telemetry') or [], now)
    if payload.get('checks'):
        from . import monitoring
        monitoring.passive(db, node, payload['checks'], now)
    commands = []
    for report in payload.get('workloads') or []:
        commands += apply_report(db, node, report, now)
    if 'reclaimed' in payload and bool(payload['reclaimed']) != node.reclaimed:
        node.reclaimed = bool(payload['reclaimed'])
        audit_chain.append(db, node.org_id, f'owner:{node.id}', 'node.reclaim' if node.reclaimed else 'node.release', 'node', node.id)
    commands += commands_for(db, node, now)
    return {'server_time': now, 'commands': commands, 'node': {'id': node.id, 'lifecycle': node.lifecycle, 'state': inventory.node_state(node, now),
                                                                'reclaimed': node.reclaimed}}


def apply_passport(db, node, passports):
    retest = False
    for item in passports:
        gpu = db.get(Gpu, f'{node.id}:{int(item.get("index", 0))}')
        if not gpu:
            continue
        result = verification.passport_check(gpu.catalog_id, item)
        gpu.passport = {**item, 'check': result, 'received_at': time.time()}
        if result['status'] == 'retest':
            retest = True
        if item.get('measured') and result.get('perf_factor'):
            gpu.perf_factor = result['perf_factor']
        if result['status'] == 'mismatch':
            gpu.health = 'suspect'
            gpu.rep_alpha, gpu.rep_beta = verification.update_reputation(gpu.rep_alpha, gpu.rep_beta, False, 2)
    if node.lifecycle == 'burn-in' and not retest:
        node.lifecycle = 'ready'
        audit_chain.append(db, node.org_id, f'agent:{node.id}', 'node.ready', 'node', node.id, passports=len(passports))


def apply_report(db, node, report, now):
    w = db.get(Workload, report.get('id'))
    if not w or not any(p['node_id'] == node.id for p in w.placement) or int(report.get('fence', -1)) != w.fence or w.status in FINAL:
        return [{'type': 'stop', 'id': report.get('id'), 'fence': report.get('fence'), 'reason': 'stale: this attempt is no longer current', 'grace_s': 0}]
    state = report.get('state')
    if state == 'running' and w.status == 'admitted':
        w.status = 'running'
        w.started_at = float(report.get('started_at') or now)
        w.metered_until = w.started_at
        event(db, w, 'Started', f'Running on {node.name}.')
    if report.get('progress'):
        w.progress = finite_metrics({**(w.progress or {}), **report['progress'], 'at': now})
    if report.get('checkpoint'):
        w.last_checkpoint = report['checkpoint']
    if report.get('receipts'):
        store_receipts(db, node, w, report['receipts'])
    if state == 'succeeded' and w.spec.get('group_mode') == 'real' and w.kind != 'verification':
        from .shard_files import collect
        if not collect(db, w, report.get('shard_bytes')):
            state = 'failed'
            report = {**report, 'message': 'Missing or invalid signed embedding output.'}
    if state == 'succeeded' and w.template == 'image-batch':
        from . import inputs
        problem = inputs.completed(db, w)
        if problem:
            state, report = 'failed', {**report, 'message': problem}
    if report.get('log_tail'):
        from . import logs
        logs.append(w.id, report['log_tail'])
    if state in ('succeeded', 'failed'):
        if w.status in STOPPING and state == 'failed':
            _complete_stop(db, w, None)
        else:
            finish(db, w, state, report.get('message') or ('Completed.' if state == 'succeeded' else 'The workload exited with an error.'))
    elif state == 'stopped':
        if w.status in STOPPING:
            _complete_stop(db, w, report.get('message'))
        elif w.status in ('admitted', 'running'):
            finish(db, w, 'cancelled', report.get('message') or 'Local worker stopped the attempt.')
    return []


def store_receipts(db, node, w, receipts):
    last = db.scalar(select(Receipt).where(Receipt.workload_id == w.id).order_by(Receipt.seq.desc()).limit(1))
    prev = last.hash if last else '0' * 64
    seq = (last.seq + 1) if last else 0
    chain = [{'seq': seq + i, 'payload': r['payload'], 'prev_hash': r['prev_hash'], 'hash': r['hash'], 'signature': r.get('signature')}
             for i, r in enumerate(receipts)]
    same_attempt = last is not None and last.payload.get('fence') == (chain[0]['payload'].get('fence') if chain else None)
    check = verification.verify_receipts(chain, node.public_key, start=prev,
                                         last_step=(last.payload.get('step') or -1) if same_attempt else -1, workload_id=w.id)
    if any(r['payload'].get('fence') != w.fence for r in chain):
        check = {'ok': False, 'detail': 'Receipt fence does not match the active attempt.'}
    if not check['ok']:
        set_json(w, 'verification', 'receipts_ok', False)
        set_json(w, 'verification', 'receipts_detail', check['detail'])
        event(db, w, 'ReceiptRejected', check['detail'])
        return
    now = time.time()
    for item in chain:
        db.add(Receipt(workload_id=w.id, seq=item['seq'], at=now, payload=item['payload'], prev_hash=item['prev_hash'],
                       hash=item['hash'], signature=item['signature']))
        payload = item['payload']
        if (node.public_key and item.get('signature') and payload.get('workload') == w.id
                and payload.get('fence') == w.fence and isinstance(payload.get('result'), dict)
                and verification.compare_results(payload['result'], payload['result'])['status'] != 'incomplete'):
            set_json(w, 'verification', 'result', payload['result'])
    if w.verification.get('receipts_ok') is not False:
        set_json(w, 'verification', 'receipts_ok', True)
    set_json(w, 'verification', 'receipts', seq + len(chain))


def _receipt_head(db, workload_id):
    last = db.scalar(select(Receipt).where(Receipt.workload_id == workload_id).order_by(Receipt.seq.desc()).limit(1))
    return last.hash if last else '0' * 64


def commands_for(db, node, now):
    commands = []
    rows = db.scalars(select(Workload).where(Workload.org_id == node.org_id, Workload.status.in_(('admitted',) + STOPPING)))
    cfg = settings.get(db, node.org_id, 'cluster')
    for w in rows:
        mine = [p for p in w.placement if p['node_id'] == node.id]
        if not mine:
            continue
        if w.status == 'admitted':
            if w.spec.get('group_id'):
                from .groups import eligibility, batch_ready
                if not batch_ready(db, w, now):
                    continue
                reason = eligibility(db, node, now)
                if w.spec.get('group_mode') != node.provenance or reason:
                    finish(db, w, 'cancelled', reason or 'Group provenance changed.')
                    continue
            indices = [int(p['gpu_id'].rsplit(':', 1)[1]) for p in mine]
            tpl = get_template(w.template)
            commands.append({'type': 'start', 'workload': {
                'id': w.id, 'fence': w.fence, 'name': w.name, 'template': w.template, 'module': tpl.get('module'), 'params': w.spec.get('params', {}),
                'profile': w.spec.get('profile'), 'gpu_indices': indices, 'memory_fraction': mine[0].get('units') if str(w.spec.get('profile', '')).startswith('fraction-') else None,
                'max_seconds': w.spec.get('max_seconds'), 'checkpoint': w.last_checkpoint, 'checkpoint_minutes': cfg['checkpoint_minutes'],
                'collect_shard': w.spec.get('group_mode') == 'real' and w.kind != 'verification',
                'world_size': len(w.placement), 'rank_offset': w.placement.index(mine[0]), 'receipt_head': _receipt_head(db, w.id)}})
        else:
            commands.append({'type': 'stop', 'id': w.id, 'fence': w.fence, 'reason': w.message, 'grace_s': cfg['preempt_grace_s']})
    for ch in db.scalars(select(Challenge).where(Challenge.node_id == node.id, Challenge.status == 'queued')):
        ch.status, ch.issued_at = 'issued', now
        commands.append({'type': 'challenge', 'id': ch.id, 'seed': ch.seed, 'size': ch.size, 'gpu_index': int(ch.gpu_id.rsplit(':', 1)[1]),
                         'deadline_ms': ch.deadline_ms})
    return commands


# ---------------------------------------------------------------- challenges

def issue_challenge(db, gpu, node, workload_id=None, now=None):
    spec = verification.new_challenge(gpu.catalog_id, gpu.vram_mib, node.rtt_ms or 0)
    ch = Challenge(node_id=node.id, gpu_id=gpu.id, workload_id=workload_id, seed=spec['seed'], size=spec['size'],
                   deadline_ms=spec['deadline_ms'], status='queued', issued_at=now or time.time())
    db.add(ch)
    db.flush()
    return ch


def schedule_challenges(db, org_id, now):
    vcfg = settings.get(db, org_id, 'verification')
    for node in db.scalars(select(Node).where(Node.org_id == org_id, Node.kind != 'simulated', Node.lifecycle == 'ready')):
        if now - (node.last_seen or 0) > 10:
            continue
        for gpu in db.scalars(select(Gpu).where(Gpu.node_id == node.id)):
            last = db.scalar(select(Challenge).where(Challenge.gpu_id == gpu.id).order_by(Challenge.issued_at.desc()).limit(1))
            if last and last.status in ('queued', 'issued', 'committed') and now - last.issued_at < 120:
                continue
            interval = vcfg['challenge_every_s'] * max(0.1, 1 - verification.sampling_rate(gpu.rep_alpha, gpu.rep_beta))
            if last is None or now - last.issued_at > interval:
                running = _running_on_gpu(db, gpu.id)
                issue_challenge(db, gpu, node, running.id if running else None, now)


def _running_on_gpu(db, gpu_id):
    for w in db.scalars(select(Workload).where(Workload.status == 'running')):
        if any(p['gpu_id'] == gpu_id for p in w.placement):
            return w
    return None


def challenge_commit(db, node, challenge_id, commitment, now=None):
    now = now or time.time()
    ch = db.get(Challenge, challenge_id)
    if not ch or ch.node_id != node.id or ch.status != 'issued':
        raise AllocationError(404, 'Challenge not found or not open.')
    elapsed = (now - ch.issued_at) * 1000 - (node.rtt_ms or 0)
    ch.commitment, ch.committed_at = commitment, now
    if elapsed > ch.deadline_ms:
        gpu = db.get(Gpu, ch.gpu_id)
        excuse = verification.thermal_excuse(gpu.last_metrics if gpu else None)
        if excuse:
            ch.status, ch.detail = 'inconclusive', f'Committed after {elapsed:.0f} ms; deadline {ch.deadline_ms:.0f} ms. {excuse}'[:300]
            if ch.workload_id and (w := db.get(Workload, ch.workload_id)):
                set_json(w, 'verification', 'last_challenge', {'id': ch.id, 'status': ch.status, 'detail': ch.detail, 'at': time.time()})
                event(db, w, 'ChallengeInconclusive', ch.detail)
            return {'status': 'inconclusive', 'detail': ch.detail}
        _challenge_result(db, ch, False, f'Committed after {elapsed:.0f} ms; deadline {ch.deadline_ms:.0f} ms. A GPU of the claimed class would be faster.')
        return {'status': 'failed', 'detail': ch.detail}
    ch.status = 'committed'
    ch.rows = verification.pick_rows(ch.size, settings.get(db, node.org_id, 'verification')['challenge_rows'])
    ch.detail = f'committed in {elapsed:.0f} ms'
    return {'status': 'committed', 'rows': ch.rows, 'elapsed_ms': round(elapsed, 1)}


def challenge_reveal_check(seed, size, commitment, rows, reveals):
    """Run outside the database session: recomputes the requested rows (CPU, about a second for n=4096)."""
    return verification.check_reveal(seed, size, commitment, rows, reveals)


def challenge_finish(db, challenge_id, ok, detail):
    ch = db.get(Challenge, challenge_id)
    if ch and ch.status == 'committed':
        _challenge_result(db, ch, ok, (ch.detail + '; ' if ch.detail else '') + detail)
    return ch


def _challenge_result(db, ch, passed, detail):
    ch.status, ch.detail = ('passed' if passed else 'failed'), detail[:300]
    gpu = db.get(Gpu, ch.gpu_id)
    if gpu:
        gpu.rep_alpha, gpu.rep_beta = verification.update_reputation(gpu.rep_alpha, gpu.rep_beta, passed)
    if ch.workload_id:
        w = db.get(Workload, ch.workload_id)
        if w:
            set_json(w, 'verification', 'last_challenge', {'id': ch.id, 'status': ch.status, 'detail': ch.detail, 'at': time.time()})
            event(db, w, 'ChallengePassed' if passed else 'ChallengeFailed', detail[:300])
