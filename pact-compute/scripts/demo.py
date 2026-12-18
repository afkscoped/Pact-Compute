"""Persistent local faculty demo, isolated from the configured teammate database."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import urlopen
import webbrowser

import psutil

ROOT = Path(__file__).resolve().parents[1]
PROFILE = os.getenv('PACT_DEMO_PROFILE', 'faculty-demo')
PORTS = {'faculty-demo': 8767, 'independent': 8771, 'shared': 8772, 'replay': 8773}
if PROFILE not in PORTS:
    raise SystemExit('Invalid demo profile')
STATE = ROOT / '.local' / PROFILE
HOST = '127.0.0.1'
PORT = PORTS[PROFILE]
URL = f'http://{HOST}:{PORT}'
SIGN_IN_URL = f'{URL}/?start=sign-in'
START_REQUIRED = 3  # Exit status for the PowerShell launcher's preflight.
PLATFORM_ACCOUNTS = STATE / 'platform-credentials.json'  # researcher accounts of the GPU platform demo
AGENT_HOME = STATE / 'agent'  # the real GPU's node identity on the GPU platform


def registered_process(row):
    try:
        process = psutil.Process(row['pid'])
        if abs(process.create_time() - row['created']) < .01:
            return process
    except psutil.NoSuchProcess:
        pass
    return None


def check_port():
    with socket.socket() as probe:
        try:
            probe.bind((HOST, PORT))
        except OSError as error:
            raise SystemExit(f'Cannot start the faculty demo on {URL}: {error}') from None


def show_demo(args, already_running=False):
    status = 'already running' if already_running else 'running'
    print(f'{PROFILE} demo {status}. Open the sign-in page at {SIGN_IN_URL}')
    print(f'Admin password (admin_password): {STATE / "local-credentials.json"}')
    print(f'Producer and consumer passwords: {STATE / "market-credentials.json"}')
    print(f'GPU platform researcher passwords: {PLATFORM_ACCOUNTS}')
    print('Stop with option 6 in pact-demo.cmd.' if PROFILE != 'faculty-demo' else 'Stop with run-demo.cmd -Stop.')
    if not args.no_browser:
        webbrowser.open_new_tab(SIGN_IN_URL)


def open_existing(registry, args):
    rows = json.loads(registry.read_text()) if registry.exists() else []
    processes = [registered_process(row) for row in rows]
    if not any(processes):
        check_port()
        return False

    if not all(processes):
        raise SystemExit('A demo service stopped. Run .\\run-demo.cmd -Stop and then .\\run-demo.cmd.')
    api = processes[0]
    api_pids = {api.pid, *(child.pid for child in api.children(recursive=True))}
    owns_port = any(connection.pid in api_pids and connection.status == psutil.CONN_LISTEN
                    and connection.laddr == (HOST, PORT) for connection in psutil.net_connections(kind='tcp4'))
    if not owns_port:
        raise SystemExit(f'The saved demo is not listening on {URL}. Run .\\run-demo.cmd -Stop before retrying.')
    try:
        with urlopen(URL + '/api/health', timeout=3) as response:
            healthy = json.load(response).get('status') == 'ok'
    except (OSError, ValueError):
        healthy = False
    if not healthy:
        raise SystemExit('The demo API did not pass its health check. Run .\\run-demo.cmd -Stop before retrying.')
    if len(processes) < 3 and not args.no_gpu:
        raise SystemExit('The demo is running without the GPU. Run .\\run-demo.cmd -Stop and then .\\run-demo.cmd.')
    show_demo(args, already_running=True)
    return True


def check_evidence(registry, series):
    study = registry.get('slicing', {})
    tariff = registry.get('tariff_example', {})
    if (not registry.get('entries') or study.get('provenance') != 'simulated'
            or len(study.get('snapshots', [])) != 8 or len(series) < 4
            or not all(s.get('rows') for s in series)):
        raise ValueError('Missing replay or simulated study data')
    if (tariff.get('posted') is not False or not tariff.get('journal')
            or any(r['project'] + r['producer'] + r['platform'] != 0 for r in tariff['journal'])):
        raise ValueError('Invalid demonstration journal')


def validate_local():
    import httpx
    accounts = {**json.loads(PLATFORM_ACCOUNTS.read_text()),
                **json.loads((STATE / 'market-credentials.json').read_text()),
                'admin': json.loads((STATE / 'local-credentials.json').read_text())['admin_password']}
    roles = {'admin': 'admin', 'demo-consumer': 'consumer', 'demo-producer': 'producer',
             'demo-reviewer': 'reviewer', 'priya': 'consumer'}
    counts = {}
    for name, role in roles.items():
        with httpx.Client(base_url=URL + '/api/v2/', timeout=20, trust_env=False) as client:
            login = client.post('auth/login', json=dict(username=name, password=accounts[name]))
            login.raise_for_status()
            try:
                if login.json().get('role') != role:
                    raise SystemExit(f'Unexpected role for {name}')
                if role == 'admin':
                    for path in ('rules', 'agreements', 'workloads'):
                        counts[path] = len(client.get(path).raise_for_status().json())
                        if not counts[path]:
                            raise SystemExit(f'No {path} in this demo')
                    registry = client.get('results/registry').raise_for_status().json()
                    series = client.get('results/replay').raise_for_status().json()
                    check_evidence(registry, series)
                    counts.update(entries=len(registry['entries']), series=len(series))
            finally:
                client.post('auth/logout').raise_for_status()
    print(json.dumps(dict(profile=PROFILE, accounts=len(roles), counts=counts, checked_at=time.time(),
                          scope='Local sign-in, seed, replay, slicing and journal only. No GPU or cluster test.')))


def agent_python():
    """A Python with CUDA PyTorch for the GPU platform's node agent: PACT_DEMO_AGENT_PYTHON or pact-compute/.venv-agent."""
    candidate = os.getenv('PACT_DEMO_AGENT_PYTHON') or str(ROOT / '.venv-agent' / 'Scripts' / 'python.exe')
    return candidate if Path(candidate).exists() else None


