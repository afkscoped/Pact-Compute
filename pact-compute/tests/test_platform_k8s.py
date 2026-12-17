"""Kubernetes backend against an in-memory cluster double (FakeKube): manifests for KAI, queue sync, Job lifecycle,
KAI pending reasons, eviction and the admission webhook. A live-cluster check is in deploy/k8s/README.md."""
import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-platform-k8s-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from sqlalchemy import func, select  # noqa: E402

from pact import security  # noqa: E402
from pact.db import Base, Event, Member, engine, session  # noqa: E402
from pact.platform import allocation, controller, identity, inventory, metering, orgtree, settings  # noqa: E402
from pact.platform.k8s import backend, manifests  # noqa: E402
from pact.platform.k8s.kube import FakeKube, KubeError, Kubectl, KubeTimeout  # noqa: E402
from pact.platform.models import Alert, AuditEntry, Node, Queue, Workload  # noqa: E402

ORG = security.ORG_ID


@pytest.fixture(scope='module')
def world():
    Base.metadata.create_all(engine)
    security.bootstrap()
    s = str(int(time.time() * 1000) % 10 ** 7)
    with session(write=True) as db:
        row = db.scalar(select(Member).where(Member.username == 'admin'))
        admin = identity.Principal(row.id, 'admin', ORG, 'admin')
        dept = orgtree.create_department(db, admin, f'k{s}', 'K8s dept')
        user, _ = identity.create_user(db, admin, f'kuser{s}', 'researcher')
        project = orgtree.create_project(db, admin, dept.id, f'kp{s}', 'K8s project', quota=2, lead_member_id=user.id)
        pool = f'kpool{s}'
        inventory.create_simulated_node(db, admin, f'kwok{s}', pool, 'h100-sxm', count=4)
        settings.put(db, admin, 'cluster', {'kubernetes_pools': [pool]})
        metering.fund_project(db, admin, project.id, 100_000)
        ids = {'admin': admin, 'user': identity.Principal(user.id, user.username, ORG, 'researcher'), 'project': project.id, 'slug': project.slug,
               'pool': pool, 'node': f'kwok{s}'}
    return ids


def test_manifest_shapes():
    class Q:
        name, kind, priority, gpu_quota, gpu_limit, over_quota_weight = 'proj-a', 'project', 0, 2.0, -1.0, 1.5
    doc = manifests.queue(Q, 'dept-x')
    assert doc['apiVersion'] == 'scheduling.run.ai/v2' and doc['spec']['parentQueue'] == 'dept-x'
    assert doc['spec']['resources']['gpu'] == {'quota': 2.0, 'limit': -1.0, 'overQuotaWeight': 1.5}
    values = manifests.fake_gpu_operator_values({'pact-a100-80-pcie-x8': ('a100-80-pcie', 8)})
    assert values['topology']['nodePools']['pact-a100-80-pcie-x8']['gpuCount'] == 8 and values['devicePlugin']['enabled'] is False
    # KAI's reservation pods must be faked in KAI's own namespace, or fractional pods never bind (found on a live cluster)
    assert values['environment']['resourceReservationNamespace'] == 'kai-resource-reservation'
    hook = manifests.admission_webhook('https://gpu.example.edu')
    assert hook['webhooks'][1]['rules'][0]['resources'] == ['pods/binding']
    assert {p['metadata']['name']: p['value'] for p in manifests.priority_classes()}['pact-inference'] >= 100


