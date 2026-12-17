"""Kubernetes backend: the platform keeps ownership of identity, grants, credits, verification and audit; KAI
Scheduler on the cluster does the placement, quota borrowing, reclaim and gang scheduling.

Before each controller cycle `observe` asks the cluster which nodes, namespaces and queues it has, outside any database
transaction. No answer means "unknown", never "empty": the cycle then leaves the cluster alone and the check is
repeated after a growing pause (5 s to 60 s), so an unreachable cluster does not slow the other pools. Objects on the
cluster that the platform did not create are never changed.

Each controller cycle (`reconcile`):
  1. syncs Namespaces, NetworkPolicies, ResourceQuotas and the KAI Queue tree (department -> project / grant queues)
     whenever a queue changed (synced_at is cleared on every quota change) or one is missing on the cluster;
  2. syncs KWOK nodes for simulated platform nodes in Kubernetes pools that the cluster does not have (or has in another pool),
     and cordons the ones that are not ready (draining, maintenance, retired);
  3. submits pending Kubernetes workloads as Jobs (gangs via kai.scheduler/batch-min-member), one per attempt (fence);
  4. reads pods back: Pending with KAI's reason becomes the workload's pending reason, Running gives placement and
     start time (metering starts), Succeeded/Failed finish the workload; a pod evicted by KAI reclaim is recreated by
     the Job (podFailurePolicy Ignore on DisruptionTarget) and shows up as Pending again;
  5. deletes Jobs of workloads being stopped (cancel, expiry, budget) and completes the stop once their pods are gone.
"""
import logging
import time
from typing import Any, NamedTuple

from sqlalchemy import func, select

from ...db import session
from .. import settings
from ..models import Department, Gpu, Node, Project, Queue, Workload
from . import manifests
from .kube import KubeError, Kubectl, KubeTimeout, Seen

STATUS = {'last_sync': None, 'error': None, 'pods': 0}
FINAL = ('succeeded', 'failed', 'cancelled', 'expired')
LOG = logging.getLogger('pact.platform.k8s')
OBSERVED = {}  # org id -> what its cluster has ({(kind, name): Seen}), or None while unknown; for /k8s/status
_retries = {}  # (org id, what) -> (failures in a row, not before, error)
_failing = set()  # org ids whose problem is already logged


class Observation(NamedTuple):
    kube: Any
    objects: dict | None  # {(kind, name): Seen}; None: the cluster did not answer, so nothing is known
    error: str | None = None


def _due(key, now):
    return key not in _retries or now >= _retries[key][1]


def _failed(key, now, error):
    count = _retries[key][0] + 1 if key in _retries else 1
    _retries[key] = (count, now + min(60, 5 * 2 ** min(count - 1, 4)), str(error)[:300])
    return _retries[key][2]


def _log_once(org_id, error):
    """One line when a cluster starts failing and one when it works again, however many cycles that takes."""
    if error and org_id not in _failing:
        _failing.add(org_id)
        LOG.warning('Kubernetes sync problem (retrying quietly): %s', error)
    elif not error and org_id in _failing:
        _failing.discard(org_id)
        LOG.info('Kubernetes sync works again.')


def look(org_id, kube, now):
    if not kube.available():
        return Observation(kube, None, 'kubectl not found: Kubernetes pools are paused.')
    if not _due((org_id, 'cluster'), now):
        return Observation(kube, None, _retries[org_id, 'cluster'][2])
    try:
        return Observation(kube, kube.inventory())
    except KubeError as error:
        return Observation(kube, None, _failed((org_id, 'cluster'), now, error))


def observe(org_id, now):
    """Ask the cluster what it has. Call it BEFORE opening a write transaction: kubectl can take seconds.
    Returns None for an organisation without Kubernetes pools."""
    with session() as db:
        cfg = settings.get(db, org_id, 'cluster')
        if cfg['backend'] != 'kubernetes' and not cfg.get('kubernetes_pools'):
            OBSERVED.pop(org_id, None)
            return None
        kube = client_for(db, org_id)
    return look(org_id, kube, now)


