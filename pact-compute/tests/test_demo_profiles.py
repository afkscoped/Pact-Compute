import importlib.util
from pathlib import Path
import pytest
from pact.gpu_task import safe_reading
from pact.platform.evidence import archive_series

ROOT = Path(__file__).resolve().parents[1]


def test_profiles_are_disjoint(monkeypatch):
    roots, ports = set(), set()
    for name in ('independent', 'replay', 'shared', 'faculty-demo'):
        monkeypatch.setenv('PACT_DEMO_PROFILE', name)
        spec = importlib.util.spec_from_file_location('demo_launcher', ROOT / 'scripts/demo.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if name == 'independent':
            from pact.platform.slice_study import study
            from pact.platform.work_tariff import example
            report = dict(entries=[1], slicing=study(), tariff_example=example())
            module.check_evidence(report, archive_series())
            with pytest.raises(ValueError, match='Missing replay'):
                module.check_evidence(report, [])
            report['tariff_example']['journal'][0]['project'] += 1
            with pytest.raises(ValueError, match='journal'):
                module.check_evidence(report, archive_series())
        roots.add(module.STATE)
        ports.add(module.PORT)
        assert module.STATE.parent == ROOT / '.local'
        assert module.AGENT_HOME.parent == module.STATE
    assert len(roots) == len(ports) == 4
    monkeypatch.setenv('PACT_DEMO_PROFILE', '../shared')
    with pytest.raises(SystemExit):
        spec.loader.exec_module(module)


def test_no_load_on_restricted_device_or_unsafe_reading():
    assert safe_reading('RTX 4050, 55, 0x01', 70)
    assert not safe_reading('RTX 3060, 70, 0x0', 70)
    assert not safe_reading('RTX 3060, 50, 0x40', 70)
    assert not safe_reading('GTX 1650, 40, 0x0', 70)
    with pytest.raises(ValueError):
        safe_reading('RTX 4050, N/A, 0', 70)


def test_archived_samples_are_labelled_and_ordered():
    series = archive_series()
    assert len(series) == 4
    for item in series:
        assert item['title'].startswith(('Recorded NVML', 'Archived KAI on simulated GPUs'))
        times = [row[0] for row in item['rows']]
        assert times and times == sorted(times)
        assert len(item['sha256']) == 64
