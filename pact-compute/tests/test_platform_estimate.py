"""POST /api/v2/workloads/estimate: the request wizard's live quote (cost, credits left, wait outlook), read-only."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-platform-estimate-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402

from pact.api import app  # noqa: E402

PASSWORD = os.environ['PACT_ADMIN_PASSWORD']
SUFFIX = str(int(time.time() * 1000) % 10 ** 7)


@pytest.fixture(scope='module')
def admin():
    with TestClient(app) as client:
        assert client.post('/api/v2/auth/login', json={'username': 'admin', 'password': PASSWORD}).status_code == 200
        yield client


def test_estimate_quotes_without_writing(admin):
    pool = f'est{SUFFIX}'
    dept = admin.post('/api/v2/departments', json={'slug': f'q{SUFFIX}', 'name': 'Quotes'}).json()
    project = admin.post('/api/v2/projects', json={'department_id': dept['id'], 'slug': f'qp{SUFFIX}', 'name': 'Quoting', 'quota': 1,
                                                   'pool': pool}).json()
    assert admin.post('/api/v2/nodes/simulated', json={'node_id': f'qn{SUFFIX}', 'pool': pool, 'count': 2, 'sharing': 'fraction'}).status_code == 200
    body = {'project_id': project['id'], 'template': 'gemm-burn', 'profile': 'whole', 'count': 1, 'pool': pool, 'max_hours': 2}

    for endpoint in ('/api/v2/workloads/estimate', '/api/v2/workloads'):
        for params in ({'duration_s': 61}, {'duration_s': True}, {'duration_s': 1.2},
                       {'mode': 'idle'}, {'probe_version': 2}, {'duration_s': 0}):
            assert admin.post(endpoint, json={**body, 'template': 'memory-stream', 'params': params}).status_code == 400
    invalid = {**body, 'node_id': 'nonexistent'}
    for endpoint in ('/api/v2/workloads/estimate', '/api/v2/workloads'):
        assert admin.post(endpoint, json=invalid).status_code == 400
    pinned = admin.post('/api/v2/workloads/estimate', json={**body, 'node_id': f'qn{SUFFIX}'})
    assert pinned.json()['suitable_gpus'] == 2
    before = len(admin.get('/api/v2/workloads?status=').json())
    quote = admin.post('/api/v2/workloads/estimate', json=body)
    assert quote.status_code == 200, quote.text
    q = quote.json()
    assert q['units'] == 1 and q['pool'] == pool and q['suitable_gpus'] == 2 and q['outlook'] == 'now'
    assert q['max_cost_cents'] == round(q['rate_cents_hour'] * 2) and q['borrowed_rate_cents_hour'] < q['rate_cents_hour']
    assert q['available_cents'] == 0 and q['affordable'] is False  # project not funded yet
    assert len(admin.get('/api/v2/workloads?status=').json()) == before  # a quote submits nothing

    admin.post(f'/api/v2/credits/projects/{project["id"]}/fund', json={'credits': 50})
    funded = admin.post('/api/v2/workloads/estimate', json=body).json()
    assert funded['available_cents'] == 5000 and funded['affordable'] is True

    created = admin.post('/api/v2/workloads', json=body).json()
    url = '/api/v2/workloads/' + created['id']
    bill = admin.get(url + '/verify').json()['statement']
    assert bill['held_cents'] == funded['max_cost_cents']
    assert bill['quote']['available_before'] == 5000
    assert admin.post(url + '/cancel').is_success
    released = admin.get(url + '/verify').json()['statement']
    assert released['net_cents'] == released['held_cents'] == 0
    assert [e['kind'] for e in released['journal']] == ['hold', 'release']

    too_many = admin.post('/api/v2/workloads/estimate', json={**body, 'count': 3}).json()
    assert too_many['outlook'] == 'no_capacity' and too_many['borrowed'] is True  # 3 GPUs over a quota of 1

    half = admin.post('/api/v2/workloads/estimate', json={**body, 'profile': 'fraction-0.5'}).json()
    assert half['outlook'] == 'now' and half['units'] == 0.5  # the node allows fractions
    mig = admin.post('/api/v2/workloads/estimate', json={**body, 'profile': 'mig-1g.10gb'}).json()
    assert mig['outlook'] == 'no_capacity' and 'MIG' in mig['message']  # no GPU in the pool is partitioned

    assert admin.post('/api/v2/workloads/estimate', json={**body, 'template': 'nope'}).status_code == 400
    assert admin.post('/api/v2/workloads/estimate', json={**body, 'project_id': 'nope'}).status_code == 404


def test_estimate_needs_project_membership(admin):
    dept = admin.post('/api/v2/departments', json={'slug': f'm{SUFFIX}', 'name': 'Members'}).json()
    project = admin.post('/api/v2/projects', json={'department_id': dept['id'], 'slug': f'mp{SUFFIX}', 'name': 'Private'}).json()
    outsider = admin.post('/api/v2/users', json={'username': f'out{SUFFIX}', 'role': 'consumer'}).json()
    with TestClient(app) as client:
        assert client.post('/api/v2/auth/login', json={'username': outsider['username'], 'password': outsider['temporary_password']}).status_code == 200
        r = client.post('/api/v2/workloads/estimate', json={'project_id': project['id'], 'template': 'gemm-burn'})
        assert r.status_code == 403


def test_group_preview_and_atomic_rollback(admin, monkeypatch):
    from pact.platform import allocation
    pool = f'g{SUFFIX}'
    dept = admin.post('/api/v2/departments', json={'slug': pool, 'name': 'Group'}).json()
    project = admin.post('/api/v2/projects', json={'department_id': dept['id'], 'slug': pool, 'name': 'Group',
                                                   'quota': 2, 'limit': 2, 'pool': pool}).json()
    admin.post(f'/api/v2/credits/projects/{project["id"]}/fund', json={'credits': 10}).raise_for_status()
    for n in ('a', 'b'):
        admin.post('/api/v2/nodes/simulated', json={'node_id': pool+n, 'pool': pool, 'count': 1, 'sharing': 'fraction'}).raise_for_status()
    data = dict(project_id=project['id'], pool=pool, request_id='b'*32, rows=17)
    preview = '/api/v2/batch/preview'
    submit = '/api/v2/batch/submit'
    assert admin.post(preview, json={**data, 'workers': 3}).status_code == 409
    assert admin.post(preview, json={**data, 'mode': 'real'}).status_code == 409
    plan = admin.post(preview, json=data).json()
    assert [(s['start'], s['end']) for s in plan['shards']] == [(0, 8), (8, 17)]
    assert admin.post(submit, json=data).status_code == 409
    data['digest'] = plan['digest']
    original = allocation.submit
    def fail_second(*args, **kw):
        if kw['node_id'] == plan['shards'][1]['node']:
            raise allocation.AllocationError(409, 'Second worker refused')
        return original(*args, **kw)
    monkeypatch.setattr(allocation, 'submit', fail_second)
    assert admin.post(submit, json=data).status_code == 409
    assert admin.get('/api/v2/workloads', params={'project': project['id']}).json() == []
    monkeypatch.setattr(allocation, 'submit', original)
    result = admin.post(submit, json=data)
    assert result.status_code == 200, result.text
    assert admin.post(submit, json=data).status_code == 409
    detail = '/api/v2/workloads/' + result.json()['shards'][0]['job']
    batch = admin.get(detail).json()['batch']
    assert batch['coverage_valid'] and len(batch['parts']) == 2 and not batch['complete']
    for shard in result.json()['shards']:
        admin.post('/api/v2/workloads/' + shard['job'] + '/cancel').raise_for_status()

    assert all(p['status'] == 'cancelled' for p in admin.get(detail).json()['batch']['parts'])


def test_batch_manifest():
    from types import SimpleNamespace
    from pact.platform.groups import aggregate
    spec = dict(group_digest='a'*64, group_workers=2, group_rows=4, group_mode='real')
    def job(start):
        params = dict(row_start=start, images=2, seed=1, batch_size=4)
        manifest = dict(row_start=start, version=1, template='embeddings', preprocessing='synthetic-f32-chw-224-v1',
                        precision='fp16', batch=4, inputs='b'*64, model='c'*64)
        result = dict(manifest=manifest, output_sha256='d'*64, seed=1, rows=2)
        return SimpleNamespace(status='succeeded', provenance='real', id=str(start), spec=dict(spec, params=params),
                               verification=dict(receipts_ok=True, result=result), charged_cents=3, disputed_cents=1)
    a, b = job(0), job(2)
    report = aggregate(spec, [b,a])
    assert report['manifest_sha256'] and report == aggregate(spec, [a,b])
    assert (report['charged'],report['disputed']) == (6,2)
    for jobs in ([a], [a,a], [a,job(3)]):
        assert not aggregate(spec, jobs)['manifest_sha256']
    b.verification['receipts_ok'] = False
    assert not aggregate(spec, [a,b])['complete']
    for j in (a,b):
        j.provenance = j.spec['group_mode'] = 'simulated'
    assert not aggregate(spec, [a,b])['complete']
    simulated = aggregate(dict(spec, group_mode='simulated'), [a,b])
    assert simulated['complete'] and not simulated['manifest_sha256']


def test_shadow_close_and_refund_are_durable_and_serialized(admin):
    from concurrent.futures import ThreadPoolExecutor
    from pact.db import session
    from pact.platform.models import Workload
    from pact.platform import shadow_journal as journal
    pool = f'bill{SUFFIX}'
    dep = admin.post('/api/v2/departments', json=dict(slug=pool, name='Journal')).json()
    project = admin.post('/api/v2/projects', json=dict(department_id=dep['id'], slug=pool, name='Journal',
                                                      quota=1, limit=1, pool=pool)).json()
    admin.post(f'/api/v2/credits/projects/{project["id"]}/fund', json={'credits': 10}).raise_for_status()
    admin.post('/api/v2/nodes/simulated', json=dict(node_id=pool, pool=pool, count=1)).raise_for_status()
    response = admin.post('/api/v2/workloads', json=dict(project_id=project['id'], template='embeddings',
                                                        pool=pool, params=dict(images=120)))
    response.raise_for_status()
    job = response.json()['id']
    path = '/api/v2/workloads/' + job
    assert admin.post(path+'/shadow').status_code == 409
    admin.post(path+'/cancel').raise_for_status()
    with session(write=True) as db:
        w = db.get(Workload, job)
        w.status, w.provenance = 'succeeded', 'simulated'
    before = admin.get(path+'/verify').json()['statement']
    assert admin.post(path+'/shadow?refund_through=3').status_code == 409
    def submit(target):
        r = admin.post(path+'/shadow', params={'refund_through':target})
        r.raise_for_status()
        return r.json()
    with ThreadPoolExecutor(2) as pool:
        for n in (0,5):
            a,b = pool.map(submit,[n,n])
            assert a == b and a['reconciled'] and not a['posted']
    assert len(a['transactions']) == 2 and a['net_mc'] == 1150000
    assert submit(2) == a
    assert admin.post(path+'/shadow?refund_through=121').status_code == 409
    verify = admin.get(path+'/verify').json()
    assert verify['work_journal'] == a
    assert verify['statement'] == before
    with pytest.raises(RuntimeError):
        with session(write=True) as db:
            journal.change(db, db.get(Workload, job), 'fixture', None, 6)
            raise RuntimeError('simulated interruption before commit')
    assert submit(5) == a
    with session() as db:
        records = journal.entries(db, db.get(Workload, job))
        records[0].payload['delta']['project'] += 1
        assert not journal.reconcile(records)['reconciled']


def test_three_distinct_presenters_can_submit_and_monitor_same_project(admin):
    pool = 'present' + SUFFIX
    api = '/api/v2'
    dep = admin.post(api+'/departments', json=dict(slug=pool,name='Presentation')).json()
    project = admin.post(api+'/projects',json=dict(slug=pool,name='Campus rehearsal',department_id=dep['id'],
                                                   quota=1,limit=2,pool=pool)).json()
    admin.post(api+'/credits/projects/'+project['id']+'/fund',json={'credits':100}).raise_for_status()
    admin.post(api+'/nodes/simulated',json=dict(node_id=pool,pool=pool,count=2)).raise_for_status()
    users, jobs = [], []
    try:
        for i in range(3):
            username = pool+str(i)
            created = admin.post(api+'/users',json=dict(username=username,role='researcher',project_ids=[project['id']]))
            created.raise_for_status()
            user = TestClient(app)
            users.append(user)
            user.post(api+'/auth/login',json={'username':username,'password':created.json()['temporary_password']}).raise_for_status()
            assert user.get(api+'/users').status_code == 403
            request = dict(project_id=project['id'],template='embeddings',pool=pool,node_id=pool,profile='whole')
            quote = user.post(api+'/workloads/estimate',json=request)
            quote.raise_for_status()
            assert quote.json()['affordable']
            job = user.post(api+'/workloads',json=request)
            job.raise_for_status()
            jobs.append(api+'/workloads/'+job.json()['id'])
        for user in users:
            for path in jobs:
                for suffix in ('','/metrics','/logs','/verify'):
                    assert user.get(path+suffix).status_code == 200
    finally:
        for path in jobs:
            admin.post(path+'/cancel').raise_for_status()
        for user in users:
            user.close()