def test_kubernetes_lifecycle(world):
    kube = FakeKube()
    with session(write=True) as db:
        w = allocation.submit(db, world['user'], world['project'], 'resnet50-train', profile='fraction-0.5', pool=world['pool'], max_seconds=3600)
        assert w.backend == 'kubernetes'
        wid = w.id
        g = allocation.submit(db, world['user'], world['project'], 'distributed-train', count=2, pool=world['pool'], max_seconds=3600)
        gid = g.id
    with session(write=True) as db:
        out = backend.reconcile(db, ORG, kube=kube)
        assert out['applied'] == 2 and out['queues'] > 0
        kinds = [o['kind'] for o in kube.objects]
        assert {'Queue', 'Namespace', 'NetworkPolicy', 'ResourceQuota', 'PriorityClass', 'Job', 'Node'} <= set(kinds)
        assert 'PodGroup' not in kinds  # KAI's pod-grouper creates it from the Job annotation (two PodGroups otherwise)
        gang = next(o for o in kube.objects if o['kind'] == 'Job' and o['metadata']['labels']['pact.io/workload'] == gid)
        assert gang['metadata']['annotations']['kai.scheduler/batch-min-member'] == '2'
        node = next(o for o in kube.objects if o['kind'] == 'Node')
        assert node['metadata']['labels']['run.ai/simulated-gpu-node-pool'] == 'pact-h100-sxm-x4'  # per shape, not per pool
        job = next(o for o in kube.objects if o['kind'] == 'Job' and o['metadata']['labels']['pact.io/workload'] == wid)
        pod = job['spec']['template']
        assert pod['spec']['schedulerName'] == 'kai-scheduler' and pod['metadata']['annotations']['gpu-fraction'] == '0.5'
        assert pod['metadata']['labels']['kai.scheduler/queue'] == f'proj-{world["slug"]}'
        assert pod['spec']['nodeSelector'] == {'pact.io/pool': world['pool']}
        assert 'run.ai/simulated-gpu-utilization' in pod['metadata']['annotations']
        assert all(q.synced_at for q in db.scalars(select(Queue).where(Queue.org_id == ORG)))
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        w = db.get(Workload, wid)
        assert w.status == 'admitted' and w.pending_reason['code'] == 'KAI_UNSCHEDULABLE'
    kube.bind(wid, world['node'], start=time.time() - 30)
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        w = db.get(Workload, wid)
        assert w.status == 'running' and w.placement[0]['node_id'] == world['node'] and w.provenance == 'simulated'
    kube.bind(wid, world['node'], phase='Pending')  # KAI reclaim: pod evicted, the Job recreates it
    for p in kube.pod_list:
        if p['metadata']['labels']['pact.io/workload'] == wid:
            p['status']['conditions'] = [{'type': 'PodScheduled', 'status': 'False', 'reason': 'Unschedulable', 'message': 'reclaimed'}]
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        w = db.get(Workload, wid)
        assert w.status == 'admitted' and w.placement == []
    kube.bind(wid, world['node'], phase='Succeeded', start=time.time() - 10)
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        assert db.get(Workload, wid).status == 'succeeded'
        allocation.cancel(db, world['user'], gid)
        assert db.get(Workload, gid).status in ('cancelled', 'stopping')
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        backend.reconcile(db, ORG, kube=kube)
        assert db.get(Workload, gid).status == 'cancelled'


def test_admission_webhook(world):
    kube = FakeKube()
    with session(write=True) as db:
        w = allocation.submit(db, world['user'], world['project'], 'gemm-burn', pool=world['pool'], max_seconds=600)
        backend.reconcile(db, ORG, kube=kube)
        w = db.get(Workload, w.id)
        job = next(o for o in kube.objects if o['kind'] == 'Job' and o['metadata']['labels']['pact.io/workload'] == w.id)
        review = {'request': {'uid': 'u1', 'object': {'metadata': {'labels': job['spec']['template']['metadata']['labels']}}}}
        assert backend.admission(db, review)['response']['allowed']
        stale = {'request': {'uid': 'u2', 'object': {'metadata': {'labels': {**job['spec']['template']['metadata']['labels'], 'pact.io/fence': '0'}}}}}
        assert not backend.admission(db, stale)['response']['allowed']
        rogue = {'request': {'uid': 'u3', 'object': {'metadata': {'labels': {}}}}}
        assert 'created by the platform' in backend.admission(db, rogue)['response']['status']['message']
        allocation.cancel(db, world['user'], w.id)