def platform_client(username, password):
    import httpx
    client = httpx.Client(base_url=URL + '/api/v2', timeout=60)
    client.post('/auth/login', json={'username': username, 'password': password}).raise_for_status()
    return client


def refresh_exchange_offers():
    """Every start: demo-producer keeps the classic exchange bookable on the local GPU runner, so demo-consumer always has
    GPU time to book: a slot open now (for 6 hours) unless one is bookable now for an hour or more, and a 09:00-17:00 slot
    for each of the next two days that has none. Titles carry the date, so they stay true on later days."""
    import httpx
    market = json.loads((STATE / 'market-credentials.json').read_text())
    client = httpx.Client(base_url=URL, timeout=60, headers={'Origin': URL})
    client.post('/api/v1/session', json={'username': 'demo-producer', 'password': market['demo-producer'],
                                         'workspace': 'producer'}).raise_for_status()
    now = time.time()
    offers = [o for o in client.get('/api/v1/market/offers').json() if o['status'] == 'published']
    day = time.mktime(time.localtime(now)[:3] + (9, 0, 0, 0, 0, -1))  # today 09:00 local time
    windows = []
    if not any(o['starts_at'] <= now + 900 and o['ends_at'] >= now + 3600 for o in offers):
        windows.append((f'Lab RTX: open now until {time.strftime("%H:%M", time.localtime(now + 6 * 3600))}', now + 60, now + 6 * 3600))
    for n in (1, 2):
        start = time.mktime(time.localtime(day + n * 86400 + 3 * 3600)[:3] + (9, 0, 0, 0, 0, -1))  # 09:00, also across DST
        if not any(start <= o['starts_at'] < start + 86400 - 9 * 3600 for o in offers):
            windows.append((f'Lab RTX: {time.strftime("%d %b", time.localtime(start))} 09:00-17:00', start, start + 8 * 3600))
    for title, start, end in windows:
        client.post('/api/v1/market/offers', json={'runner_id': 'native-gpu', 'title': title, 'starts_at': start,
                                                   'ends_at': end, 'rate_cents': 250}).raise_for_status()


