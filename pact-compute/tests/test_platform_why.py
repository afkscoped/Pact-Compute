"""GET /api/v2/why: rule-based explanations for console pages, computed from live state and scoped by role."""
import os
import random
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-platform-why-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402

from pact.api import app  # noqa: E402
from pact.platform import controller  # noqa: E402

PASSWORD = os.environ['PACT_ADMIN_PASSWORD']
S = str(int(time.time() * 1000) % 10 ** 7)


@pytest.fixture(scope='module')
def world():
    with TestClient(app) as admin:
        assert admin.post('/api/v2/auth/login', json={'username': 'admin', 'password': PASSWORD}).status_code == 200
        dept = admin.post('/api/v2/departments', json={'slug': f'why{S}', 'name': 'Why dept'}).json()
        project = admin.post('/api/v2/projects', json={'department_id': dept['id'], 'slug': f'wp{S}', 'name': 'Why lab', 'quota': 1,
                                                       'pool': f'wpool{S}'}).json()
        other = admin.post('/api/v2/projects', json={'department_id': dept['id'], 'slug': f'wo{S}', 'name': 'Other lab', 'quota': 1}).json()
        admin.post(f'/api/v2/credits/projects/{project["id"]}/fund', json={'credits': 100})
        user = admin.post('/api/v2/users', json={'username': f'wu{S}', 'role': 'researcher'}).json()
        admin.post(f'/api/v2/projects/{project["id"]}/members', json={'username': user['username'], 'role': 'member'})
        assert admin.post('/api/v2/nodes/simulated', json={'node_id': f'wn{S}', 'pool': f'wpool{S}', 'gpu': 'h100-sxm', 'count': 1,
                                                           'sharing': 'whole'}).status_code == 200
        researcher = TestClient(app)
        researcher.__enter__()
        assert researcher.post('/api/v2/auth/login', json={'username': user['username'], 'password': user['temporary_password']}).status_code == 200
        running = researcher.post('/api/v2/workloads', json={'project_id': project['id'], 'template': 'gemm-burn', 'max_hours': 1})
        waiting = researcher.post('/api/v2/workloads', json={'project_id': project['id'], 'template': 'gemm-burn', 'max_hours': 1})
        assert running.status_code == 200 and waiting.status_code == 200, (running.text, waiting.text)
        controller.run_once()
        controller.run_once()
        yield {'admin': admin, 'researcher': researcher, 'running': running.json()['id'], 'waiting': waiting.json()['id'],
               'project': project, 'other': other}
        researcher.__exit__(None, None, None)


def text(answer):
    return ' '.join([answer['headline']] + [i['title'] + ' ' + ' '.join(i['because']) for i in answer['items']])


def test_every_topic_answers_with_evidence(world):
    for topic in ('fleet', 'workloads', 'quotas', 'usage', 'health', 'people', 'mine'):
        r = world['admin'].get('/api/v2/why', params={'topic': topic})
        assert r.status_code == 200, (topic, r.text)
        body = r.json()
        assert body['items'] and body['method'].startswith('Rule-based'), topic
        assert all(i['tone'] in ('good', 'info', 'warn', 'bad') and i['title'] for i in body['items'])
    assert world['admin'].get('/api/v2/why', params={'topic': 'nonsense'}).status_code == 422


def test_waiting_work_is_explained_with_the_scheduler_reason(world):
    detail = world['admin'].get(f'/api/v2/workloads/{world["waiting"]}').json()
    assert detail['status'] == 'pending' and detail['pending_reason']
    answer = world['researcher'].get('/api/v2/why', params={'topic': 'workload', 'ref': world['waiting']}).json()
    assert detail['pending_reason']['code'] in text(answer) and 'waiting because' in text(answer)
    assert 'waiting because' in text(world['researcher'].get('/api/v2/why', params={'topic': 'mine'}).json())


def test_placed_work_explains_where_and_how_it_is_charged(world):
    answer = world['admin'].get('/api/v2/why', params={'topic': 'workload', 'ref': world['running']}).json()
    assert 'Placed on 1 GPU' in text(answer) and f'wn{S}' in text(answer)
    fleet = text(world['admin'].get('/api/v2/why', params={'topic': 'fleet'}).json())
    assert 'simulated' in fleet and 'GPUs busy' in fleet


def test_explanations_are_scoped_to_the_caller(world):
    r = world['researcher']
    assert r.get('/api/v2/why', params={'topic': 'people'}).json()['items'] == []
    quotas = text(r.get('/api/v2/why', params={'topic': 'quotas'}).json())
    assert f'wp{S}' in quotas and f'wo{S}' not in quotas  # only the projects the researcher belongs to
    assert r.get('/api/v2/why', params={'topic': 'workload', 'ref': 'does-not-exist'}).json()['items'] == []


def test_free_simulated_gpus_report_idle_and_old_readings_are_not_current(world):
    # Found in the demo: a simulated GPU kept its finished job's last sample, so the fleet map showed it busy forever.
    admin = world['admin']
    assert admin.post('/api/v2/nodes/simulated', json={'node_id': f'wi{S}', 'pool': f'idle{S}', 'gpu': 'a100-80-pcie', 'count': 1,
                                                       'sharing': 'whole'}).status_code == 200
    from pact.platform import simulated
    simulated.STATE[f'wi{S}:0'] = {'rng': random.Random(7)}  # the measured idle profile spikes in 0.3 % of seconds; fix the draw
    controller.run_once()
    node = next(n for n in admin.get('/api/v2/fleet').json()['nodes'] if n['id'] == f'wi{S}')
    metrics = node['gpus'][0]['metrics']
    assert metrics['util'] < 10 and metrics['provenance'] == 'simulated' and time.time() - node['gpus'][0]['metrics_at'] < 30

    from pact.platform import inventory
    from pact.platform.models import Gpu
    old = Gpu(id='nowhere:0', index=0, model='x', health='ok', passport={}, rep_alpha=2, rep_beta=1, perf_factor=1,
              last_metrics={'util': 97, 'at': time.time() - 600})
    assert inventory.gpu_view(old)['metrics'] == {}  # ten minutes old: not shown as the current state
    assert inventory.gpu_view(old, live=False)['metrics']['util'] == 97  # history views still get the last reading