def test_simulated_kubernetes_workload_runs_for_its_modelled_duration(world):
    # Found on a live cluster: KWOK's pod-complete stage finished Job pods at once, so simulated runs "succeeded" in
    # seconds. The platform now ends a simulated KAI workload itself when its modelled work is done.
    from pact.platform import simulated
    kube = FakeKube()
    with session(write=True) as db:
        w = allocation.submit(db, world['user'], world['project'], 'gemm-burn', pool=world['pool'], max_seconds=3600,
                              params={'sim_seconds': 60})
        wid = w.id
        backend.reconcile(db, ORG, kube=kube)
    t0 = time.time()
    kube.bind(wid, world['node'], phase='Pending')  # placed by KAI, binder still reserving: say so
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        assert db.get(Workload, wid).pending_reason['code'] == 'KAI_BINDING'
    kube.bind(wid, world['node'], start=t0)
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube, now=t0)
        simulated.tick(db, ORG, t0 + 30)
        w = db.get(Workload, wid)
        assert w.status == 'running' and 0 < w.progress['fraction'] < 1
        simulated.tick(db, ORG, t0 + 61)
        assert db.get(Workload, wid).status == 'stopping'
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)  # deletes the Job
        backend.reconcile(db, ORG, kube=kube)  # pods gone: the stop completes
        assert db.get(Workload, wid).status == 'succeeded'


def test_pods_get_distinct_gpus_and_shared_fractions_share_one(world):
    # Found on a live cluster: every workload's first pod was reported on GPU 0 of its node.
    kube = FakeKube()
    with session(write=True) as db:
        ids = [allocation.submit(db, world['user'], world['project'], 'resnet50-train', pool=world['pool'], max_seconds=3600).id,
               allocation.submit(db, world['user'], world['project'], 'resnet50-train', pool=world['pool'], max_seconds=3600).id,
               allocation.submit(db, world['user'], world['project'], 'llm-inference', profile='fraction-0.5', pool=world['pool'], max_seconds=3600).id,
               allocation.submit(db, world['user'], world['project'], 'embeddings', profile='fraction-0.25', pool=world['pool'], max_seconds=3600).id]
        backend.reconcile(db, ORG, kube=kube)
    for wid in ids:
        kube.bind(wid, world['node'], start=time.time())
    for p in kube.pod_list:
        if p['metadata']['labels']['pact.io/workload'] in ids[2:]:
            p['metadata']['labels']['runai-gpu-group'] = 'shared-1'  # KAI packed both fractions on one GPU
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        gpu = {wid: db.get(Workload, wid).placement[0]['gpu_id'] for wid in ids}
    assert len({gpu[ids[0]], gpu[ids[1]], gpu[ids[2]]}) == 3 and gpu[ids[2]] == gpu[ids[3]]
    with session(write=True) as db:  # stable across reconciles
        backend.reconcile(db, ORG, kube=kube)
        assert {wid: db.get(Workload, wid).placement[0]['gpu_id'] for wid in ids} == gpu


def test_conflicting_stored_gpu_slots_are_repaired(world):
    kube = FakeKube()
    with session(write=True) as db:
        ids = [allocation.submit(db, world['user'], world['project'], 'resnet50-train', pool=world['pool'], max_seconds=3600).id for _ in range(2)]
        backend.reconcile(db, ORG, kube=kube)
    for wid in ids:
        kube.bind(wid, world['node'], start=time.time())
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        for wid in ids:  # placements written by an older version: both on GPU 0
            w = db.get(Workload, wid)
            w.placement = [{**w.placement[0], 'gpu_id': f'{world["node"]}:0'}]
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        assert len({db.get(Workload, wid).placement[0]['gpu_id'] for wid in ids}) == 2


# ---------------------------------------------------------------- the cluster does not match what was synced before