def _split(docs, objects):
    """(documents that may be applied, names already used on the cluster by objects the platform did not create)."""
    taken = {key for key, seen in objects.items() if not seen.ours}
    spaces = {name for kind, name in taken if kind == 'Namespace'}
    keep = [d for d in docs if (d['kind'], d['metadata']['name']) not in taken and d['metadata'].get('namespace') not in spaces]
    return keep, sorted(f'{d["kind"]} {d["metadata"]["name"]}' for d in docs if (d['kind'], d['metadata']['name']) in taken)


def _applied(objects, docs):
    for d in docs:
        if d['kind'] in ('Node', 'Namespace', 'PriorityClass', 'Queue'):
            objects[d['kind'], d['metadata']['name']] = Seen(True, d['metadata'].get('labels', {}).get('pact.io/pool'),
                                                              d.get('spec', {}).get('unschedulable', False))


def kubernetes_pool(db, org_id, pool):
    cfg = settings.get(db, org_id, 'cluster')
    return pool in (cfg.get('kubernetes_pools') or [])


def client_for(db, org_id):
    cfg = settings.get(db, org_id, 'cluster')
    return Kubectl(cfg.get('kube_context'))


def queue_docs(db, org_id, prefix, active_only=False):
    """Priority classes, the namespaces with their policies and quotas, and the KAI queue tree."""
    queues = list(db.scalars(select(Queue).where(Queue.org_id == org_id)))
    by_id = {q.id: q for q in queues}
    docs = manifests.priority_classes()
    projects = {p.id: p for p in db.scalars(select(Project).where(Project.org_id == org_id))}
    depts = {d.id: d for d in db.scalars(select(Department).where(Department.org_id == org_id))}
    for p in projects.values():
        dept = depts.get(p.department_id)
        docs.append(manifests.namespace(p.slug, dept.slug if dept else 'none', prefix))
        docs.append(manifests.network_policy(p.slug, prefix))
        pq = next((q for q in queues if q.kind == 'project' and q.project_id == p.id), None)
        docs.append(manifests.resource_quota(p.slug, pq.gpu_limit if pq else None, prefix))
    for kind in ('department', 'project', 'grant'):  # parents before children
        for q in queues:
            if q.kind == kind and (q.active or not active_only):
                docs.append(manifests.queue(q, by_id[q.parent_id].name if q.parent_id in by_id else None))
    return docs


def render(db, org_id):
    """What the controller keeps on the cluster for this organisation, as YAML (jobs excluded); empty without Kubernetes pools."""
    cfg = settings.get(db, org_id, 'cluster')
    pools = cfg.get('kubernetes_pools') or []
    if cfg['backend'] != 'kubernetes' and not pools:
        return ''
    docs = queue_docs(db, org_id, cfg.get('namespace_prefix') or 'pact-', active_only=True)
    for node in db.scalars(select(Node).where(Node.org_id == org_id, Node.kind == 'simulated', Node.pool.in_(pools), Node.lifecycle != 'retired')
                           .order_by(Node.id)):
        docs.append(manifests.kwok_node(node, list(db.scalars(select(Gpu).where(Gpu.node_id == node.id).order_by(Gpu.index)))))
    return manifests.to_yaml(docs)


def sync_view(db, org_id):
    """For this organisation's nodes and queues: present, missing, conflict (somebody else's object has the name) or
    unknown (the cluster has not answered this server)."""
    objects = OBSERVED.get(org_id)
    cfg = settings.get(db, org_id, 'cluster')

    def state(kind, name, current=lambda seen: True):
        if objects is None:
            return 'unknown'
        seen = objects.get((kind, name))
        return 'missing' if not seen else 'conflict' if not seen.ours else 'present' if current(seen) else 'missing'
    nodes = db.scalars(select(Node).where(Node.org_id == org_id, Node.kind == 'simulated', Node.pool.in_(cfg.get('kubernetes_pools') or []),
                                          Node.lifecycle != 'retired'))
    queues = db.scalars(select(Queue).where(Queue.org_id == org_id, Queue.kind != 'grant'))
    return {'nodes': {n.id: state('Node', n.id, lambda seen, n=n: seen.pool == n.pool and seen.cordoned == (n.lifecycle != 'ready')) for n in nodes},
            'queues': {q.name: state('Queue', q.name, lambda seen, q=q: q.synced_at is not None) for q in queues}}


