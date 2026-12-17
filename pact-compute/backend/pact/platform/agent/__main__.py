"""PACT node agent: joins a GPU machine (Windows or WSL2) to the platform as a bridge node.

    python -m pact.platform.agent doctor                       check driver, GPUs, CUDA PyTorch, server reachability
    python -m pact.platform.agent enroll --server URL --token enroll_...
    python -m pact.platform.agent run                          heartbeat, telemetry, run workloads, answer challenges
    python -m pact.platform.agent benchmark                    measure the hardware passport (FP32 TFLOPS, bandwidth)
    python -m pact.platform.agent reclaim on|off               owner takes the GPU back (work checkpoints and moves)
    python -m pact.platform.agent status

Only outbound HTTPS to the server is needed (works behind NAT; over Tailscale use the server's tailnet name).
State lives in ~/.pact-agent (config, Ed25519 node key, work directories).
"""
import argparse
import json
import os
import shutil
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path

HOME = Path(os.getenv('PACT_AGENT_HOME') or Path.home() / '.pact-agent')
CONFIG = HOME / 'config.json'
KEY = HOME / 'node_key.pem'
VERSION = '2.0.0'


def load():
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def save(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2))
    try:
        os.chmod(CONFIG, 0o600)
    except OSError:
        pass


def node_key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    HOME.mkdir(parents=True, exist_ok=True)
    if KEY.exists():
        key = serialization.load_pem_private_key(KEY.read_bytes(), password=None)
    else:
        key = Ed25519PrivateKey.generate()
        KEY.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        try:
            os.chmod(KEY, 0o600)
        except OSError:
            pass
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return key, public


def call(server, path, body=None, token=None, timeout=20):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(server.rstrip('/') + path, data=data, method='POST' if data is not None else 'GET')
    request.add_header('Content-Type', 'application/json')
    if token:
        request.add_header('Authorization', 'Bearer ' + token)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read() or b'{}')
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors='replace')
        try:
            detail = json.loads(detail).get('detail', detail)
        except ValueError:
            pass
        raise SystemExit(f'Server refused {path}: HTTP {error.code}: {detail}') from None


# ---------------------------------------------------------------- commands

def cmd_doctor(_args):
    from .gpu import Probe, cuda_version
    ok = True
    print(f'PACT agent {VERSION} on {socket.gethostname()} ({sys.platform}), Python {sys.version.split()[0]}')
    probe = Probe()
    inv = probe.inventory()
    print(f'GPU access: {probe.source}')
    if not inv['gpus']:
        ok = False
        print('  No NVIDIA GPU found. On WSL2 install only the Windows NVIDIA driver (not a Linux driver) and check `nvidia-smi` works.')
    for g in inv['gpus']:
        print(f'  GPU {g["index"]}: {g["name"]}, {g["memory_mib"]} MiB, compute {g["compute_capability"]}, catalogue: {g["catalog_id"] or "not in catalogue"}')
    print(f'Driver {inv["driver_version"]}, CUDA driver API {cuda_version() or "unknown"}')
    try:
        import torch
        cuda = torch.cuda.is_available()
        print(f'PyTorch {torch.__version__}, CUDA available: {cuda}')
        if not cuda:
            ok = False
            print('  Workloads and verification challenges need a CUDA build of PyTorch, e.g.\n'
                  '  pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128')
    except ImportError:
        ok = False
        print('PyTorch not installed (needed to run workloads and answer challenges).')
    cfg = load()
    if cfg.get('server'):
        try:
            started = time.perf_counter()
            health = call(cfg['server'], '/api/health')
            print(f'Server {cfg["server"]} reachable in {(time.perf_counter() - started) * 1000:.0f} ms: {health.get("status", health)}')
        except (OSError, SystemExit) as error:
            ok = False
            print(f'Server {cfg["server"]} not reachable: {error}')
        print(f'Enrolled as node {cfg.get("node_id")}' if cfg.get('node_token') else 'Not enrolled yet.')
    else:
        print('No server configured: run `enroll --server URL --token TOKEN`.')
    print('Doctor: all good.' if ok else 'Doctor: fix the items above.')
    return 0 if ok else 1


def cmd_enroll(args):
    from .gpu import Probe
    _, public = node_key()
    inv = Probe().inventory()
    result = call(args.server, '/api/v2/agent/enroll', {'token': args.token, 'inventory': inv, 'public_key': public, 'agent_version': VERSION})
    save({'server': args.server.rstrip('/'), 'node_id': result['node_id'], 'node_token': result['node_token'], 'pool': result['pool'],
          'reclaimed': False})
    print(f'Enrolled as node {result["node_id"]} in pool {result["pool"]} with {len(inv["gpus"])} GPU(s).')
    print('Next: `python -m pact.platform.agent benchmark` (optional), then `python -m pact.platform.agent run`.')


