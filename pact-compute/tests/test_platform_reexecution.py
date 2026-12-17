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


def _real_node(db, admin, pool, name):
    """A ready real node in `pool` (no agent; tests drive placement directly)."""
    import time
    from pact.platform import inventory
    node, token = inventory.create_enrollment(db, admin, name, name, pool)
    node, _ = inventory.enroll(db, token, {'gpus': [{'index': 0, 'name': 'NVIDIA GeForce RTX 4050 Laptop GPU', 'memory_mib': 6144}]})
    node.lifecycle, node.last_seen = 'ready', time.time()
    return node


def _charged_original(db, world, pool, charged_mc=120_000, unverified_mc=0):
    """A finished gemm-burn on the world's real node with signed result [1.0] and charged GPU time."""
    import time
    from pact.platform import allocation, metering
    from pact.platform.models import MeterInterval
    original = allocation.submit(db, world['asha'], world['vision'], 'gemm-burn', pool=pool)
    original.placement = [{'node_id': world['real'], 'gpu_id': world['real'] + ':0', 'units': 1}]
    start = time.time() - 100
    for i, (mc, charged) in enumerate([(charged_mc, True), (unverified_mc, False)]):
        if mc:
            db.add(MeterInterval(workload_id=original.id, org_id=original.org_id, project_id=original.project_id,
                                 member_id=original.member_id, start=start + 10 * i, end=start + 10 * i + 10, gpu_units=1,
                                 rate_cents_hour=1, cost_millicents=mc, status='verified' if charged else 'suspect', charged=charged))
    db.flush()
    metering.settle_incremental(db, original)
    original.status = 'succeeded'
    original.verification = {**original.verification, 'result': result([1.0])}
    metering.release_hold(db, original)
    return original


def _rerun_finishes(db, run, node_id, values):
    from pact.platform import reexecution
    run.placement = [{'node_id': node_id, 'gpu_id': node_id + ':0', 'units': 1}]
    run.status = 'succeeded'
    run.verification = {**run.verification, 'result': result(values)}
    reexecution.completed(db, run)


def test_l6_dispute_is_separate_and_waiving_it_refunds_the_researcher(world):
    from sqlalchemy import select
    from pact.db import session
    from pact.platform import metering, reexecution
    from pact.platform.models import Dispute, Node, Workload
    with session(write=True) as db:
        original = _charged_original(db, world, world['rpool'], charged_mc=120_000, unverified_mc=5_000)
        assert original.charged_cents == 120 and original.disputed_cents == 5
        wallet = metering.project_wallet(db, original.org_id, original.project_id)
        producer = metering.producer_wallet(db, db.get(Node, world['real']))
        balance, earned = wallet.balance, producer.balance
        reexecution.completed(db, original, base=1.0)
        run = db.get(Workload, original.verification['reexecution']['workload_id'])
        _rerun_finishes(db, run, world['sim'], [2.0])  # no third real node in this pool: dispute, nobody blamed
        assert original.verification['reexecution']['status'] == 'mismatch'
        disputes = {d.reason[:3]: d for d in db.scalars(select(Dispute).where(Dispute.workload_id == original.id))}
        assert set(disputes) == {'L6:', 'GPU'}  # L6 dispute does not swallow the unverified-time dispute
        l6, unverified = disputes['L6:'], disputes['GPU']
        assert l6.cents == 120 and unverified.cents == 5
        metering.settle_incremental(db, original)  # a later settlement must not overwrite the L6 amount
        assert l6.cents == 120 and unverified.cents == 5
        metering.resolve_dispute(db, world['admin'], l6.id, 'waive')
        assert l6.status == 'waived'
        assert wallet.balance == balance + 120  # the researcher gets the disputed credits back
        assert producer.balance < earned  # and the producer's payout for them is reversed
        assert metering.reconcile(db, original.org_id)['ok']
        assert unverified.status == 'open'
        with pytest.raises(metering.BudgetError):
            metering.resolve_dispute(db, world['admin'], l6.id, 'waive')  # resolving twice refunds once


def test_l6_dispute_charge_keeps_the_payment(world):
    from sqlalchemy import select
    from pact.db import session
    from pact.platform import metering, reexecution
    from pact.platform.models import Dispute, Workload
    with session(write=True) as db:
        original = _charged_original(db, world, world['rpool'])
        wallet = metering.project_wallet(db, original.org_id, original.project_id)
        reexecution.completed(db, original, base=1.0)
        _rerun_finishes(db, db.get(Workload, original.verification['reexecution']['workload_id']), world['sim'], [2.0])
        balance = wallet.balance
        dispute = db.scalar(select(Dispute).where(Dispute.workload_id == original.id, Dispute.status == 'open'))
        metering.resolve_dispute(db, world['admin'], dispute.id, 'charge')
        assert dispute.status == 'charged' and wallet.balance == balance
        assert original.charged_cents == 120 and metering.reconcile(db, original.org_id)['ok']


