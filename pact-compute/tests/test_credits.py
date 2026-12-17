"""Campus credit wallets: weekly grant, hold on booking, settlement on completion, refusal when short, top-ups."""
import os
import tempfile
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

state = tempfile.TemporaryDirectory(prefix='pact-credits-')
os.environ['PACT_STATE_DIR'] = state.name
os.environ['PACT_DATABASE_URL'] = 'sqlite:///' + (Path(state.name) / 'test.db').as_posix()
os.environ['PACT_ADMIN_PASSWORD'] = 'test-admin-credentials'
os.environ['PACT_RUNNER_TOKEN'] = 'test-runner-token'
os.environ['GROQ_API_KEY'] = ''
os.environ['PACT_LLM_API_KEY'] = ''

from pact import credits  # noqa: E402
from pact.api import app  # noqa: E402
from pact.db import LedgerEntry, engine, session  # noqa: E402
from pact.policy import EXAMPLE  # noqa: E402

AUTH = {'Authorization': 'Bearer test-runner-token'}


@pytest.fixture(scope='module')
def client():
    with TestClient(app) as test:
        assert test.post('/api/v1/session', json={'username': 'admin', 'password': 'test-admin-credentials'}).status_code == 200
        yield test
    engine.dispose()


def booking(client, rate_cents, title):
    assert client.post('/api/v1/runners/native-gpu/heartbeat', headers=AUTH,
                       json={'device': 'Test GPU', 'vram_mib': 6144, 'ready': True}).status_code == 200
    draft = client.post('/api/v1/policies', json={'title': title, 'source': EXAMPLE}).json()
    assert client.post('/api/v1/policies/' + draft['id'] + '/approve').status_code == 200
    now = time.time()
    offer = client.post('/api/v1/market/offers', json={'runner_id': 'native-gpu', 'title': title, 'starts_at': now - 10,
                                                        'ends_at': now + 600, 'rate_cents': rate_cents}).json()
    quote = client.post('/api/v1/market/quotes', json={'offer_id': offer['id'], 'policy_id': draft['id'],
                                                       'title': title, 'sample_count': 1}).json()
    assert quote['id'], quote
    return offer, quote


def test_weekly_grant_is_applied_once(client):
    first = client.get('/api/v1/credits/wallet').json()
    again = client.get('/api/v1/credits/wallet').json()
    assert first['balance_cents'] == again['balance_cents'] >= credits.WEEKLY_GRANT
    week = credits.week_label()
    assert [e['ref_id'] for e in again['entries'] if e['kind'] == 'grant'].count(week) == 1


def test_booking_holds_then_settles_usage_to_the_producer(client):
    offer, quote = booking(client, 1200, 'Credit settlement')
    start = client.get('/api/v1/credits/wallet').json()
    paid = (client.get('/api/v1/credits/workspace').json()['treasury'] or {}).get('balance_cents', 0)
    confirmed = client.post(f"/api/v1/market/quotes/{quote['id']}/confirm", json={})
    assert confirmed.status_code == 201, confirmed.text
    maximum = confirmed.json()['maximum_charge_cents']
    wallet = client.get('/api/v1/credits/wallet').json()
    assert wallet['held_cents'] == start['held_cents'] + maximum
    assert wallet['available_cents'] == start['available_cents'] - maximum
    lease = client.post('/api/v1/runners/native-gpu/claim', headers=AUTH).json()
    assert lease['job_id'] == confirmed.json()['job_id']
    events = f"/api/v1/runners/native-gpu/attempts/{lease['attempt_id']}/events"
    assert client.post(events, headers=AUTH, json={'fence': lease['fence'], 'state': 'started'}).status_code == 200
    assert client.post(events, headers=AUTH, json={'fence': lease['fence'], 'state': 'failed', 'duration_s': 60}).status_code == 200
    charged = -(-1200 * 60 // 3600)
    wallet = client.get('/api/v1/credits/wallet').json()
    assert wallet['held_cents'] == start['held_cents'] and wallet['balance_cents'] == start['balance_cents'] - charged
    assert [e['kind'] for e in wallet['entries'][:3]] == ['charge', 'release', 'hold']
    treasury = client.get('/api/v1/credits/workspace').json()['treasury']
    assert treasury['balance_cents'] == paid + charged
    with session(write=True) as db:  # settlement is idempotent
        from pact.db import Job
        job = db.get(Job, confirmed.json()['job_id'])
        assert credits.settle(db, job) is None
        assert db.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.ref_id == job.id)) == 4


def test_cancel_releases_the_whole_hold(client):
    _, quote = booking(client, 300, 'Credit cancel')
    confirmed = client.post(f"/api/v1/market/quotes/{quote['id']}/confirm", json={}).json()
    before = client.get('/api/v1/credits/wallet').json()
    assert client.post('/api/v1/jobs/' + confirmed['job_id'] + '/cancel').status_code == 200
    after = client.get('/api/v1/credits/wallet').json()
    assert after['held_cents'] == before['held_cents'] - confirmed['maximum_charge_cents']
    assert after['balance_cents'] == before['balance_cents']


def test_short_wallet_is_refused_and_top_up_fixes_it(client):
    _, quote = booking(client, 1200, 'Credit shortfall')
    wallet_id = client.get('/api/v1/credits/wallet').json()['id']
    with session(write=True) as db:  # drain the admin wallet to zero available
        account = db.get(credits.Wallet, wallet_id)
        credits.post(db, account, 'adjust', account.held - account.balance, 'test-drain-' + wallet_id)
    refused = client.post(f"/api/v1/market/quotes/{quote['id']}/confirm", json={})
    assert refused.status_code == 402 and 'Not enough credits' in refused.json()['detail']
    me = client.get('/api/v1/session').json()
    granted = client.post('/api/v1/credits/grants', json={'credits': 5000, 'member_ids': [me['id']], 'note': 'TA top-up'})
    assert granted.status_code == 201, granted.text
    assert client.post(f"/api/v1/market/quotes/{quote['id']}/confirm", json={}).status_code == 201
    assert client.post('/api/v1/credits/grants', json={'credits': 1, 'member_ids': ['nobody']}).status_code == 404


def test_entries_in_one_clock_tick_keep_posting_order(client, monkeypatch):
    wallet_id = client.get('/api/v1/credits/wallet').json()['id']
    monkeypatch.setattr(credits.time, 'time', lambda: 1_900_000_000.0)  # every entry lands in the same tick
    with session(write=True) as db:
        account = db.get(credits.Wallet, wallet_id)
        for kind in ('hold', 'release', 'charge'):
            credits.post(db, account, kind, 0, f'tick-{kind}-{wallet_id}')
        assert [e.kind for e in credits.recent(db, account, 3)] == ['charge', 'release', 'hold']

def test_workspace_treasury_is_not_a_v2_project_wallet(client):
    """A v2 project wallet (owner key 'org:project:<id>', no member) sorts before 'org:treasury'; it must not be shown
    as the workspace treasury."""
    from pact.platform import metering
    org = client.get('/api/v1/credits/wallet').json()['org_id']
    with session(write=True) as db:
        project = metering.project_wallet(db, org, 'credits-test-project')
        credits.post(db, project, 'adjust', 777, f'adjust:{project.id}:treasury-test')
    shown = client.get('/api/v1/credits/workspace').json()['treasury']
    assert shown['id'] != project.id and shown['balance_cents'] != 777
    with session() as db:
        assert shown['id'] == credits.wallet(db, org).id