def cmd_benchmark(args):
    from .gpu import Probe, benchmark
    results = []
    probe = Probe()
    from .guard import monitor_only
    devices = probe.inventory()['gpus']
    if monitor_only(devices, os.getenv('PACT_OWNER_TEMP_C')):
        raise SystemExit('Monitor-only inventory. No benchmark or passport changes.')
    for g in devices:
        before = probe.sample()
        r = benchmark(g['index'])
        samples = [s for s in before + probe.sample() if s['index'] == g['index']]
        if any('thermal' in flag for s in samples for flag in s.get('throttle', [])):
            r['thermal_throttling'] = True
        r['index'] = g['index']
        results.append(r)
        print(json.dumps(r))
    cfg = load()
    cfg['passport'] = results
    save(cfg)
    return results


def cmd_reclaim(args):
    cfg = load()
    cfg['reclaimed'] = args.state == 'on'
    save(cfg)
    print('GPU reclaimed by owner: running work will checkpoint and move.' if cfg['reclaimed'] else 'GPU released back to the platform.')


def cmd_status(_args):
    cfg = load()
    if not cfg.get('node_token'):
        print('Not enrolled.')
        return
    print(json.dumps({k: v for k, v in cfg.items() if k not in ('node_token', 'passport')}, indent=2))


def passive_checks(workdir):
    usage = shutil.disk_usage(workdir)
    free = usage.free / usage.total * 100
    code = 2 if free < 5 else 1 if free < 15 else 0
    label = {0: 'OK', 1: 'WARNING', 2: 'CRITICAL'}[code]
    return [{'service': 'disk', 'exit_code': code, 'output': f'DISK {label} - {free:.0f}% free on work volume | free={free:.1f}%;15;5;0;100'}]


