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
