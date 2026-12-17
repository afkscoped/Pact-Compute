"""Cluster builder (POST /api/v2/cluster/build, task U4): all or nothing, a preview that changes nothing, server-side
permissions and validation, and a refusal when the state changed since the preview."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-platform-builder-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from pact.api import app  # noqa: E402
from pact.db import Base, Member, Organization, session  # noqa: E402
from pact.platform import allocation, audit_chain, controller, identity, inventory, metering, orgtree, settings  # noqa: E402
from pact.platform.k8s import backend  # noqa: E402
from pact.platform.k8s.kube import FakeKube  # noqa: E402
from pact.platform.models import AuditEntry, Gpu, Node, NodePool, Workload  # noqa: E402
from pact.security import password_digest  # noqa: E402

PASSWORD = 'builder-test-password'
URL = '/api/v2/cluster/build'


@pytest.fixture
def lab():
    """A fresh organisation per test: an admin, an operator, a project and two idle 8 x A100 nodes in pool `old`."""
    s = str(time.time_ns() % 10 ** 10)
    with TestClient(app):
        pass  # startup: tables
    with session(write=True) as db:
        db.add(Organization(id=f'b{s}', name='Builder org'))
        db.flush()
        ids = {}
        for role in ('admin', 'operator', 'auditor', 'researcher'):
            row = Member(org_id=f'b{s}', username=f'{role}-b{s}', password=password_digest(PASSWORD), role=role)
            db.add(row)
            db.flush()
            ids[role] = row.id
        admin = identity.Principal(ids['admin'], f'admin-b{s}', f'b{s}', 'admin')
        dept = orgtree.create_department(db, admin, f'bd{s}', 'Dept')
        project = orgtree.create_project(db, admin, dept.id, f'bp{s}', 'Project', quota=2, limit=4)
        metering.fund_project(db, admin, project.id, 100_000)
        for n in ('x', 'y'):
            inventory.create_simulated_node(db, admin, f'b{s}{n}', f'old{s}', 'a100-80-pcie', count=2)

    class Lab:
        org, pool, old, x, y = f'b{s}', f'new{s}', f'old{s}', f'b{s}x', f'b{s}y'
        principal, project_id, slug = admin, project.id, f'bp{s}'

        def login(self, role):
            client = TestClient(app)
            assert client.post('/api/v2/auth/login', json={'username': f'{role}-b{s}', 'password': PASSWORD}).status_code == 200
            return client

        def plan(self, **over):
            return {'node_ids': [self.x], 'pool': self.pool, 'gpus': [{'gpu_id': f'{self.x}:0', 'mode': 'fraction'},
                    {'gpu_id': f'{self.x}:1', 'mode': 'mig', 'mig_layout': ['3g.40gb', '3g.40gb']}], **over}

        def full(self, **over):
            return self.plan(kubernetes=True, quotas=[{'project_id': self.project_id, 'quota': 1, 'limit': 2, 'weight': 3}], **over)

        def submit(self, pool, **kw):
            with session(write=True) as db:
                return allocation.submit(db, self.principal, self.project_id, 'gemm-burn', pool=pool, max_seconds=3600, **kw).id
    return Lab()


def apply(client, plan):
    shown = client.post(URL, json=plan)
    assert shown.status_code == 200, shown.text
    return client.post(URL, json={**plan, 'dry_run': False, 'preview': shown.json()['preview']})


def everything():
    """Every row of every table, except the caller's own sign-in bookkeeping."""
    with session() as db:
        return {t.name: sorted(map(repr, db.execute(select(t)).all())) for t in Base.metadata.sorted_tables
                if t.name not in ('sessions', 'p_session_meta')}


def test_apply_makes_every_change_with_its_audit_entries(lab):
    admin = lab.login('admin')
    with session() as db:
        seq = db.scalar(select(func.max(AuditEntry.seq)))
    r = apply(admin, lab.full())
    assert r.status_code == 200 and r.json()['applied'] and r.json()['kubernetes']
    assert [(c['kind'], c['target']) for c in r.json()['changes']] == [
        ('pool', lab.pool), ('node', lab.x), ('kubernetes', lab.pool), ('gpu', f'{lab.x}:0'), ('gpu', f'{lab.x}:1'), ('quota', lab.slug)]
    with session() as db:
        assert db.get(Node, lab.x).pool == lab.pool and db.get(Node, lab.y).pool == lab.old
        assert db.get(Gpu, f'{lab.x}:0').sharing == 'fraction' and db.get(Gpu, f'{lab.x}:1').mig_layout == ['3g.40gb', '3g.40gb']
        queue = orgtree.project_queue(db, lab.project_id)
        assert (queue.gpu_quota, queue.gpu_limit, queue.over_quota_weight, queue.synced_at) == (1, 2, 3, None)
        assert settings.get(db, lab.org, 'cluster')['kubernetes_pools'] == [lab.pool]
        entries = list(db.scalars(select(AuditEntry).where(AuditEntry.seq > seq).order_by(AuditEntry.seq)))
        assert [e.action for e in entries] == ['pool.create', 'node.pool', 'settings.cluster', 'gpu.sharing', 'gpu.sharing', 'project.quota']
        assert {e.actor for e in entries} == {lab.principal.username} and audit_chain.verify(db)['ok']
    again = admin.post(URL, json=lab.full()).json()
    assert again['changes'] == []  # already so: nothing to change