@pytest.fixture(autouse=True)
def no_pauses_left_over():
    backend._retries.clear()
    backend._failing.clear()


def names(kube, kind):
    return {o['metadata']['name'] for o in kube.objects if o['kind'] == kind}


def test_a_failed_node_apply_is_retried(world):
    class NodesFail(FakeKube):
        broken = True

        def apply(self, docs):
            if self.broken and any(d['kind'] == 'Node' for d in docs):
                raise KubeError('connection refused')
            return super().apply(docs)
    kube, t0 = NodesFail(), time.time()
    with session(write=True) as db:
        db.get(Node, world['node']).labels = {}  # never synced
    with session(write=True) as db:
        backend.reconcile(db, ORG, now=t0, kube=kube)
    assert world['node'] not in names(kube, 'Node')
    kube.broken = False
    with session(write=True) as db:
        backend.reconcile(db, ORG, now=t0 + 120, kube=kube)
    assert world['node'] in names(kube, 'Node')


def test_a_recreated_cluster_gets_its_nodes_and_queues_again(world):
    first, second = FakeKube(), FakeKube()
    t0 = time.time()
    with session(write=True) as db:
        backend.reconcile(db, ORG, now=t0, kube=first)
    with session(write=True) as db:
        backend.reconcile(db, ORG, now=t0 + 120, kube=second)  # same context, empty cluster
    assert world['node'] in names(second, 'Node')
    assert f'proj-{world["slug"]}' in names(second, 'Queue')
    assert f'pact-{world["slug"]}' in names(second, 'Namespace')


class Silent(FakeKube):
    """A cluster that does not answer the question "what do you have?"."""
    asked = 0

    def __init__(self, error):
        super().__init__()
        self.error, self.writes = error, 0

    def inventory(self):
        self.asked += 1
        raise self.error

    def apply(self, docs):
        self.writes += 1
        return super().apply(docs)


@pytest.mark.parametrize('error', [KubeError('connection refused'), KubeTimeout('no answer')])
def test_no_answer_means_unknown_never_empty(world, error):
    kube = Silent(error)
    with session(write=True) as db:
        db.scalar(select(Queue).where(Queue.project_id == world['project'])).synced_at = None  # even with changes waiting
    with session(write=True) as db:
        out = backend.reconcile(db, ORG, kube=kube)
    assert out == {'error': str(error)} and kube.writes == 0 and backend.OBSERVED[ORG] is None


@pytest.mark.parametrize('answer', ['', 'Node\tn1\t\tkubelet\n', 'garbage'])
def test_an_incomplete_kubectl_answer_is_an_error(monkeypatch, answer):
    kube = Kubectl(binary='kubectl')
    monkeypatch.setattr(kube, 'run', lambda *a, **k: answer)
    with pytest.raises(KubeError):
        kube.inventory()


def test_kubectl_timeout_and_missing_binary_are_kube_errors(monkeypatch):
    def hang(*_a, **_k):
        raise subprocess.TimeoutExpired('kubectl', 5)
    monkeypatch.setattr(subprocess, 'run', hang)
    with pytest.raises(KubeTimeout, match='no answer'):
        Kubectl(binary='kubectl').pods()
    monkeypatch.undo()
    with pytest.raises(KubeError, match='could not be started'):
        Kubectl(binary='no-such-kubectl-binary').pods()


def test_errors_leave_out_kubectls_debug_lines(monkeypatch):
    noise = 'E1216 18:35:00.801614   25404 memcache.go:265] "Unhandled Error" err="couldn\'t get current server API group list"\n'

    def answer(stderr):
        monkeypatch.setattr(subprocess, 'run', lambda *_a, **_k: subprocess.CompletedProcess([], 1, '', stderr))
        with pytest.raises(KubeError) as caught:
            Kubectl(binary='kubectl').pods()
        return str(caught.value)
    assert answer(noise * 5 + 'Unable to connect to the server: connection refused\n') == 'Unable to connect to the server: connection refused'
    assert 'Unhandled Error' in answer(noise)  # nothing else to show


