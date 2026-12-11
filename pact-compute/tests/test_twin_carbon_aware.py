"""Carbon-aware scheduling in the digital twin (task S3): batch and training jobs wait for a cleaner half hour, at most
carbon_defer_hours; inference and interactive work never waits. A controlled day/night grid makes the effect testable."""
import os
import tempfile
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-twin-carbon-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())

from pact.platform.twin import engine, service, traces  # noqa: E402

DIRTY, CLEAN = 400.0, 100.0


@pytest.fixture(autouse=True)
def day_night_grid(monkeypatch):
    # 12 dirty hours then 12 clean hours, repeating (half-hour values).
    monkeypatch.setattr(traces, 'carbon_series', lambda path=None: [DIRTY] * 24 + [CLEAN] * 24)


def run(**overrides):
    base = {'trace': 'synthetic', 'nodes': 8, 'hours': 72, 'synthetic_load': 0.5, 'seed': 5}
    return engine.run(service.make_config({**base, **overrides}))


def test_carbon_aware_runs_cleaner_and_only_delays_deferrable_work():
    base, aware = run(), run(carbon_aware=True)
    assert base['summary']['carbon_deferred_jobs'] == 0
    assert aware['summary']['carbon_deferred_jobs'] > 0
    assert aware['summary']['mean_carbon_g_kwh'] < base['summary']['mean_carbon_g_kwh'] - 10
    assert aware['carbon_deferred_kinds'] and set(aware['carbon_deferred_kinds']) <= {'batch', 'train'}
    assert aware['summary']['longest_deferral_h'] <= 6.0 + 0.05  # the cap, plus at most one scheduling cycle
    # The price is honest: deferrable work waits longer; nothing else is held back by the policy.
    assert aware['wait_seconds']['batch']['p95'] > base['wait_seconds']['batch']['p95']


def test_deferral_cap_is_respected_and_runs_are_deterministic():
    short = run(carbon_aware=True, carbon_defer_hours=1)
    assert short['summary']['longest_deferral_h'] <= 1.0 + 0.05
    assert run(carbon_aware=True)['summary'] == run(carbon_aware=True)['summary']


def test_settings_are_validated():
    with pytest.raises(service.TwinError):
        service.make_config({'carbon_defer_hours': 100})
    with pytest.raises(service.TwinError):
        service.make_config({'carbon_defer_hours': -1})
    assert service.make_config({'carbon_aware': True}).carbon_defer_hours == 6.0
