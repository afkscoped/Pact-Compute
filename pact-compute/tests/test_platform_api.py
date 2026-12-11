"""/api/v2 over HTTP: admin login, MFA, API tokens with scopes, user administration, org tree, grants, workloads,
the node agent protocol including a real timed challenge, verification report, monitoring, audit chain."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-platform-api-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402

from pact.api import app  # noqa: E402
from pact.platform import controller, verification  # noqa: E402
from pact.platform.secrets_util import totp_now  # noqa: E402

PASSWORD = os.environ['PACT_ADMIN_PASSWORD']
SUFFIX = str(int(time.time() * 1000) % 10 ** 7)


@pytest.fixture(scope='module')
def admin():
    with TestClient(app) as client:
        r = client.post('/api/v2/auth/login', json={'username': 'admin', 'password': PASSWORD})
        assert r.status_code == 200, r.text
        yield client


def test_me_and_unauthenticated(admin):
    assert admin.get('/api/v2/me').json()['role'] == 'admin'
    with TestClient(app) as anon:
        assert anon.get('/api/v2/fleet').status_code == 401


def test_user_lifecycle_mfa_and_tokens(admin):
    r = admin.post('/api/v2/users', json={'username': f'mira{SUFFIX}', 'role': 'consumer', 'full_name': 'Mira', 'email': 'mira@example.edu'})
    assert r.status_code == 200, r.text
    user, temporary = r.json(), r.json()['temporary_password']
    with TestClient(app) as mira:
        assert mira.post('/api/v2/auth/login', json={'username': user['username'], 'password': 'wrong'}).status_code == 401
        assert mira.post('/api/v2/auth/login', json={'username': user['username'], 'password': temporary}).status_code == 200
        begin = mira.post('/api/v2/me/mfa/begin').json()
        assert begin['otpauth_uri'].startswith('otpauth://totp/')
        codes = mira.post('/api/v2/me/mfa/confirm', json={'code': totp_now(begin['secret'])}).json()['recovery_codes']
        assert len(codes) == 8
        token = mira.post('/api/v2/me/tokens', json={'name': 'cli', 'scopes': ['read']}).json()
        assert token['token'].startswith('pact_')
    with TestClient(app) as again:
        r = again.post('/api/v2/auth/login', json={'username': user['username'], 'password': temporary})
        assert r.status_code == 401 and r.json()['code'] == 'mfa_required'
        assert again.post('/api/v2/auth/login', json={'username': user['username'], 'password': temporary, 'code': codes[0]}).status_code == 200
    with TestClient(app) as cli:
        headers = {'Authorization': 'Bearer ' + token['token']}
        assert cli.get('/api/v2/me', headers=headers).json()['scopes'] == ['read']
        assert cli.post('/api/v2/workloads', headers=headers, json={'project_id': 'x', 'template': 'gemm-burn'}).status_code == 403
    detail = admin.get(f'/api/v2/users/{user["id"]}').json()
    assert detail['mfa'] and detail['failed_logins_24h'] >= 1 and detail['tokens'][0]['prefix'] == token['prefix']
    assert any(e['kind'] == 'login_failed' for e in detail['auth_events'])
    assert admin.post(f'/api/v2/users/{user["id"]}/status', json={'status': 'suspended', 'reason': 'test'}).json()['status'] == 'suspended'
    with TestClient(app) as cli:
        assert cli.get('/api/v2/me', headers={'Authorization': 'Bearer ' + token['token']}).status_code == 401


def test_full_allocation_flow_with_real_challenge(admin):
    dept = admin.post('/api/v2/departments', json={'slug': f'ee{SUFFIX}', 'name': 'Electrical'}).json()
    lead = admin.post('/api/v2/users', json={'username': f'lead{SUFFIX}', 'role': 'researcher'}).json()
    owner = admin.post('/api/v2/users', json={'username': f'own{SUFFIX}', 'role': 'producer'}).json()
    project = admin.post('/api/v2/projects', json={'department_id': dept['id'], 'slug': f'rob{SUFFIX}', 'name': 'Robotics', 'quota': 1,
                                                   'lead_member_id': lead['id']}).json()
    assert admin.post(f'/api/v2/credits/projects/{project["id"]}/fund', json={'credits': 100}).json()['balance_cents'] == 10000
    enrol = admin.post('/api/v2/nodes/enrollments', json={'node_id': f'lap{SUFFIX}', 'name': 'Team laptop', 'pool': f'p{SUFFIX}',
                                                          'owner': owner['username'], 'max_temp_c': 85}).json()
    with TestClient(app) as agent:
        r = agent.post('/api/v2/agent/enroll', json={'token': enrol['enrollment_token'], 'agent_version': 'test',
                                                     'inventory': {'os': 'Windows 11', 'gpus': [{'index': 0, 'name': 'NVIDIA GeForce RTX 4050 Laptop GPU',
                                                                                                'memory_mib': 6141}]}})
        assert r.status_code == 200, r.text
        node_auth = {'Authorization': 'Bearer ' + r.json()['node_token']}
        assert agent.post('/api/v2/agent/enroll', json={'token': enrol['enrollment_token'], 'inventory': {}}).status_code == 401
        sync = agent.post('/api/v2/agent/sync', headers=node_auth, json={'passport': [{'index': 0, 'measured': True, 'fp32_tflops': 9.2,
                                                                                         'mem_bandwidth_gbs': 180}]}).json()
        assert sync['node']['lifecycle'] == 'ready'
        grant = admin.post('/api/v2/grants', json={'project_id': project['id'], 'pool': f'p{SUFFIX}', 'count': 1, 'hours': 2,
                                                   'member': lead['username'], 'reason': 'thesis deadline'})
        assert grant.status_code == 200, grant.text
        lead_client = TestClient(app)
        lead_client.__enter__()
        temp = admin.post(f'/api/v2/users/{lead["id"]}/reset-password').json()['temporary_password']
        assert lead_client.post('/api/v2/auth/login', json={'username': lead['username'], 'password': temp}).status_code == 200
        w = lead_client.post('/api/v2/workloads', json={'project_id': project['id'], 'template': 'resnet50-train', 'grant_id': grant.json()['id'],
                                                        'max_hours': 1})
        assert w.status_code == 200, w.text
        wid = w.json()['id']
        controller.run_once()
        start = agent.post('/api/v2/agent/sync', headers=node_auth, json={'clock': time.time()}).json()['commands']
        starts = [c for c in start if c['type'] == 'start']
        assert starts and starts[0]['workload']['id'] == wid and starts[0]['workload']['gpu_indices'] == [0]
        challenge = next((c for c in start if c['type'] == 'challenge'), None)
        assert challenge, start
        # Solve a reduced challenge on the CPU to exercise commit/reveal; a deadline far beyond CPU speed fails instead.
        product, levels = verification.solve_cpu(challenge['seed'], challenge['size'])
        commit = agent.post(f'/api/v2/agent/challenges/{challenge["id"]}/commit', headers=node_auth, json={'root': levels[-1][0].hex()}).json()
        if commit['status'] == 'committed':
            reveals = [{'row': i, 'values': product[i].astype(int).tolist(), 'proof': verification.merkle_proof(levels, i)} for i in commit['rows']]
            result = agent.post(f'/api/v2/agent/challenges/{challenge["id"]}/reveal', headers=node_auth, json={'reveals': reveals}).json()
            assert result['status'] == 'passed', result
        else:
            assert commit['status'] == 'failed' and 'deadline' in commit['detail']
        t0 = time.time()
        fence = starts[0]['workload']['fence']
        agent.post('/api/v2/agent/sync', headers=node_auth, json={'workloads': [{'id': wid, 'fence': fence, 'state': 'running', 'started_at': t0}]})
        detail = lead_client.get(f'/api/v2/workloads/{wid}').json()
        assert detail['status'] == 'running' and detail['provenance'] == 'real'
        cancel = lead_client.post(f'/api/v2/workloads/{wid}/cancel').json()
        assert cancel['status'] == 'stopping'
        stop = agent.post('/api/v2/agent/sync', headers=node_auth, json={}).json()['commands']
        assert any(c['type'] == 'stop' and c['id'] == wid for c in stop)
        agent.post('/api/v2/agent/sync', headers=node_auth, json={'workloads': [{'id': wid, 'fence': fence, 'state': 'stopped'}]})
        assert lead_client.get(f'/api/v2/workloads/{wid}').json()['status'] == 'cancelled'
        report = lead_client.get(f'/api/v2/workloads/{wid}/verify').json()
        assert report['verdict'] in ('verified', 'unverified', 'failed') and report['challenges']
        lead_client.__exit__(None, None, None)
    fleet = admin.get('/api/v2/fleet').json()
    assert any(n['id'] == f'lap{SUFFIX}' and n['gpus'][0]['catalog_id'] == 'rtx-4050-laptop' for n in fleet['nodes'])
    assert admin.get('/api/v2/audit/verify').json()['ok']
    assert admin.get('/api/v2/credits/reconcile').json()['ok']


def test_rules_and_monitoring_endpoints(admin):
    r = admin.post('/api/v2/rules', json={'source': 'No new work on GPUs hotter than 99 C', 'activate': True})
    assert r.status_code == 200 and r.json()['ltlf'].startswith('G(')
    assert admin.post('/api/v2/rules', json={'source': 'please be kind'}).status_code == 400
    check = admin.post('/api/v2/rules/check', json={'action': {'type': 'place', 'hour': 12, 'workload': {'id': 'w', 'units': 1},
                                                                 'gpu': {'id': 'g', 'temp_c': 100}}}).json()
    assert check['violation']['counterexample']
    admin.post(f'/api/v2/rules/{r.json()["id"]}/status', json={'status': 'disabled'})
    overview = admin.get('/api/v2/monitoring').json()
    assert 'counts' in overview and isinstance(overview['checks'], list)
    assert admin.get('/api/v2/controller/status').json()['backend'] == 'embedded'
    assert admin.get('/api/v2/catalog').json()['mig']['a100-80-pcie']['3g.40gb']['compute'] == 3
