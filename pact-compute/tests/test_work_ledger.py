"""Useful-work contracts: the worked example, retries, partial batches, disputes, recovery, the production gate (T01-T04, T26)."""
import json
import os
import tempfile
import threading
import time
import uuid
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-work-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from pact import security  # noqa: E402
from pact.db import Base, LedgerEntry, Member, Wallet, engine, session  # noqa: E402
from pact.platform import allocation, identity, inventory, metering, models, orgtree, settings  # noqa: E402
from pact.platform import work_ledger as wl  # noqa: E402
from pact.platform.models import BoardWindow, MeterInterval, Project, WorkContract, WorkEvidence, Workload, WorkPosting, WorkUnit  # noqa: E402

ORG = security.ORG_ID


@pytest.fixture(scope='module')
def people():
    Base.metadata.create_all(engine)
    security.bootstrap()
    s = uuid.uuid4().hex[:8]
    with session(write=True) as db:
        row = db.scalar(select(Member).where(Member.username == 'admin'))
        admin = identity.Principal(row.id, 'admin', ORG, 'admin')
        out = {'admin': admin}
        for name, role in (('buyer', 'consumer'), ('owner', 'producer'), ('judge', 'reviewer'), ('second', 'admin')):
            m, _ = identity.create_user(db, admin, f'{name}{s}', role, name)
            out[name] = identity.Principal(m.id, m.username, ORG, role)
        dept = orgtree.create_department(db, admin, f'wd{s}', 'Work')
        out['project'] = orgtree.create_project(db, admin, dept.id, f'wp{s}', 'Work', quota=1, limit=-1, lead_member_id=out['buyer'].id)
        wl.fund(db, admin, out['project'].id, 10_000 * wl.CREDIT, s)
    return out


def contract(db, people, **terms):
    c = wl.propose(db, people['buyer'], people['project'], people['owner'].id, wl.tariff(**terms), request_id=uuid.uuid4().hex)
    for who, party in (('buyer', 'buyer'), ('owner', 'provider')):
        wl.sign(db, people[who], c.id, party, c.tariff_digest)
    return c


def good(fence, seq, start, end, **more):
    return dict(fence=fence, seq=seq, start=start, end=end, signed=True, output_ok=True, checks='passed', attribution='exclusive', **more)


def worked(db, people):
    c = contract(db, people)
    wl.begin_attempt(c, 1, 'n1')
    wl.record(db, c, good(1, 0, 0, 90))
    wl.record(db, c, dict(good(1, 1, 90, 100), output_ok=False))
    wl.end_attempt(c, 1, 'succeeded')
    return c


def legs(db, c, kind):
    return {p.account.split(':')[0]: (p.amount_mc, p.held_mc)
            for p in db.scalars(select(WorkPosting).where(WorkPosting.contract_id == c.id, WorkPosting.kind == kind))}


def posted(db, contract_id, kind):
    return db.scalar(select(func.count()).select_from(WorkPosting).where(WorkPosting.contract_id == contract_id, WorkPosting.kind == kind))


def test_worked_example_hold_close_and_refund(people):
    with session(write=True) as db:
        wallets = dict(db.execute(select(Wallet.id, Wallet.balance)).all())
        c = worked(db, people)
        assert c.hold['held_mc'] == 12 * wl.CREDIT == c.hold['available_before_mc'] - c.hold['available_after_mc']
        wl.close(db, ORG, c.id)
        assert legs(db, c, 'close') == {'project': (-900_000, -1_200_000), 'producer': (720_000, 0), 'platform': (180_000, 0)}
        assert wl.view(db, c)['released_mc'] == 300_000
        for _ in range(2):  # the second refund of the same five images changes nothing
            wl.refund(db, people['owner'], c.id, range(5), 'blurred inputs')
        assert legs(db, c, 'reversal') == {'project': (50_000, 0), 'producer': (-40_000, 0), 'platform': (-10_000, 0)}
        assert posted(db, c.id, 'reversal') == 3
        assert wl.view(db, c)['net_mc'] == {'project': -850_000, 'producer': 680_000, 'platform': 170_000}
        text = ' '.join(wl.explain(db, c))
        for part in ('12.00 credits', '90 rows accepted', '10 rows rejected', '20 rows were never produced', 'Charged 9.00', '7.20 to the provider',
                     '1.80 to the platform', 'Released 3.00', '5 rows refunded', 'No project or producer wallet changed'):
            assert part in text, (part, text)
        assert wl.reconcile(db, ORG)['ok']
        assert dict(db.execute(select(Wallet.id, Wallet.balance)).all()) == wallets  # the sandbox never reaches a wallet


