"""G1: process evidence is scoped to each GPU, workload and execution fence."""
from types import SimpleNamespace
import sys
import time

import pytest

from pact.platform import inventory, verification
from pact.platform.agent.gpu import Probe


def sample(at=1, processes=None, supported=True):
    return {'at': at, 'processes_supported': supported, 'ownership_supported': True,
            'mem_used_mib': 1000, 'processes': processes if processes is not None else [
                {'pid': 12, 'mem_mib': 500, 'sm_util': 80, 'ours': True, 'workload': 'work', 'fence': 2}]}


def check(rows, **kw):
    return verification.process_check(rows, 'work', fence=2, **kw)


def test_process_presence_is_checked_on_every_placed_gpu():
    rows = [sample(i) for i in range(10)]
    assert check({'a': rows, 'b': rows})['status'] == 'ok'
    result = check({'a': rows, 'b': [sample(i, []) for i in range(10)]})
    assert result['status'] == 'absent'
    assert result['gpus']['b']['present_samples'] == 0
    assert verification.interval_status(process_result=result) == 'suspect'


def test_unknown_and_short_windows_do_not_accuse_a_process():
    assert check({'a': [sample(1, [], False)]})['status'] == 'unknown'
    assert check({'a': [sample(1, [])]})['status'] == 'unknown'
    assert check({'a': []})['status'] == 'unknown'
    result = check({'a': [sample(i, supported=False) for i in range(10)]})
    assert verification.interval_status(process_result=result) == 'verified'


def test_foreign_usage_is_shared_and_never_a_process_failure():
    foreign = {'pid': 20, 'mem_mib': 100, 'sm_util': 10, 'ours': False}
    rows = [{**sample(i), 'processes': sample()['processes'] + [foreign]} for i in range(10)]
    result = check({'a': rows})
    assert result['status'] == 'shared' and result['shared_gpu']
    assert verification.interval_status(process_result=result) == 'verified'


def test_sharing_does_not_hide_inconsistent_physics_on_another_gpu():
    rows = [{'at': i, 'util': 99, 'power_w': 2, 'sm_clock_mhz': 100, 'temp_c': 70} for i in range(10)]
    result = verification.physics_multi({'a': (rows, {'power_w': 75}), 'b': (rows, {'power_w': 75})},
                                       {'gpus': {'a': {'shared_gpu': True}}})
    assert result['status'] == 'suspect' and result['gpus']['b'] == 'suspect'
    assert result['gpus']['a'] == 'unknown'


def test_stale_fence_and_another_workload_do_not_count_as_our_attempt():
    for fields in ({'fence': 1}, {'workload': 'other'}, {'ours': False}):
        proc = {**sample()['processes'][0], **fields}
        assert check({'a': [sample(i, [proc]) for i in range(10)]})['status'] == 'absent'


def test_sampling_gaps_and_partial_presence_are_reported_honestly():
    rows = [sample(1), sample(2, []), sample(40, [])]
    result = check({'a': rows})
    assert result['status'] == 'unknown'
    assert result['gpus']['a']['largest_gap_s'] == 38
    assert result['gpus']['a']['presence_fraction'] == pytest.approx(1 / 3)


def test_aggregation_retains_process_windows_for_restart_verification():
    rows = [sample(i) for i in range(10)]
    aggregate = inventory.aggregate([(r['at'], r) for r in rows])
    assert len(aggregate['process_samples']) == 10
    assert check({'a': [aggregate]})['status'] == 'ok'
    assert aggregate['process_samples'][0]['at'] == 0


class FakeNvml:
    def nvmlDeviceGetHandleByIndex(self, i):
        return i

    def nvmlDeviceGetUtilizationRates(self, h):
        return SimpleNamespace(gpu=80, memory=10)

    def nvmlDeviceGetMemoryInfo(self, h):
        return SimpleNamespace(used=1024, free=4096)

    def nvmlDeviceGetComputeRunningProcesses(self, h):
        return [SimpleNamespace(pid=12, usedGpuMemory=None)]


