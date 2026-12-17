"""gpu_task.py runs as a plain script (the native GPU runner and the faculty demo start it by file path), so Python puts
backend/pact first on sys.path. The pact/platform package must not then hide the standard library's `platform`, which
torch imports (regression: the faculty demo's GPU prepare step failed with "module 'platform' has no attribute
'machine'")."""
import subprocess
import sys
from pathlib import Path

PACT = Path(__file__).resolve().parents[1] / 'backend' / 'pact'
TASK = PACT / 'gpu_task.py'


def test_standard_library_platform_wins_when_gpu_task_runs_as_a_script():
    code = ('import runpy, sys\n'
            f'sys.path.insert(0, {str(PACT)!r})  # what `python gpu_task.py` does\n'
            "sys.modules.pop('platform', None)\n"
            f"runpy.run_path({str(TASK)!r}, run_name='gpu_task_check')\n"
            'import platform\n'
            'print(platform.machine() is not None, platform.__file__)\n'
            "import cuda_driver  # the sibling module gpu_task loads must still be importable\n")
    done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-800:]
    ok, location = done.stdout.split(' ', 1)
    assert ok == 'True' and 'pact' not in Path(location.strip()).parts