def test_both_parties_sign_the_same_digest(people):
    with session(write=True) as db:
        c = wl.propose(db, people['buyer'], people['project'], people['owner'].id, wl.tariff(), request_id=uuid.uuid4().hex)
        with pytest.raises(wl.LedgerError, match='terms changed'):
            wl.sign(db, people['buyer'], c.id, 'buyer', '0' * 64)
        with pytest.raises(wl.LedgerError, match='named party'):
            wl.sign(db, people['owner'], c.id, 'buyer', c.tariff_digest)
        wl.sign(db, people['buyer'], c.id, 'buyer', c.tariff_digest)
        assert c.state == 'proposed' and c.hold is None
        with pytest.raises(wl.LedgerError, match='not active'):
            wl.begin_attempt(c, 1)
        for _ in range(2):
            wl.sign(db, people['owner'], c.id, 'provider', c.tariff_digest)
        assert c.state == 'active' and len(c.signatures) == 2 and posted(db, c.id, 'hold') == 1
        assert all(wl.attested(s, c.id, c.tariff_digest) for s in c.signatures)
        assert not wl.attested(c.signatures[0], c.id, '1' * 64)
        assert not wl.attested(dict(c.signatures[0], party='provider'), c.id, c.tariff_digest)


@pytest.mark.parametrize('bad', [dict(maximum=0), dict(price_mc=0.5), dict(provider_bps=10_001), dict(fee_mc=-1), dict(unit='watt'), dict(maximum=True)])
def test_tariff_bounds(bad):
    with pytest.raises(wl.LedgerError):
        wl.tariff(**bad)


@pytest.mark.parametrize('price,bps,fee', [(1, 3333, 0), (231, 8000, 7), (7, 9999, 1), (0, 5000, 0)])
def test_split_always_balances_and_leaves_the_residual_with_the_platform(price, bps, fee):
    t = wl.tariff(price_mc=price, provider_bps=bps, fee_mc=fee, maximum=1000)
    for units in (0, 1, 3, 999, 1000):
        buyer, provider, platform = wl.split(t, units)
        assert buyer + provider + platform == 0 and provider == units * price * bps // 10_000 and platform >= 0 and -buyer <= wl.ceiling(t)


def test_a_retry_resume_or_duplicate_never_pays_twice(people):
    with session(write=True) as db:
        c = contract(db, people)
        wl.begin_attempt(c, 1, 'n1')
        first = wl.record(db, c, good(1, 0, 0, 60))
        assert wl.record(db, c, good(1, 0, 0, 60)) is first  # the same message delivered twice
        with pytest.raises(wl.LedgerError, match='different record'):
            wl.record(db, c, good(1, 0, 0, 61))
        with pytest.raises(wl.LedgerError, match='missing before'):
            wl.record(db, c, good(1, 2, 60, 70))
        with pytest.raises(wl.LedgerError, match='backwards'):
            wl.record(db, c, good(1, 1, 50, 70))
        with pytest.raises(wl.LedgerError, match='not been confirmed stopped'):
            wl.begin_attempt(c, 2, 'n2')
        with pytest.raises(wl.LedgerError, match='still running'):
            wl.close(db, ORG, c.id)
        wl.end_attempt(c, 1, 'interrupted')
        assert wl.end_attempt(c, 1, 'succeeded')['state'] == 'interrupted'  # one terminal state per attempt
        wl.begin_attempt(c, 2, 'n2')
        with pytest.raises(wl.LedgerError, match='no longer current'):
            wl.record(db, c, good(1, 1, 60, 70))
        redo = wl.record(db, c, good(2, 0, 0, 60))
        assert (redo.accepted_units, redo.reason) == (0, 'duplicate')
        assert wl.record(db, c, good(2, 1, 60, 120)).accepted_units == 60
        wl.end_attempt(c, 2, 'succeeded')
        wl.close(db, ORG, c.id)
        assert c.settled_units == 120 and legs(db, c, 'close')['project'] == (-1_200_000, -1_200_000)


