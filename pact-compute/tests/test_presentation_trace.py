from types import SimpleNamespace as Row
from contextlib import nullcontext

from pact.platform import api, metering


def test_job_chart_excludes_other_jobs_and_unstarted_work(monkeypatch):
    job = Row(id='demo', placement=[{'gpu_id':'board'}], progress={}, started_at=10, finished_at=20)
    db = Row(scalars=lambda stmt: [])
    monkeypatch.setattr(api, 'session', lambda: nullcontext(db))
    monkeypatch.setattr(api, 'workload_or_404', lambda *args: job)
    monkeypatch.setattr(api.inventory, 'workload_samples', lambda *args: [])
    hub = api.inventory.Hub()
    monkeypatch.setattr(api.inventory, 'HUB', hub)
    for t in (9,10,15,20,25):
        hub.add('board', t, {'util': t})
    def times():
        return [r['at'] for r in api.workload_metrics('demo', None, since=1)['live']['board']]
    assert times() == [10,15]
    job.started_at = None
    assert times() == []


def test_interval_trace_counts_boundaries_once_and_respects_fences():
    windows = [Row(start=t, end=t+10, charged=c, cost_millicents=600, status='verified' if c else 'suspect')
               for t,c in [(10, True),(20, False),(30, True)]]
    receipts = [Row(at=t,seq=i,payload={'step':step,'fence':attempt})
                for i,(t,step,attempt) in enumerate([(9,0,1),(10,1,1),(18,4,1),(20,8,1),(30,2,2),(39,4,2),(40,9,2)])]
    rows = metering.window_trace(windows, receipts)
    assert [r['sequences'] for r in rows] == [[1,2],[3],[4,5]]
    assert [r['step_change'] for r in rows] == [3,None,2]
    assert [r['billable_mc'] for r in rows] == [600,0,600]
    assert [r['new_cents'] for r in rows] == [0,0,1]
    assert rows[-1]['carry_mc'] == 200
    receipts[5].payload['fence'] = 3
    assert metering.window_trace(windows,receipts)[-1]['step_change'] is None
    assert metering.window_trace(windows,[])[0]['sequences'] == []