@pytest.mark.parametrize('third_agrees_with', ['original', 'first_rerun'])
@pytest.mark.parametrize('pooled', [True, False])
def test_third_node_tie_break(world, third_agrees_with, pooled):
    import time
    from sqlalchemy import select
    from pact.db import session
    from pact.platform import reexecution
    from pact.platform.models import Dispute, Gpu, Workload
    with session(write=True) as db:
        pool = world['rpool']
        second = _real_node(db, world['admin'], pool, f'l6b{time.time_ns() % 10 ** 9}')
        third = _real_node(db, world['admin'], pool, f'l6c{time.time_ns() % 10 ** 9}')
        original = _charged_original(db, world, pool)
        if not pooled:  # a workload submitted without a pool may land anywhere; the tie-break must still find a node
            original.spec = {**original.spec, 'pool': None}
        producer = db.get(Gpu, world['real'] + ':0')
        alpha, beta = producer.rep_alpha, producer.rep_beta
        reexecution.completed(db, original, base=1.0)
        _rerun_finishes(db, db.get(Workload, original.verification['reexecution']['workload_id']), second.id, [2.0])
        state = original.verification['reexecution']
        assert state['status'] == 'pending' and state['blame_assigned'] is False
        tie = db.get(Workload, state['workload_id'])
        assert set(tie.spec['exclude_nodes']) == {world['real'], second.id}
        _rerun_finishes(db, tie, third.id, [1.0] if third_agrees_with == 'original' else [2.0])
        state = original.verification['reexecution']
        dispute = db.scalar(select(Dispute).where(Dispute.workload_id == original.id, Dispute.reason.like('L6:%')))
        if third_agrees_with == 'original':
            assert state['majority'] == 'original' and producer.rep_alpha > alpha
            assert db.get(Gpu, second.id + ':0').rep_beta > 1  # the dissenting re-executor loses trust
            assert dispute.status == 'charged' and dispute.resolved_by == 'L6 majority'  # the producer is cleared
            assert 'reexecution_finding' not in original.verification
            first = db.get(Workload, state['first_run'])
            assert first.verification['reexecution_finding']['subject'] == f'node {second.id}'
        else:
            assert state['majority'] == 'reexecutors' and producer.rep_beta > beta
            assert dispute.status == 'open'  # an admin decides whether to refund
            assert original.verification['reexecution_finding']['kind'] == 'reexecution_mismatch'

def test_pinning_is_enforced_and_does_not_follow_l6(world):
    import time
    from pact.db import session
    from pact.platform import allocation, reexecution
    with session(write=True) as db:
        args = (db, world['asha'], world['vision'], 'gemm-burn')
        pin = world['real']
        pool = world['rpool']
        for fn in (allocation.estimate, allocation.submit):
            with pytest.raises(allocation.AllocationError):
                fn(*args, pool=pool, node_id='missing')
            with pytest.raises(allocation.AllocationError):
                fn(*args, pool='wrong', node_id=pin)
        job = allocation.submit(*args, pool=pool, node_id=pin)
        job.provenance = 'real'
        replay = reexecution._create(db, job, {pin})
        assert 'node_id' not in replay.spec
        _, _, _, pending, nodes = allocation.build_state(db, job.org_id, time.time())
        requests = {r.id: r for r in pending}
        from pact.platform.scheduler import Cluster, GpuState
        cluster = Cluster([], [])
        local = GpuState('a', pin, pool, None, labels={'provenance': 'real'})
        other = GpuState('b', 'other', pool, None, labels={'provenance': 'real'})
        assert cluster.fits(local, requests[job.id])
        assert not cluster.fits(other, requests[job.id])
        assert not cluster.fits(local, requests[replay.id])
        assert cluster.fits(other, requests[replay.id])
        other.labels['provenance'] = 'simulated'
        assert not cluster.fits(other, requests[replay.id])
        assert pin in requests[replay.id].exclude_nodes
        db.rollback()


def test_embedding_summary_cannot_replace_small_norms_with_zeros():
    from pact.platform.verification import compare_results
    real = result([1e-8] * 64 + [0.95] * 8)
    fake = result([0.0] * 64 + [0.95] * 8)
    assert compare_results(real, fake)['status'] == 'mismatch'


def test_targeted_l6_is_admin_only_and_does_not_pin_tiebreak(world):
    import time
    from pact.db import session
    from pact.platform import allocation, reexecution
    from pact.platform.models import Workload
    with session(write=True) as db:
        pool = world['rpool']
        second = _real_node(db, world['admin'], pool, f'target{time.time_ns() % 10**9}')
        kwargs = dict(pool=pool, node_id=world['real'], verify_on=second.id)
        with pytest.raises(allocation.AllocationError):
            allocation.submit(db, world['asha'], world['vision'], 'gemm-burn', **kwargs)
        original = allocation.submit(db, world['admin'], world['vision'], 'gemm-burn', **kwargs)
        original.placement = [{'node_id': world['real'], 'gpu_id': world['real'] + ':0', 'units': 1}]
        original.status = 'succeeded'
        original.provenance = 'real'
        original.verification = {'result': result([1.0])}
        reexecution.completed(db, original, base=0)
        rerun = db.get(Workload, original.verification['reexecution']['workload_id'])
        assert rerun.spec['node_id'] == second.id and 'verify_on' not in rerun.spec
        tie = reexecution._create(db, original, {world['real'], second.id})
        assert 'node_id' not in tie.spec
        db.rollback()