def test_unknown_evidence_waits_for_an_independent_person(people):
    with session(write=True) as db:
        c = contract(db, people)
        wl.begin_attempt(c, 1, 'n1')
        shared = wl.record(db, c, dict(good(1, 0, 0, 10), attribution='unknown'))  # register row 16: signed, but the card was shared
        wait = wl.record(db, c, dict(good(1, 1, 10, 20), checks='waiting'))
        over = wl.record(db, c, good(1, 2, 119, 130))
        assert [(r.disposition, r.reason) for r in (shared, wait, over)] == [
            ('deferred', 'unknown_attribution'), ('deferred', 'awaiting_check'), ('rejected', 'over_cap')]
        assert wl.judge(c.tariff, dict(good(1, 0, 0, 1), signed=False)) == ('rejected', 'bad_signature')
        assert wl.judge(c.tariff, dict(good(1, 0, 0, 1), checks='failed')) == ('rejected', 'bad_output')
        wl.end_attempt(c, 1, 'succeeded')
        with pytest.raises(wl.LedgerError, match='waits for review'):
            wl.close(db, ORG, c.id)
        for who in ('buyer', 'owner'):
            with pytest.raises(wl.LedgerError, match='party'):
                wl.review(db, people[who], c.id, shared.id, True, 'mine')
        with pytest.raises(wl.LedgerError, match='reason'):
            wl.review(db, people['judge'], c.id, shared.id, True, ' ')
        wl.review(db, people['judge'], c.id, shared.id, False, 'No copies were made')
        wl.review(db, people['judge'], c.id, wait.id, True, 'Replay agreed')
        assert shared.review['from'] == 'unknown_attribution' and wait.accepted_units == 10
        wl.close(db, ORG, c.id)
        assert c.settled_units == 10


def test_partial_results_need_a_contract_that_pays_for_them(people):
    with session(write=True) as db:
        c = contract(db, people, partial=False, fee_mc=5000)
        wl.begin_attempt(c, 1)
        wl.record(db, c, good(1, 0, 0, 119))
        wl.end_attempt(c, 1, 'failed')
        wl.close(db, ORG, c.id, outcome='failed')
        assert wl.view(db, c)['released_mc'] == wl.ceiling(c.tariff) and 'complete batch' in ' '.join(wl.explain(db, c))
        with pytest.raises(wl.LedgerError, match='settled sandbox'):
            wl.dispute(db, people['buyer'], c.id, [1], 'x')