def sync_queues(db, org_id, kube, prefix, objects):
    """Returns (documents applied, names in use by somebody else's objects)."""
    docs, conflicts = _split(queue_docs(db, org_id, prefix), objects)
    queues = list(db.scalars(select(Queue).where(Queue.org_id == org_id)))
    blocked = {q.id for q in queues if f'Queue {q.name}' in conflicts}
    blocked |= {q.id for q in queues if q.parent_id in blocked}  # never hang our queues under somebody else's
    for q in queues:
        if q.id in blocked:
            q.synced_at, q.sync_error = None, 'A queue with this name (or its parent) on the cluster was not created by PACT; it is left alone.'
    names = {q.name for q in queues if q.id in blocked}
    docs = [d for d in docs if d['kind'] != 'Queue' or d['metadata']['name'] not in names]
    stale = [q for q in queues if q.synced_at is None and q.id not in blocked]
    missing = [d for d in docs if 'namespace' not in d['metadata'] and (d['kind'], d['metadata']['name']) not in objects]
    if not stale and not missing:
        return 0, conflicts, names
    now = time.time()
    try:
        kube.apply(docs)
        _applied(objects, docs)
        for q in queues:
            if q.id not in blocked:
                q.synced_at, q.sync_error = now, None
    except KubeError as error:
        for q in stale:
            q.sync_error = str(error)[:300]
        raise
    return len(docs), conflicts, names


def sync_simulated_nodes(db, org_id, kube, objects):
    """Create the KWOK nodes the cluster lacks, correct the pool label of nodes that moved, and cordon nodes that are not
    ready (draining, maintenance, retired). A retired node stays on the cluster, cordoned. Compares with the cluster
    itself, so a failed apply or a recreated cluster is repaired on the next cycle. Returns like `_split`."""
    cfg = settings.get(db, org_id, 'cluster')
    pools = set(cfg.get('kubernetes_pools') or [])
    docs = []
    for node in db.scalars(select(Node).where(Node.org_id == org_id, Node.kind == 'simulated')):
        seen = objects.get(('Node', node.id))
        wanted = node.pool in pools and node.lifecycle != 'retired'
        changed = seen and (seen.pool != node.pool or seen.cordoned != (node.lifecycle != 'ready')) and (seen.ours or wanted)
        if changed or (wanted and not seen):
            gpus = list(db.scalars(select(Gpu).where(Gpu.node_id == node.id).order_by(Gpu.index)))
            docs.append(manifests.kwok_node(node, gpus))
    docs, conflicts = _split(docs, objects)
    if docs:
        kube.apply(docs)
        _applied(objects, docs)
    return len(docs), conflicts


