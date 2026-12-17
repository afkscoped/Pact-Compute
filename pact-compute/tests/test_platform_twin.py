"""Digital twin: trace replay, determinism, and the effects the twin exists to show (reclaim and verification)."""
import json
import os
import tempfile
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-platform-twin-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())

from pact.platform.twin import engine, service, traces  # noqa: E402

HAVE_OPENB = (traces.ROOT / 'openb_pod_list_default.csv').exists()


@pytest.mark.skipif(not HAVE_OPENB, reason='openb trace not present')
def test_openb_replay_keeps_trace_shapes():
    nodes, jobs, meta = traces.sample_openb(24, 6, seed=3)
    assert len(nodes) >= 7 and {n.source_model for n in nodes} >= {'G2', 'T4'}  # stratified by model
    assert jobs and all(0 <= j.arrival <= 6 * 3600 for j in jobs)
    assert any(j.profile.startswith('fraction-') for j in jobs)  # fractional GPU requests survive
    assert meta['pods_replayed'] == len(jobs) and 'compressed' in meta['arrivals']
    assert sorted(j.arrival for j in jobs) == [j.arrival for j in jobs]  # creation order kept


def test_synthetic_run_is_deterministic_and_consistent():
    cfg = engine.TwinConfig(trace='synthetic', nodes=4, hours=12, seed=11)
    a, b = engine.run(cfg), engine.run(cfg)
    assert a['summary'] == b['summary']
    s = a['summary']
    assert 0 < s['busy_rate'] <= s['allocation_rate'] <= 1
    assert s['energy_kwh'] > 0 and s['carbon_kg'] > 0 and 0 < s['jain_fairness'] <= 1
    assert a['provenance'] == 'simulated' and len(a['series']) == 13  # hourly, both ends


def test_reclaim_and_priority_preemption_cut_inference_waits():
    base = dict(trace='synthetic', nodes=8, hours=24, seed=7)
    on = engine.run(engine.TwinConfig(**base))
    off = engine.run(engine.TwinConfig(**base, reclaim=False))
    assert on['summary']['preemptions'] > 0 and off['summary']['preemptions'] == 0
    assert on['wait_seconds']['inference']['p50'] < off['wait_seconds']['inference']['p50']


def test_verification_catches_dishonest_nodes():
    base = dict(trace='synthetic', nodes=8, hours=24, seed=7, dishonest_fraction=0.25)
    on = engine.run(engine.TwinConfig(**base))['integrity']
    off = engine.run(engine.TwinConfig(**base, verification=False))['integrity']
    assert on['nodes_caught'] == on['dishonest_nodes'] == 2 and off['nodes_caught'] == 0
    assert on['fake_share_of_billing'] < 0.02 < off['fake_share_of_billing']


def test_failures_lose_work_since_last_checkpoint():
    r = engine.run(engine.TwinConfig(trace='synthetic', nodes=4, hours=24, mtbf_hours=50, reclaim=False, seed=5))
    assert r['summary']['gpu_failures'] > 0 and r['summary']['lost_gpu_hours'] > 0


def test_service_runs_variants_and_validates():
    with pytest.raises(service.TwinError):
        service.make_config({'nodes': 0})
    with pytest.raises(service.TwinError):
        service.make_config({'bogus': 1})
    doc = service.start('org-a', 'tester', {'trace': 'synthetic', 'nodes': 4, 'hours': 6}, [{'name': 'spread', 'overrides': {'strategy': 'spread'}}], wait=True)
    assert doc['status'] == 'succeeded' and [r['name'] for r in doc['results']] == ['base', 'spread']
    assert doc['variants'][0]['overrides'] == {'strategy': 'spread'}
    assert 'allocation_rate_delta' in doc['comparison'][1]
    assert any(row['id'] == doc['id'] for row in service.listing('org-a'))
    assert service.get('org-b', doc['id']) is None and not any(row['id'] == doc['id'] for row in service.listing('org-b'))
    fleet = [traces.TraceNode('lab-1', 'rtx-4090', 2, 'bridge'), traces.TraceNode('lab-2', 'tesla-t4', 4, 'native')]
    r = engine.run(engine.TwinConfig(hours=6, nodes=1), fleet=fleet)
    assert r['capacity_gpus'] == 6 and r['trace']['fleet_nodes'] == 2


def test_runs_keep_a_replayable_timeline_per_result():
    from pact.platform.twin import validation
    doc = service.start('org-t', 'tester', {'trace': 'synthetic', 'nodes': 2, 'hours': 4, 'tenants': 2},
                        [{'name': 'no reclaim', 'overrides': {'reclaim': False}}], wait=True)
    assert doc['status'] == 'succeeded' and all(r['timeline']['events'] > 0 for r in doc['results'])
    for index in (0, 1):
        tl = service.timeline('org-t', doc['id'], index)
        assert tl['name'] == doc['results'][index]['name'] and tl['provenance'] == 'simulated'
        check = validation.check_timeline({'timeline': tl})
        assert check['ok'] and check['final'] == {k: tl['summary'][k] for k in check['final']}
    assert service.timeline('org-other', doc['id'], 0) is None  # another organisation's run
    assert service.timeline('org-t', doc['id'], 2) is None      # no such result
    stored = json.loads(service._path(doc['id']).read_text(encoding='utf-8'))['results'][0]['timeline']
    assert set(stored) == {'events', 'jobs'}  # the run file keeps only the size; the events live in their own file