def seed_platform(env):
    """Once: the GPU platform demo (department, projects, 12 simulated A100/H100 GPUs, grants, a rule, workloads, a twin run)
    and its researcher accounts, kept in platform-credentials.json for demo-accounts.cmd."""
    if PLATFORM_ACCOUNTS.exists():
        return
    done = subprocess.run([sys.executable, 'scripts/platform_demo.py', '--server', URL], cwd=ROOT, env=env,
                          capture_output=True, text=True)
    if done.returncode:
        print('GPU platform seed failed. Check the API log in the active demo profile.')
        return
    accounts = {}
    for line in done.stdout.splitlines():
        if line.startswith('user ') and ': temporary password ' in line:
            name, password = line[5:].split(': temporary password ', 1)
            accounts[name.strip()] = password.strip()
    PLATFORM_ACCOUNTS.write_text(json.dumps(accounts, indent=2))


def add_platform_student(env):
    """Once: a student consumer on the GPU platform (`priya`, in the funded `vision-lab` project), kept with the researchers in
    platform-credentials.json. The exchange's demo-consumer belongs to another organisation (its buyer lab), and the platform
    shows each person only their own organisation's GPUs, projects and offers, so it cannot be this student."""
    if not PLATFORM_ACCOUNTS.exists():
        return
    accounts = json.loads(PLATFORM_ACCOUNTS.read_text())
    if 'priya' in accounts:
        return
    admin = platform_client('admin', env['PACT_ADMIN_PASSWORD'])
    r = admin.get('/projects')
    r.raise_for_status()
    project = next(p for p in r.json() if p['slug'] == 'vision-lab')
    r = admin.post('/users', json={'username': 'priya', 'role': 'consumer', 'full_name': 'Priya Nair (student)',
                                    'email': 'priya@example.edu'})
    r.raise_for_status()
    admin.post(f'/projects/{project["id"]}/members', json={'username': 'priya', 'role': 'member'}).raise_for_status()
    accounts['priya'] = r.json()['temporary_password']
    PLATFORM_ACCOUNTS.write_text(json.dumps(accounts, indent=2))


def add_demo_scenarios(env):
    """Once: default scenarios so every demo page opens with real-data content instead of an empty form.
    - A digital-twin comparison on the REAL Alibaba openb trace with recorded NESO grid data (the first seed used the
      synthetic trace): quota reclaim on/off, cheating nodes with and without verification, carbon-aware waiting.
    - Two preloaded rules: a GPU cap per workload (submit 6 GPUs to see a refusal with its reason) and a heat guard.
    Recorded in demo-scenarios.json; delete that file to add them again."""
    marker = STATE / 'demo-scenarios.json'
    if marker.exists() or not PLATFORM_ACCOUNTS.exists():
        return
    admin = platform_client('admin', env['PACT_ADMIN_PASSWORD'])
    done = {}
    for source in ('each workload may use at most 4 gpus', 'no new work on gpus hotter than 85 c'):
        r = admin.post('/rules', json={'source': source, 'activate': True})
        done[source] = r.status_code
    r = admin.post('/twin/runs', json={'base': {'trace': 'openb', 'nodes': 8, 'hours': 6, 'carbon': 'recorded'},
                                       'variants': [{'name': 'no reclaim', 'overrides': {'reclaim': False}},
                                                    {'name': '2 of 8 nodes cheat, verification on', 'overrides': {'dishonest_fraction': 0.25}},
                                                    {'name': '2 of 8 nodes cheat, no verification', 'overrides': {'dishonest_fraction': 0.25, 'verification': False}},
                                                    {'name': 'carbon-aware waiting', 'overrides': {'carbon_aware': True}}]})
    done['twin_openb'] = r.status_code
    marker.write_text(json.dumps(done, indent=2))
    print('Demo scenarios added: rules', [k for k, v in done.items() if k != 'twin_openb' and v < 300],
          '| real-trace twin run', 'started' if done['twin_openb'] < 300 else f'failed ({done["twin_openb"]})')


