"""Kubernetes backend: the platform keeps ownership of identity, grants, credits, verification and audit; KAI
Scheduler on the cluster does the placement, quota borrowing, reclaim and gang scheduling.

Each controller cycle (`reconcile`):
  1. syncs Namespaces, NetworkPolicies, ResourceQuotas and the KAI Queue tree (department -> project / grant queues)
     whenever a queue changed (synced_at is cleared on every quota change);
  2. syncs KWOK nodes for simulated platform nodes in Kubernetes pools;
  3. submits pending Kubernetes workloads as Jobs (gangs via kai.scheduler/batch-min-member), one per attempt (fence);
  4. reads pods back: Pending with KAI's reason becomes the workload's pending reason, Running gives placement and
     start time (metering starts), Succeeded/Failed finish the workload; a pod evicted by KAI reclaim is recreated by
     the Job (podFailurePolicy Ignore on DisruptionTarget) and shows up as Pending again;
  5. deletes Jobs of workloads being stopped (cancel, expiry, budget) and completes the stop once their pods are gone.
"""
import time

from sqlalchemy import func, select

from .. import settings
from ..models import Department, Gpu, Node, Project, Queue, Workload
from . import manifests
from .kube import KubeError, Kubectl

STATUS = {'last_sync': None, 'error': None, 'pods': 0}
FINAL = ('succeeded', 'failed', 'cancelled', 'expired')


def kubernetes_pool(db, org_id, pool):
    cfg = settings.get(db, org_id, 'cluster')
    return pool in (cfg.get('kubernetes_pools') or [])


def client_for(db, org_id):
    cfg = settings.get(db, org_id, 'cluster')
    return Kubectl(cfg.get('kube_context'))


def sync_queues(db, org_id, kube, prefix, force=False):
    queues = list(db.scalars(select(Queue).where(Queue.org_id == org_id)))
    by_id = {q.id: q for q in queues}
    stale = [q for q in queues if force or q.synced_at is None]
    if not stale:
        return 0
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
            if q.kind == kind:
                docs.append(manifests.queue(q, by_id[q.parent_id].name if q.parent_id in by_id else None))
    now = time.time()
    try:
        kube.apply(docs)
        for q in queues:
            q.synced_at, q.sync_error = now, None
    except KubeError as error:
        for q in stale:
            q.sync_error = str(error)[:300]
        raise
    return len(docs)


def sync_simulated_nodes(db, org_id, kube):
    cfg = settings.get(db, org_id, 'cluster')
    pools = set(cfg.get('kubernetes_pools') or [])
    docs = []
    for node in db.scalars(select(Node).where(Node.org_id == org_id, Node.kind == 'simulated')):
        if node.pool in pools and not (node.labels or {}).get('pact.io/kwok-synced'):
            gpus = list(db.scalars(select(Gpu).where(Gpu.node_id == node.id).order_by(Gpu.index)))
            docs.append(manifests.kwok_node(node, gpus))
            node.labels = {**(node.labels or {}), 'pact.io/kwok-synced': '1'}
    if docs:
        kube.apply(docs)
    return len(docs)


def reconcile(db, org_id, now=None, kube=None):
    now = now or time.time()
    cfg = settings.get(db, org_id, 'cluster')
    kube = kube or client_for(db, org_id)
    if not kube.available():
        STATUS['error'] = 'kubectl not found: Kubernetes pools are paused.'
        return {'error': STATUS['error']}
    prefix = cfg.get('namespace_prefix') or 'pact-'
    out = {'applied': 0, 'started': 0, 'finished': 0, 'stopped': 0}
    from .. import allocation
    try:
        out['queues'] = sync_queues(db, org_id, kube, prefix)
        out['nodes'] = sync_simulated_nodes(db, org_id, kube)
        projects = {p.id: p for p in db.scalars(select(Project).where(Project.org_id == org_id))}
        queues = {q.id: q for q in db.scalars(select(Queue).where(Queue.org_id == org_id))}
        sim_pools = {n.pool for n in db.scalars(select(Node).where(Node.org_id == org_id, Node.kind == 'simulated'))}
        rows = list(db.scalars(select(Workload).where(Workload.org_id == org_id, Workload.backend == 'kubernetes', Workload.status.notin_(FINAL))))
        for w in rows:
            if w.status == 'pending':
                w.fence += 1
                w.attempts += 1
                project = projects[w.project_id]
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
        STATUS['error'] = None
    except KubeError as error:
        STATUS['error'] = str(error)[:300]
        out['error'] = STATUS['error']
    STATUS['last_sync'] = now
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
            'gpu': {'id': gpu.id if gpu else node_name, 'node_id': node_name, 'temp_c': metrics.get('temp_c'),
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