def reconcile(db, org_id, now=None, kube=None, observed=None):
    """`observed` comes from `observe`, made before this transaction; without it (tests) the cluster is asked here."""
    now = now or time.time()
    cfg = settings.get(db, org_id, 'cluster')
    observed = observed or look(org_id, kube or client_for(db, org_id), now)
    kube, objects = observed.kube, observed.objects
    OBSERVED[org_id] = objects
    if objects is None:
        STATUS['error'] = observed.error
        _log_once(org_id, observed.error)
        return {'error': observed.error}
    prefix = cfg.get('namespace_prefix') or 'pact-'
    out = {'applied': 0, 'started': 0, 'finished': 0, 'stopped': 0}
    from .. import allocation
    problem = None
    try:
        out['queues'], conflicts, blocked_queues = sync_queues(db, org_id, kube, prefix, objects)
        if _due((org_id, 'nodes'), now):
            try:
                out['nodes'], more = sync_simulated_nodes(db, org_id, kube, objects)
                conflicts += more
                _retries.pop((org_id, 'nodes'), None)
            except KubeTimeout:
                raise
            except KubeError as error:  # jobs and pods go on; the nodes are tried again after a pause
                problem = _failed((org_id, 'nodes'), now, f'Simulated nodes were not created: {error}')
        else:
            problem = _retries[org_id, 'nodes'][2]
        if conflicts:
            problem = problem or f'Left alone, because PACT did not create them: {", ".join(conflicts)}. Rename the project or node.'[:300]
        projects = {p.id: p for p in db.scalars(select(Project).where(Project.org_id == org_id))}
        queues = {q.id: q for q in db.scalars(select(Queue).where(Queue.org_id == org_id))}
        sim_pools = {n.pool for n in db.scalars(select(Node).where(Node.org_id == org_id, Node.kind == 'simulated'))}
        rows = list(db.scalars(select(Workload).where(Workload.org_id == org_id, Workload.backend == 'kubernetes', Workload.status.notin_(FINAL))))
        for w in rows:
            if w.status == 'pending':
                project = projects[w.project_id]
                space = objects.get(('Namespace', manifests.namespace_of(project.slug, prefix)))
                if queues[w.queue_id].name in blocked_queues or (space and not space.ours):
                    w.pending_reason = {'code': 'KAI_NAME_CONFLICT', 'message': 'The project\'s queue or namespace on the cluster was not created by PACT, '
                                        'so nothing is submitted there. Ask an administrator to rename one of them.'}
                    continue
                w.fence += 1
                w.attempts += 1
                pool = w.spec.get('pool')
                docs = manifests.workload(w, project.slug, queues[w.queue_id].name, cfg.get('image') or 'pact-workloads:latest', pool,
                                          pool in sim_pools, prefix, cfg.get('server_url'))
                kube.apply(docs)
                allocation.set_json(w, 'spec', 'k8s_fence', w.fence)
                w.status, w.admitted_at = 'admitted', now
                w.provenance = 'simulated' if pool in sim_pools else 'real'
                allocation.event(db, w, 'Submitted', f'Job {manifests.name_of(w.id)} created in {manifests.namespace_of(project.slug, prefix)} '
                                 f'for KAI queue {queues[w.queue_id].name}.')
                out['applied'] += 1
        pods = {}
        for pod in kube.pods():
            labels = pod['metadata'].get('labels', {})
            pods.setdefault(labels.get('pact.io/workload'), []).append(pod)
        STATUS['pods'] = sum(len(v) for v in pods.values())
        slots = _Slots(db, rows)
        for w in rows:
            mine = [p for p in pods.get(w.id, []) if p['metadata']['labels'].get('pact.io/fence') == str(w.fence)]
            project = projects[w.project_id]
            ns = manifests.namespace_of(project.slug, prefix)
            if w.status in allocation.STOPPING:
                if mine:
                    kube.delete_workload(ns, w.id)
                else:
                    allocation._complete_stop(db, w, None)
                    out['stopped'] += 1
                continue
            if w.status not in ('admitted', 'running') or not mine:
                continue
            phases = {p['status'].get('phase') for p in mine}
            count = int(w.spec.get('count', 1))
            if phases == {'Succeeded'} and len(mine) >= count:
                allocation.finish(db, w, 'succeeded', 'All pods completed.')
                out['finished'] += 1
            elif 'Failed' in phases:
                allocation.finish(db, w, 'failed', 'A pod failed: see `kubectl logs` or the workload log.')
                out['finished'] += 1
            elif phases <= {'Running', 'Succeeded'} and len(mine) >= count:
                placement = slots.place(w, mine)
                if w.status == 'admitted' or [p['gpu_id'] for p in w.placement] != [p['gpu_id'] for p in placement]:
                    started = min(_ts(p['status'].get('startTime')) or now for p in mine)
                    w.placement = placement
                    if w.status == 'admitted':
                        w.status, w.started_at, w.metered_until, w.pending_reason = 'running', started, started, None
                        allocation.event(db, w, 'Started', f'Running on {", ".join(sorted({p["node_id"] for p in placement}))} (scheduled by KAI).')
                        out['started'] += 1
            else:
                reason = _pending_reason(mine)
                if w.status == 'running':  # evicted by KAI and recreated by the Job: back to waiting, metering stops
                    from .. import metering
                    metering.meter(db, w, now, samples_for=allocation._samples_for(db))
                    w.status, w.placement, w.pending_reason = 'admitted', [], reason
                    w.metered_until = None
                    allocation.event(db, w, 'Evicted', 'KAI reclaimed the GPU; the pod waits for capacity and resumes from its checkpoint.')
                elif reason and reason != w.pending_reason:
                    w.pending_reason = reason
        _retries.pop((org_id, 'cluster'), None)
        STATUS['last_sync'] = now
    except KubeError as error:
        problem = _failed((org_id, 'cluster'), now, error)
        if isinstance(error, KubeTimeout):
            OBSERVED[org_id] = None
    STATUS['error'] = problem
    if problem:
        out['error'] = problem
    _log_once(org_id, problem)
    return out