@pytest.mark.parametrize('uphold', [False, True])
def test_dispute_freezes_then_dismiss_or_uphold(people, uphold):
    with session(write=True) as db:
        c = worked(db, people)
        wl.close(db, ORG, c.id)
        with pytest.raises(wl.LedgerError, match='Only a party'):
            wl.dispute(db, people['judge'], c.id, range(10), 'x')
        wl.dispute(db, people['buyer'], c.id, range(10), 'Two results disagree')
        assert legs(db, c, 'freeze') == {'producer': (0, 80_000), 'platform': (0, 20_000)}
        assert wl.reconcile(db, ORG)['ok']
        with pytest.raises(wl.LedgerError, match='party'):
            wl.resolve(db, people['owner'], c.id, False, 'fine')
        with pytest.raises(wl.LedgerError):
            wl.refund(db, people['owner'], c.id, range(3))  # frozen units are decided by the reviewer only
        wl.resolve(db, people['judge'], c.id, uphold, 'Independent replay')
        assert wl.view(db, c)['net_mc']['project'] == (-800_000 if uphold else -900_000)
        wl.dispute(db, people['buyer'], c.id, range(20, 22), 'a second question')
        wl.resolve(db, people['judge'], c.id, False, 'fine')
        assert wl.reconcile(db, ORG)['ok']


def test_fee_is_returned_only_with_the_last_unit(people):
    with session(write=True) as db:
        c = contract(db, people, maximum=3, price_mc=333, fee_mc=101, provider_bps=7777)
        wl.begin_attempt(c, 1)
        wl.record(db, c, good(1, 0, 0, 3))
        wl.end_attempt(c, 1, 'succeeded')
        wl.close(db, ORG, c.id)
        wl.refund(db, people['owner'], c.id, [0, 1])
        assert wl.view(db, c)['net_mc']['project'] == -(333 + 101)
        wl.refund(db, people['owner'], c.id, [0, 1, 2])
        assert set(wl.view(db, c)['net_mc'].values()) == {0} and wl.reconcile(db, ORG)['ok']


def test_hold_respects_balance_and_budget(people):
    with session(write=True) as db:
        with pytest.raises(wl.LedgerError, match='are available'):
            contract(db, people, maximum=100_000, price_mc=wl.CREDIT)
        db.rollback()
    with session(write=True) as db:
        db.add(models.Budget(org_id=ORG, scope_type='project', scope_id=people['project'].id, period='total', limit_cents=1, overdraft_cents=0,
                             hard_action='block', soft_thresholds=[], notified=[]))
        db.flush()
        with pytest.raises(wl.LedgerError, match='budget') as error:
            contract(db, people)
        assert error.value.status == 402
        db.rollback()
    with session() as db:
        assert wl.reconcile(db, ORG)['ok']


def test_cancel_before_and_after_signing(people):
    with session(write=True) as db:
        c = wl.propose(db, people['buyer'], people['project'], people['owner'].id, wl.tariff(), request_id=uuid.uuid4().hex)
        assert wl.propose(db, people['buyer'], people['project'], people['owner'].id, wl.tariff(), request_id=c.request_id) is c
        assert wl.cancel(db, people['buyer'], c.id).state == 'cancelled'
        c = contract(db, people)
        wl.begin_attempt(c, 1)
        wl.record(db, c, good(1, 0, 0, 7))
        wl.cancel(db, people['buyer'], c.id)
        assert (c.state, c.outcome, c.settled_units, c.attempts[0]['state']) == ('closed', 'cancelled', 7, 'cancelled')
        assert wl.view(db, c)['released_mc'] == 113 * 10_000


def test_tampering_is_found(people):
    with session(write=True) as db:
        c = worked(db, people)
        wl.close(db, ORG, c.id)
        db.scalar(select(WorkPosting).where(WorkPosting.contract_id == c.id, WorkPosting.kind == 'close')).amount_mc -= 1
        db.flush()
        found = wl.reconcile(db, ORG)
        assert not found['ok'] and {next(iter(p)) for p in found['problems']} >= {'posting', 'transaction', 'contract'}
        db.rollback()
    with session(write=True) as db:
        c = worked(db, people)
        c.tariff = {**c.tariff, 'price_mc': 1}
        db.flush()
        assert any('signed digest' in p['problem'] for p in wl.reconcile(db, ORG)['problems'])
        db.rollback()


