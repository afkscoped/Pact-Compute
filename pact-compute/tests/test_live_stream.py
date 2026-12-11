"""GET /api/v2/stream (task C1): Server-Sent Events over the transactional outbox, scoped per organisation and role.

Every stream here is bounded (feed.WINDOW is a second or two), so no test can hang. Notices are published from a timer
thread while the stream is open, through the same allocation.event path the controller uses."""
import os
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-live-stream-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from pact import security  # noqa: E402
from pact.api import app  # noqa: E402
from pact.db import Base, Event, Member, Organization, engine, session  # noqa: E402
from pact.platform import allocation, feed, identity, orgtree  # noqa: E402

ORG = security.ORG_ID
S = str(time.time_ns() % 10 ** 9)


@pytest.fixture(autouse=True)
def short_streams(monkeypatch):
    monkeypatch.setattr(feed, 'WINDOW', 1.5)
    monkeypatch.setattr(feed, 'PAUSE', 0.1)
    monkeypatch.setattr(feed, 'TELEMETRY_EVERY', 0.5)


@pytest.fixture(scope='module')
def world():
    Base.metadata.create_all(engine)
    security.bootstrap()
    with session(write=True) as db:
        row = db.scalar(select(Member).where(Member.username == 'admin'))
        admin = identity.Principal(row.id, 'admin', ORG, 'admin')
        insider, insider_pw = identity.create_user(db, admin, f'insider{S}', 'consumer')
        outsider, outsider_pw = identity.create_user(db, admin, f'outsider{S}', 'consumer')
        dept = orgtree.create_department(db, admin, f'live{S}', 'Live dept')
        project = orgtree.create_project(db, admin, dept.id, f'livep{S}', 'Live project', quota=1, lead_member_id=insider.id)
        db.add(Organization(id=f'other{S}', name='Other org'))
        db.flush()
        stranger = Member(org_id=f'other{S}', username=f'stranger{S}', password=security.password_digest('stranger-password-1'), role='admin')
        db.add(stranger)
        db.flush()
        ids = SimpleNamespace(admin=admin, insider=insider.id, outsider=outsider.id, project=project.id, other_org=f'other{S}')
    clients = {}
    for name, password in ((f'insider{S}', insider_pw), (f'outsider{S}', outsider_pw), (f'stranger{S}', 'stranger-password-1'),
                           ('admin', os.environ['PACT_ADMIN_PASSWORD'])):
        c = TestClient(app)
        assert c.post('/api/v2/auth/login', json={'username': name, 'password': password}).status_code == 200, name
        clients[name.removesuffix(S)] = c
    return SimpleNamespace(ids=ids, **clients)


def publish(org, project_id, member_id, kind='Started'):
    w = SimpleNamespace(id='w' + os.urandom(6).hex(), org_id=org, project_id=project_id, member_id=member_id)
    with session(write=True) as db:
        allocation.event(db, w, kind, 'stream test')
    return w.id


def later(seconds, fn, *args):
    timer = threading.Timer(seconds, fn, args)
    timer.start()
    return timer


def read(client, headers=None):
    """Return (status, [{'id', 'event', 'data'}...]) for one bounded connection."""
    messages, current = [], {}
    with client.stream('GET', '/api/v2/stream', headers=headers or {}) as response:
        if response.status_code != 200:
            return response.status_code, []
        for line in response.iter_lines():
            if not line:
                if current:
                    messages.append(current)
                current = {}
            elif not line.startswith(':'):
                key, _, value = line.partition(': ')
                current[key] = value
    return 200, messages


def workload_ids(messages):
    return [m['data'] for m in messages if m.get('event') == 'workload']


def test_signed_in_user_receives_a_new_event_and_telemetry_ticks(world):
    timer = later(0.4, publish, ORG, world.ids.project, world.ids.insider, 'Started')
    status, messages = read(world.admin)
    timer.join()
    assert status == 200 and messages[0]['event'] == 'ready'
    new = [m for m in messages if m.get('event') == 'workload' and '"kind": "Started"' in m['data']]
    assert len(new) == 1 and new[0]['id'].isdecimal()
    assert any(m.get('event') == 'telemetry' for m in messages)


def test_another_organisations_events_never_arrive(world):
    # Replay from just before these events (history), plus one published while the stream is open (live). Replaying
    # from 0 would also work, but outbox.horizon rightly waits up to 3 s at each rolled-back sequence gap that other
    # test modules leave in the shared database, which is longer than this test's window.
    before = str(max_seq())
    mine = publish(ORG, world.ids.project, world.ids.insider)
    theirs = publish(world.ids.other_org, 'p-elsewhere', 'm-elsewhere')
    timer = later(0.3, publish, ORG, world.ids.project, world.ids.insider)
    status, messages = read(world.stranger, {'Last-Event-ID': before})
    timer.join()
    assert status == 200
    text = repr(messages)
    assert mine not in text and world.ids.project not in text
    assert [d for d in workload_ids(messages) if theirs not in d] == []  # nothing but their own organisation's notice
    assert any(theirs in d for d in workload_ids(messages))