def test_a_preview_changes_nothing_at_all(lab, monkeypatch):
    class NoCluster(FakeKube):
        def apply(self, docs):
            raise AssertionError('a preview must not reach the cluster')
        inventory = pods = delete_workload = apply
    monkeypatch.setattr(backend, 'client_for', lambda *_a: NoCluster())
    admin = lab.login('admin')
    before, hub = everything(), inventory.HUB.version
    r = admin.post(URL, json=lab.full())
    body = r.json()
    assert r.status_code == 200 and not body['applied'] and len(body['changes']) == 6
    assert f'name: {lab.x}' in body['manifests'] and f'pact.io/pool: {lab.pool}' in body['manifests'] and 'kind: ResourceQuota' in body['manifests']
    assert everything() == before and inventory.HUB.version == hub  # no rows: no audit entries, no live events (outbox) either


def test_applying_needs_a_preview_of_the_same_plan(lab):
    admin = lab.login('admin')
    assert admin.post(URL, json=lab.plan(dry_run=False)).status_code == 400
    mark = admin.post(URL, json=lab.plan()).json()['preview']
    other = admin.post(URL, json=lab.plan(node_ids=[lab.x, lab.y], dry_run=False, preview=mark))
    assert other.status_code == 409 and other.json()['code'] == 'preview_outdated'


@pytest.mark.parametrize('change', ['node', 'gpu', 'quota', 'settings'])
def test_a_change_since_the_preview_is_refused(lab, change):
    admin = lab.login('admin')
    mark = admin.post(URL, json=lab.plan()).json()['preview']
    with session(write=True) as db:
        if change == 'node':
            inventory.move_node(db, lab.principal, lab.y, 'somewhere')
        elif change == 'gpu':
            inventory.set_sharing(db, lab.principal, f'{lab.y}:0', 'fraction')
        elif change == 'quota':
            orgtree.set_quota(db, lab.principal, lab.project_id, quota=0)
        else:
            settings.put(db, lab.principal, 'cluster', {'kubernetes_pools': [lab.old]})
    before = everything()
    r = admin.post(URL, json=lab.plan(dry_run=False, preview=mark))
    assert r.status_code == 409 and 'make a new preview' in r.json()['detail'] and everything() == before


def test_work_that_started_after_the_preview_is_refused(lab):
    admin = lab.login('admin')
    mark = admin.post(URL, json=lab.plan()).json()['preview']
    with session(write=True) as db:
        db.get(Node, lab.y).lifecycle = 'maintenance'  # so the job lands on x
    with session(write=True) as db:
        db.get(Node, lab.y).lifecycle = 'maintenance'
    lab.submit(lab.old)
    with session(write=True) as db:
        allocation.tick(db, lab.org)
        db.get(Node, lab.y).lifecycle = 'ready'
    r = admin.post(URL, json=lab.plan(dry_run=False, preview=mark))
    assert r.status_code == 409 and 'Drain it first' in r.json()['detail']


def test_operators_build_pools_but_not_quotas_or_the_kubernetes_switch(lab):
    operator = lab.login('operator')
    quota = [{'project_id': lab.project_id, 'quota': 2, 'limit': 4, 'weight': 1}]  # even the current values
    before = everything()
    for extra in ({'quotas': quota}, {'kubernetes': True}, {'kubernetes': False}):
        for mode in ({}, {'dry_run': False, 'preview': 'x' * 64}):
            r = operator.post(URL, json=lab.plan(**extra, **mode))
            assert r.status_code == 403 and 'Only an administrator' in r.json()['detail'], extra
    assert everything() == before
    assert apply(operator, lab.plan()).status_code == 200
    for role in ('auditor', 'researcher'):
        assert lab.login(role).post(URL, json=lab.plan()).status_code == 403


