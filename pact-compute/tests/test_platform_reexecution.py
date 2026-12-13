import json
import pytest
from pact.platform import verification
from pact.platform.workloads import sdk


def result(values, digest='a' * 64):
    return {'summary': values, 'digest': digest}


@pytest.mark.parametrize('a,b,status', [
    (result([1.0]), result([1.0]), 'identical'),
    (result([1.0]), result([1.0001], 'b' * 64), 'equivalent'),
    (result([1.0]), result([2.0], 'b' * 64), 'mismatch'),
    (None, result([1.0]), 'incomplete'),
    (result([float('nan')]), result([1.0]), 'incomplete'),
    (result([]), result([]), 'incomplete'),
    (result([1.0]), result([2.0]), 'mismatch'),
])
def test_compare_results(a, b, status):
    assert verification.compare_results(a, b)['status'] == status


def test_result_emission_and_seed(capsys, monkeypatch):
    monkeypatch.setenv('PACT_WORKLOAD_ID', 'original-job')
    assert sdk.seed({}) == sdk.seed({})
    assert sdk.seed({'seed': 123}) == 123
    sdk.result('a' * 64, [1.0, 2.0], seed=123)
    data = json.loads(capsys.readouterr().out)
    assert data['pact'] == 'result' and data['summary'] == [1.0, 2.0]
    assert data['seed'] == 123


def test_executor_signs_and_reports_result(tmp_path):
    from types import SimpleNamespace
    from pact.platform.agent.executor import Task
    task = Task({'id': 'job', 'fence': 3}, tmp_path, lambda digest: 'signature')
    payload = {'pact': 'result', 'digest': 'a' * 64, 'summary': [1.0], 'at': 10}
    task.process = SimpleNamespace(stdout=[json.dumps(payload)], poll=lambda: 0)
    task._read()
    report = task.report()
    assert report['result']['summary'] == [1.0]
    assert report['receipts'][0]['payload']['result'] == report['result']
    assert report['receipts'][0]['payload']['workload'] == 'job'
    assert report['receipts'][0]['payload']['fence'] == 3


from test_platform_allocation import world  # noqa: E402,F401


def test_sampled_run_excludes_producer_and_is_free(world):
    import time
    from pact.db import session
    from pact.platform import allocation, reexecution, metering
    from pact.platform.models import Workload
    with session(write=True) as db:
        original = allocation.submit(db, world['asha'], world['vision'], 'gemm-burn', pool=world['rpool'])
        original.placement = [{'node_id': world['real'], 'gpu_id': world['real'] + ':0', 'units': 1}]
        original.status = 'succeeded'
        original.verification = {'result': result([1.0])}
        reexecution.completed(db, original, base=1.0)
        rerun = db.get(Workload, original.verification['reexecution']['workload_id'])
        assert rerun.kind == 'verification' and rerun.hold_cents == 0
        assert rerun.spec['exclude_nodes'] == [world['real']]
        assert rerun.spec['params'] == original.spec['params']
        requests = allocation.build_state(db, original.org_id, time.time())[3]
        assert next(r for r in requests if r.id == rerun.id).exclude_nodes == frozenset([world['real']])
        assert metering.hold_amount(db, rerun) == 0
        rerun.started_at = rerun.metered_until = time.time() - 30
        rerun.placement = original.placement
        rows = metering.meter(db, rerun, samples_for=lambda *_: [])
        assert rows and all(r.cost_millicents == 0 and not r.charged for r in rows)
        assert rerun.charged_cents == 0 and rerun.disputed_cents == 0
        rerun.status = 'pending'
        rerun.placement = []
        reexecution.expire(db, original.org_id, rerun.created_at + 86401)
        assert original.verification['reexecution']['status'] == 'skipped'
        assert rerun.status == 'expired'
        metering.release_hold(db, original)


def test_user_cannot_request_free_verification(world):
    from pact.db import session
    from pact.platform import allocation
    with session(write=True) as db, pytest.raises(allocation.AllocationError):
        allocation.submit(db, world['asha'], world['vision'], 'gemm-burn', kind='verification')


@pytest.mark.parametrize('different', [False, True])
def test_two_signed_agents_over_http(world, monkeypatch, different):
    import time
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from pact.api import app
    from pact.db import session
    from pact.platform import allocation, inventory, settings
    from pact.platform.models import Workload, Gpu, Dispute

    get = settings.get
    monkeypatch.setattr(settings, 'get', lambda db, org, section: {**get(db, org, section), 'reexecution_base_rate': 1.0}
                        if section == 'verification' else get(db, org, section))
    pool = 'l6-' + str(time.time_ns())
    keys = [Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()]
    tokens, nodes = [], []
    with session(write=True) as db:
        for i, key in enumerate(keys):
            node, token = inventory.create_enrollment(db, world['admin'], pool + str(i), 'L6 test', pool)
            pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
            node, token = inventory.enroll(db, token, {'gpus': [{'index': 0, 'name': 'NVIDIA GeForce RTX 4050 Laptop GPU', 'memory_mib': 6144}]}, pem)
            node.lifecycle, node.last_seen = 'ready', time.time()
            tokens.append(token); nodes.append(node.id)
        original = allocation.submit(db, world['asha'], world['vision'], 'gemm-burn', pool=pool)
        allocation.tick(db, original.org_id)
        wid, fence = original.id, original.fence
        producer = nodes.index(original.placement[0]['node_id'])
    client = TestClient(app)

    def report(index, job, fence, values, stale=False):
        payload = {'workload': job, 'fence': fence, 'result': result(values, sdk.summary_digest(values)), 'at': time.time()}
        digest = verification.receipt_hash('0' * 64, payload)
        receipt = {'payload': payload, 'prev_hash': '0' * 64, 'hash': digest, 'signature': keys[index].sign(digest.encode()).hex()}
        response = client.post('/api/v2/agent/sync', headers={'Authorization': 'Bearer ' + tokens[index]},
                               json={'workloads': [{'id': job, 'fence': fence - 1 if stale else fence,
                                                    'state': 'succeeded', 'receipts': [receipt]}]})
        assert response.status_code == 200, response.text
        return response.json()

    report(producer, wid, fence, [1.0], stale=True)
    with session() as db:
        assert db.get(Workload, wid).status == 'admitted'
    report(producer, wid, fence, [1.0])
    with session(write=True) as db:
        original = db.get(Workload, wid)
        assert original.verification.get('result'), original.verification
        rid = original.verification['reexecution']['workload_id']
        allocation.tick(db, original.org_id)
        rerun = db.get(Workload, rid)
        assert rerun.placement[0]['node_id'] == nodes[1 - producer]
        rfence = rerun.fence
        before = db.get(Gpu, nodes[producer] + ':0').rep_alpha
    report(1 - producer, rid, rfence, [2.0] if different else [1.0])
    report(1 - producer, rid, rfence, [2.0] if different else [1.0])  # replay must not duplicate effects
    with session() as db:
        original = db.get(Workload, wid)
        assert original.verification['reexecution']['status'] == ('mismatch' if different else 'identical')
        gpu = db.get(Gpu, nodes[producer] + ':0')
        assert gpu.rep_alpha == before if different else gpu.rep_alpha > before
        disputes = list(db.scalars(select(Dispute).where(Dispute.workload_id == wid)))
        assert len(disputes) == (1 if different else 0)
        assert db.get(Workload, rid).charged_cents == 0
    client.close()
