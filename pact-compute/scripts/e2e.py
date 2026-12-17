"""Run the browser tests (frontend/e2e) against a throwaway local server.

    python scripts/e2e.py                              every test that needs no GPU (Playwright project "console")
    python scripts/e2e.py accessibility.spec.ts        extra arguments go to Playwright

Creates a temporary folder with a new SQLite database and random passwords, starts the API on 127.0.0.1 on a free port,
seeds it with platform_demo.py and runs Playwright with the installed Microsoft Edge. Every PACT_* variable and any .env
file are ignored, so it can never reach another database. The folder is deleted at the end, also when a test fails or
this script is stopped: the server process watches this one and cleans up when it disappears.

Needs the Python environment of HANDOFF.md 3.1 and a built console (cd frontend; npm ci; npm run build). The tests of
the Playwright project "gpu" need a real NVIDIA GPU and are run by scripts/browser_validation.py instead.
"""
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
DROP = ('PACT_', 'GROQ_', 'AWS_', 'POSTGRES_', 'GF_', 'KUBECONFIG')


def environment(folder, port, inherited):
    """The server's environment: nothing that could point at another database, cluster, bucket or paid service."""
    env = {k: v for k, v in inherited.items() if not k.upper().startswith(DROP)}
    env.update(PYTHON_DOTENV_DISABLED='1', PYTHONPATH=str(ROOT / 'backend'), PYTHONUTF8='1', PACT_STATE_DIR=str(folder),
               PACT_DATABASE_URL='sqlite:///' + (folder / 'e2e.db').as_posix(), PACT_DB_TLS='0', PACT_URL=f'http://127.0.0.1:{port}',
               PACT_ADMIN_PASSWORD=secrets.token_urlsafe(18), PACT_LIVE_CARBON='0', PACT_CAMPUS_OFFLINE='1')
    return env


def remove(folder):
    """Delete the temporary folder this script created; a file may stay locked for a moment on Windows."""
    for _ in range(40):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return True
        time.sleep(0.25)
    return False


def write_to(path):
    """Send this process's output to a file. Opened here, not inherited: on Windows the Python launcher of a virtual
    environment would keep an inherited file open, and the folder could not be deleted."""
    with open(path, 'a', encoding='utf-8') as target:
        for stream in (1, 2):
            os.dup2(target.fileno(), stream)


def serve(folder, port, lifeline):
    """Server process. It holds a connection to the runner: when that closes, for whatever reason, stop and clean up.
    (Not standard input: on Windows a blocked read there stalls the loading of libraries.)"""
    runner = socket.create_connection(('127.0.0.1', lifeline), timeout=10)
    runner.settimeout(None)
    write_to(folder / 'server.log')
    import uvicorn
    server = uvicorn.Server(uvicorn.Config('pact.api:app', host='127.0.0.1', port=port, log_level='warning', timeout_graceful_shutdown=3))

    def watch():
        try:
            runner.recv(1)
        except OSError:
            pass
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    try:
        server.run()
    finally:
        from pact.db import engine
        engine.dispose()
        write_to(os.devnull)  # let go of server.log, which is in the folder
        remove(folder)


def main(arguments):
    if not (ROOT / 'frontend' / 'dist' / 'index.html').is_file():
        sys.exit('The console is not built. Run: cd frontend; npm ci; npm run build')
    for name in ('SIGTERM', 'SIGBREAK'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit(1))  # run the cleanup below
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    folder = Path(tempfile.mkdtemp(prefix='pact-e2e-'))
    env, url, server, held = environment(folder, port, os.environ), f'http://127.0.0.1:{port}', None, None
    lifeline = socket.create_server(('127.0.0.1', 0))
    lifeline.settimeout(30)
    try:
        quiet = subprocess.DEVNULL  # it writes server.log itself
        server = subprocess.Popen([sys.executable, __file__, '--serve', str(folder), str(port), str(lifeline.getsockname()[1])],
                                  cwd=ROOT, env=env, stdin=quiet, stdout=quiet, stderr=quiet)
        held, _ = lifeline.accept()
        for _ in range(120):
            if server.poll() is not None:
                sys.exit('The test server did not start:\n' + (folder / 'server.log').read_text(encoding='utf-8')[-2000:])
            try:
                with urlopen(url + '/api/health', timeout=2) as answer:
                    health = json.load(answer)
                break
            except OSError:
                time.sleep(0.5)
        else:
            sys.exit('The test server did not answer within a minute.')
        if health['database'] != 'sqlite':
            sys.exit('Refusing to run: the test server is not on its own SQLite database.')
        demo = subprocess.run([sys.executable, 'scripts/platform_demo.py', '--server', url], cwd=ROOT, env=env, capture_output=True, text=True)
        if demo.returncode:
            sys.exit('Seeding failed: ' + demo.stderr[-500:])  # its normal output holds passwords and is not shown
        print(f'Test server ready on {url} (temporary database, demo data, simulated GPUs).', flush=True)
        npx = shutil.which('npx.cmd' if os.name == 'nt' else 'npx') or sys.exit('npx was not found; install Node.js.')
        chosen = [] if any(a.startswith('--project') for a in arguments) else ['--project=console']
        return subprocess.run([npx, 'playwright', 'test', *chosen, *arguments], cwd=ROOT / 'frontend', env={**env, 'PACT_TEST_URL': url, 'PACT_TEST_REPORT_DIR': str(folder)}).returncode
    except KeyboardInterrupt:
        return 130
    finally:
        lifeline.close()
        if held:
            held.close()
        if server:
            try:
                server.wait(timeout=20 if held else 1)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
        if not remove(folder):
            print(f'Could not delete {folder}; delete it yourself.', file=sys.stderr)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--serve']:
        serve(Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
    else:
        raise SystemExit(main(sys.argv[1:]))
