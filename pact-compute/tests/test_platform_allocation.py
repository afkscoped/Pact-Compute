"""Allocation service end to end on a fresh SQLite database: org tree, grants with calendar conflicts, credits,
scheduling with KAI semantics, the agent protocol with fencing, verified metering, payouts and budgets."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-platform-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from sqlalchemy import select  # noqa: E402

from pact import security  # noqa: E402
from pact.db import Base, LedgerEntry, Member, engine, session  # noqa: E402
from pact.platform import allocation, audit_chain, identity, inventory, metering, models, monitoring, orgtree  # noqa: E402,F401
from pact.platform.models import Budget, Dispute, MeterInterval, Workload  # noqa: E402

ORG = security.ORG_ID


@pytest.fixture(scope='module')
def world():
    Base.metadata.create_all(engine)
    security.bootstrap()
    inventory.HUB.clear()
    suffix = str(int(time.time() * 1000) % 10 ** 8)
    with session(write=True) as db:
        admin_row = db.scalar(select(Member).where(Member.username == 'admin'))
        admin = identity.Principal(admin_row.id, 'admin', ORG, 'admin')
        dept = orgtree.create_department(db, admin, f'cs{suffix}', 'Computer Science')
        asha, _ = identity.create_user(db, admin, f'asha{suffix}', 'consumer', 'Asha')
        ravi, _ = identity.create_user(db, admin, f'ravi{suffix}', 'consumer', 'Ravi')
        owner, _ = identity.create_user(db, admin, f'owner{suffix}', 'producer', 'Node Owner')
        vision = orgtree.create_project(db, admin, dept.id, f'vis{suffix}', 'Vision', quota=1, limit=-1, lead_member_id=asha.id)
        nlp = orgtree.create_project(db, admin, dept.id, f'nlp{suffix}', 'NLP', quota=1, limit=-1, lead_member_id=ravi.id)
        pool = f'pool{suffix}'
        rpool = f'real{suffix}'
        sim = inventory.create_simulated_node(db, admin, f'sim{suffix}', pool, 'a100-80-pcie', count=3, sharing='fraction')
        node, token = inventory.create_enrollment(db, admin, f'real{suffix}', 'Laptop', rpool, owner_member_id=owner.id)
        node, node_token = inventory.enroll(db, token, {'os': 'Windows 11', 'gpus': [{'index': 0, 'name': 'NVIDIA GeForce RTX 4050 Laptop GPU',
                                                                                      'memory_mib': 6141, 'compute_capability': '8.9'}]})
        allocation.apply_passport(db, node, [{'index': 0, 'measured': True, 'fp32_tflops': 9.0, 'mem_bandwidth_gbs': 170}])
        for project in (vision, nlp):
            metering.fund_project(db, admin, project.id, 50_000)
        ids = {'admin': admin, 'asha': identity.Principal(asha.id, asha.username, ORG, 'consumer'),
               'ravi': identity.Principal(ravi.id, ravi.username, ORG, 'consumer'), 'owner_id': owner.id, 'vision': vision.id, 'nlp': nlp.id,
               'pool': pool, 'rpool': rpool, 'sim': sim.id, 'real': node.id, 'node_token': node_token}
    yield ids
    with session(write=True) as db:
        for w in db.scalars(select(Workload).where(Workload.status.notin_(allocation.FINAL))):
            w.status = 'cancelled'


def test_passport_moves_node_to_ready_with_measured_factor(world):
    with session() as db:
        node = db.get(models.Node, world['real'])
        gpu = db.get(models.Gpu, world['real'] + ':0')
        assert node.lifecycle == 'ready' and gpu.catalog_id == 'rtx-4050-laptop'
        assert gpu.passport['check']['status'] == 'ok' and gpu.perf_factor > 1.0


def test_grant_calendar_conflict(world):
    now = time.time()
    with session(write=True) as db:
        admin = world['admin']
        g1 = allocation.create_grant(db, admin, world['vision'], world['pool'], 'whole', 2, now + 3600, now + 7200)
        with pytest.raises(allocation.AllocationError) as error:
            allocation.create_grant(db, admin, world['nlp'], world['pool'], 'whole', 2, now + 5400, now + 9000)
        assert error.value.code == 'grant_conflict' and error.value.details['reserved'] == 2
        ok = allocation.create_grant(db, admin, world['nlp'], world['pool'], 'whole', 1, now + 5400, now + 9000)
        assert ok.status == 'scheduled'
        allocation.revoke_grant(db, admin, g1.id)
        allocation.revoke_grant(db, admin, ok.id)


def test_submit_schedule_run_meter_and_pay(world):
    with session(write=True) as db:
        w = allocation.submit(db, world['asha'], world['vision'], 'resnet50-train', name='rn50', profile='whole', pool=world['rpool'], max_seconds=3600)
        assert w.hold_cents > 0
        wid = w.id
    with session(write=True) as db:
        allocation.agent_sync(db, inventory.node_for_token(db, world['node_token']), {})  # node is online
        allocation.tick(db, ORG)
        w = db.get(Workload, wid)
        assert w.status == 'admitted' and len(w.placement) == 1, w.pending_reason
        assert w.placement[0]['node_id'] == world['real'] and w.provenance == 'real'
        fence = w.fence
    t0 = time.time()
    with session(write=True) as db:
        node = inventory.node_for_token(db, world['node_token'])
        reply = allocation.agent_sync(db, node, {'telemetry': [], 'workloads': []}, t0)
        assert reply['commands'][0]['type'] == 'start' and reply['commands'][0]['workload']['fence'] == fence
        allocation.agent_sync(db, node, {'workloads': [{'id': wid, 'fence': fence, 'state': 'running', 'started_at': t0}]}, t0)
        stale = allocation.agent_sync(db, node, {'workloads': [{'id': wid, 'fence': fence - 1, 'state': 'running'}]}, t0)
        assert any(c['type'] == 'stop' and 'stale' in c['reason'] for c in stale['commands'])
    samples = [{'index': 0, 'at': t0 + i, 'util': 94 + i % 4, 'power_w': 70 + i % 6, 'temp_c': 66 + i % 3, 'sm_clock_mhz': 2300,
                'mem_used_mib': 4200 + i, 'energy_mj': 72000 * i} for i in range(65)]
    with session(write=True) as db:
        node = inventory.node_for_token(db, world['node_token'])
        allocation.agent_sync(db, node, {'telemetry': samples, 'workloads': [{'id': wid, 'fence': fence, 'state': 'running',
                                                                                  'progress': {'step': 100, 'images_per_s': 410}}]}, t0 + 64)
        rows = metering.meter(db, db.get(Workload, wid), t0 + 60, samples_for=allocation._samples_for(db))
        assert len(rows) == 6 and all(r.status == 'verified' for r in rows)
        allocation.agent_sync(db, node, {'workloads': [{'id': wid, 'fence': fence, 'state': 'succeeded'}]}, t0 + 65)
    with session() as db:
        w = db.get(Workload, wid)
        assert w.status == 'succeeded' and w.progress['images_per_s'] == 410
        payouts = list(db.scalars(select(LedgerEntry).where(LedgerEntry.ref_id == wid, LedgerEntry.kind == 'payout')))
        assert sum(p.amount for p in payouts) == w.charged_cents
        assert metering.reconcile(db, ORG)['ok']
        assert audit_chain.verify(db)['ok']


def test_unverified_time_is_disputed_not_charged(world):
    with session(write=True) as db:
        w = allocation.submit(db, world['ravi'], world['nlp'], 'gemm-burn', profile='fraction-0.5', pool=world['pool'], max_seconds=600)
        wid = w.id
        allocation.tick(db, ORG)
        w = db.get(Workload, wid)
        assert w.status == 'admitted', w.pending_reason
        w.status, w.started_at, w.metered_until = 'running', time.time() - 40, time.time() - 40
        rows = metering.meter(db, w, time.time(), samples_for=lambda *_: [])
        assert rows and all(r.status == 'unverified' and not r.charged for r in rows)
        assert w.charged_cents == 0
        assert db.scalar(select(Dispute).where(Dispute.workload_id == wid)) is not None
        allocation.cancel(db, world['ravi'], wid)


def test_quota_borrowing_and_reclaim(world):
    """Vision borrows idle capacity over its quota; when NLP submits within its own quota, the borrower is preempted."""
    with session(write=True) as db:
        a = [allocation.submit(db, world['asha'], world['vision'], 'gemm-burn', name=f'b{i}', profile='whole', pool=world['pool'], max_seconds=3600,
                                 params={'sim_seconds': 10 ** 6}).id for i in range(3)]
        allocation.tick(db, ORG)
        placed = [db.get(Workload, i) for i in a]
        assert sum(1 for w in placed if w.status == 'admitted') == 3
        assert sum(1 for w in placed if w.over_quota) >= 2
        for w in placed:
            w.status, w.started_at, w.metered_until = 'running', time.time() - 600, time.time() - 600
    with session(write=True) as db:
        n = allocation.submit(db, world['ravi'], world['nlp'], 'gemm-burn', name='mine', profile='whole', pool=world['pool'], max_seconds=3600)
        allocation.tick(db, ORG)
        preempting = [db.get(Workload, i) for i in a if db.get(Workload, i).status == 'preempting']
        assert len(preempting) == 1 and preempting[0].over_quota
        mine = db.get(Workload, n.id)
        assert mine.status == 'pending' and mine.pending_reason['code'] == 'WAITING_FOR_RECLAIM'
    with session(write=True) as db:
        allocation.tick(db, ORG)  # the simulated node completes the checkpoint-and-stop; the freed GPU is bound
        assert db.get(Workload, preempting[0].id).status == 'pending'
        assert db.get(Workload, n.id).status == 'admitted' and not db.get(Workload, n.id).over_quota
        for w in [db.get(Workload, i) for i in a] + [db.get(Workload, n.id)]:
            allocation.cancel(db, world['admin'], w.id)


def test_budget_blocks_submission(world):
    with session(write=True) as db:
        db.add(Budget(org_id=ORG, scope_type='member', scope_id=world['ravi'].id, period='month', limit_cents=1, hard_action='block'))
        db.flush()
        with pytest.raises(allocation.AllocationError) as error:
            allocation.submit(db, world['ravi'], world['nlp'], 'resnet50-train', max_seconds=3600)
        assert error.value.code == 'budget_exceeded'
        for b in db.scalars(select(Budget).where(Budget.scope_id == world['ravi'].id)):
            db.delete(b)


def test_monitoring_soft_hard_and_drain(world):
    now = time.time()
    with session(write=True) as db:
        node = db.get(models.Node, world['real'])
        node.last_seen = now
        gpu = db.get(models.Gpu, world['real'] + ':0')
        gpu.last_metrics = {'temp_c': 60, 'xid': 79, 'power_w': 40}
        monitoring.evaluate_node(db, node, now)
        assert db.get(models.Gpu, gpu.id).health == 'failed'
        check = db.scalar(select(models.Check).where(models.Check.host == node.id, models.Check.service == 'gpu0/xid'))
        assert check.state == 'CRITICAL' and check.state_type == 'HARD'
        gpu.health, gpu.last_metrics = 'ok', {'temp_c': 60, 'power_w': 40}
        monitoring.evaluate_node(db, node, now + 1)
