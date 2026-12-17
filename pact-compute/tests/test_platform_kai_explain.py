"""Scheduler internals explained: golden answers for each cycle action (allocate, backfill, consolidate, reclaim,
preempt, wait), the fair-share arithmetic, the cycle log, the preloaded scenario, and the read-only API."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-kai-explain-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402

from pact.api import app  # noqa: E402
from pact.platform import cyclelog, fairshare, kai_demo  # noqa: E402
from pact.platform.scheduler import GpuState, QueueState, Request, Running, schedule  # noqa: E402

SUFFIX = str(int(time.time() * 1000) % 10 ** 7)


def queues():
    return [QueueState('dept', None, quota=-1, limit=-1, leaf=False),
            QueueState('a', 'dept', quota=1, limit=-1, weight=2),
            QueueState('b', 'dept', quota=1, limit=-1, weight=1)]


def gpus(n=2, sharing='fraction'):
    return [GpuState(f'n{i // 2}:{i % 2}', f'n{i // 2}', 'p', 'a100-80-pcie', sharing) for i in range(n)]


def kinds(decision):
    return [(a['kind'], a['workload']) for a in decision.actions]


# ------------------------------------------------------------------------------------------- one golden case per action

def test_allocate_within_quota_shows_the_sum():
    d = schedule(queues(), gpus(), [], [Request('x', 'a')])
    assert kinds(d) == [('allocate', 'x')]
    assert d.actions[0]['quota'] == [{'queue': 'a', 'used': 0.0, 'need': 1.0, 'after': 1.0, 'quota': 1, 'within': True}]
    assert '0 used + 1 asked = 1 ≤ quota 1' in d.actions[0]['message']


def test_backfill_borrows_idle_gpu_beyond_quota():
    d = schedule(queues(), gpus(), [Running('r', 'a', 'whole', [('n0:0', None)])], [Request('x', 'a', preemptible=True)])
    assert kinds(d) == [('backfill', 'x')]
    assert d.actions[0]['borrowed'] == 1.0 and 'above its guaranteed 1' in d.actions[0]['message']


def test_consolidate_packs_onto_a_busy_node_and_keeps_a_node_free():
    d = schedule(queues(), gpus(4), [Running('r', 'b', 'fraction-0.5', [('n0:0', None)])], [Request('x', 'a')])
    assert kinds(d) == [('allocate', 'x'), ('consolidate', 'x')]
    assert d.placements['x'] == [('n0:1', None)]
    assert d.actions[1]['node'] == 'n0' and d.actions[1]['kept_free'] == 'n1'


def test_consolidate_shares_a_partly_used_gpu():
    d = schedule(queues(), gpus(2), [Running('r', 'b', 'fraction-0.5', [('n0:0', None)])], [Request('x', 'a', profile='fraction-0.5')])
    assert d.placements['x'] == [('n0:0', None)]
    assert d.actions[-1]['kind'] == 'consolidate' and d.actions[-1]['gpu_used_before'] == 0.5 and d.actions[-1]['kept_free'] == 'n0:1'


def test_reclaim_takes_back_a_borrowed_gpu_with_the_numbers():
    running = [Running('r1', 'a', 'whole', [('n0:0', None)], started_at=1),
               Running('r2', 'a', 'whole', [('n0:1', None)], started_at=2, over_quota=True)]
    d = schedule(queues(), gpus(), running, [Request('x', 'b', preemptible=False)], now=1000)
    assert kinds(d) == [('reclaim', 'r2'), ('allocate', 'x')]
    victim = d.actions[0]
    assert (victim['queue_used'], victim['queue_quota'], victim['borrowing'], victim['by']) == (2.0, 1, 1.0, 'x')
    assert 'held 2 GPU with 1 guaranteed (borrowing 1)' in victim['message']


def test_preempt_inside_a_queue_by_priority():
    running = [Running('low', 'a', 'whole', [('n0:0', None)], priority=50, started_at=1)]
    d = schedule(queues(), gpus(1), running, [Request('hi', 'a', priority=80, preemptible=False)], now=1000)
    assert kinds(d) == [('preempt', 'low'), ('allocate', 'hi')]
    assert (d.actions[0]['priority'], d.actions[0]['by_priority']) == (50, 80)
    assert '(1 + 1 > 1)' in d.actions[0]['message']


def test_wait_carries_the_pending_reason():
    d = schedule(queues(), gpus(1), [Running('r', 'b', 'whole', [('n0:0', None)])], [Request('x', 'a', preemptible=True)], now=0)
    assert kinds(d) == [('wait', 'x')] and d.actions[0]['code'] == d.pending['x']['code']


def test_protected_new_work_is_not_reclaimed():
    running = [Running('r2', 'a', 'whole', [('n0:0', None)], started_at=990, protected_until=1290, over_quota=True),
               Running('r1', 'a', 'whole', [('n0:1', None)], started_at=980, protected_until=1280)]
    d = schedule(queues(), gpus(), running, [Request('x', 'b')], now=1000)
    assert kinds(d) == [('wait', 'x')]


# ------------------------------------------------------------------------------------------- fair share

def test_fair_share_splits_spare_gpus_by_weight():
    shares, steps = fairshare.divide([{'name': 'a', 'quota': 1, 'limit': -1, 'weight': 2, 'demand': 4},
                                      {'name': 'b', 'quota': 2, 'limit': -1, 'weight': 1, 'demand': 4}], 4)
    assert shares == {'a': 1.667, 'b': 2.333}  # 1 + 1 x 2/3 and 2 + 1 x 1/3
    assert steps[0]['total_deserved'] == 3 and steps[1]['lines'][0]['offer'] == 0.667


def test_fair_share_respects_limits_and_demand_and_redistributes():
    shares, steps = fairshare.divide([{'name': 'a', 'quota': 0, 'limit': 1, 'weight': 3, 'demand': 5},
                                      {'name': 'b', 'quota': 0, 'limit': -1, 'weight': 1, 'demand': 5}], 4)
    assert shares == {'a': 1.0, 'b': 3.0}  # a capped at its limit; b takes the rest in round 2
    assert steps[1]['lines'][0]['capped'] and steps[2]['step'] == 'round 2'


def test_fair_share_scales_guarantees_down_when_oversubscribed():
    shares, steps = fairshare.divide([{'name': 'a', 'quota': 3, 'limit': -1, 'weight': 1, 'demand': 3},
                                      {'name': 'b', 'quota': 3, 'limit': -1, 'weight': 1, 'demand': 3}], 4)
    assert shares == {'a': 2.0, 'b': 2.0} and steps[0]['scale'] == 0.667


def test_fair_share_leaves_unwanted_gpus_idle():
    shares, steps = fairshare.divide([{'name': 'a', 'quota': 1, 'limit': -1, 'weight': 1, 'demand': 1}], 3)
    assert shares == {'a': 1.0} and steps[-1]['step'] == 'idle' and steps[-1]['remaining'] == 2


# ------------------------------------------------------------------------------------------- preloaded scenario

def test_demo_scenario_borrow_then_reclaim_golden():
    demo = kai_demo.run()
    assert demo['provenance'] == 'simulated'
    c1, c2, c3 = demo['cycles']
    assert [(a['kind'], a['workload']) for a in c1['actions']] == [
        ('allocate', 'nf1'), ('allocate', 'v1'), ('consolidate', 'v1'), ('allocate', 'v2'), ('backfill', 'v3')]
    assert [(a['kind'], a['workload']) for a in c2['actions']] == [('reclaim', 'v3'), ('allocate', 'n2')]
    assert [(a['kind'], a['workload']) for a in c3['actions']] == [
        ('allocate', 'nf2'), ('preempt', 'v2'), ('allocate', 'v4'), ('wait', 'v3')]
    vision = c1['before']['children'][0]['children'][1]
    assert (vision['name'], vision['deserved'], vision['fair_share']) == ('proj-vision', 2.0, 3.0)
    after = {q['name']: q for q in c2['after']['children'][0]['children']}
    assert (after['proj-vision']['allocated'], after['proj-vision']['borrowed'], after['proj-nlp']['allocated']) == (2.0, 0.0, 1.5)
    assert c3['waiting'] == ['v3', 'v2']


# ------------------------------------------------------------------------------------------- cycle log

def test_cycle_log_folds_repeated_waits():
    cyclelog.clear('org-x')
    wait = [{'kind': 'wait', 'workload': 'w1', 'code': 'NO_CAPACITY', 'message': 'busy'}]
    cyclelog.record('org-x', 1, wait)
    cyclelog.record('org-x', 2, wait)
    cyclelog.record('org-x', 3, [{'kind': 'allocate', 'workload': 'w1', 'message': 'placed'}])
    log = cyclelog.recent('org-x')
    assert [c['counts'] for c in log] == [{'allocate': 1}, {'wait': 1}]
    assert log[1]['repeats'] == 2 and log[1]['last_at'] == 2
    assert cyclelog.record('org-x', 4, []) is None


# ------------------------------------------------------------------------------------------- API

@pytest.fixture(scope='module')
def admin():
    with TestClient(app) as client:
        r = client.post('/api/v2/auth/login', json={'username': 'admin', 'password': os.environ['PACT_ADMIN_PASSWORD']})
        assert r.status_code == 200, r.text
        yield client


def test_api_queue_tree_cycle_log_and_demo(admin):
    pool = f'kai{SUFFIX}'
    dept = admin.post('/api/v2/departments', json={'slug': f'kd{SUFFIX}', 'name': 'KAI dept'}).json()
    project = admin.post('/api/v2/projects', json={'department_id': dept['id'], 'slug': f'kp{SUFFIX}', 'name': 'KAI proj', 'quota': 1,
                                                   'weight': 2}).json()
    assert admin.post(f'/api/v2/credits/projects/{project["id"]}/fund', json={'credits': 100}).status_code == 200
    assert admin.post('/api/v2/nodes/simulated', json={'node_id': f'ksim{SUFFIX}', 'pool': pool, 'count': 2}).status_code == 200
    for _ in range(2):
        r = admin.post('/api/v2/workloads', json={'project_id': project['id'], 'template': 'gemm-burn', 'pool': pool, 'max_hours': 1})
        assert r.status_code == 200, r.text
    assert admin.post('/api/v2/controller/tick').status_code == 200
    cycles = admin.get('/api/v2/scheduler/cycles').json()['cycles']
    acted = [a['kind'] for c in cycles for a in c['actions'] if a['queue'] == f'proj-kp{SUFFIX}']
    assert 'allocate' in acted and 'backfill' in acted  # one GPU within quota 1, the second borrowed
    tree = admin.get('/api/v2/scheduler/queues').json()
    assert tree['gpus_by_provenance'].get('simulated', 0) >= 2
    depts = {d['name']: d for d in tree['tree']['children']}
    proj = next(p for p in depts[f'dept-kd{SUFFIX}']['children'] if p['name'] == f'proj-kp{SUFFIX}')
    assert (proj['quota'], proj['weight'], proj['allocated'], proj['borrowed']) == (1, 2, 2.0, 1.0)
    demo = admin.get('/api/v2/scheduler/demo').json()
    assert len(demo['cycles']) == 3 and demo['provenance'] == 'simulated'