def _ts(value):
    if not value:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    import datetime as dt
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


class _Slots:
    """Which GPU of a node each pod holds. Kubernetes reports only the node, so the platform numbers the GPUs itself:
    a pod keeps the GPU it had, fractional pods that KAI put on one shared GPU (same runai-gpu-group) share an index,
    and anything else takes the lowest free index. Keeps per-GPU telemetry, metering and the fleet view truthful."""

    def __init__(self, db, rows):
        self.db, self.taken, self.groups, self.sizes, self.kept = db, {}, {}, {}, set()
        for w in sorted(rows, key=lambda r: r.started_at or 0):  # earlier holders keep their GPU on a conflict
            if w.status == 'running':
                for p in w.placement or []:
                    holders = self.taken.get(p['node_id'], {}).get(p['gpu_id'], [])
                    if not holders or (p.get('gpu_group') and all(h[2] == p.get('gpu_group') for h in holders)):
                        self._hold(p['node_id'], p['gpu_id'], p.get('pod'), p.get('gpu_group'), p.get('units', 1.0))
                        self.kept.add(p.get('pod'))

    def _hold(self, node, gpu_id, pod, group, units):
        self.taken.setdefault(node, {}).setdefault(gpu_id, []).append((pod, units, group))
        if group:
            self.groups[group] = gpu_id

    def _count(self, node):
        if node not in self.sizes:
            self.sizes[node] = self.db.scalar(select(func.count()).select_from(Gpu).where(Gpu.node_id == node)) or 8
        return self.sizes[node]

    def place(self, w, pods):
        from .. import catalog
        profile = w.spec.get('profile', 'whole')
        units = catalog.profile_units(None, profile)
        before = {p.get('pod'): p for p in w.placement or []}
        for p in before.values():  # release this workload's own GPUs before re-deriving them
            holders = self.taken.get(p['node_id'], {}).get(p['gpu_id'], [])
            holders[:] = [h for h in holders if h[0] != p.get('pod')]
        out = []
        for pod in sorted(pods, key=lambda p: p['metadata']['name']):
            name, node = pod['metadata']['name'], pod['spec'].get('nodeName')
            group = (pod['metadata'].get('labels') or {}).get('runai-gpu-group')
            old = before.get(name)
            if old and old['node_id'] == node and name in self.kept:
                gpu_id = old['gpu_id']
            elif group and group in self.groups and self.groups[group].startswith(f'{node}:'):
                gpu_id = self.groups[group]
            else:
                busy = {g for g, holders in self.taken.get(node, {}).items() if holders}
                free = [i for i in range(self._count(node)) if f'{node}:{i}' not in busy]
                gpu_id = f'{node}:{free[0] if free else 0}'
            self._hold(node, gpu_id, name, group, units)
            out.append({'gpu_id': gpu_id, 'node_id': node, 'profile': profile, 'units': units, 'mig_start': None, 'pod': name,
                        **({'gpu_group': group} if group else {})})
        return out


