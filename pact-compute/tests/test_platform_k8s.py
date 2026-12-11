"""Kubernetes backend against an in-memory cluster double (FakeKube): manifests for KAI, queue sync, Job lifecycle,
KAI pending reasons, eviction and the admission webhook. A live-cluster check is in deploy/k8s/README.md."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-platform-k8s-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from sqlalchemy import select  # noqa: E402

from pact import security  # noqa: E402
from pact.db import Base, Member, engine, session  # noqa: E402
from pact.platform import allocation, identity, inventory, metering, orgtree, settings  # noqa: E402
from pact.platform.k8s import backend, manifests  # noqa: E402
from pact.platform.k8s.kube import FakeKube  # noqa: E402
from pact.platform.models import Queue, Workload  # noqa: E402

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