def test_inventory_recognises_its_own_objects(monkeypatch):
    kube = Kubectl(binary='kubectl')
    monkeypatch.setattr(kube, 'run', lambda *a, **k: 'Namespace\tkube-system\t\tk3s\t\nNode\tdgx-a\ttwin\tpact-platform kwok\t\n'
                                                   'Node\tdgx-b\ttwin\tpact-platform\ttrue\nNode\treal\t\tk3s\t\n')
    seen = kube.inventory()
    assert seen['Node', 'dgx-a'] == (True, 'twin', False) and seen['Node', 'real'] == (False, None, False)
    assert seen['Node', 'dgx-b'] == (True, 'twin', True)  # cordoned


def test_an_unreachable_cluster_does_not_stop_other_pools_or_flood_anything(world, monkeypatch, caplog):
    kube = Silent(KubeTimeout('kubectl get got no answer from the cluster within 5 s.'))
    monkeypatch.setattr(backend, 'client_for', lambda *_a: kube)
    pool = world['pool'] + 'e'
    t0 = time.time()
    with session(write=True) as db:
        inventory.create_simulated_node(db, world['admin'], f'{world["node"]}e', pool, 'a100-80-pcie', count=1)
        wid = allocation.submit(db, world['user'], world['project'], 'gemm-burn', pool=pool, max_seconds=600).id
    with session() as db:
        before = [db.scalar(select(func.count()).select_from(t)) for t in (AuditEntry, Event)]
    with caplog.at_level(logging.INFO, logger='pact.platform.k8s'):
        controller.run_once(ORG, t0)
        with session() as db:
            assert db.get(Workload, wid).status in ('admitted', 'running')  # the embedded pool was scheduled in that same cycle
            started = [db.scalar(select(func.count()).select_from(t)) for t in (AuditEntry, Event)]
        assert controller.STATUS['last_error'] is None
        for i in range(1, 60):  # two minutes of cycles
            controller.run_once(ORG, t0 + 2 * i)
    assert kube.asked <= 6 and kube.writes == 0  # 0, 5, 15, 35, 75, (135) s instead of 60 times
    assert len([r for r in caplog.records if r.name == 'pact.platform.k8s']) == 1
    with session() as db:
        audit, events = [db.scalar(select(func.count()).select_from(t)) for t in (AuditEntry, Event)]
        assert audit == started[0] == before[0]
        for alert in db.scalars(select(Alert)):  # (other tests' agent nodes may raise heartbeat alerts here)
            assert not alert.host.startswith(world['node']) and 'kube' not in (alert.service + alert.message).lower()
        kinds = {e.entity_type for e in db.scalars(select(Event).order_by(Event.seq.desc()).limit(max(1, events - started[1])))}
        assert kinds - {'p_alert'} <= {'p_workload', 'p_meter'}  # the embedded job's own progress only; alerts are checked above
    with session(write=True) as db:
        allocation.cancel(db, world['user'], wid)


def test_the_cluster_is_asked_before_the_write_lock_is_taken(world, monkeypatch):
    kube, written = FakeKube(), []

    def inventory_while_writing():
        with session(write=True) as other:  # would wait for the lock and fail if the controller held it
            other.get(Node, world['node']).site = 'twin'
        written.append(True)
        return {}
    kube.inventory = inventory_while_writing
    monkeypatch.setattr(backend, 'client_for', lambda *_a: kube)
    controller.run_once(ORG)
    assert written and controller.STATUS['last_error'] is None