def test_crash_before_commit_leaves_nothing_and_a_concurrent_close_posts_once(people):
    with session(write=True) as db:
        cid = worked(db, people).id
    with pytest.raises(RuntimeError):
        with session(write=True) as db:
            wl.close(db, ORG, cid)
            raise RuntimeError('power cut between debit and confirmation')
    with session() as db:
        assert db.get(WorkContract, cid).state == 'active' and posted(db, cid, 'close') == 0
    errors = []

    def go():
        try:
            with session(write=True) as db:
                wl.close(db, ORG, cid)
        except Exception as error:  # noqa: BLE001 - reported by the assertion below
            errors.append(error)
    threads = [threading.Thread(target=go) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with session() as db:
        assert not errors and posted(db, cid, 'close') == 3 and wl.reconcile(db, ORG)['ok']


REPORT = {'verdict': 'verified', 'receipts': {'ok': True}, 'process': {'status': 'ok', 'shared_gpu': False}}
RESULT = {'receipts_ok': True, 'result': {'rows': 100, 'output_sha256': 'a' * 64, 'manifest': {'inputs': 'b' * 64}, 'rejected_rows': list(range(90, 100))}}


def job(db, people, provenance='real', status='succeeded', **more):
    now = time.time()
    queue = db.scalar(select(models.Queue).where(models.Queue.org_id == ORG, models.Queue.project_id == people['project'].id))
    w = Workload(org_id=ORG, project_id=people['project'].id, member_id=people['buyer'].id, queue_id=queue.id, name='j', template='embeddings', kind='batch', priority_class='train',
                 spec={'params': {'images': 120}, 'max_seconds': 24 * 3600}, status=status, provenance=provenance, fence=1, started_at=now - 30,
                 finished_at=now if status == 'succeeded' else None, placement=[{'node_id': 'nope', 'gpu_id': 'nope:0', 'units': 1}], **more)
    db.add(w)
    db.flush()
    return w


def bound(db, people, w, namespace='sandbox', **terms):
    c = wl.propose(db, people['buyer'], people['project'], people['owner'].id, wl.tariff(**terms), namespace, w, request_id=uuid.uuid4().hex)
    wl.sign(db, people['buyer'], c.id, 'buyer', c.tariff_digest)
    wl.sign(db, people['owner'], c.id, 'provider', c.tariff_digest)
    return c


def test_recovery_settles_finished_jobs_once_from_signed_results(people):
    with session(write=True) as db:
        c, shared = bound(db, people, job(db, people, verification=RESULT)), bound(db, people, job(db, people, verification=RESULT))
        running = bound(db, people, job(db, people, status='running', verification={}))
        report = {c.workload_id: REPORT, shared.workload_id: dict(REPORT, process={'status': 'shared', 'shared_gpu': True})}
        assert wl.recover(db, ORG, lambda _db, w: report[w.id]) == [c.id]
        assert c.settled_units == 90 and running.state == 'active'
        assert shared.state == 'active' and wl.waiting(db, shared)  # unknown attribution keeps the hold open for a person
        assert wl.recover(db, ORG, lambda _db, w: report[w.id]) == []
        with pytest.raises(wl.LedgerError, match='already has'):
            bound(db, people, db.get(Workload, c.workload_id))
        nodes = {e.node for e in db.scalars(select(WorkEvidence).where(WorkEvidence.contract_id.in_([c.id, shared.id])))}
        assert len(nodes) == 2 and not any('nope' in n for n in nodes)  # one machine, unlinkable across contracts


def test_an_interrupted_job_resumes_without_paying_twice(people):
    with session(write=True) as db:
        w = job(db, people, status='running', verification={})
        c = bound(db, people, w)
        wl.ingest(db, c, REPORT)
        wl.record(db, c, good(1, 0, 0, 40))
        w.fence, w.status, w.verification = 2, 'succeeded', {**RESULT, 'result': {**RESULT['result'], 'rows': 120, 'rejected_rows': []}}
        wl.ingest(db, c, REPORT)
        wl.close(db, ORG, c.id)
        assert [a['state'] for a in c.attempts] == ['interrupted', 'succeeded'] and c.settled_units == 120


def test_production_gate_is_shut_and_simulated_work_never_qualifies(people):
    with session(write=True) as db:
        sim, real = job(db, people, 'simulated', 'pending'), job(db, people, 'real', 'pending', hold_cents=5000)
        for w, reason in ((sim, 'never earns production'), (None, 'never earns production'), (real, 'switched off')):
            with pytest.raises(wl.LedgerError, match=reason):
                wl.propose(db, people['buyer'], people['project'], people['owner'].id, wl.tariff(), 'canary', w)
        gate = wl.readiness(db, ORG, people['project'].id)
        assert not gate['open'] and {c['name'] for c in gate['checks'] if not c['ok']} >= {'switch', 'canary', 'finance approval', 'owner approval', 'separate people'}
        wl.approve(db, people['admin'], 'finance')
        with pytest.raises(wl.LedgerError, match='two different people'):
            wl.approve(db, people['admin'], 'owner')
        db.rollback()


def test_canary_settles_into_wallets_exactly_once_in_an_isolated_database(people):
    """The production path, on this throwaway database only. Time is metered but not charged: one tariff per job."""
    with session(write=True) as db:
        c = worked(db, people)
        wl.close(db, ORG, c.id)  # the gate asks for a rehearsal by this project
        project = db.get(Project, people['project'].id)
        settings.put(db, people['admin'], 'work_billing', {'enabled': True, 'canary_projects': [project.id]})
        wl.approve(db, people['admin'], 'finance')
        wl.approve(db, people['second'], 'owner')
        metering.fund_project(db, people['admin'], project.id, 50_000)
        node, _ = inventory.create_enrollment(db, people['admin'], 'canary' + uuid.uuid4().hex[:6], 'Laptop', 'cp' + uuid.uuid4().hex[:6],
                                              owner_member_id=people['owner'].id)
        w = job(db, people, status='pending')
        held = metering.place_hold(db, w)
        c = bound(db, people, w, 'canary', price_mc=9_999)
        w.status, w.placement = 'running', [{'node_id': node.id, 'gpu_id': f'{node.id}:0', 'units': 1}]
        rows = metering.meter(db, w, time.time())
        assert rows and all(r.cost_millicents == 0 for r in rows)
        allocation.finish(db, w, 'succeeded', 'done')
        account = metering.project_wallet(db, ORG, project.id)
        assert account.held == held  # the hold stays until the contract settles
        w.verification = RESULT
        wl.ingest(db, c, REPORT)
        for _ in range(2):
            wl.close(db, ORG, c.id)
        assert c.settlement == {'charged_cents': 899, 'provider_cents': 719, 'platform_cents': 180, 'carry_mc': 910}
        assert (account.balance, account.held) == (50_000 - 899, 0)
        assert metering.reconcile(db, ORG)['ok'] and wl.reconcile(db, ORG, 'canary')['ok']
        assert sorted(e.kind for e in db.scalars(select(LedgerEntry).where(LedgerEntry.ref_id == w.id))) == ['charge', 'hold', 'payout', 'payout', 'release']
        db.rollback()


def test_old_and_new_bills_on_the_field_register():
    register = json.loads(Path(wl.__file__).with_name('field_register.json').read_text(encoding='utf-8'))
    out = wl.compare(register['jobs'])
    assert (out['jobs'], out['billable_mc'], out['posted_cents'], out['unposted_mc'], out['grouped_once_cents'], out['matches_rule']) == (21, 7239, 4, 3239, 7, True)


def test_grouping_changes_the_old_bill_but_not_the_new_one():
    g = wl.grouping()
    assert [(c['jobs'], c['legacy_cents'], c['legacy_mc'], c['work_mc']) for c in g['cases']] == [(1, 2, 2772, 2772), (6, 0, 2772, 2772), (12, 0, 2772, 2772)]
    assert [b['windows'] for b in g['boundary']] == [0, 1, 1]


def test_one_board_energy_total_for_two_jobs_and_a_shadow_run(people):
    org = 'energy' + uuid.uuid4().hex[:8]
    with session(write=True) as db:
        row = dict(org_id=org, member_id='m')
        for name, start, cost in (('e1', 0.0, 100), ('e2', 4.0, 100), ('replay', 4.0, 0)):
            db.add(MeterInterval(workload_id=name + org, project_id=name, start=start, end=start + 10, gpu_units=.5, rate_cents_hour=0, cost_millicents=cost,
                                 status='verified', charged=bool(cost), energy_j=500, active_fraction=1, **row))
            db.add(BoardWindow(workload_id=name + org, project_id=name, gpu_id='g', start=start, end=start + 10, energy_j=500, **row))
        db.add(MeterInterval(workload_id='solo' + org, project_id='solo', start=0, end=10, gpu_units=1, rate_cents_hour=0, cost_millicents=100,
                             status='verified', charged=True, energy_j=300, active_fraction=1, **row))
        db.flush()
        e = metering.board_energy(db, org)
        assert (e['board_j'], e['attributed_j'], e['unattributed_j'], e['removed_overlap_j']) == (1000.0, 300.0, 700.0, 800.0)
        db.rollback()
    assert wl.energy_split(700, [{}, {}])['unattributed_j'] == 700
    with pytest.raises(wl.LedgerError):
        wl.energy_split(100, [{'energy_j': 90}, {'energy_j': 20}])


def test_units_are_unique_in_the_database(people):
    with session(write=True) as db:
        c = worked(db, people)
        row = db.scalar(select(WorkUnit).where(WorkUnit.contract_id == c.id))
        with pytest.raises(IntegrityError), db.begin_nested():
            db.execute(WorkUnit.__table__.insert().values(contract_id=c.id, unit=row.unit, evidence_id=row.evidence_id, state='accepted'))
        db.rollback()


def test_routes_scope_the_parties_and_the_reviewer(people):
    from fastapi.testclient import TestClient

    from pact.api import app
    with session(write=True) as db:
        cid = worked(db, people).id
        wl.close(db, ORG, cid)
        outsider, _ = identity.create_user(db, people['admin'], 'out' + uuid.uuid4().hex[:6], 'consumer', 'Outsider')
        names = {**{k: people[k].username for k in ('buyer', 'owner', 'judge')}, 'out': outsider.username}
        for m in db.scalars(select(Member).where(Member.username.in_(names.values()))):
            m.password = security.password_digest('work-ledger-tests')
    clients = {}
    for name, username in names.items():
        clients[name] = TestClient(app)
        assert clients[name].post('/api/v2/auth/login', json={'username': username, 'password': 'work-ledger-tests'}).status_code == 200

    def call(who, method, path, **kw):
        return clients[who].request(method, '/api/v2/work' + path, **kw)
    assert call('out', 'GET', f'/contracts/{cid}').status_code == 404
    assert call('out', 'GET', '/contracts').json() == []
    assert call('buyer', 'GET', f'/contracts/{cid}').json()['you_are'] == ['buyer']
    seen = call('judge', 'GET', f'/contracts/{cid}').json()
    assert seen['buyer_member_id'] is None and seen['evidence'] and seen['journal']
    assert call('buyer', 'POST', f'/contracts/{cid}/refund', json={'start': 0, 'end': 1}).status_code == 403
    assert call('buyer', 'POST', f'/contracts/{cid}/resolve', json={'accept': True, 'note': 'x'}).status_code == 403
    assert call('owner', 'POST', f'/contracts/{cid}/refund', json={'start': 0, 'end': 5}).json()['units']['refunded'] == 5
    bills = call('buyer', 'GET', '/compare').json()
    assert bills['bills']['unposted_mc'] == 3239 and len(bills['jobs']) == 21