def seed_agreement(env):
    marker = STATE / 'sample-agreement.json'
    if marker.exists():
        return
    with closing(platform_client('admin', env['PACT_ADMIN_PASSWORD'])) as client:
        project = next(p for p in client.get('/projects').json() if p['slug'] == 'vision-lab')
        response = client.post('/offers', json={'pool': 'twin', 'profile': 'whole', 'max_count': 1,
                               'rate_credits_hour': 1, 'hours': 720, 'terms': 'Simulated classroom offer'})
        response.raise_for_status()
        offer = response.json()['id']
    with closing(platform_client('priya', json.loads(PLATFORM_ACCOUNTS.read_text())['priya'])) as client:
        response = client.post('/agreements', json={'offer_id': offer, 'project_id': project['id'],
                               'text': 'Jobs must use 1 GPU. Maximum rate is 3 credits per GPU-hour.', 'hours': 1})
        response.raise_for_status()
        marker.write_text(json.dumps({'agreement': response.json()['id']}))


def join_real_gpu(env, python):
    """Enroll this machine's GPU on the GPU platform as a node owned by demo-producer (pool `campus`), measure its passport,
    and publish demo-producer's offer for it, so real and simulated GPUs are scheduled side by side. Each step runs once."""
    agent_env = {**env, 'PACT_AGENT_HOME': str(AGENT_HOME)}
    if not (AGENT_HOME / 'config.json').exists():
        admin = platform_client('admin', env['PACT_ADMIN_PASSWORD'])
        r = admin.post('/nodes/enrollments', json={'node_id': 'lab-rtx', 'name': 'Lab RTX (real GPU)', 'pool': 'campus',
                                                   'owner': 'demo-producer', 'site': 'campus'})
        r.raise_for_status()
        subprocess.run([python, '-m', 'pact.platform.agent', 'enroll', '--server', URL, '--token', r.json()['enrollment_token']],
                       cwd=ROOT, env=agent_env, check=True, capture_output=True)
        # Optional passport (FP32 TFLOPS, bandwidth); the agent exits non-zero after printing it, so the status is not checked.
        subprocess.run([python, '-m', 'pact.platform.agent', 'benchmark'], cwd=ROOT, env=agent_env, capture_output=True)
    offer = STATE / 'platform-offer.json'
    if not offer.exists():
        market = json.loads((STATE / 'market-credentials.json').read_text())
        producer = platform_client('demo-producer', market['demo-producer'])
        r = producer.post('/offers', json={'pool': 'campus', 'profile': 'whole', 'max_count': 1, 'rate_credits_hour': 1.2,
                                           'hours': 24 * 60, 'terms': 'Lab RTX for student projects'})
        r.raise_for_status()
        offer.write_text(json.dumps({'offer_id': r.json()['id']}))


def tailnet_origin():
    """This machine's HTTPS address on its Tailscale network, if Tailscale is installed and signed in. `tailscale serve`
    publishes the demo there (tailnet only), and the API must accept changes made from that address."""
    exe = shutil.which('tailscale') or next((p for p in (r'C:\Program Files\Tailscale\tailscale.exe',) if Path(p).exists()), None)
    if not exe:
        return ''
    try:
        status = json.loads(subprocess.run([exe, 'status', '--json'], capture_output=True, text=True, timeout=5).stdout or '{}')
    except (OSError, subprocess.SubprocessError, ValueError):
        return ''
    name = ((status.get('Self') or {}).get('DNSName') or '').rstrip('.')
    return f'https://{name}' if name.endswith('.ts.net') else ''