def _pending_reason(pods):
    for pod in pods:
        for c in pod['status'].get('conditions') or []:
            if c.get('type') == 'PodScheduled' and c.get('status') == 'False':
                return {'code': 'KAI_' + (c.get('reason') or 'PENDING').upper(), 'message': c.get('message') or 'Waiting for the KAI scheduler.'}
    placed = [p for p in pods if p['spec'].get('nodeName') or any(c.get('type') == 'PodScheduled' and c.get('status') == 'True'
                                                                  for c in p['status'].get('conditions') or [])]
    if placed:
        nodes = sorted({p['spec'].get('nodeName') for p in placed if p['spec'].get('nodeName')})
        return {'code': 'KAI_BINDING', 'message': f'KAI placed {len(placed)} of {len(pods)} pod(s)' + (f' on {", ".join(nodes)}' if nodes else '')
                + '; waiting for the binder (GPU reservation for fractions, or the rest of the gang). '
                  '`kubectl describe pod` shows the binder events.'}
    return {'code': 'KAI_PENDING', 'message': 'Waiting for the KAI scheduler.'}


# ---------------------------------------------------------------- admission webhook

def admission(db, review):
    """AdmissionReview v1 for pods (CREATE) and pods/binding in pact-* namespaces."""
    from .. import allocation, metering, shield
    request = review.get('request') or {}
    uid = request.get('uid')

    def answer(allowed, message=None, code=403):
        body = {'uid': uid, 'allowed': allowed}
        if not allowed:
            body['status'] = {'code': code, 'message': message}
        return {'apiVersion': 'admission.k8s.io/v1', 'kind': 'AdmissionReview', 'response': body}

    obj = request.get('object') or {}
    if request.get('subResource') == 'binding' or obj.get('kind') == 'Binding':
        pod_name, node_name = request.get('name'), (obj.get('target') or {}).get('name')
        ns = request.get('namespace')
        w = _workload_for_pod(db, ns, pod_name)
        if not w:
            return answer(True)
        gpu = db.scalar(select(Gpu).where(Gpu.node_id == node_name).order_by(Gpu.index).limit(1))
        metrics = (gpu.last_metrics if gpu else {}) or {}
        from .. import verification
        violation = shield.check(allocation.active_rules(db, w.org_id), {
            'type': 'place', 'hour': time.localtime().tm_hour, 'workload': {'id': w.id, 'kind': w.kind, 'units': 1},
            'gpu': {'id': gpu.id if gpu else node_name, 'node_id': node_name, 'temp_c': metrics.get('temp_c'), 'temp_age_s': time.time() - (metrics.get('at') or time.time()),
                    'reputation': verification.reputation(gpu.rep_alpha, gpu.rep_beta) if gpu else 1.0}})
        return answer(violation is None, violation and violation['message'])
    labels = (obj.get('metadata') or {}).get('labels') or {}
    wid = labels.get('pact.io/workload')
    if not wid:
        return answer(False, 'Pods in PACT project namespaces must be created by the platform (pact submit).')
    w = db.get(Workload, wid)
    if not w or w.status in FINAL or labels.get('pact.io/fence') != str(w.fence):
        return answer(False, 'This workload attempt is no longer current.')
    queue = db.get(Queue, w.queue_id)
    if not queue or not queue.active or labels.get('kai.scheduler/queue') != queue.name:
        return answer(False, f'Queue {labels.get("kai.scheduler/queue")} is not this workload\'s active queue.')
    account = metering.project_wallet(db, w.org_id, w.project_id)
    if account.balance <= 0:
        return answer(False, 'The project has no credits left.', 402)
    return answer(True)


def _workload_for_pod(db, namespace, pod_name):
    if not pod_name or not pod_name.startswith('w-'):
        return None
    prefix = pod_name[2:18]
    return db.scalar(select(Workload).where(Workload.id.like(prefix + '%'), Workload.backend == 'kubernetes'))
