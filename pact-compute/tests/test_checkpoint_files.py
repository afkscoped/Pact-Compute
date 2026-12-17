"""A checkpoint is replaced in one step, so a kill while writing leaves the older one usable. The exact resume of the
real trainer is measured by scripts/checkpoint_recovery.py, which needs PyTorch."""
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from pact.platform.workloads import sdk

REPORTS = Path(__file__).resolve().parents[2] / 'reports/checkpoint-recovery'


def fake(save):
    return NS(save=save, get_rng_state=lambda: 'rng', cuda=NS(is_available=lambda: False))


def test_a_crash_while_writing_keeps_the_old_checkpoint(tmp_path):
    path = tmp_path / 'x.pt'
    sdk.save(fake(lambda state, p: Path(p).write_text(json.dumps(state))), str(path), {'step': 1})
    assert json.loads(path.read_text()) == {'step': 1, 'rng': 'rng', 'data_rng': None, 'cuda_rng': None}

    def broken(state, p):
        Path(p).write_text('half')
        raise OSError('disk full')
    with pytest.raises(OSError):
        sdk.save(fake(broken), str(path), {'step': 2})
    assert json.loads(path.read_text())['step'] == 1


def test_archived_runs_show_the_defect_and_the_fix():
    before, after = (json.loads((REPORTS / f'2026-12-18-cpu-{x}-fix.json').read_text()) for x in ('before', 'after'))
    assert not before['identical'] and after['identical'] and len(after['killed_and_resumed']) == 3
