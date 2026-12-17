"""Does the digital twin work as intended? Conservation, determinism, known answers and trace fidelity.

The full study (more seeds, larger runs, the comparison with real KAI) is scripts/twin_validation.py, which writes
reports/twin-validation. These tests keep the same checks small enough for the normal suite."""
import os
import statistics
import tempfile
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-twin-validation-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())

from pact.platform.twin import engine, traces, validation  # noqa: E402

HAVE_OPENB = (traces.ROOT / 'openb_pod_list_default.csv').exists()


def job(i, arrival, duration, tenant=0, kind='batch', profile='whole', count=1):
    return traces.TraceJob(f'j{i}', float(arrival), float(duration), profile, count, kind, tenant)


def workload(jobs, gpus=4, nodes=1):
    return [traces.TraceNode(f'n{i}', 'v100-32', gpus, 'test') for i in range(nodes)], jobs, {'trace': 'hand-written test workload'}


# ---------------------------------------------------------------- conservation

def test_every_job_is_accounted_for_once_including_requeued_and_rejected():
    """A job that was preempted and is waiting again at the end, a job too big for any node, and jobs cut by max_jobs
    must all appear in the summary: in_trace = rejected + after window + completed + running + waiting + requeued."""
    cfg = engine.TwinConfig(trace='synthetic', nodes=2, hours=6, seed=6, synthetic_load=1.4, tenants=2, quota_fraction=0.5, max_jobs=30)
    r = engine.run(cfg, record=True)
    s = r['summary']
    assert s['preemptions'] > 0 and s['jobs_requeued_at_end'] > 0  # the case the old summary lost
    assert s['jobs_in_trace'] == (s['jobs_rejected'] + s['jobs_after_window'] + s['jobs_completed'] + s['jobs_running_at_end']
                                  + s['jobs_waiting_at_end'] + s['jobs_requeued_at_end'])
    nodes, jobs, meta = traces.synthetic(2, 6, seed=6, load=1.4)
    assert s['jobs_in_trace'] == len(jobs) and s['jobs_rejected'] == len(jobs) - 30  # truncation is a rejection, not a silent drop


def test_too_big_jobs_are_rejected_not_dropped():
    r = engine.run(engine.TwinConfig(hours=1, tenants=1), workload=workload([job(0, 0, 60), job(1, 0, 60, count=16)]))
    assert r['summary']['jobs_rejected'] == 1 and r['summary']['jobs_completed'] == 1 and r['summary']['jobs_in_trace'] == 2


def test_timeline_replays_without_over_allocation_and_matches_the_ledger():
    cfg = engine.TwinConfig(trace='synthetic', nodes=3, hours=8, seed=5, synthetic_load=1.3, tenants=3, mtbf_hours=40, dishonest_fraction=0.34)
    r = engine.run(cfg, record=True)
    check = validation.check_timeline(r)
    assert check['ok'], check['problems'][:5]
    assert check['max_gpu_units'] <= 1 + 1e-9 and check['steps'] > 100
    assert check['final'] == {k: r['summary'][k] for k in check['final']}  # fold of the events = engine's own ledger


# ---------------------------------------------------------------- the scheduler sees borrowed work as borrowed

def test_running_work_admitted_over_quota_reaches_the_scheduler_as_borrowed(monkeypatch):
    """The live platform marks work admitted beyond its queue's quota (allocation.py, Workload.over_quota) and the
    scheduler reclaims that borrowed work first. The twin must pass the same flag, or it runs a different policy."""
    seen = []
    real = engine.schedule

    def spy(queues, gpus, running, pending, now, *a, **kw):
        seen.extend((r.id, r.over_quota) for r in running)
        return real(queues, gpus, running, pending, now, *a, **kw)
    monkeypatch.setattr(engine, 'schedule', spy)
    # 4 GPUs, 2 tenants, quota 1 GPU each: tenant 0's second job is borrowed, its first is not
    jobs = [job(0, 0, 3600), job(1, 0, 3600), job(2, 600, 60, tenant=1)]
    engine.run(engine.TwinConfig(hours=1, tenants=2, quota_fraction=0.5, cycle_s=5), workload=workload(jobs))
    flags = dict(seen)
    assert flags == {'j0': False, 'j1': True}


# ---------------------------------------------------------------- known answers

def test_a_lone_job_on_an_empty_cluster_starts_at_once_and_runs_its_duration():
    r = engine.run(engine.TwinConfig(hours=1, tenants=1), workload=workload([job(0, 100, 900)]), record=True)
    ledger = validation.check_timeline(r)['jobs']['j0']
    assert ledger['first_start'] == 100 and ledger['finished'] == 1000 and r['wait_seconds']['batch']['p50'] == 0


def test_near_zero_load_waits_at_most_one_scheduling_cycle():
    r = engine.run(engine.TwinConfig(trace='synthetic', nodes=4, hours=24, seed=2, synthetic_load=0.1, tenants=2), record=True)
    waits = validation.waits(r)
    assert waits and max(waits) <= r['config']['cycle_s'] and statistics.median(waits) == 0


def test_doubling_capacity_at_a_fixed_workload_lowers_the_wait():
    nodes, jobs, _ = traces.synthetic(2, 12, seed=4, load=1.1)
    small = engine.run(engine.TwinConfig(hours=12, tenants=4), workload=(nodes, jobs, {}), record=True)
    double = engine.run(engine.TwinConfig(hours=12, tenants=4), workload=(nodes + [traces.TraceNode(n.id + 'b', n.catalog_id, n.gpus, 'x') for n in nodes], jobs, {}),
                        record=True)
    a, b = validation.waits(small), validation.waits(double)
    assert statistics.fmean(b) < statistics.fmean(a) and validation.pct(b, 0.95) <= validation.pct(a, 0.95)


def test_same_seed_same_result_and_seeds_differ():
    cfg = dict(trace='synthetic', nodes=2, hours=6, tenants=2)
    a, b = engine.run(engine.TwinConfig(**cfg, seed=1)), engine.run(engine.TwinConfig(**cfg, seed=1))
    c = engine.run(engine.TwinConfig(**cfg, seed=2))
    a.pop('runtime_s'), b.pop('runtime_s'), c.pop('runtime_s')
    assert a == b and a['summary'] != c['summary']


# ---------------------------------------------------------------- trace fidelity and the KAI comparison

@pytest.mark.skipif(not HAVE_OPENB, reason='openb trace not present')
def test_openb_sample_keeps_the_trace_mix():
    f = validation.trace_fidelity(nodes=20, hours=1, seeds=[1, 2, 3])
    assert f['gpu_count']['max_abs_diff'] < 0.1 and f['fractional_share']['abs_diff'] < 0.15
    assert f['qos']['max_abs_diff'] < 0.2 and f['arrival_compression']['factor'] > 1


@pytest.mark.skipif(not HAVE_OPENB, reason='openb trace not present')
def test_the_twin_gets_the_same_slice_as_the_kai_replay():
    """B's S1 replay (scripts/replay_openb_k8s.py) samples with traces.sample_openb; the twin must see the same pods."""
    nodes, jobs, meta = traces.sample_openb(2, 0.1, 1, load=0.85)
    assert meta['first_pod'] == 'openb-pod-0241' and len(jobs) == 35 and sum(n.gpus for n in nodes) == 10
