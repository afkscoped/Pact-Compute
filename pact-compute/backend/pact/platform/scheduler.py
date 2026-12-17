"""A scheduler with KAI Scheduler semantics, used where no Kubernetes cluster runs it for us.

In a Kubernetes deployment, KAI Scheduler places pods and this module is not in the placement path. It is used
  * by the embedded backend (real bridge nodes without a cluster, and the test suite),
  * by the digital twin, which must run weeks of trace in minutes, faster than KWOK runs in real time,
  * as the "KAI semantics" reference the Kubernetes integration tests compare against.

Semantics followed (from KAI's queue and GPU-sharing docs):
  * hierarchical queues; only leaf queues hold workloads; each queue has a GPU quota (guaranteed), an over-quota
    weight and a limit (-1 = uncapped); quota -1 means unlimited;
  * in-quota requests are served before over-quota ones; only preemptible workloads may run over quota;
  * idle capacity is shared by over-quota weight; queues over their fair share lose preemptible work (reclaim)
    when an in-quota request cannot otherwise be placed; a min-guaranteed-runtime protects new work;
  * gang workloads are placed all-or-nothing;
  * GPU fractions share a device; MIG profiles must fit the device's slot layout; bin-packing consolidates.
The function is pure: it takes the cluster state and returns decisions, so it can be tested and replayed.
"""
from dataclasses import dataclass, field
from typing import Callable

from . import catalog

EPS = 1e-9


@dataclass
class QueueState:
    name: str
    parent: str | None
    quota: float = 0.0
    limit: float = -1.0
    weight: float = 1.0
    priority: int = 0
    leaf: bool = True


@dataclass
class GpuState:
    id: str
    node_id: str
    pool: str
    catalog_id: str | None
    sharing: str = 'whole'  # whole fraction timeslice mig
    vram_mib: int = 0
    schedulable: bool = True
    used_fraction: float = 0.0  # for whole/fraction sharing
    exclusive: bool = False  # held by a whole-GPU allocation
    mig_layout: list = field(default_factory=list)  # [(profile, start)]
    labels: dict = field(default_factory=dict)


@dataclass
class Request:
    id: str
    queue: str
    profile: str = 'whole'
    count: int = 1
    pool: str | None = None
    preemptible: bool = True
    priority: int = 50
    created_at: float = 0.0
    multi_node: bool = True
    exclude_gpus: frozenset = frozenset()
    exclude_nodes: frozenset = frozenset()
    node_id: str | None = None
    replay_source: str | None = None

    @property
    def per_device(self):
        return catalog.profile_units(None, self.profile)

    @property
    def units(self):
        return self.per_device * self.count


@dataclass
class Running:
    id: str
    queue: str
    profile: str
    placement: list  # [(gpu_id, mig_start or None)]
    preemptible: bool = True
    priority: int = 50
    started_at: float = 0.0
    protected_until: float = 0.0
    over_quota: bool = False  # admitted on borrowed capacity: reclaimed before the queue's in-quota work

    @property
    def units(self):
        return catalog.profile_units(None, self.profile) * len(self.placement)


@dataclass
class Decision:
    placements: dict = field(default_factory=dict)  # request id -> [(gpu_id, mig_start)]
    preemptions: dict = field(default_factory=dict)  # running id -> reason
    pending: dict = field(default_factory=dict)  # request id -> reason dict
    order: list = field(default_factory=list)


def reason(code, message, **details):
    return {'code': code, 'message': message, **details}


