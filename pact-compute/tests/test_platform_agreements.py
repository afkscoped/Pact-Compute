"""Contract-grounded agreements (the Phase-1 governance loop inside the platform): compiling agreement text into
source-linked clauses, the agreement protocol automaton and its independent trace checker, offers from GPU owners,
acceptance into a grant, clause enforcement at admission, the pinned price in metering, the clause-level compliance
audit, and the producers' pricing-automaton audit."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-agreements-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from sqlalchemy import select  # noqa: E402

from pact import security  # noqa: E402
from pact.db import Base, Member, engine, session  # noqa: E402
from pact.platform import agreements, allocation, audit_chain, identity, integrity, inventory, metering, orgtree  # noqa: E402
from pact.platform.models import Agreement, Grant, Offer, Workload  # noqa: E402

ORG = security.ORG_ID
TEXT = ('Jobs must use 1 GPU. Jobs require at least 4 GiB VRAM. Maximum rate is 3 credits per GPU-hour. '
        'Total charge must not exceed 3 compute credits. Jobs must finish within 90 minutes. A workload may use at most 1 GPU.')


@pytest.fixture(scope='module')
def world():
    Base.metadata.create_all(engine)
    security.bootstrap()
    inventory.HUB.clear()
    suffix = str(int(time.time() * 1000) % 10 ** 8)
    with session(write=True) as db:
        admin_row = db.scalar(select(Member).where(Member.username == 'admin'))
        admin = identity.Principal(admin_row.id, 'admin', ORG, 'admin')
        dept = orgtree.create_department(db, admin, f'ag{suffix}', 'Agreements')
        asha, _ = identity.create_user(db, admin, f'asha{suffix}', 'consumer', 'Asha')
        owner, _ = identity.create_user(db, admin, f'gowner{suffix}', 'producer', 'GPU Owner')
        other, _ = identity.create_user(db, admin, f'other{suffix}', 'producer', 'Other Owner')
        outsider, _ = identity.create_user(db, admin, f'out{suffix}', 'consumer', 'Outsider')
        vision = orgtree.create_project(db, admin, dept.id, f'agv{suffix}', 'Vision', quota=0, limit=-1, lead_member_id=asha.id)
        pool = f'agpool{suffix}'
        node, token = inventory.create_enrollment(db, admin, f'agnode{suffix}', 'Owner laptop', pool, owner_member_id=owner.id)
        node, node_token = inventory.enroll(db, token, {'os': 'Windows 11', 'gpus': [{'index': 0, 'name': 'NVIDIA GeForce RTX 4050 Laptop GPU',
                                                                                      'memory_mib': 6141, 'compute_capability': '8.9'}]})
        allocation.apply_passport(db, node, [{'index': 0, 'measured': True, 'fp32_tflops': 9.0, 'mem_bandwidth_gbs': 170}])
        sim_pool = f'agsim{suffix}'
        inventory.create_simulated_node(db, admin, f'agsim{suffix}', sim_pool, 'a100-80-pcie', count=2)
        metering.fund_project(db, admin, vision.id, 50_000)
        ids = {'admin': admin, 'asha': identity.Principal(asha.id, asha.username, ORG, 'consumer'),
               'owner': identity.Principal(owner.id, owner.username, ORG, 'producer'),
               'other': identity.Principal(other.id, other.username, ORG, 'producer'),
               'outsider': identity.Principal(outsider.id, outsider.username, ORG, 'consumer'),
               'vision': vision.id, 'pool': pool, 'sim_pool': sim_pool, 'node': node.id, 'node_token': node_token}
    yield ids
    with session(write=True) as db:
        for w in db.scalars(select(Workload).where(Workload.status.notin_(allocation.FINAL))):
            w.status = 'cancelled'


# ---------------------------------------------------------------- compiler (pure)

def test_text_compiles_into_source_linked_clauses_from_both_grammars():
    source = TEXT + ' Students may use at most 2 GPUs between 9am and 5pm. The provider should be nice.'
    clauses, rejected = agreements.compile_text(source)
    kinds = [c['kind'] for c in clauses]
    assert kinds == ['gpu_count', 'min_vram_mib', 'max_rate_cents', 'max_charge_cents', 'deadline_seconds', 'max_gpus_per_workload']
    assert [c['id'] for c in clauses] == ['c1', 'c2', 'c3', 'c4', 'c5', 'c6']
    for c in clauses:  # every clause points back to its exact sentence
        assert source[c['start']:c['end']] == c['text']
    by_kind = {c['kind']: c for c in clauses}
    assert by_kind['max_rate_cents']['value'] == 300 and by_kind['max_charge_cents']['value'] == 300
    assert by_kind['deadline_seconds']['pattern'] == 'max_runtime' and by_kind['deadline_seconds']['params'] == {'kind': 'any', 'hours': 1.5}
    assert by_kind['max_gpus_per_workload']['engine'] == 'shield' and 'G(admit(w)' in by_kind['max_gpus_per_workload']['ltlf']
    # Nothing is guessed: an organisation-wide rule and an unsupported sentence are both rejected, with reasons.
    assert [r['text'] for r in rejected] == ['Students may use at most 2 GPUs between 9am and 5pm', 'The provider should be nice']
    assert 'whole organisation' in rejected[0]['reason'] and 'neither' in rejected[1]['reason']


def test_duplicates_and_empty_text_are_rejected():
    _, rejected = agreements.compile_text('Jobs must use 1 GPU. Jobs must use 2 GPUs.')
    assert any('duplicate' in r['reason'].lower() for r in rejected)
    _, rejected = agreements.compile_text('Please be quick.')
    assert any('at least one' in r['reason'] for r in rejected)


def test_trace_checker_replays_the_protocol_automaton():
    good = [{'kind': 'Drafted', 'at': 1, 'details': {}}, {'kind': 'Compiled', 'at': 2, 'details': {'terms_digest': 'd'}},
            {'kind': 'Accepted', 'at': 3, 'details': {'terms_digest': 'd', 'grant_id': 'g'}},
            {'kind': 'Activated', 'at': 4, 'details': {'terms_digest': 'd', 'grant_id': 'g'}},
            {'kind': 'Completed', 'at': 9, 'details': {'terms_digest': 'd'}}]
    assert agreements.check_trace(good) == {**agreements.check_trace(good), 'state': 'completed', 'ok': True}
    skipped = [good[0], good[1], good[3]]  # activated without acceptance
    assert 'Activated: unexpected_transition' in agreements.check_trace(skipped)['errors']
    tampered = good[:2] + [{**good[2], 'details': {'terms_digest': 'other', 'grant_id': 'g'}}]
    assert 'Accepted: terms_changed' in agreements.check_trace(tampered)['errors']
    swapped = good[:3] + [{**good[3], 'details': {'terms_digest': 'd', 'grant_id': 'h'}}]
    assert 'Activated: grant_mismatch' in agreements.check_trace(swapped)['errors']
    reversed_ = good[:2] + [{**good[2], 'at': 1}]
    assert 'Accepted: event_time_reversed' in agreements.check_trace(reversed_)['errors']


# ---------------------------------------------------------------- offers, agreements, enforcement, audit

def test_only_the_owner_of_every_machine_in_a_pool_may_offer_it(world):
    with session(write=True) as db:
        with pytest.raises(allocation.AllocationError) as error:
            agreements.create_offer(db, world['other'], world['pool'], 'whole', 1, 200, 24)
        assert error.value.status == 403
        with pytest.raises(allocation.AllocationError):
            agreements.create_offer(db, world['owner'], 'no-such-pool', 'whole', 1, 200, 24)


def test_agreement_lifecycle_enforcement_pinned_price_and_audit(world):
    now = time.time()
    with session(write=True) as db:
        offer = agreements.create_offer(db, world['owner'], world['pool'], 'whole', 1, 200, 48, now=now)
        offer_id = offer.id
        # The offer cannot satisfy a price ceiling below its price: refused with the failing check.
        with pytest.raises(allocation.AllocationError) as error:
            agreements.propose(db, world['asha'], offer_id, world['vision'], 'Maximum rate is 1 credits per GPU-hour.', 2)
        assert error.value.code == 'agreement_unsatisfiable'
        with pytest.raises(allocation.AllocationError) as error:
            agreements.propose(db, world['asha'], offer_id, world['vision'], TEXT + ' Be nice.', 2)
        assert error.value.code == 'agreement_rejected' and error.value.details['rejected'][0]['text'] == 'Be nice'
        with pytest.raises(allocation.AllocationError) as error:
            agreements.propose(db, world['outsider'], offer_id, world['vision'], TEXT, 2)
        assert error.value.status == 403
        a = agreements.propose(db, world['asha'], offer_id, world['vision'], TEXT, 2, now=now)
        aid = a.id
        assert a.state == 'compiled' and a.terms['rate_cents_hour'] == 200 and a.terms['budget_cents'] == 300
        with pytest.raises(allocation.AllocationError) as error:
            agreements.accept(db, world['asha'], aid)  # only the producer accepts
        assert error.value.status == 403
        # A later price change does not touch the compiled terms.
        agreements.reprice(db, world['owner'], offer_id, 260, now=now + 1)
        a = agreements.accept(db, world['owner'], aid, now=now + 2)
        assert a.state == 'active' and [e['kind'] for e in a.trace] == ['Drafted', 'Compiled', 'Accepted', 'Activated']
        grant = db.get(Grant, a.grant_id)
        assert grant.status == 'active' and grant.pool == world['pool'] and grant.budget_cents == 300
        gid = grant.id
    # Clause c5 ("finish within 90 minutes") is an agreement-scoped shield monitor. (The error leaves the session so
    # the refused workload row is rolled back, as it is behind the API.)
    with pytest.raises(allocation.AllocationError) as error:
        with session(write=True) as db:
            allocation.submit(db, world['asha'], world['vision'], 'resnet50-train', profile='whole', pool=world['pool'], grant_id=gid, max_seconds=2 * 3600)
        assert error.value.code == 'shield_blocked' and error.value.details['rule'].startswith(f'agreement:{aid}:')
    with session(write=True) as db:
        w = allocation.submit(db, world['asha'], world['vision'], 'resnet50-train', name='agreed', profile='whole', pool=world['pool'],
                              grant_id=gid, max_seconds=3600)
        assert w.hold_cents == 200  # the pinned 2.00 credits per GPU-hour, not the rate card and not the new price
        wid = w.id
    # Clause c4 ("total charge must not exceed 3 credits"): a second hour would take the agreement past its cap.
    with pytest.raises(allocation.AllocationError) as error:
        with session(write=True) as db:
            allocation.submit(db, world['asha'], world['vision'], 'resnet50-train', profile='whole', pool=world['pool'], grant_id=gid, max_seconds=3600)
        assert error.value.code == 'agreement_budget'
    with session(write=True) as db:
        allocation.agent_sync(db, inventory.node_for_token(db, world['node_token']), {})
        allocation.tick(db, ORG)
        w = db.get(Workload, wid)
        assert w.status == 'admitted', w.pending_reason
        fence = w.fence
    t0 = time.time()
    samples = [{'index': 0, 'at': t0 + i, 'util': 94 + i % 4, 'power_w': 70 + i % 6, 'temp_c': 66 + i % 3, 'sm_clock_mhz': 2300,
                'mem_used_mib': 4200 + i, 'energy_mj': 72000 * i} for i in range(65)]
    with session(write=True) as db:
        node = inventory.node_for_token(db, world['node_token'])
        allocation.agent_sync(db, node, {'telemetry': [], 'workloads': []}, t0)
        allocation.agent_sync(db, node, {'workloads': [{'id': wid, 'fence': fence, 'state': 'running', 'started_at': t0}]}, t0)
        allocation.agent_sync(db, node, {'telemetry': samples, 'workloads': [{'id': wid, 'fence': fence, 'state': 'running'}]}, t0 + 64)
        rows = metering.meter(db, db.get(Workload, wid), t0 + 60, samples_for=allocation._samples_for(db))
        assert rows and all(r.status == 'verified' and r.rate_cents_hour == 200 for r in rows)
        allocation.agent_sync(db, node, {'workloads': [{'id': wid, 'fence': fence, 'state': 'succeeded'}]}, t0 + 65)
    with session() as db:  # credits follow the work done: verified slices x the agreed price, project -> GPU owner
        from pact.db import LedgerEntry, Wallet
        from pact.platform.models import MeterInterval
        from pact.platform import settings
        w = db.get(Workload, wid)
        slices = db.scalars(select(MeterInterval).where(MeterInterval.workload_id == wid, MeterInterval.charged.is_(True))).all()
        assert slices and all(r.rate_cents_hour == 200 and r.cost_millicents == round(200 * (r.end - r.start) / 3600 * 1000) for r in slices)
        expected = sum(r.cost_millicents for r in slices) // 1000
        assert w.charged_cents == expected > 0
        entries = db.scalars(select(LedgerEntry).where(LedgerEntry.ref_id == wid)).all()
        charges = [e for e in entries if e.kind == 'charge']
        assert sum(e.amount for e in charges) == -expected
        project_wallet = metering.project_wallet(db, ORG, world['vision'])
        assert {e.wallet_id for e in charges} == {project_wallet.id}  # the job's own project pays, nobody else
        owner_wallet = db.scalar(select(Wallet).where(Wallet.org_id == ORG, Wallet.member_id == world['owner'].id))
        share = settings.get(db, ORG, 'rate_card')['producer_share']
        to_owner = sum(e.amount for e in entries if e.kind == 'payout' and e.wallet_id == owner_wallet.id)
        assert to_owner == int(expected * share)  # the GPU owner is paid for exactly the work charged
        assert sum(e.amount for e in entries if e.kind == 'payout') == expected
        assert sum(e.held_delta for e in entries) == 0  # the hold is released when the job ends
        assert metering.reconcile(db, ORG)['ok']
    with session(write=True) as db:
        agreements.admit_budget(db, gid, 200)  # the finished job's hold was released, so only its charge still counts
        with pytest.raises(allocation.AllocationError):
            agreements.admit_budget(db, gid, 301)
        a = db.get(Agreement, aid)
        report = agreements.audit(db, a)
        status = {f['kind']: f['status'] for f in report['findings']}
        assert status == {'gpu_count': 'kept', 'min_vram_mib': 'kept', 'max_rate_cents': 'kept', 'max_charge_cents': 'kept',
                          'deadline_seconds': 'kept', 'max_gpus_per_workload': 'kept'}, report['findings']
        assert report['verdict'] == 'compliant' and report['verified_share'] == 1.0
        assert report['explanation'][0].startswith('Clause c1 "Jobs must use 1 GPU" was kept')
        agreements.refresh(db, a, a.terms['ends_at'] + 1)
        assert a.state == 'completed'
        replay = agreements.check_trace(a.trace)
        assert replay['ok'] and replay['state'] == 'completed'
        assert audit_chain.verify(db)['ok']


def test_a_broken_clause_ends_the_agreement_as_breached(world):
    now = time.time()
    with session(write=True) as db:
        offer = agreements.create_offer(db, world['admin'], world['sim_pool'], 'whole', 2, 150, 24, now=now)
        a = agreements.propose(db, world['asha'], offer.id, world['vision'], 'Jobs must use 1 GPU. Jobs must finish within 90 minutes.', 4, now=now)
        a = agreements.accept(db, world['admin'], a.id, now=now)
        w = allocation.submit(db, world['asha'], world['vision'], 'gemm-burn', profile='whole', pool=world['sim_pool'], grant_id=a.grant_id, max_seconds=3600)
        # It ran for three hours (the agent never reported the end in time): clause c2 is broken.
        w.status, w.started_at, w.finished_at = 'succeeded', now - 3 * 3600, now
        report = agreements.audit(db, a)
        broken = [f for f in report['findings'] if f['status'] == 'broken']
        assert [f['clause'] for f in broken] == ['c2'] and broken[0]['evidence'] == [w.id]
        agreements.refresh(db, a, a.terms['ends_at'] + 1)
        assert a.state == 'breached' and a.trace[-1]['details']['broken'] == ['c2']
        assert agreements.check_trace(a.trace)['ok']


def test_decline_cancel_and_withdrawn_offers(world):
    now = time.time()
    with session(write=True) as db:
        offer = agreements.create_offer(db, world['admin'], world['sim_pool'], 'whole', 1, 150, 24, now=now)
        first = agreements.propose(db, world['asha'], offer.id, world['vision'], 'Jobs must use 1 GPU.', 1, starts_at=now + 7200, now=now)
        agreements.decline(db, world['admin'], first.id, 'busy')
        assert first.state == 'declined'
        with pytest.raises(allocation.AllocationError):
            agreements.accept(db, world['admin'], first.id)
        second = agreements.propose(db, world['asha'], offer.id, world['vision'], 'Jobs must use 1 GPU.', 1, starts_at=now + 7200, now=now)
        agreements.accept(db, world['admin'], second.id, now=now)
        assert second.state == 'accepted' and db.get(Grant, second.grant_id).status == 'scheduled'
        agreements.cancel(db, world['asha'], second.id, 'plans changed')
        assert second.state == 'cancelled' and db.get(Grant, second.grant_id).status == 'revoked'
        third = agreements.propose(db, world['asha'], offer.id, world['vision'], 'Jobs must use 1 GPU.', 1, starts_at=now + 7200, now=now)
        agreements.withdraw(db, world['admin'], offer.id)
        with pytest.raises(allocation.AllocationError) as error:
            agreements.accept(db, world['admin'], third.id)
        assert 'withdrawn' in error.value.message


# ---------------------------------------------------------------- pricing automata

def test_pricing_audit_flags_undercut_then_recover_signalling(world):
    pool = f'price{world["pool"]}'
    a_prices, b_prices, t = [], [], 1000.0
    a_prices.append({'at': t, 'rate_cents_hour': 200}); b_prices.append({'at': t + 1, 'rate_cents_hour': 200}); t += 10
    for _ in range(4):  # B undercuts, A answers with a cut, B recovers, A recovers
        b_prices.append({'at': t, 'rate_cents_hour': 170})
        a_prices.append({'at': t + 1, 'rate_cents_hour': 180})
        b_prices.append({'at': t + 2, 'rate_cents_hour': 200})
        a_prices.append({'at': t + 3, 'rate_cents_hour': 200})
        t += 10
    with session(write=True) as db:
        for who, prices in ((world['owner'].id, a_prices), (world['other'].id, b_prices)):
            db.add(Offer(org_id=ORG, producer_member_id=who, pool=pool, profile='whole', max_count=1, rate_cents_hour=prices[-1]['rate_cents_hour'],
                         available_from=t, available_until=t + 3600, status='open', prices=prices))
    with session() as db:
        rows = {r['producer_member_id']: r for r in agreements.pricing_audit(db, ORG) if r['pool'] == pool}
        responder = rows[world['owner'].id]
        assert responder['status'] == 'review' and len(responder['motifs']) >= 2 and responder['states']
        assert rows[world['other'].id]['status'] != 'review'
        found = integrity.scan(db, ORG, days=36500, only={'price_signalling'})
        assert any(f['evidence']['pool'] == pool and f['evidence']['producer_member_id'] == world['owner'].id for f in found['findings'])
        assert not found['errors']


def test_owner_rules_in_the_offer_terms_limit_each_booking_and_bookings_do_not_overlap(world):
    """The owner's terms are read with the same compiler: a booking may not be longer, or use more GPUs, than the
    terms allow. Two projects cannot hold the offer's GPUs in the same hours: the second is refused at proposal, and
    an agreement proposed before the first was accepted is refused at acceptance."""
    admin, asha, outsider = world['admin'], world['asha'], world['outsider']
    terms = 'Simulated A100 time for coursework. All workloads must finish within 4 hours. Jobs must use 1 GPU.'
    with session(write=True) as db:
        offer = agreements.create_offer(db, admin, world['sim_pool'], 'whole', 1, 200, 48, terms=terms)
        view = agreements.offer_view(db, offer)
        assert view['rules']['max_hours'] == 4 and view['rules']['max_gpus'] == 1
        assert view['rules']['ignored'] == ['Simulated A100 time for coursework']
        other = orgtree.create_project(db, admin, orgtree.create_department(db, admin, 'agx' + offer.id[:6], 'Other').id,
                                       'agx' + offer.id[:6], 'Other lab', quota=0, limit=-1, lead_member_id=outsider.id)
        offer_id, other_id = offer.id, other.id
        too_long = agreements.preview(db, asha, offer_id, 'Jobs must use 1 GPU.', 5)
        assert any(not c['ok'] and 'at most 4 h per booking' in c['message'] for c in too_long['checks'])
        first = agreements.propose(db, asha, offer_id, world['vision'], 'Jobs must use 1 GPU.', 2)  # awaiting the owner
        first_id = first.id
    with session(write=True) as db:
        # A second project's proposal for the same GPU and hours is refused while the first awaits the owner,
        with pytest.raises(allocation.AllocationError) as waiting:
            agreements.propose(db, outsider, offer_id, other_id, 'Jobs must use 1 GPU.', 2)
        assert waiting.value.status == 409 and 'awaiting the owner' in str(waiting.value)
    with session(write=True) as db:
        # and so is the same project's second proposal (a double click): one agreement per project and hours.
        with pytest.raises(allocation.AllocationError) as twice:
            agreements.propose(db, asha, offer_id, world['vision'], 'Jobs must use 1 GPU.', 2)
        assert twice.value.status == 409 and 'already has an agreement on this offer' in str(twice.value)
        assert len(agreements.preview(db, asha, offer_id, 'Jobs must use 1 GPU.', 2, project_id=world['vision'])['checks']) > 0
        agreements.accept(db, admin, first_id)
    with session(write=True) as db:
        with pytest.raises(allocation.AllocationError) as again:
            agreements.propose(db, outsider, offer_id, other_id, 'Jobs must use 1 GPU.', 2)
        assert 'already booked' in str(again.value)
        assert agreements.offer_view(db, db.get(Offer, offer_id))['booked'][0]['count'] == 1
        assert len(db.scalars(select(Agreement).where(Agreement.offer_id == offer_id)).all()) == 1


def test_proposals_that_no_longer_fit_are_declined_when_the_owner_accepts_another(world):
    """Two proposals for different hours both fit; a later booking that overlaps both is refused, and accepting one
    leaves the other untouched. Proposals made before this rule (overlapping) are declined when one is accepted."""
    admin, asha, outsider = world['admin'], world['asha'], world['outsider']
    now = time.time()
    with session(write=True) as db:
        pool = 'agfit' + world['sim_pool'][-6:]
        inventory.create_simulated_node(db, admin, pool, pool, 'a100-80-pcie', count=1)
        offer = agreements.create_offer(db, admin, pool, 'whole', 1, 200, 480, now=now)
        other = orgtree.create_project(db, admin, orgtree.create_department(db, admin, 'agy' + offer.id[:6], 'Other').id,
                                       'agy' + offer.id[:6], 'Other lab', quota=0, limit=-1, lead_member_id=outsider.id)
        early = agreements.propose(db, asha, offer.id, world['vision'], 'Jobs must use 1 GPU.', 2, starts_at=now + 4 * 86400, now=now)
        late = agreements.propose(db, outsider, offer.id, other.id, 'Jobs must use 1 GPU.', 2, starts_at=now + 5 * 86400, now=now)
        # an old-style overlapping proposal, written as it could be before this rule
        legacy = agreements.Agreement(org_id=ORG, offer_id=offer.id, project_id=other.id, consumer_member_id=outsider.id,
                                      producer_member_id=offer.producer_member_id, source='Jobs must use 1 GPU.', clauses=early.clauses,
                                      terms={**early.terms}, terms_digest='x', state='initial', trace=[], created_at=now)
        db.add(legacy)
        db.flush()
        agreements._transition(legacy, 'Drafted', now)
        agreements._transition(legacy, 'Compiled', now)
        ids = early.id, late.id, legacy.id
    with session(write=True) as db:
        agreements.accept(db, admin, ids[0], now=now + 1)
        states = [db.get(Agreement, i).state for i in ids]
        assert states == ['accepted', 'compiled', 'declined'], states
        for i in ids[:2]:  # days ahead and cancelled, so later tests' controller cycles see no change from here
            agreements.cancel(db, admin, i, 'test done', now=now + 2)


def test_a_clause_longer_than_the_owner_allows_or_the_booking_is_refused(world):
    admin, asha = world['admin'], world['asha']
    with session(write=True) as db:
        offer = agreements.create_offer(db, admin, world['sim_pool'], 'whole', 1, 200, 480,
                                        terms='All workloads must finish within 4 hours. Jobs must use 1 GPU.')
        over_owner = agreements.preview(db, asha, offer.id, 'Jobs must use 1 GPU. Jobs must finish within 100 hours.', 4)
        assert not over_owner['ok'] and any('owner allows at most 4 h' in c['message'] and not c['ok'] for c in over_owner['checks'])
        open_offer = agreements.create_offer(db, admin, world['sim_pool'], 'whole', 1, 200, 480, starts_at=time.time() + 10 * 86400)
        over_booking = agreements.preview(db, asha, open_offer.id, 'Jobs must finish within 100 hours.', 4)
        assert not over_booking['ok'] and any('longer than the 4 h you are booking' in c['message'] for c in over_booking['checks'])
        fine = agreements.preview(db, asha, offer.id, 'Jobs must use 1 GPU. Jobs must finish within 3 hours.', 4)
        assert fine['ok'], fine['checks']
        with pytest.raises(allocation.AllocationError) as refused:
            agreements.propose(db, asha, offer.id, world['vision'], 'Jobs must use 1 GPU. Jobs must finish within 100 hours.', 4)
        assert refused.value.status == 409
