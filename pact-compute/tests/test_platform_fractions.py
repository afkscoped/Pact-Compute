from types import SimpleNamespace
import sys
import pytest
from pact.platform.workloads import sdk
from pact.platform.agent.executor import Task


def test_visible_device_zero_and_fraction_environment(tmp_path, monkeypatch):
    calls = []
    torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True,
                            set_per_process_memory_fraction=lambda fraction, index: calls.append((fraction, index))), device=lambda x: x)
    monkeypatch.setitem(sys.modules, 'torch', torch)
    task = Task({'id': 'fraction', 'fence': 1, 'gpu_indices': [3], 'memory_fraction': 0.5}, tmp_path, lambda _: '')
    env = task.environment()
    assert env['CUDA_VISIBLE_DEVICES'] == '3' and env['PACT_MEMORY_FRACTION'] == '0.5'
    monkeypatch.setenv('PACT_MEMORY_FRACTION', env['PACT_MEMORY_FRACTION'])
    assert sdk.device() == 'cuda:0'
    assert calls == [(0.5, 0)]


@pytest.mark.parametrize('system,release', [('Windows', '11'), ('Linux', 'microsoft-standard-WSL2'), ('Linux', '6.8')])
def test_fraction_label_does_not_claim_unmanaged_mps(monkeypatch, system, release):
    from pact.platform.agent import gpu
    monkeypatch.setattr(gpu.platform, 'system', lambda: system)
    monkeypatch.setattr(gpu.platform, 'release', lambda: release)
    assert gpu.fraction_capabilities()['fraction_mode'] == 'memory-limit + time-slicing'


def test_fraction_allocation_failure_has_actionable_message(monkeypatch):
    class OOM(RuntimeError):
        pass
    def allocate(*a, **kw):
        raise OOM('allocator limit')
    fake = SimpleNamespace(empty=allocate, uint8='uint8', cuda=SimpleNamespace(OutOfMemoryError=OOM))
    monkeypatch.setitem(sys.modules, 'torch', fake)
    monkeypatch.setenv('PACT_MEMORY_FRACTION', '0.5')
    with pytest.raises(RuntimeError, match='50% memory share'):
        sdk.try_allocation(3, SimpleNamespace(type='cuda'))