class Cluster:
    """Mutable view of capacity during one scheduling cycle."""

    def __init__(self, gpus, running):
        self.gpus = {g.id: GpuState(**{**g.__dict__, 'mig_layout': list(g.mig_layout), 'labels': dict(g.labels)}) for g in gpus}
        self.running = {r.id: r for r in running}
        for r in running:
            self._take(r.profile, r.placement)

    def _take(self, profile, placement, sign=1):
        for gpu_id, start in placement:
            gpu = self.gpus.get(gpu_id)
            if not gpu:
                continue
            if profile == 'whole':
                gpu.exclusive = sign > 0
                gpu.used_fraction += sign * 1.0
            elif profile.startswith('fraction-'):
                gpu.used_fraction += sign * float(profile.split('-', 1)[1])
            elif profile.startswith('mig-'):
                entry = (profile[4:], start)
                if sign > 0:
                    gpu.mig_layout.append(entry)
                elif entry in gpu.mig_layout:
                    gpu.mig_layout.remove(entry)

    def release(self, running):
        self._take(running.profile, running.placement, -1)
        self.running.pop(running.id, None)

    def fits(self, gpu, req):
        if not gpu.schedulable or gpu.id in req.exclude_gpus or gpu.node_id in req.exclude_nodes:
            return None
        if req.node_id and gpu.node_id != req.node_id:
            return None
        if req.replay_source and gpu.labels.get('provenance') != req.replay_source:
            return None
        if req.pool and gpu.pool != req.pool:
            return None
        p = req.profile
        if p.startswith('mig-'):
            if gpu.sharing != 'mig' or gpu.catalog_id not in catalog.MIG or p[4:] not in catalog.MIG[gpu.catalog_id]:
                return None
            start = catalog.place_mig(gpu.catalog_id, gpu.mig_layout, p[4:])
            return ('mig', start) if start is not None else None
        if gpu.sharing == 'mig':
            return None
        if p == 'whole':
            return ('whole', None) if gpu.used_fraction < EPS else None
        if gpu.sharing == 'whole' or gpu.exclusive:  # 'whole' GPUs are dedicated: no fractions
            return None
        need = float(p.split('-', 1)[1])
        return ('fraction', None) if gpu.used_fraction + need <= 1 + EPS else None

    def candidates(self, req, strategy, score):
        out = []
        free_on = {}
        for g in self.gpus.values():
            if g.used_fraction < EPS and not g.mig_layout:
                free_on[g.node_id] = free_on.get(g.node_id, 0) + 1
        for gpu in self.gpus.values():
            fit = self.fits(gpu, req)
            if fit is None:
                continue
            node_free = free_on.get(gpu.node_id, 0)
            occupancy = gpu.used_fraction if gpu.sharing != 'mig' else 1 - catalog.mig_free_units(gpu.catalog_id, gpu.mig_layout)
            # Bin-pack: prefer busier GPUs and nodes with fewer free GPUs; spread: the opposite.
            base = occupancy * 10 - node_free if strategy == 'binpack' else -occupancy * 10 + node_free
            out.append((base + (score(gpu) if score else 0), gpu, fit[1]))
        out.sort(key=lambda item: (-item[0], item[1].id))
        return out

    def place(self, req, strategy='binpack', score=None, veto=None):
        """Return [(gpu_id, mig_start)] for all devices of the request, or (None, why)."""
        vetoed = {}
        while True:
            cands = self.candidates(req, strategy, score)
            if not cands:
                return None, vetoed
            chosen = self._choose(req, cands)
            if chosen is None:
                return None, vetoed
            if veto:
                problem = veto(req, [(g, s) for g, s in chosen])
                if problem:
                    bad = problem.get('gpu_id') or chosen[0][0].id
                    vetoed[bad] = problem
                    req = Request(**{**req.__dict__, 'exclude_gpus': req.exclude_gpus | {bad}})
                    continue
            placement = [(g.id, s) for g, s in chosen]
            self._take(req.profile, placement)
            return placement, vetoed

    def _choose(self, req, cands):
        if req.count == 1:
            return [(cands[0][1], cands[0][2])]
        # Topology: try to fit the whole gang on one node first, then across nodes if allowed.
        by_node = {}
        for _score, gpu, start in cands:
            by_node.setdefault(gpu.node_id, []).append((gpu, start))
        for node, items in sorted(by_node.items(), key=lambda kv: -len(kv[1])):
            chosen = self._distinct(req, items)
            if chosen:
                return chosen
        if req.multi_node:
            return self._distinct(req, [(g, s) for _sc, g, s in cands])
        return None

    def _distinct(self, req, items):
        """Choose `count` devices; a fractional or MIG gang may reuse a GPU if it has room for more."""
        chosen = []
        snapshot = {gid: (g.used_fraction, list(g.mig_layout), g.exclusive) for gid, g in self.gpus.items()}
        try:
            for gpu, _start in items * req.count:
                if len(chosen) == req.count:
                    break
                fit = self.fits(gpu, req)
                if fit is None:
                    continue
                self._take(req.profile, [(gpu.id, fit[1])])
                chosen.append((gpu, fit[1]))
            return chosen if len(chosen) == req.count else None
        finally:
            for gid, (used, layout, exclusive) in snapshot.items():
                g = self.gpus[gid]
                g.used_fraction, g.mig_layout, g.exclusive = used, layout, exclusive


