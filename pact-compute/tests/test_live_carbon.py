"""Live GB carbon intensity (task C2): NESO forecast with a cache, a stale-cache and recorded-file fallback, and its use
in the digital twin. The network is never called: the fetcher is replaced in every test."""
import json
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-live-carbon-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')

from pact import carbon  # noqa: E402
from pact.platform.twin import engine, service as twin  # noqa: E402


def snapshot(now, intensity=150.0, hours=24):
    return {'source': 'test', 'zone': 'GB', 'retrieved_at': now, 'unit': 'gCO2/kWh',
            'intervals': [{'start': now - 600 + i * 1800, 'end': now - 600 + (i + 1) * 1800, 'intensity': intensity + i} for i in range(hours * 2)]}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(carbon, 'LIVE_CARBON', tmp_path / 'live-carbon.json')
    monkeypatch.setattr(carbon, '_last_attempt', 0.0)
    monkeypatch.setenv('PACT_LIVE_CARBON', '1')
    yield


def test_fresh_fetch_is_live_and_reports_the_current_interval(monkeypatch):
    now = time.time()
    calls = []

    def fetch():
        calls.append(1)
        snap = snapshot(now)
        carbon.LIVE_CARBON.write_text(json.dumps(snap))
        return snap
    monkeypatch.setattr(carbon, 'refresh_gb', fetch)
    feed = carbon.gb_feed(now)
    assert feed['source'] == 'live' and feed['intensity_now'] == 150.0 and len(feed['intervals']) == 48
    assert feed['cleanest']['intensity'] == 150.0
    carbon.gb_feed(now + 60)
    assert len(calls) == 1  # served from the cache while it is fresh


def test_failed_fetch_falls_back_to_stale_cache_then_recorded(monkeypatch):
    now = time.time()
    carbon.LIVE_CARBON.write_text(json.dumps(snapshot(now - 7200)))  # two hours old, still covers now
    calls = []

    def broken():
        calls.append(1)
        raise OSError('network down')
    monkeypatch.setattr(carbon, 'refresh_gb', broken)
    feed = carbon.gb_feed(now)
    assert feed['source'] == 'cached' and feed['intensity_now'] is not None and 'h ago' in feed['note']
    carbon.gb_feed(now + 30)
    assert len(calls) == 1  # no retry storm: one attempt per retry window
    carbon.LIVE_CARBON.unlink()
    monkeypatch.setattr(carbon, '_last_attempt', 0.0)
    feed = carbon.gb_feed(now)
    assert feed['source'] == 'recorded' and feed['intensity_now'] is not None and 'not today' in feed['note']


def test_disabled_live_feed_never_calls_the_network(monkeypatch):
    monkeypatch.setenv('PACT_LIVE_CARBON', '0')
    monkeypatch.setattr(carbon, 'refresh_gb', lambda: pytest.fail('network called'))
    assert carbon.gb_feed()['source'] == 'recorded'


def test_twin_accepts_live_carbon_and_records_its_source(monkeypatch):
    now = time.time()
    def fetch():
        snap = snapshot(now, 90.0)
        carbon.LIVE_CARBON.write_text(json.dumps(snap))
        return snap
    monkeypatch.setattr(carbon, 'refresh_gb', fetch)
    with pytest.raises(twin.TwinError):
        twin.make_config({'carbon': 'tomorrow'})
    config = twin.make_config({'carbon': 'live', 'hours': 2, 'nodes': 4, 'trace': 'synthetic'})
    result = engine.run(config)
    assert result['carbon_source'] == 'live'
    recorded = engine.run(twin.make_config({'hours': 2, 'nodes': 4, 'trace': 'synthetic'}))
    assert recorded['carbon_source'] == 'recorded'


def test_notes_say_when_live_fetching_is_switched_off(monkeypatch):
    monkeypatch.setenv('PACT_LIVE_CARBON', '0')
    monkeypatch.setattr(carbon, 'refresh_gb', lambda: pytest.fail('network called'))
    now = time.time()
    carbon.LIVE_CARBON.write_text(json.dumps(snapshot(now - 7200)))
    feed = carbon.gb_feed(now)
    assert feed['source'] == 'cached' and 'switched off' in feed['note'] and 'could not be reached' not in feed['note']
    carbon.LIVE_CARBON.unlink()
    feed = carbon.gb_feed(now)
    assert feed['source'] == 'recorded' and 'switched off' in feed['note'] and 'unavailable' not in feed['note']
