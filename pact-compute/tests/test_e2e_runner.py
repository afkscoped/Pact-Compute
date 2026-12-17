"""scripts/e2e.py runs the browser tests on a throwaway server: it must ignore every outside database and .env file, listen
on loopback only, and delete its temporary folder (and nothing else) also when the runner is killed."""
import importlib.util
import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('e2e', ROOT / 'scripts' / 'e2e.py')
e2e = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e2e)
OUTSIDE = {'PACT_DATABASE_URL': 'postgresql://LEAK/real', 'PACT_ADMIN_PASSWORD': 'LEAK', 'PACT_ARTIFACT_BACKEND': 's3', 'GROQ_API_KEY': 'LEAK',
           'AWS_SECRET_ACCESS_KEY': 'LEAK', 'KUBECONFIG': 'LEAK', 'PATH': 'kept'}


def test_outside_settings_never_reach_the_test_server(tmp_path):
    env = e2e.environment(tmp_path, 1234, OUTSIDE)
    assert env['PATH'] == 'kept' and not any('LEAK' in v for v in env.values())
    assert env['PACT_DATABASE_URL'] == f'sqlite:///{tmp_path.as_posix()}/e2e.db' and env['PACT_URL'] == 'http://127.0.0.1:1234'
    assert 'PACT_ARTIFACT_BACKEND' not in env and env['PYTHON_DOTENV_DISABLED'] == '1'
    (tmp_path / '.env').write_text('PACT_FROM_DOTENV=yes\n')
    code = f"import dotenv, os; dotenv.load_dotenv(r'{tmp_path / '.env'}'); print(os.getenv('PACT_FROM_DOTENV'))"
    run = subprocess.run([sys.executable, '-c', code], env={**e2e.environment(tmp_path, 1, dict(e2e.os.environ))}, capture_output=True, text=True)
    assert run.stdout.strip() == 'None', run.stderr


def test_the_server_cleans_up_when_the_runner_disappears(tmp_path):
    folder, neighbour = tmp_path / 'pact-e2e-x', tmp_path / 'somebody-elses'
    folder.mkdir()
    neighbour.mkdir()
    with socket.create_server(('127.0.0.1', 0)) as lifeline, socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
        probe.close()
        lifeline.settimeout(30)
        env = e2e.environment(folder, port, dict(e2e.os.environ))
        server = subprocess.Popen([sys.executable, str(ROOT / 'scripts' / 'e2e.py'), '--serve', str(folder), str(port), str(lifeline.getsockname()[1])],
                                  cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            held, _ = lifeline.accept()
            for _ in range(120):
                try:
                    with urlopen(f'http://127.0.0.1:{port}/api/health', timeout=2) as answer:
                        assert json.load(answer)['database'] == 'sqlite'
                    break
                except OSError:
                    time.sleep(0.25)
            assert (folder / 'e2e.db').is_file() and (folder / 'server.log').is_file()
            held.close()  # what the operating system does when the runner is killed
            server.wait(timeout=30)
        finally:
            server.kill()
    assert not folder.exists() and neighbour.is_dir()