def queue_paths(queues):
    by_name = {q.name: q for q in queues}

    def path(name):
        out, seen = [], set()
        while name and name in by_name and name not in seen:
            seen.add(name)
            out.append(by_name[name])
            name = by_name[name].parent
        return out
    return by_name, path


def usage(queues, running):
    by_name, path = queue_paths(queues)
    used = {q.name: 0.0 for q in queues}
    for r in running:
        for q in path(r.queue):
            used[q.name] += r.units
    return used


def within(value, cap):
    return cap < 0 or value <= cap + EPS


def schedule(queues, gpus, running, pending, now=0.0, strategy='binpack', score: Callable | None = None,
             veto: Callable | None = None, allow_reclaim=True):
    """One scheduling cycle. Returns a Decision. `veto(req, [(gpu, start)])` is the policy shield hook: it returns
    None to allow a placement or a dict describing the violated rule. `score(gpu)` adds a placement preference."""
    by_name, path = queue_paths(queues)
    cluster = Cluster(gpus, running)
    used = usage(queues, running)
    decision = Decision()

    def in_quota(req):
        return all(q.quota < 0 or used[q.name] + req.units <= q.quota + EPS for q in path(req.queue))

    def share(req):
        leaf = by_name.get(req.queue)
        if not leaf:
            return 1e9
        base = leaf.quota if leaf.quota > 0 else 0
        return (used[leaf.name] - base) / max(leaf.weight, EPS)

    def order_key(req):
        leaf = by_name.get(req.queue)
        return (0 if in_quota(req) else 1, -(leaf.priority if leaf else 0), share(req), -req.priority, req.created_at, req.id)

    for req in sorted(pending, key=order_key):
        decision.order.append(req.id)
        leaf = by_name.get(req.queue)
        if not leaf:
            decision.pending[req.id] = reason('NO_QUEUE', f'Queue {req.queue} does not exist.')
            continue
        if not leaf.leaf:
            decision.pending[req.id] = reason('NOT_LEAF', f'Queue {req.queue} is a parent queue; submit to a project queue.')
            continue
        try:
            units = req.units
        except ValueError as error:
            decision.pending[req.id] = reason('BAD_PROFILE', str(error))
            continue
        over = [q for q in path(req.queue) if not within(used[q.name] + units, q.limit)]
        if over:
            q = over[0]
            decision.pending[req.id] = reason('OVER_LIMIT', f'Queue {q.name} would use {used[q.name] + units:.2f} GPU, above its limit of {q.limit:g}.',
                                              queue=q.name, used=round(used[q.name], 3), limit=q.limit, need=units)
            continue
        quota_ok = in_quota(req)
        displaced = []
        if not quota_ok and allow_reclaim:
            displaced = _displace_within_queue(cluster, req, path, used, now)
            quota_ok = bool(displaced)
        if not quota_ok and not req.preemptible:
            q = next(q for q in path(req.queue) if q.quota >= 0 and used[q.name] + units > q.quota + EPS)
            decision.pending[req.id] = reason('OVER_QUOTA_NON_PREEMPTIBLE',
                                              f'Only preemptible workloads may run beyond the guaranteed quota; {q.name} has {q.quota:g} GPU guaranteed and uses {used[q.name]:.2f}.',
                                              queue=q.name, quota=q.quota, used=round(used[q.name], 3), need=units)
            continue
        placement, vetoed = cluster.place(req, strategy, score, veto)
        if placement is None and quota_ok and allow_reclaim:
            placement, victims = _reclaim(cluster, req, by_name, path, used, now, strategy, score, veto)
            for victim, why in victims:
                decision.preemptions[victim.id] = why
                for q in path(victim.queue):
                    used[q.name] -= victim.units
        if placement is None and displaced:  # the queue was brought within quota but the request still does not fit: undo
            for victim, _ in displaced:
                cluster._take(victim.profile, victim.placement)
                cluster.running[victim.id] = victim
                for q in path(victim.queue):
                    used[q.name] += victim.units
            displaced = []
        for victim, why in displaced:
            decision.preemptions[victim.id] = why
        if placement is None:
            if vetoed:
                first = next(iter(vetoed.values()))
                decision.pending[req.id] = reason('SHIELD_BLOCKED', first.get('message', 'A policy rule forbids every possible placement.'),
                                                  rule=first.get('rule'), counterexample=first.get('counterexample'), vetoed=len(vetoed))
            else:
                decision.pending[req.id] = _no_capacity(cluster, req, quota_ok)
            continue
        decision.placements[req.id] = placement
        for q in path(req.queue):
            used[q.name] += units
        cluster.running[req.id] = Running(req.id, req.queue, req.profile, placement, req.preemptible, req.priority, now,
                                          protected_until=float('inf'))  # placed this cycle: never a victim in the same cycle
    return decision