def cmd_run(args):
    from .executor import Executor
    from .gpu import Probe, solve_challenge, prepare_cuda
    from .. import verification
    cfg = load()
    if not cfg.get('node_token'):
        raise SystemExit('Enroll first: python -m pact.platform.agent enroll --server URL --token TOKEN')
    os.environ['CUDA_DEVICE_ORDER'] = 'PCI_BUS_ID'
    key, _ = node_key()
    workdir = HOME / 'work'
    workdir.mkdir(parents=True, exist_ok=True)
    from .files import Files
    private = os.getenv('PACT_ALLOW_PRIVATE_FILES') == '1' and bool(os.getenv('PACT_OWNER_TEMP_C'))  # the owner opts in, with a thermal limit
    executor = Executor(workdir, lambda digest: key.sign(digest.encode()).hex(), Files(cfg['server'], cfg['node_token']) if private else None)
    probe = Probe()
    from .guard import Guard, monitor_only
    devices = probe.inventory()['gpus']
    limit = os.getenv('PACT_OWNER_TEMP_C')
    guard = Guard(limit) if limit else None
    restricted = monitor_only(devices, limit)
    if not restricted and guard:
        captured = time.monotonic()
        guard.observe(probe.sample(), captured)
        restricted = bool(guard.reason([g['index'] for g in devices], time.monotonic()))
    if restricted:
        print('Monitor only. No CUDA warm-up, workloads or challenges. Check device, permission and telemetry.')
    elif not prepare_cuda([g['index'] for g in devices]):
        raise SystemExit('CUDA is unavailable: run doctor and install a compatible CUDA PyTorch build before accepting work.')
    samples, lock = deque(maxlen=600), threading.Lock()
    from .health import HealthProbe
    health = HealthProbe(probe.nvml)
    stop = threading.Event()

    from .metrics import record

    def watchdog():
        while not stop.wait(0.25):
            try:
                reclaimed = load().get('reclaimed', False)
            except (OSError, ValueError):
                reclaimed = True
            for task in list(executor.tasks.values()):
                if task.finished:
                    continue
                reason = 'Owner reclaim' if reclaimed else None
                if guard:
                    reason = guard.reason(task.spec.get('gpu_indices'), time.monotonic(), running=True) or reason
                if reason:
                    task.message = reason
                    task.request_stop(0)

    threading.Thread(target=watchdog, daemon=True).start()

    def sampler():
        failures = 0
        report_at = 0.0
        while not stop.is_set():
            started = time.monotonic()
            try:
                rows = executor.annotate_processes(probe.sample())
                if guard:
                    guard.observe(rows, started)
                health.observe(rows)
                with lock:
                    samples.extend(rows)
                record(HOME / 'metrics', list(executor.tasks.values()), rows, probe.source)
                if getattr(probe, 'errors', None) and time.monotonic() >= report_at:
                    report_at = time.monotonic() + 60
                    print(f'NVML read failures: {dict(probe.errors)}', file=sys.stderr)
                    probe.errors.clear()
            except Exception as error:  # a sensor hiccup must not stop the agent
                failures += 1
                if failures == 1 or failures % 60 == 0:
                    print(f'telemetry error ({failures} total): {error}', file=sys.stderr)
            stop.wait(max(0.05, 1.0 - (time.monotonic() - started)))

    threading.Thread(target=sampler, daemon=True).start()
    busy_challenges = set()

    def answer(ch):
        try:
            product, levels, timing = solve_challenge(ch['seed'], ch['size'], ch.get('gpu_index', 0))
            commit = call(cfg['server'], f'/api/v2/agent/challenges/{ch["id"]}/commit', {'root': levels[-1][0].hex()}, cfg['node_token'])
            print(f'challenge {ch["id"][:8]}: {timing["engine"]} {timing["total_ms"]:.0f} ms, deadline {ch["deadline_ms"]:.0f} ms -> {commit["status"]}')
            if commit['status'] == 'committed':
                reveals = [{'row': i, 'values': product[i].astype(int).tolist(), 'proof': verification.merkle_proof(levels, i)} for i in commit['rows']]
                result = call(cfg['server'], f'/api/v2/agent/challenges/{ch["id"]}/reveal', {'reveals': reveals}, cfg['node_token'], timeout=120)
                print(f'challenge {ch["id"][:8]}: {result["status"]}')
        except (Exception, SystemExit) as error:
            print(f'challenge {ch["id"][:8]} failed locally: {error}', file=sys.stderr)
        finally:
            busy_challenges.discard(ch['id'])

    first = True
    rtt = None
    print(f'Agent running as node {cfg["node_id"]} -> {cfg["server"]} (Ctrl+C to stop; running work is stopped and requeued).')
    try:
        while True:
            cfg = load()
            with lock:
                batch = list(samples)
                samples.clear()
            body = {'clock': time.time(), 'rtt_ms': rtt, 'telemetry': batch, 'workloads': executor.reports(),
                    'reclaimed': bool(restricted or cfg.get('reclaimed') or (guard and guard.incident))}
            if first:
                body['inventory'] = probe.inventory()
                if not restricted and guard and os.getenv('PACT_ALLOW_EMBEDDING_GROUPS') == '1':
                    body['inventory']['guarded_embeddings'] = guard.limit
                if not restricted and guard and os.getenv('PACT_ALLOW_RESEARCH_MIX') == '1':
                    body['inventory']['guarded_mix'] = guard.limit
                if not restricted and guard and private:
                    body['inventory']['private_files'] = True
                # Unmeasured passports still finish burn-in; the platform then uses catalogue estimates and lower trust.
                body['passport'] = cfg.get('passport') or [{'index': g['index'], 'measured': False} for g in body['inventory']['gpus']]
                body['checks'] = passive_checks(workdir) + health.results()
            elif int(time.time()) % 60 < 2:
                body['checks'] = passive_checks(workdir) + health.results()
            started = time.perf_counter()
            try:
                reply = call(cfg['server'], '/api/v2/agent/sync', body, cfg['node_token'])
                rtt = round((time.perf_counter() - started) * 1000, 1)
                first = False
            except (OSError, SystemExit) as error:
                print(f'server unreachable ({error}); retrying', file=sys.stderr)
                with lock:
                    samples.extendleft(reversed(batch[-300:]))
                time.sleep(5)
                continue
            for command in reply.get('commands', []):
                if command['type'] == 'start':
                    spec = command['workload']
                    print(f'start {spec["name"]} ({spec["template"]}) on GPU {spec["gpu_indices"]} attempt fence {spec["fence"]}')
                    reason = guard.reason(spec['gpu_indices'], time.monotonic()) if guard else None
                    if spec.get('params', {}).get('group_version') and (
                            not guard or os.getenv('PACT_ALLOW_EMBEDDING_GROUPS') != '1'):
                        reason = 'Owner has not enabled guarded embedding groups'
                    if spec.get('params', {}).get('research_mix') and (
                            not guard or os.getenv('PACT_ALLOW_RESEARCH_MIX') != '1'):
                        reason = 'Owner has not enabled monitored research probes'
                    executor.start(spec, refusal='Owner reclaim' if restricted or load().get('reclaimed') else reason)
                elif command['type'] == 'stop':
                    executor.stop(command['id'], command.get('fence'), command.get('grace_s', 30))
                elif command['type'] == 'challenge' and command['id'] not in busy_challenges:
                    if restricted or load().get('reclaimed') or (guard and guard.reason([command.get('gpu_index', 0)], time.monotonic())):
                        continue
                    busy_challenges.add(command['id'])
                    threading.Thread(target=answer, args=(command,), daemon=True).start()
            time.sleep(max(0.5, args.interval - (time.perf_counter() - started)))
    except KeyboardInterrupt:
        print('stopping: asking running workloads to checkpoint')
        for task in executor.tasks.values():
            task.request_stop(20)
        stop.set()
        health.close()


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pact-agent', description='PACT GPU node agent')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('doctor')
    e = sub.add_parser('enroll')
    e.add_argument('--server', required=True)
    e.add_argument('--token', required=True)
    r = sub.add_parser('run')
    r.add_argument('--interval', type=float, default=2.0)
    sub.add_parser('benchmark')
    c = sub.add_parser('reclaim')
    c.add_argument('state', choices=['on', 'off'])
    sub.add_parser('status')
    args = parser.parse_args(argv)
    if args.command == 'benchmark':
        cmd_benchmark(args)
        return 0
    return {'doctor': cmd_doctor, 'enroll': cmd_enroll, 'run': cmd_run, 'reclaim': cmd_reclaim,
            'status': cmd_status}[args.command](args)


if __name__ == '__main__':
    sys.exit(main() or 0)