def test_members_only_see_their_projects(world):
    before = str(max_seq())
    seen_by_project = publish(ORG, world.ids.project, 'someone-else')
    _, insider = read(world.insider, {'Last-Event-ID': before})
    _, outsider = read(world.outsider, {'Last-Event-ID': before})
    assert any(seen_by_project in d for d in workload_ids(insider))
    assert not any(seen_by_project in d for d in workload_ids(outsider))


def test_unauthenticated_and_bad_tokens_are_refused():
    with TestClient(app) as anon:
        assert anon.get('/api/v2/stream').status_code == 401
        assert anon.get('/api/v2/stream', headers={'Authorization': 'Bearer pact_not_a_real_token'}).status_code == 401


def test_suspension_cuts_an_open_stream_off(world, monkeypatch):
    monkeypatch.setattr(feed, 'WINDOW', 6.0)
    user, password = None, None
    with session(write=True) as db:
        user, password = identity.create_user(db, world.ids.admin, f'leaver{S}', 'consumer')
    client = TestClient(app)
    assert client.post('/api/v2/auth/login', json={'username': f'leaver{S}', 'password': password}).status_code == 200

    def suspend():
        with session(write=True) as db:
            identity.set_status(db, world.ids.admin, user.id, 'suspended', 'stream test')
    timer = later(0.5, suspend)
    started = time.monotonic()
    status, messages = read(client)
    timer.join()
    assert status == 200 and messages[-1] == {'event': 'end', 'data': '{"reason": "signed_out"}'}
    assert time.monotonic() - started < 4.0  # cut off at once, not at the end of the window
    assert client.get('/api/v2/stream').status_code == 401


def max_seq():
    with session() as db:
        return db.scalar(select(Event.seq).order_by(Event.seq.desc()).limit(1)) or 0


def test_resume_from_last_event_id_has_no_gaps_or_duplicates(world):
    published = [publish(ORG, world.ids.project, world.ids.insider, f'Step{i}') for i in range(3)]
    with session() as db:
        seqs = {e.entity_id: e.seq for e in db.scalars(select(Event).where(Event.entity_id.in_(published)))}
    first = seqs[published[0]]
    _, messages = read(world.admin, {'Last-Event-ID': str(first)})
    got = [int(m['id']) for m in messages if m.get('event') == 'workload']
    assert len(got) == len(set(got)), 'duplicate notices'
    assert seqs[published[1]] in got and seqs[published[2]] in got and first not in got
    assert got == sorted(got)
    _, again = read(world.admin, {'Last-Event-ID': str(max(got))})
    assert not [m for m in again if m.get('event') == 'workload' and int(m['id']) <= max(got)]


def test_a_backlog_is_drained_without_waiting_between_full_pages(world, monkeypatch):
    monkeypatch.setattr(feed, 'PAGE', 5)
    monkeypatch.setattr(feed, 'PAUSE', 0.5)  # 30 notices at 5 per poll would need 3 s with a pause after every poll
    before = str(max_seq())
    published = [publish(ORG, world.ids.project, world.ids.insider, f'Bulk{i}') for i in range(30)]
    _, messages = read(world.admin, {'Last-Event-ID': before})
    got = ' '.join(workload_ids(messages))
    assert all(w in got for w in published)


def test_each_person_may_hold_only_a_few_streams(world):
    slots = [feed.acquire(world.ids.insider) for _ in range(feed.MAX_STREAMS)]
    assert all(slots) and feed.acquire(world.ids.insider) is None
    response = world.insider.get('/api/v2/stream')
    assert response.status_code == 429 and 'live streams' in response.json()['detail']
    assert world.outsider.get('/api/v2/stream').status_code == 200  # a different person is unaffected
    for slot in slots:
        feed.release(world.ids.insider, slot)
    assert world.insider.get('/api/v2/stream').status_code == 200


def test_slots_expire_if_a_stream_never_closes(world):
    slot = feed.acquire('ghost-member', now=100.0)
    assert slot
    for _ in range(feed.MAX_STREAMS - 1):
        assert feed.acquire('ghost-member', now=100.0)
    assert feed.acquire('ghost-member', now=100.0) is None
    assert feed.acquire('ghost-member', now=100.0 + feed.WINDOW + feed.SLOT_GRACE + 1)  # stale slots were purged