def probe(nvml):
    p = Probe.__new__(Probe)
    p.nvml = nvml
    p.energy_base = {}
    return p


def test_nvml_unknown_memory_stays_null_and_no_process_names_leave_host():
    row = probe(FakeNvml())._nvml_sample(0, 10)
    assert row['processes_supported'] is True
    assert row['processes'] == [{'pid': 12, 'mem_mib': None, 'sm_util': None}]


def test_nvml_unsupported_is_explicit_and_does_not_crash():
    class Unsupported(FakeNvml):
        def nvmlDeviceGetComputeRunningProcesses(self, h):
            raise RuntimeError('NotSupported')
    row = probe(Unsupported())._nvml_sample(0, 10)
    assert row['processes_supported'] is False
    assert row['processes'] == []


def test_executor_tracks_children_but_rejects_reused_pid(monkeypatch, tmp_path):
    from pact.platform.agent.executor import Executor
    class Process:
        def __init__(self, pid, created=100):
            self.pid, self.created = pid, created
        def create_time(self):
            return self.created
        def parents(self):
            return [Process(12)] if self.pid == 20 else []
    monkeypatch.setitem(sys.modules, 'psutil', SimpleNamespace(Process=Process, Error=RuntimeError))
    executor = Executor(tmp_path, str)
    executor.tasks['work'] = SimpleNamespace(process=SimpleNamespace(pid=12), process_created_at=100,
        started_at=100, finished=False, id='work', fence=2)
    rows = executor.annotate_processes([sample(200, [{'pid': 20, 'mem_mib': None, 'sm_util': None}])])
    assert rows[0]['processes'][0]['workload'] == 'work'
    assert rows[0]['processes'][0]['fence'] == 2
    executor.tasks['work'].process_created_at = 99  # same numeric PID, a different process lifetime
    rows = executor.annotate_processes([sample(200, [{'pid': 12, 'mem_mib': None, 'sm_util': None}])])
    assert rows[0]['processes'][0]['ours'] is False


from test_platform_allocation import world  # noqa: E402,F401 shared isolated SQLite fixture


def test_agent_sync_process_evidence_controls_interval_status(world):
    from pact.db import session
    from pact.platform import allocation, metering
    from pact.platform.models import Workload
    with session(write=True) as db:
        node = inventory.node_for_token(db, world['node_token'])
        allocation.agent_sync(db, node, {})
        w = allocation.submit(db, world['asha'], world['vision'], 'gemm-burn', pool=world['rpool'], max_seconds=300)
        allocation.tick(db, world['admin'].org_id)
        assert w.status == 'admitted'
        now = time.time() // 10 * 10  # on a 10 s boundary: the server persists telemetry in whole 10 s buckets
        allocation.agent_sync(db, node, {'workloads': [{'id': w.id, 'fence': w.fence, 'state': 'running', 'started_at': now}]}, now)
        rows = [{**sample(now + i, []), 'index': 0, 'util': 90 + i % 3, 'power_w': 70 + i % 3,
                 'temp_c': 65 + i % 2, 'sm_clock_mhz': 2300} for i in range(10)]
        allocation.agent_sync(db, node, {'telemetry': rows}, now + 10)
        intervals = metering.meter(db, w, now + 10, samples_for=allocation._samples_for(db))
        assert len(intervals) == 1 and intervals[0].status == 'suspect'
        assert not intervals[0].charged and w.verification['process']['status'] == 'absent'
        wid = w.id
    inventory.HUB.clear()  # persisted process windows survive controller restart
    with session() as db:
        w = db.get(Workload, wid)
        stored = allocation._samples_for(db)(w.placement[0]['gpu_id'], now, now + 10)
        assert verification.process_check({'gpu': stored}, wid, w.fence)['status'] == 'absent'