def _displace_within_queue(cluster, req, path, used, now):
    """KAI-style priority preemption inside one queue: a request over its queue's quota may displace the queue's own
    lower-priority preemptible work, newest first, when that brings the queue back within quota. Returns the victims
    (already released from the cluster and usage), or [] when even that would not be enough."""
    same = [r for r in cluster.running.values()
            if r.queue == req.queue and r.preemptible and r.priority < req.priority and r.protected_until <= now]
    if not same:
        return []
    same.sort(key=lambda r: (r.priority, -r.started_at))

    def fits_quota(extra_freed):
        return all(q.quota < 0 or used[q.name] - extra_freed + req.units <= q.quota + EPS for q in path(req.queue))

    if not fits_quota(sum(r.units for r in same)):
        return []
    taken, freed = [], 0.0
    for victim in same:
        if fits_quota(freed):
            break
        cluster.release(victim)
        for q in path(victim.queue):
            used[q.name] -= victim.units
        freed += victim.units
        taken.append((victim, reason('PREEMPTED', f'Preempted by higher-priority work in {req.queue} to stay within its quota.', by=req.id)))
    return taken


def _reclaim(cluster, req, by_name, path, used, now, strategy, score, veto):
    """Free capacity for an in-quota request by preempting preemptible work from queues above their quota, lowest
    priority and newest first. Same-queue lower-priority preemptible work is the second source."""
    def over_quota(r):
        q = by_name.get(r.queue)
        return q is not None and q.quota >= 0 and used[q.name] > q.quota + EPS

    victims = [r for r in cluster.running.values()
               if r.preemptible and r.id != req.id and r.protected_until <= now and r.queue != req.queue and over_quota(r)]
    victims.sort(key=lambda r: (r.priority, not r.over_quota, -r.started_at))  # borrowed capacity goes back first
    same = [r for r in cluster.running.values()
            if r.preemptible and r.queue == req.queue and r.priority < req.priority and r.protected_until <= now]
    same.sort(key=lambda r: (r.priority, -r.started_at))
    taken = []
    for victim in victims + same:
        cluster.release(victim)
        why = (f'Reclaimed for {req.queue}: queue {victim.queue} was above its guaranteed quota.' if victim.queue != req.queue
               else f'Preempted by a higher-priority workload in {req.queue}.')
        taken.append((victim, reason('RECLAIMED' if victim.queue != req.queue else 'PREEMPTED', why, by=req.id)))
        placement, _ = cluster.place(req, strategy, score, veto)
        if placement is not None:
            return placement, taken
    # Could not place even after preempting everything eligible: undo.
    for victim, _ in taken:
        cluster._take(victim.profile, victim.placement)
        cluster.running[victim.id] = victim
    return None, []


def _no_capacity(cluster, req, quota_ok):
    eligible = [g for g in cluster.gpus.values() if (not req.pool or g.pool == req.pool)]
    if not eligible:
        return reason('NO_POOL_CAPACITY', f'No GPUs exist in pool {req.pool}.' if req.pool else 'No GPUs are registered.', pool=req.pool)
    if req.profile.startswith('mig-') and not any(g.sharing == 'mig' and req.profile[4:] in catalog.MIG.get(g.catalog_id, {}) for g in eligible):
        return reason('PROFILE_UNAVAILABLE', f'No GPU in this pool is partitioned for MIG profile {req.profile[4:]}.', profile=req.profile)
    fitting = sum(1 for g in eligible if cluster.fits(g, Request(**{**req.__dict__, 'count': 1})) is not None)
    if req.count > 1 and fitting:
        return reason('GANG_WAIT', f'Gang needs {req.count} devices together; {fitting} can be placed now. Waiting without holding any.',
                      placeable=fitting, needed=req.count)
    schedulable = sum(1 for g in eligible if g.schedulable)
    msg = 'All matching GPUs are busy.' if schedulable else 'Matching GPUs are drained, offline or reclaimed by their owners.'
    if not quota_ok:
        msg += ' The workload is over quota, so it cannot reclaim capacity from other queues.'
    return reason('NO_CAPACITY', msg, schedulable=schedulable, total=len(eligible), over_quota=not quota_ok)