def main():
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--validate', action='store_true')
    action.add_argument('--stop', action='store_true')
    action.add_argument('--open-existing', action='store_true')
    parser.add_argument('--no-gpu', action='store_true')
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    if PROFILE in ('replay', 'shared') or (PROFILE == 'independent' and not os.getenv('PACT_OWNER_TEMP_C')):
        args.no_gpu = True
    STATE.mkdir(parents=True, exist_ok=True)
    registry = STATE / 'processes.json'
    if args.validate:
        if PROFILE not in ('independent', 'replay') or not open_existing(registry, args):
            raise SystemExit('Start an independent or replay instance first.')
        validate_local()
        return
    if args.stop:
        if not registry.exists():
            check_port()
        if registry.exists():
            for row in reversed(json.loads(registry.read_text())):
                try:
                    process = registered_process(row)
                    if process is not None:
                        for child in process.children(recursive=True):
                            child.terminate()
                        process.terminate()
                        try:
                            process.wait(10)
                        except psutil.TimeoutExpired:
                            process.kill()
                except psutil.NoSuchProcess:
                    pass
            registry.unlink()
        print('Faculty demo stopped. Saved accounts and results are retained.')
        return
    if open_existing(registry, args):
        return
    if args.open_existing:
        return START_REQUIRED
    credentials = STATE / 'local-credentials.json'
    if not credentials.exists():
        credentials.write_text(json.dumps({k: secrets.token_urlsafe(32) for k in
            ('admin_password', 'runner_token', 'signing_secret')}, indent=2))
    secret = json.loads(credentials.read_text())
    extra = (os.getenv('PACT_EXTRA_ORIGINS') or tailnet_origin()) if PROFILE in ('faculty-demo', 'shared') else ''
    if PROFILE == 'shared' and not extra:
        raise SystemExit('Connect Tailscale before starting a shared host.')
    base = os.environ if PROFILE == 'faculty-demo' else {k: v for k, v in os.environ.items()
        if not k.startswith('PACT_') or k in ('PACT_DEMO_PROFILE', 'PACT_OWNER_TEMP_C')}
    kube = Path.home() / '.pact' / 'pact-dev.kubeconfig'  # the local KWOK cluster (deploy/k8s/dev-cluster.ps1), if made
    if 'KUBECONFIG' not in base and kube.exists():
        base = {**base, 'KUBECONFIG': str(kube)}
    env = {**base, 'PACT_EXTRA_ORIGINS': extra, 'PYTHONPATH': str(ROOT / 'backend'), 'PYTHONUTF8': '1',
           'PACT_STATE_DIR': str(STATE), 'PACT_DATABASE_URL': 'sqlite:///' + (STATE / 'demo.db').as_posix(),
           'PACT_DB_TLS': '0', 'PACT_URL': URL, 'PACT_SECURE_COOKIE': '0',
           'PACT_ARTIFACT_BACKEND': 'local', 'PACT_SOURCE_DIR': str(ROOT.parent / 'PACT-Compute-data-preflight'),
           'GROQ_API_KEY': '', 'PACT_LLM_API_KEY': '', 'PACT_RUNNER_ID': 'native-gpu',
           'PACT_RUNNER_GRID_ZONE': '', 'PACT_GPU_PYTHON': os.getenv('PACT_DEMO_GPU_PYTHON', sys.executable), 'PACT_GPU_ENGINE': 'driver',
           'PACT_ADMIN_PASSWORD': secret['admin_password'], 'PACT_RUNNER_TOKEN': secret['runner_token'],
           'PACT_SIGNING_SECRET': secret['signing_secret'], 'TORCH_HOME': str(STATE / 'torch')}
    if PROFILE != 'faculty-demo':
        env.update(PACT_LIVE_CARBON='0', PACT_CAMPUS_OFFLINE='1', PYTHON_DOTENV_DISABLED='1')
    if extra:
        print(f'Teammates on the private network can also use {extra} (after `tailscale serve --bg {PORT}`).')
    def run(*command):
        subprocess.run([sys.executable, *command], cwd=ROOT, env=env, check=True,
                       stdout=subprocess.DEVNULL if PROFILE != 'faculty-demo' else None)
    for command in ('init', 'import', 'market-demo'):
        run('-m', 'pact.cli', command)
    if PROFILE == 'faculty-demo' and not (STATE / 'evaluations' / 'publication-study.json').exists():
        run('-m', 'pact.cli', 'publication-study', '--seeds', '20', '--jobs', '90')
        run('-m', 'pact.cli', 'benchmark')
    if not args.no_gpu:
        weights = STATE / 'torch/hub/checkpoints/mobilenet_v3_large-5c1a4163.pth'
        cached = ROOT / '.local/torch/hub/checkpoints' / weights.name
        if not weights.exists() and cached.exists():
            weights.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cached, weights)
        try:
            subprocess.run([env['PACT_GPU_PYTHON'], 'backend/pact/gpu_task.py', 'prepare', '--engine', 'driver'],
                           cwd=ROOT, env=env, check=True, timeout=180)
            env['PACT_MODEL_WEIGHTS_SHA256'] = hashlib.sha256(weights.read_bytes()).hexdigest()
        except (OSError, subprocess.SubprocessError):
            if PROFILE != 'independent':
                raise
            print('GPU preparation unavailable. Check the local thermal-stop marker, driver and model cache. Continuing in simulation.')
            args.no_gpu = True
    children = []
    try:
        commands = [('api', ['uvicorn', 'pact.api:app', '--host', HOST, '--port', str(PORT)])]
        commands += [('worker', ['pact.worker'])]
        if not args.no_gpu:
            commands += [('runner', ['pact.runner'])]
        for name, command in commands:
            with (STATE / (name + '.log')).open('w') as log:
                child = subprocess.Popen([sys.executable, '-m', *command], cwd=ROOT, env=env,
                    stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            children.append(child)
        for _ in range(90):
            if any(child.poll() is not None for child in children):
                raise RuntimeError('A service exited. See .local/faculty-demo/*.log.')
            try:
                with urlopen(URL + '/api/health', timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(.5)
        else:
            raise RuntimeError('API did not become ready.')
        seed_platform(env)
        if PROFILE != 'faculty-demo' and not PLATFORM_ACCOUNTS.exists():
            raise RuntimeError('Platform seed incomplete. Inspect the isolated profile before restarting.')
        try:
            refresh_exchange_offers()
        except Exception as error:  # demo-producer can still publish an offer on the Capacity page
            print(f'Fresh exchange offers could not be published: {error}')
        try:
            add_platform_student(env)
        except Exception as error:  # the demo still starts; an admin can add a student on the People page
            print(f'The GPU platform student account could not be created: {error}')
        try:
            add_demo_scenarios(env)
        except Exception as error:  # the demo still starts; the scenarios can be made by hand on the Rules and Twin pages
            print(f'The demo scenarios could not be added: {error}')
        if PROFILE != 'faculty-demo':
            seed_agreement(env)
        python = agent_python() if PROFILE == 'faculty-demo' else None
        if PROFILE != 'faculty-demo':
            print('Platform capacity is simulated. Native file inference:', 'off' if args.no_gpu else 'local GPU')
        elif args.no_gpu or not python:
            print('The real GPU is not joined to the GPU platform (needs -NoGpu off and a CUDA PyTorch environment: '
                  'pact-compute/.venv-agent or PACT_DEMO_AGENT_PYTHON). Simulated GPUs still run.')
        else:
            try:
                join_real_gpu(env, python)
                with (STATE / 'agent.log').open('w') as log:
                    children.append(subprocess.Popen([python, '-m', 'pact.platform.agent', 'run'], cwd=ROOT,
                                                     env={**env, 'PACT_AGENT_HOME': str(AGENT_HOME)}, stdout=log,
                                                     stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW))
            except Exception as error:  # the market demo must still start
                print(f'The real GPU could not join the GPU platform: {error}. See {STATE / "agent.log"}.')
        registry.write_text(json.dumps([{'pid': child.pid, 'created': psutil.Process(child.pid).create_time()}
                                       for child in children]))
    except BaseException:
        for child in children:
            child.terminate()
        raise
    show_demo(args)


if __name__ == '__main__':
    sys.exit(main())