@pytest.mark.parametrize('over, status, text', [
    ({'pool': 'Not A Pool'}, 400, 'lowercase'),
    ({'node_ids': ['nope']}, 404, 'not found'),
    ({'node_ids': []}, 422, ''),
    ({'gpus': [{'gpu_id': 'Y', 'mode': 'whole'}]}, 400, 'not on one of the chosen nodes'),
    ({'gpus': [{'gpu_id': 'X', 'mode': 'mig', 'mig_layout': ['4g.40gb', '4g.40gb']}]}, 400, 'does not fit'),
    ({'gpus': [{'gpu_id': 'X', 'mode': 'mig', 'mig_layout': ['9g.90gb']}]}, 400, 'does not fit'),
    ({'gpus': [{'gpu_id': 'X', 'mode': 'mig'}]}, 400, 'at least one MIG slice'),
    ({'quotas': [{'project_id': 'P', 'quota': 5, 'limit': 2, 'weight': 1}]}, 400, 'above the hard limit'),
    ({'quotas': [{'project_id': 'P', 'quota': -7, 'limit': 2, 'weight': 1}]}, 422, ''),
    ({'quotas': [{'project_id': 'nope', 'quota': 1, 'limit': 2, 'weight': 1}]}, 404, 'Project not found'),
])
def test_bad_plans_are_refused_and_save_nothing(lab, over, status, text):
    for item in over.get('gpus', []):
        item.update(gpu_id={'X': f'{lab.x}:0', 'Y': f'{lab.y}:0'}.get(item['gpu_id'], item['gpu_id']))
    for item in over.get('quotas', []):
        item.update(project_id=lab.project_id if item['project_id'] == 'P' else item['project_id'])
    admin = lab.login('admin')
    before = everything()
    r = admin.post(URL, json=lab.plan(**over))
    assert r.status_code == status and text in str(r.json()['detail'])
    assert everything() == before  # the pool and node changes made before the failing step are gone too


def test_another_organisation_cannot_be_touched(lab):
    s = str(time.time_ns() % 10 ** 10)
    with session(write=True) as db:
        db.add(Organization(id=f'c{s}', name='Other'))
        db.flush()
        db.add(Member(org_id=f'c{s}', username=f'other-{s}', password=password_digest(PASSWORD), role='admin'))
    other = TestClient(app)
    assert other.post('/api/v2/auth/login', json={'username': f'other-{s}', 'password': PASSWORD}).status_code == 200
    r = other.post(URL, json=lab.plan())
    assert r.status_code == 404 and lab.old not in r.text


def test_gpus_promised_to_a_grant_stay_in_their_pool(lab):
    with session(write=True) as db:
        now = time.time()
        allocation.create_grant(db, lab.principal, lab.project_id, lab.old, 'whole', 3, now + 3600, now + 7200)
    r = lab.login('admin').post(URL, json=lab.plan())
    assert r.status_code == 409 and 'grants for 3 GPU' in r.json()['detail']


def test_kubernetes_pools_take_no_agent_nodes_and_switch_only_when_empty(lab):
    admin = lab.login('admin')
    wid = lab.submit(lab.pool)  # waits for a pool that does not exist yet
    r = admin.post(URL, json=lab.full())
    assert r.status_code == 409 and 'unfinished work' in r.json()['detail']
    with session(write=True) as db:
        allocation.cancel(db, lab.principal, wid)
        db.get(Node, lab.x).kind, db.get(Node, lab.x).provenance = 'bridge', 'real'
    r = admin.post(URL, json=lab.full())
    assert r.status_code == 409 and 'PACT agent' in r.json()['detail']


def test_the_built_pool_reaches_the_cluster_and_runs_a_fraction(lab, monkeypatch):
    kube = FakeKube()
    monkeypatch.setattr(backend, 'client_for', lambda *_a: kube)
    backend._retries.clear()
    admin = lab.login('admin')
    both = lab.full(node_ids=[lab.x, lab.y], gpus=[{'gpu_id': f'{n}:{i}', 'mode': 'fraction'} for n in (lab.x, lab.y) for i in (0, 1)])
    assert apply(admin, both).status_code == 200
    assert set(admin.get('/api/v2/k8s/status').json()['nodes'].values()) == {'unknown'}
    wid = lab.submit(lab.pool, profile='fraction-0.5')
    controller.run_once(lab.org)
    view = admin.get('/api/v2/k8s/status').json()
    assert view['nodes'] == {lab.x: 'present', lab.y: 'present'} and view['queues'][f'proj-{lab.slug}'] == 'present'
    queue, = [o for o in kube.objects if o['kind'] == 'Queue' and o['metadata']['name'] == f'proj-{lab.slug}']
    assert queue['spec']['resources']['gpu'] == {'quota': 1.0, 'limit': 2.0, 'overQuotaWeight': 3.0}
    kube.bind(wid, lab.x, start=time.time())
    controller.run_once(lab.org)
    with session(write=True) as db:
        assert db.get(Workload, wid).status == 'running' and db.get(Workload, wid).placement[0]['units'] == 0.5
        allocation.cancel(db, lab.principal, wid)


def test_a_new_pool_name_leaves_no_trace_when_refused(lab):
    lab.login('admin').post(URL, json=lab.plan(quotas=[{'project_id': 'nope', 'quota': 1, 'limit': 1, 'weight': 1}]))
    with session() as db:
        assert db.scalar(select(NodePool).where(NodePool.name == lab.pool)) is None
