"""Live collusion watch (campus/live.py, platform/collusion.py): the step-wise market, the online detector and its API."""
import os
import tempfile
import time
from pathlib import Path

state = tempfile.TemporaryDirectory(prefix='pact-collusion-watch-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from pact.campus import live, market  # noqa: E402


@pytest.mark.parametrize('kinds', [('punisher', 'punisher'), ('competitive', 'scarcity'), ('follower', 'fixed_premium')])
def test_live_market_with_two_producers_reproduces_run_episode(kinds):
    episode = market.run_episode([live.make_agent(k, i) for i, k in enumerate(kinds)], ticks=168, seed=3, record=False)
    stepped = live.LiveMarket([live.make_agent(k, i) for i, k in enumerate(kinds)], seed=3)
    for _ in range(168):
        stepped.step()
    assert stepped.history == episode.prices
    assert [round(p, 6) for p in stepped.profits] == [round(p, 6) for p in episode.profits]


def run(seed=1, hours=120, **kw):
    watch = live.Watch('collusive_pair', seed=seed, **kw)
    watch.step(hours)
    return watch


def test_detector_flags_the_colluding_pair_and_not_the_competitive_producer():
    watch = run()
    a, b, c = (watch.detector(i) for i in range(3))
    assert a['confirmed'] and b['confirmed'] and not c['confirmed']
    assert a['automaton']['motif_score'] == b['automaton']['motif_score'] == 1.0 and c['automaton']['motif_score'] == 0.0
    # Each colluder was probed on a copy of the market: it cut and stayed down while the untouched copy held the high price.
    for d in (a, b):
        probe = next(p for p in d['live_probes'] if p['punishes'])
        assert probe['before'] == live.HIGH and max(probe['after'][:2]) < live.HIGH and min(probe['control']) == live.HIGH
    # The competitive producer never holds a high price, so it is never probed and never flagged.
    assert all(p['status'] == 'skipped' for p in watch.probes if p['target'] == 2)
    alerts = watch.view()['alerts']
    assert [(x['pair'], x['active']) for x in alerts] == [(['A', 'B'], True)]
    # The live market itself is not disturbed by probing: the colluders hold the monopoly price throughout.
    assert {tuple(row['prices'][:2]) for row in watch.rows} == {(live.HIGH, live.HIGH)}


def test_detector_is_deterministic_under_the_seed():
    first, second = run(seed=5, hours=96).view(), run(seed=5, hours=96).view()
    assert first['rows'] == second['rows'] and first['alerts'] == second['alerts'] and first['tally'] == second['tally']
    assert first['alerts'][0]['t'] == second['alerts'][0]['t']


def test_switching_a_colluder_to_competitive_clears_the_alert():
    watch = run(hours=60)
    assert watch.view()['alerts'][0]['active']
    watch.set_agent(1, 'competitive')
    watch.step(48)
    view = watch.view()
    assert not any(a['active'] for a in view['alerts'])
    assert not view['detectors'][1]['confirmed']


def test_markup_threshold_raises_false_alarms_that_the_motif_does_not():
    """A scarcity pricer charges high prices when demand is high: legitimate, but the markup threshold flags it."""
    watch = run(hours=60)
    watch.set_agent(2, 'scarcity')
    watch.step(200)
    tally = watch.view()['tally']
    assert tally['markup']['legitimate'] > 0
    assert tally['motif']['legitimate'] == 0 and tally['impulse']['legitimate'] == 0
    assert tally['motif']['collusive'] > 0


def test_rule_shield_lowers_deadline_prices_but_does_not_hide_the_strategy():
    off, on = run(hours=336), run(hours=336, shield=True)
    deadline = lambda w: [r['prices'][0] for r in w.rows if r['phase'] == 'deadline']  # noqa: E731
    assert max(deadline(on)) <= 1.2 < min(deadline(off))
    assert on.view()['alerts'] and on.detector(0)['confirmed']


def test_q_learning_pair_is_not_confirmed_as_collusive():
    """Measured, not assumed: the self-play Q-learners price above competitive at times but show no punishment motif."""
    watch = live.Watch('q_learning_pair', seed=1)
    watch.step(96)
    view = watch.view()
    assert all(d['automaton']['motif_score'] < live.MOTIF_THRESHOLD for d in view['detectors'])
    assert not view['alerts']


# ---------------------------------------------------------------- API

@pytest.fixture(scope='module')
def client():
    from pact.api import app
    with TestClient(app) as c:
        r = c.post('/api/v2/auth/login', json={'username': 'admin', 'password': os.environ['PACT_ADMIN_PASSWORD']})
        assert r.status_code == 200, r.text
        yield c


def test_api_streams_the_default_and_opens_one_integrity_finding(client):
    started = client.post('/api/v2/collusion/watch', json={})
    assert started.status_code == 200, started.text
    body = started.json()
    assert body['cast'] == 'collusive_pair' and body['kinds'] == ['punisher', 'punisher', 'competitive'] and body['hour'] == 0
    watch_id, after = body['id'], 0
    for _ in range(4):
        step = client.post(f'/api/v2/collusion/watch/{watch_id}/step', json={'hours': 12, 'after': after}).json()
        assert len(step['rows']) == 12 and step['rows'][0]['t'] == after
        after = step['hour']
    assert step['alerts'] and step['alerts'][0]['active'] and step['alerts'][0]['finding']
    again = client.post(f'/api/v2/collusion/watch/{watch_id}/step', json={'hours': 2, 'after': after}).json()
    assert again['alerts'][0]['finding'] == step['alerts'][0]['finding']  # one finding per alert
    scan = client.get('/api/v2/integrity', params={'only': 'collusion_watch'}).json()
    found = [f for f in scan['findings'] if f['evidence'].get('watch') == watch_id]
    assert len(found) == 1 and found[0]['kind'] == 'collusion_watch'
    evidence = found[0]['evidence']
    assert evidence['source'] == 'simulated agents' and [p['producer'] for p in evidence['producers']] == ['A', 'B']
    assert all(p['live_probe']['punishes'] and p['automaton_states'] >= 2 for p in evidence['producers'])
    controlled = client.post(f'/api/v2/collusion/watch/{watch_id}/control', json={'producer': 1, 'strategy': 'competitive', 'after': after}).json()
    assert controlled['kinds'][1] == 'competitive' and not controlled['alerts'][0]['active']
    assert client.post(f'/api/v2/collusion/watch/{watch_id}/control', json={'shield': True}).json()['shield'] is True


def test_api_watch_belongs_to_its_owner(client):
    from pact.api import app
    from pact.db import Member, session
    from pact.security import password_digest
    from sqlalchemy import select
    name = f'cw-other-{int(time.time() * 1000) % 10 ** 7}'
    with session(write=True) as db:
        org = db.scalar(select(Member.org_id).where(Member.username == 'admin'))
        db.add(Member(org_id=org, username=name, password=password_digest('collusion-watch-password'), role='researcher'))
    other = TestClient(app)
    assert other.post('/api/v2/auth/login', json={'username': name, 'password': 'collusion-watch-password'}).status_code == 200
    watch_id = client.post('/api/v2/collusion/watch', json={'cast': 'competitive'}).json()['id']
    assert other.post(f'/api/v2/collusion/watch/{watch_id}/step', json={'hours': 1}).status_code == 404
    assert other.get('/api/v2/collusion/offers').status_code == 403
    assert client.get('/api/v2/collusion/offers').status_code == 200
