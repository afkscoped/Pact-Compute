import csv
from types import SimpleNamespace

from pact.platform.agent import __main__ as agent
from pact.platform.agent.gpu import Probe


def test_export_separates_attempts_and_unknowns(tmp_path):
    from pact.platform.agent.metrics import record
    task = SimpleNamespace(id='job1', fence=4, finished=False, progress={'tflops': 1.2},
                           spec={'gpu_indices': [0], 'template': 'gemm-burn'})
    rows = [{'index': 0, 'at': 12, 'power_w': 0, 'throttle': []}, {'index': 1, 'at': 12}]
    record(tmp_path, [task], rows, 'nvml')
    record(tmp_path, [task], rows, 'nvml')
    with (tmp_path / 'job1-4.csv').open() as f:
        data = list(csv.DictReader(f))
    assert len(data) == 2
    assert data[0]['tflops'] == '1.2' and data[0]['power_w'] == '0'
    assert data[0]['fan_pct'] == '' and data[0]['xid'] == ''


def test_benchmark_cli_success(monkeypatch):
    monkeypatch.setattr(agent, 'cmd_benchmark', lambda _: [{'measured': True}])
    assert not agent.main(['benchmark'])


def test_nvml_counter_error_does_not_lose_other_fields():
    def missing(_):
        raise RuntimeError('unknown')
    from collections import Counter
    probe = Probe.__new__(Probe)
    probe.errors = Counter()
    probe.nvml = SimpleNamespace(nvmlDeviceGetHandleByIndex=lambda i: i,
        nvmlDeviceGetUtilizationRates=missing, nvmlDeviceGetMemoryInfo=missing,
        nvmlDeviceGetFanSpeed=lambda _: 42, nvmlDeviceGetPowerUsage=lambda _: 31000)
    row = probe._nvml_sample(0, 5)
    assert row['fan_pct'] == 42 and row['power_w'] == 31
    assert row.get('util') is None
    assert probe.errors['nvmlDeviceGetUtilizationRates'] == 1


def test_hot_passport_requires_retest_without_acceptance():
    from pact.platform.verification import passport_check
    measured = {'fp32_tflops': 0.2, 'mem_bandwidth_gbs': 110}
    assert passport_check('gtx-1650', measured)['status'] == 'mismatch'
    verdict = passport_check('gtx-1650', dict(measured, thermal_throttling=True))
    assert verdict['status'] == 'retest' and verdict['perf_factor'] is None


def test_restrict_templates_and_module(monkeypatch):
    from pact.platform.agent.executor import Task
    monkeypatch.setenv('PACT_ALLOWED_TEMPLATES', 'gemm-burn,embeddings')
    for template in ('gemm-burn', 'resnet50-train'):
        task = SimpleNamespace(spec={'template': template, 'module': 'pact.platform.workloads.resnet_train'})
        Task.start(task)
        assert task.state == 'failed' and 'policy' in task.message


def test_windows_gtx_precision_policy():
    from pact.platform.workloads.resnet_train import use_amp
    assert not use_amp('win32', 'NVIDIA GeForce GTX 1650')
    assert use_amp('win32', 'NVIDIA GeForce RTX 4050 Laptop GPU')


def test_load_mix_is_short_distinct_and_in_catalogue():
    from pact.platform.experiments import mix
    from pact.platform.workloads import TEMPLATES
    import pytest
    with pytest.raises(ValueError):
        mix(['a'] * 5)
    plan = mix(['a', 'b', 'c', 'd', 'e'])
    assert len(plan) == 5 and all(item['max_hours'] <= 1/60 for item in plan)
    assert all(TEMPLATES[item['template']]['module'] for item in plan)
    with pytest.raises(ValueError):
        mix(['a', 'nithesh-gtx1650', 'c', 'd', 'e'])


def test_replay_requires_both_directions():
    from pact.platform.experiments import report
    import pytest
    def sample(a, b):
        return {'provenance': 'real', 'workload': {'status': 'succeeded', 'placement': [{'node_id': a}]},
                'reexecution': {'node': b, 'status': 'identical', 'workload_id': 'check'}}
    assert report([sample('a','b'), sample('b','a')])['agreements'] == 2
    with pytest.raises(ValueError):
        report([sample('a','b'), sample('a','b')])


def test_hot_passport_does_not_release_burn_in():
    from pact.platform.allocation import apply_passport
    gpu = SimpleNamespace(catalog_id='gtx-1650', rep_beta=1)
    node = SimpleNamespace(id='gpu', lifecycle='burn-in')
    db = SimpleNamespace(get=lambda *args: gpu)
    apply_passport(db, node, [{'index': 0, 'measured': True, 'fp32_tflops': 0.15, 'thermal_throttling': True}])
    assert node.lifecycle == 'burn-in' and gpu.rep_beta == 1