def test_objects_pact_did_not_create_are_never_touched(world):
    kube = FakeKube()
    slug, space = world['slug'], f'pact-{world["slug"]}'
    kube.foreign = {('Node', world['node']), ('Queue', f'proj-{slug}'), ('Namespace', space), ('PriorityClass', 'pact-batch')}
    with session(write=True) as db:
        wid = allocation.submit(db, world['user'], world['project'], 'gemm-burn', pool=world['pool'], max_seconds=600).id
        fence = db.get(Workload, wid).fence
        out = backend.reconcile(db, ORG, kube=kube)
    applied = {(o['kind'], o['metadata']['name']) for o in kube.objects}
    assert not applied & kube.foreign and not any(o['metadata'].get('namespace') == space for o in kube.objects)
    assert 'PACT did not create' in out['error'] and ('Queue', f'dept-k{slug[2:]}') in applied  # the rest is still synced
    with session(write=True) as db:
        w, queue = db.get(Workload, wid), db.scalar(select(Queue).where(Queue.name == f'proj-{slug}'))
        assert (w.status, w.fence, w.pending_reason['code']) == ('pending', fence, 'KAI_NAME_CONFLICT')
        assert queue.synced_at is None and 'not created by PACT' in queue.sync_error
    kube.foreign = set()  # renamed: everything is sent
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        assert db.get(Workload, wid).status == 'admitted' and db.scalar(select(Queue).where(Queue.name == f'proj-{slug}')).sync_error is None
        allocation.cancel(db, world['user'], wid)


def test_a_moved_node_is_relabelled_and_nothing_is_sent_twice(world):
    class Counting(FakeKube):
        applies = 0

        def apply(self, docs):
            self.applies += 1
            return super().apply(docs)
    kube = Counting()
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        sent = kube.applies
        backend.reconcile(db, ORG, kube=kube)
        assert kube.applies == sent  # nothing changed, nothing applied
        db.get(Node, world['node']).pool = 'elsewhere'  # an embedded pool: the cluster must stop offering it under the old name
        backend.reconcile(db, ORG, kube=kube)
        node, = [o for o in kube.objects if o['kind'] == 'Node' and o['metadata']['name'] == world['node']]
        assert node['metadata']['labels']['pact.io/pool'] == 'elsewhere'
        db.get(Node, world['node']).pool = world['pool']


def test_jobs_are_not_requeued_after_a_cluster_is_recreated(world):
    # Team decision, 16 December 2026: automatic requeueing would change scheduling and charging.
    first, second = FakeKube(), FakeKube()
    with session(write=True) as db:
        wid = allocation.submit(db, world['user'], world['project'], 'gemm-burn', pool=world['pool'], max_seconds=600).id
        backend.reconcile(db, ORG, kube=first)
        fence = db.get(Workload, wid).fence
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=second)
        w = db.get(Workload, wid)
        assert (w.status, w.fence) == ('admitted', fence) and not names(second, 'Job')
        allocation.cancel(db, world['user'], wid)


def test_a_job_without_a_pool_never_gets_a_kubernetes_gpu(world):
    # Such a job is scheduled by the platform itself, so KAI would not know that the GPU is taken.
    with session(write=True) as db:
        for wid in [w.id for w in db.scalars(select(Workload).where(Workload.status.notin_(allocation.FINAL)))]:
            db.get(Workload, wid).status = 'cancelled'
        db.flush()
        w = allocation.submit(db, world['user'], world['project'], 'gemm-burn', max_seconds=600)
        assert (w.backend, w.spec['pool']) == ('embedded', None)
        pools = sorted(set(db.scalars(select(Node.pool).where(Node.org_id == ORG))))  # other tests' nodes too
        settings.put(db, world['admin'], 'cluster', {'kubernetes_pools': pools})
        quote = allocation.estimate(db, world['user'], world['project'], 'gemm-burn')
        assert quote['outlook'] == 'no_capacity' and 'Choose a pool' in quote['message']
        listed = quote['message'].split('(')[-1].split(')')[0].split(', ')  # the hint names the first 5 pools, then '...'
        assert set(listed) - {'...'} <= set(pools) and (world['pool'] in listed or listed[-1] == '...')
        allocation.tick(db, ORG, time.time())
        assert (w.status, w.placement) == ('pending', [])
        assert w.pending_reason['code'] == 'POOL_REQUIRED' and 'Choose a pool' in w.pending_reason['message']
        assert world['pool'] in w.pending_reason['pools']
        # With a GPU the platform schedules itself, the same job starts there.
        own = world['pool'] + 'own'
        inventory.create_simulated_node(db, world['admin'], f'{world["node"]}own', own, 'h100-sxm', count=1)
        allocation.tick(db, ORG, time.time())
        assert w.status == 'admitted' and {p['node_id'] for p in w.placement} == {f'{world["node"]}own'}
        db.rollback()


