"""The research export refuses damaged input and never lets a name, address or token through."""
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pact.platform import export

ROOT = Path(__file__).resolve().parents[1]
REV = 'a' * 40


def broken(change):
    tables = copy.deepcopy(export.fixture())
    change(tables)
    return tables


def test_fixture_exports_with_counted_captions():
    files = export.bundle(export.fixture(), 's', REV, '2026-12-18T00:00:00+00:00')
    m = json.loads(files['manifest.json'])
    assert m['schema'] == export.SCHEMA and m['files']['windows.csv']['rows'] == 9
    assert m['captions']['windows'].startswith('9 meter windows, 8 with an energy reading') and 'w0' not in files['jobs.csv'] and 'n1' not in files['jobs.csv']
    assert files == export.bundle(export.fixture(), 's', REV, '2026-12-18T00:00:00+00:00')
    assert files['jobs.csv'] != export.bundle(export.fixture(), 'other', REV, 'x')['jobs.csv']


@pytest.mark.parametrize('change,why', [
    (lambda t: t['jobs'].append(dict(t['jobs'][0])), 'repeated key'), (lambda t: t.pop('receipts'), 'input is missing'), (lambda t: t['windows'][0].update(job='ghost'), 'not in the job table'),
    (lambda t: t['windows'].__setitem__(slice(0, 2), t['windows'][1::-1]), 'not sorted'), (lambda t: t['windows'][2].update(end=t['windows'][2]['start'] + 4), 'partial window'),
    (lambda t: t['windows'][1].update(start=115.0, end=125.0), 'overlapping'), (lambda t: t['jobs'][0].update(email='x'), 'columns must be exactly'), (lambda t: t['jobs'][0].update(created_at=None), 'must be numbers')])
def test_damaged_input_stops_the_export(change, why):
    with pytest.raises(export.ExportError, match=why):
        export.bundle(broken(change), 's', REV, 'x')


@pytest.mark.parametrize('leak', ['someone@example.org', 'C:\\Users\\someone\\x', '192.168.1.4', 'pact_abcdefghij', 'host.ts.net'])
def test_personal_values_stop_the_export(leak):
    with pytest.raises(export.ExportError, match='still contains'):
        export.bundle(broken(lambda t: t['jobs'][0].update(template=leak)), 's', REV, 'x')


def test_script_never_overwrites(tmp_path):
    command = [sys.executable, str(ROOT / 'scripts/export_el.py'), str(tmp_path / 'out'), '--study', 'demo', '--fixture']
    # a snapshot without git history cannot name its commit, and then nothing may be written
    first = subprocess.run(command, capture_output=True, text=True)
    if first.returncode:
        assert not (tmp_path / 'out').exists()
        return
    assert subprocess.run(command, capture_output=True, text=True).returncode != 0