def test_a_job_left_behind_in_a_pool_moved_to_kubernetes_says_so(world):
    with session(write=True) as db:
        pool = world['pool'] + 'late'
        inventory.create_simulated_node(db, world['admin'], f'{world["node"]}late', pool, 'h100-sxm', count=1)
        w = allocation.submit(db, world['user'], world['project'], 'gemm-burn', pool=pool, max_seconds=600)
        settings.put(db, world['admin'], 'cluster', {'kubernetes_pools': [world['pool'], pool]})
        allocation.tick(db, ORG, time.time())
        assert (w.status, w.backend) == ('pending', 'embedded')
        assert w.pending_reason['code'] == 'POOL_MOVED_TO_KUBERNETES' and 'submit it again' in w.pending_reason['message']
        db.rollback()


def test_draining_and_retiring_a_node_cordons_it_on_the_cluster(world):
    # Without this KAI goes on placing work on a node that PACT is taking out of service.
    kube, name, pool = FakeKube(), f'{world["node"]}dr', world['pool']

    def node():
        return next((o for o in kube.objects if o['kind'] == 'Node' and o['metadata']['name'] == name), None)

    def move(target):
        with session(write=True) as db:
            inventory.transition(db, world['admin'], name, target)
        with session(write=True) as db:
            sent = backend.reconcile(db, ORG, kube=kube)['nodes']
            assert backend.reconcile(db, ORG, kube=kube)['nodes'] == 0  # told once, not every cycle
            return sent, node()['spec']['unschedulable']
    with session(write=True) as db:
        inventory.create_simulated_node(db, world['admin'], name, pool, 'h100-sxm', count=1)
        backend.reconcile(db, ORG, kube=kube)
        assert node()['spec']['unschedulable'] is False
    assert move('draining') == (1, True)
    assert move('ready') == (1, False)
    assert move('draining') == (1, True)
    assert move('maintenance') == (0, True)
    assert move('ready') == (1, False)
    assert move('maintenance') == (1, True)
    assert move('retired') == (0, True)  # stays on the cluster, blocked: PACT has no permission to delete nodes
    kube.objects = [o for o in kube.objects if o['kind'] != 'Node']
    with session(write=True) as db:
        backend.reconcile(db, ORG, kube=kube)
        assert node() is None  # a retired node is not created again


def test_a_failed_cordon_is_tried_again(world):
    class Flaky(FakeKube):
        broken = False

        def apply(self, docs):
            if self.broken and any(d['kind'] == 'Node' for d in docs):
                raise KubeError('connection refused')
            return super().apply(docs)
    kube, name, t0 = Flaky(), f'{world["node"]}fc', time.time()
    with session(write=True) as db:
        inventory.create_simulated_node(db, world['admin'], name, world['pool'], 'h100-sxm', count=1)
        backend.reconcile(db, ORG, now=t0, kube=kube)
        inventory.transition(db, world['admin'], name, 'draining')
        kube.broken = True
        assert 'error' in backend.reconcile(db, ORG, now=t0 + 2, kube=kube)
        kube.broken = False
        backend.reconcile(db, ORG, now=t0 + 120, kube=kube)
    assert next(o for o in kube.objects if o['metadata']['name'] == name)['spec']['unschedulable'] is True
