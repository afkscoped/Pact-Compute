"""S1: replay a sample of the Alibaba openb trace through the REAL KAI Scheduler on SIMULATED nodes and GPUs.

    python scripts/replay_openb_k8s.py --nodes 20 --projects 8 --speed 4        one run on the local dev cluster
    python scripts/replay_openb_k8s.py --analyse <folder of a run>              recompute the results from its raw files
    python scripts/replay_openb_k8s.py --clean                                  remove what an interrupted run left behind

Needs the dev cluster (deploy/k8s/dev-cluster.ps1) and kubectl on PATH. Nodes are KWOK fake nodes, their GPUs are fake
and no job computes anything: "GPU allocation" is what the scheduler handed out, never real GPU load. The scheduling
decisions are KAI's own.

A run starts its own API on 127.0.0.1 with a new SQLite database (every PACT_* variable and any .env file are ignored),
creates the sampled nodes in the pool `s1-replay`, hands that pool to Kubernetes, submits the jobs at their trace times
divided by --speed (durations are divided too), and closes when the window ends. It refuses every cluster except the
context pact-dev on 127.0.0.1:6550. Everything it creates there carries the name s1-replay (see CLEAN) and only that is
removed at the end; the default fake GPU shapes are put back. To stop early, press Ctrl+C or create a file named STOP in
the run's folder. It also stops at --max-minutes and when less than --min-free-gb of memory is free.

Raw files are written during the run, so a crash loses nothing: plan.json, submitted.jsonl, pods.tsv (a live watch of
the cluster, stamped with this computer's clock), system.jsonl, final.json.
"""
import argparse
import ctypes
import datetime as dt
import json
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'scripts')]

NAME = 's1-replay'  # pool, department and name prefix of everything on the cluster
CONTEXT, SERVER = 'pact-dev', 'https://127.0.0.1:6550'
KUBECONFIG = Path.home() / '.pact' / 'pact-dev.kubeconfig'
QUOTA_FRACTION = 0.8  # as the twin: the projects' quotas add up to 80 % of the GPUs, the rest is borrowed
LABEL = 'SIMULATED nodes and GPUs (KWOK, fake-gpu-operator); REAL KAI Scheduler. No NVIDIA GPU was used and no job computed anything.'
CREDIT = {
    'trace': 'Alibaba cluster-trace-gpu-v2023 ("openb"), https://github.com/alibaba/clusterdata, published with Weng et al., '
             '"Beware of Fragmentation: Scheduling GPU-Sharing Workloads with Fragmentation Gradient Descent", USENIX ATC 2023',
    'tools': ['KAI Scheduler v0.19.2 (NVIDIA, formerly Run:ai)', 'KWOK v0.7.0 (Kubernetes SIGs)', 'fake-gpu-operator 0.2.1 (Run:ai)', 'k3s v1.35.11'],
}
# '|' and not a tab: kubectl aligns tabs into spaces while watching, and empty columns would be lost
WATCH = ['type', 'uid', 'workload', 'name', 'created', 'node', 'group', 'phase']
WATCH_PATH = ('{.type}{"|"}{.object.metadata.uid}{"|"}{.object.metadata.labels.pact\\.io/workload}{"|"}{.object.metadata.name}{"|"}'
              '{.object.metadata.creationTimestamp}{"|"}{.object.spec.nodeName}{"|"}{.object.metadata.labels.runai-gpu-group}{"|"}'
              '{.object.status.phase}{"\\n"}')


# ---------------------------------------------------------------- the plan and the results (pure, tested)

def units(profile):
    return float(profile.split('-', 1)[1]) if profile.startswith('fraction-') else 1.0


def make_plan(nodes_wanted, hours, seed, load, projects, speed):
    """The node sample and job list of the twin (same function, same seed), and how they map to PACT."""
    from pact.platform.twin import traces
    nodes, jobs, meta = traces.sample_openb(nodes_wanted, hours, seed, load=load)
    capacity, window = sum(n.gpus for n in nodes), hours * 3600
    return {
        'settings': {'nodes': len(nodes), 'gpus': capacity, 'hours': hours, 'seed': seed, 'load': load, 'projects': projects, 'speed': speed,
                     'quota_per_project': round(capacity * QUOTA_FRACTION / projects, 2)},
        'trace': meta,
        'nodes': [{'id': f'{NAME}-{n.id}', 'gpu': n.catalog_id, 'gpus': n.gpus, 'source_model': n.source_model} for n in nodes],
        'jobs': [{'name': f'{i:04d}-{j.id}', 'arrival': round(j.arrival, 2), 'duration': j.duration, 'profile': j.profile, 'count': j.count,
                  'kind': j.kind, 'project': j.tenant % projects,
                  'sim_seconds': round(min(j.duration, 2 * window) / speed, 3)}  # longer than the window makes no difference
                 for i, j in enumerate(sorted(jobs, key=lambda j: j.arrival))],
    }


def read_pods(lines):
    """Pods from the watch log: when each was created, got a node, and disappeared (this computer's clock)."""
    pods, clock = {}, 0.0
    for line in lines:
        at, _, rest = line.rstrip('\n').partition('\t')
        row = dict(zip(WATCH, rest.split('|')))
        if len(row) != len(WATCH):
            continue  # the last line of a crashed run may be cut short
        if not row['uid']:
            continue  # a list of pods instead of one pod
        if row['type'] == 'DELETED' and float(at) < clock - 1:
            # Runs made before the fix of after_reconnect: not a deletion, but a pod that was not seen yet after the
            # watch was opened again (these lines carry that earlier moment). `analyse` decides from what followed.
            pods[row['uid']]['unsure'] = float(at)
            continue
        clock = float(at)
        p = pods.setdefault(row['uid'], {'workload': row['workload'], 'seen': float(at), 'placed': None, 'gone': None, 'node': None, 'group': None, 'failed': False, 'unsure': None})
        if row['node'] and p['placed'] is None:
            p['placed'], p['node'] = float(at), row['node']
        p['unsure'] = None  # the cluster has said something about it again
        p['group'] = row['group'] or p['group']
        p['failed'] |= row['phase'] == 'Failed'
        if row['type'] == 'DELETED' and p['gone'] is None:
            p['gone'] = float(at)
    return pods


def eviction_reasons(lines):
    """KAI's own words, from its Evict events. Kubernetes drops and combines events when there are many, so these show
    the mix of reasons and are not a second count of the evictions."""
    out = Counter()
    for line in lines:
        count, _, message = line.partition('|')
        kind = ('bin packing (consolidation)' if 'consolidation' in message else 'higher priority work of the same project' if 'higher priority' in message
                else 'GPU taken back for another project\'s share' if 'preempted by workload' in message else 'other')
        out[kind] += int(count or 1)
    return dict(out.most_common())


def percentile(values, q):
    """Nearest rank, the same rule as the digital twin."""
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * (len(values) - 1) + 0.5))], 1) if values else None


def waits(values):
    return {'p50': percentile(values, .5), 'p95': percentile(values, .95), 'p99': percentile(values, .99),
            'mean': round(statistics.fmean(values), 1) if values else None, 'n': len(values)}


def analyse(plan, submitted, pods, final, t0, t_end, step=60.0):
    """All results of a run. Times in the results are trace seconds since the start of the window unless they end in
    `_wall_s`. `submitted`: {job name: {id, at}}; `final`: {workload id: {status, finished_at, evicted_events}}."""
    cfg = plan['settings']
    speed, capacity, quota = cfg['speed'], cfg['gpus'], cfg['quota_per_project']
    window = (t_end - t0) * speed

    def trace(at):
        return round((at - t0) * speed, 1)
    by_job = {}
    for p in pods.values():
        by_job.setdefault(p['workload'], []).append(p)
    for job in plan['jobs']:  # pods without news since the watch was opened again: gone only if the job ended or got a new pod
        mine = by_job.get(submitted.get(job['name'], {}).get('id'), [])
        ended = (final.get(submitted.get(job['name'], {}).get('id')) or {}).get('finished_at')
        for p in mine:
            if p['unsure'] and ((ended and ended <= t_end) or sum(1 for q in mine if q['gone'] is None) > job['count']):
                p['gone'] = p['unsure']
    rows, outcome, use = [], Counter(), [0.0] * cfg['projects']
    intervals, first_waits, spans, delays = [], {}, [], {'submit': [], 'pact': [], 'kai': [], 'overrun': []}
    evictions, leftover, leftover_jobs = 0, 0.0, 0
    for job in plan['jobs']:
        sent = submitted.get(job['name'])
        if not sent:
            continue
        share, mine = units(job['profile']), sorted(by_job.get(sent['id'], []), key=lambda p: p['seen'])
        placed = sorted(p['placed'] for p in mine if p['placed'] is not None and p['placed'] <= t_end)
        started = placed[job['count'] - 1] if len(placed) >= job['count'] else None  # a gang starts with its last pod
        held, span = 0.0, []
        for p in mine:
            if p['placed'] is not None and p['placed'] < t_end:
                stop = min(p['gone'] or t_end, t_end)
                intervals.append((p['placed'], stop, share, p['node'], p['group'] or None))
                held += (stop - p['placed']) * share
                span.append((p['placed'], stop))
        use[job['project']] += held * speed
        end = final.get(sent['id'], {})
        # A placed pod that disappears means that the job ended or that KAI evicted it (the Job then creates a new pod;
        # KAI leaves no mark on the old one). PACT notes the end one cycle after the GPU is free: `stopping` until then.
        gone = [p for p in mine if p['placed'] is not None and p['gone'] is not None and p['gone'] <= t_end]
        over = bool(gone) and all(p['gone'] is not None and p['gone'] <= t_end for p in mine if p['seen'] <= t_end)
        last = max((p['gone'] for p in gone), default=None)
        if over and 'status' not in end:  # a crashed run has no final states: judge by the time the GPU was held
            over = last - max(p['placed'] for p in gone) >= job['sim_seconds']
        elif over:
            over = end['status'] in ('succeeded', 'stopping')
        ended = end['finished_at'] if end.get('finished_at') and end['finished_at'] <= t_end else None
        # PACT does not remove a job from the cluster when it ends while it has no pod, or when PACT marks it failed. KAI
        # then goes on giving it GPUs. That time is part of the allocation, and also shown on its own.
        after = sum(max(0.0, b - max(a, ended)) for a, b in span) * share if ended else 0.0
        leftover += after
        leftover_jobs += after > 0
        finished = last if over else ended if end.get('status') == 'succeeded' else None
        taken = math.ceil((len(gone) - (job['count'] if over else 0)) / job['count'])
        evictions += taken
        if finished:
            state = 'completed'
        elif ended:
            state = 'cancelled' if end['status'] == 'cancelled' else 'failed'
        elif sum(1 for p in mine if p['placed'] is not None and p['placed'] <= t_end and (p['gone'] is None or p['gone'] > t_end)) >= job['count']:
            state = 'running_at_end'
        else:
            state = 'waiting'
        outcome[state] += 1
        spans.append((sent['at'], finished or ended or t_end, job['count'], span))
        delays['submit'].append(sent['at'] - (t0 + job['arrival'] / speed))
        if mine:
            delays['pact'].append(mine[0]['seen'] - sent['at'])
        if started:
            first_waits.setdefault(job['kind'], []).append((started - t0) * speed - job['arrival'])
            delays['kai'].append(started - mine[0]['seen'])
        if over and not taken and started:
            delays['overrun'].append(last - started - job['sim_seconds'])
        rows.append({'name': job['name'], 'kind': job['kind'], 'profile': job['profile'], 'count': job['count'], 'project': job['project'],
                     'arrival': job['arrival'], 'duration': job['duration'], 'submitted': trace(sent['at']),
                     'admitted': trace(mine[0]['seen']) if mine else None, 'started': trace(started) if started else None,
                     'finished': trace(finished) if finished else None, 'evictions': taken, 'outcome': state,
                     'failed_unplaced': any(p['failed'] and p['placed'] is None for p in mine)})
    series = []
    for i in range(int(window // step) + 1):
        at = min(t0 + i * step / speed, t_end - 0.001)
        live = [x for x in intervals if x[0] <= at < x[1]]
        shared = {}
        for _, _, share, node, group in live:
            if group:
                shared[node, group] = shared.get((node, group), 0.0) + share
        allocated = sum(x[2] for x in live)
        partial = sum(max(0.0, 1 - v) for v in shared.values())
        series.append({'t': round(i * step), 'allocated_gpus': round(allocated, 2),
                       'fragmentation': round(partial / (capacity - allocated), 4) if capacity - allocated > 1e-6 else 0.0,
                       'waiting_jobs': sum(1 for sent_at, end_at, count, span in spans  # evicted jobs wait again
                                           if sent_at <= at < end_at and sum(1 for a, b in span if a <= at < b) < count)})
    shares = [u / (quota * window) for u in use] if window > 0 else []
    flat = [w for v in first_waits.values() for w in v]
    done, failed, waiting, running, cancelled = (outcome[k] for k in ('completed', 'failed', 'waiting', 'running_at_end', 'cancelled'))
    return {
        'label': LABEL,
        'summary': {
            'gpu_allocation': round(sum(use) / (capacity * window), 4) if window > 0 else 0.0,
            'gpu_allocation_to_jobs_already_ended_in_pact': round(leftover / (capacity * (t_end - t0)), 4) if window > 0 else 0.0,
            'jobs_left_on_the_cluster_after_their_end': leftover_jobs,
            'jobs_planned': len(plan['jobs']), 'jobs_submitted': len(rows), 'jobs_completed': done, 'jobs_failed': failed,
            'jobs_waiting_at_end': waiting, 'jobs_running_at_end_then_cancelled': running, 'jobs_cancelled_otherwise': cancelled,
            'jobs_waiting_never_started': sum(1 for r in rows if r['started'] is None and r['outcome'] == 'waiting'),
            'jobs_failed_because_evicted_before_start': sum(1 for r in rows if r['outcome'] == 'failed' and r['failed_unplaced']),
            'totals_agree': len(rows) == len(submitted) == done + failed + waiting + running + cancelled,
            'evictions': evictions, 'jobs_evicted': sum(1 for r in rows if r['evictions']),
            'jain_fairness': round(sum(shares) ** 2 / (len(shares) * sum(s * s for s in shares)), 4) if any(shares) else None,
            'mean_fragmentation': round(statistics.fmean(s['fragmentation'] for s in series), 4), 'window_trace_s': round(window, 1),
        },
        'wait_seconds': {'all': waits(flat), **{k: waits(v) for k, v in sorted(first_waits.items())}},
        'platform_delay_wall_s': {k: waits([round(x, 2) for x in v]) for k, v in delays.items()},
        'evictions_seen_by_pact': sum(f.get('evicted_events', 0) for f in final.values()),
        'projects': [{'project': i, 'gpu_hours': round(u / 3600, 2), 'share_of_quota': round(s, 3)} for i, (u, s) in enumerate(zip(use, shares))],
        'series': series, 'jobs': rows,
    }


def system_summary(samples):
    cycles = {s['cycles']: s['cycle_ms'] for s in samples if s.get('cycle_ms') is not None}
    per = list(cycles.values())
    memory = [s['cluster_mib'] for s in samples if s.get('cluster_mib')]
    return {'min_free_gb': min((s['free_gb'] for s in samples), default=None), 'max_cluster_mib': max(memory, default=None),
            'controller_cycles_seen': len(per), 'cycle_s': {k: round(v / 1000, 2) if v else v for k, v in waits(per).items() if k != 'n'},
            'errors': dict(Counter(s['error'][:200] for s in samples if s.get('error')))}


# ---------------------------------------------------------------- this computer and the cluster

class _Memory(ctypes.Structure):
    _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ('total', 'free', 'tp', 'fp', 'tv', 'fv', 'x')]


def free_gb():
    if os.name == 'nt':
        m = _Memory(length=ctypes.sizeof(_Memory))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return round(m.free / 2 ** 30, 2)
    return round(os.sysconf('SC_AVPHYS_PAGES') * os.sysconf('SC_PAGE_SIZE') / 2 ** 30, 2)


def stay_awake(on):
    """Windows only: no sleep while this process runs. Ends with the process; no power setting is changed."""
    if os.name == 'nt':
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x1 if on else 0))


def kubectl(*args, timeout=180, check=True):
    r = subprocess.run(['kubectl', '--kubeconfig', str(KUBECONFIG), '--context', CONTEXT, *args], capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f'kubectl {args[0]}: {r.stderr.strip()[:400]}')
    return r.stdout


def check_target():
    server = kubectl('config', 'view', '--minify', '-o', 'jsonpath={.clusters[0].cluster.server}').strip()
    if server != SERVER:
        sys.exit(f'Context {CONTEXT} points at {server}, not at the local dev cluster {SERVER}. Nothing was done.')


def owned():
    """Names on the cluster that belong to a replay: recognised by label or by the s1-replay name, never by age."""
    nodes = kubectl('get', 'nodes', '-l', f'pact.io/pool={NAME}', '-o', 'name').split()
    spaces = kubectl('get', 'namespaces', '-l', f'pact.io/department={NAME}', '-o', 'name').split()
    queues = [q for q in kubectl('get', 'queues.scheduling.run.ai', '-o', 'name').split()
              if q.split('/')[1] == f'dept-{NAME}' or q.split('/')[1].startswith(f'proj-{NAME}-')]
    return {'namespaces': spaces, 'nodes': nodes, 'queues': queues}


def clean():
    """CLEAN: namespaces labelled pact.io/department=s1-replay (with their Jobs and pods), then nodes labelled
    pact.io/pool=s1-replay, then the queues dept-s1-replay and proj-s1-replay-*."""
    check_target()
    for kind, names in owned().items():
        names = sorted(names, key=lambda n: 'dept-' in n)  # child queues before their parent
        for i in range(0, len(names), 20):
            kubectl('delete', *names[i:i + 20], '--ignore-not-found', '--timeout=300s', timeout=330)
    return owned()


def gpu_shapes(values_file=None):
    """Tell the fake GPU operator which node shapes exist; without a file, put the script's defaults back."""
    args = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'deploy' / 'k8s' / 'dev-cluster.ps1')]
    r = subprocess.run(args + (['-GpuValues', str(values_file)] if values_file else []), capture_output=True, text=True, timeout=900)
    if r.returncode:
        raise RuntimeError(f'dev-cluster.ps1 failed: {(r.stderr or r.stdout).strip()[-400:]}')


class Api:
    """The run's own PACT server."""

    def __init__(self, folder):
        import socket

        import httpx
        from e2e import environment
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            port = s.getsockname()[1]
        env = environment(folder / 'state', port, os.environ)
        env.update(KUBECONFIG=str(KUBECONFIG), PACT_CONTROLLER='1', PACT_CONTROLLER_INTERVAL='1')
        (folder / 'state').mkdir(parents=True)
        self.log = open(folder / 'server.log', 'w', encoding='utf-8')
        self.process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'pact.api:app', '--host', '127.0.0.1', '--port', str(port), '--log-level', 'warning',
                                         '--timeout-keep-alive', '120'],
                                        cwd=ROOT, env=env, stdout=self.log, stderr=subprocess.STDOUT)
        self.login = {'username': 'admin', 'password': env['PACT_ADMIN_PASSWORD']}
        self.client = httpx.Client(base_url=f'http://127.0.0.1:{port}/api/v2', timeout=120)
        for _ in range(120):
            try:
                if self.client.post('/auth/login', json=self.login).status_code == 200:
                    return
            except httpx.TransportError:
                pass
            if self.process.poll() is not None:
                break
            time.sleep(1)
        raise RuntimeError(f'The API did not start; see {folder / "server.log"}')

    refused = 0  # reads answered with a server error: a long controller cycle holds the database for more than 15 s

    def call(self, method, path, **kw):
        import httpx
        for left in range(9, -1, -1):
            try:
                r = self.client.request(method, path, **kw)
                if r.status_code < 500 or method != 'GET' or not left:
                    break
                self.refused += 1
                time.sleep(1)
            except httpx.TransportError:
                if method != 'GET' or not left or self.process.poll() is not None:  # only reading is safe to repeat
                    raise
                time.sleep(1)
        if r.status_code >= 300:
            raise RuntimeError(f'{method} {path} -> {r.status_code}: {r.text[:300]}')
        return r.json() if 'json' in r.headers.get('content-type', '') else r.text

    def stop(self):
        if os.name == 'nt':  # the venv's python.exe is a launcher: end it together with the server it started
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(self.process.pid)], capture_output=True)
        else:
            self.process.terminate()
        self.process.wait(30)
        self.log.close()


def after_reconnect(alive, listed):
    """The lines to write when the watch was opened again: pods that vanished meanwhile, then the ones that exist."""
    now = {row.split('|')[0]: row for row in listed}
    lines = [f'DELETED|{row}' for uid, row in alive.items() if uid not in now] + [f'ADDED|{row}' for row in now.values()]
    alive.clear()
    alive.update(now)
    return lines


class Watch(threading.Thread):
    """Writes every change of the replay's pods to pods.tsv. The server ends a watch after 30 to 60 minutes; it is then
    opened again, and the pods are listed once, because kubectl sends existing pods as lists that the format cannot read."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path, self.stopping, self.process, self.alive, self.restarts = path, False, None, {}, 0

    def run(self):
        with open(self.path, 'a', encoding='utf-8', buffering=1) as out:
            while not self.stopping:
                self.process = subprocess.Popen(['kubectl', '--kubeconfig', str(KUBECONFIG), '--context', CONTEXT, 'get', 'pods', '-A', '-l', 'pact.io/workload',
                                                 '--watch', '--output-watch-events', '-o', f'jsonpath={WATCH_PATH}'], stdout=subprocess.PIPE, text=True)
                if self.restarts:
                    path = WATCH_PATH.removeprefix('{.type}{"|"}').replace('.object.', '.')
                    rows = kubectl('get', 'pods', '-A', '-l', 'pact.io/workload', '-o', 'jsonpath={range .items[*]}' + path + '{end}').splitlines()
                    now = time.time()
                    out.writelines(f'{now:.3f}\t{line}\n' for line in after_reconnect(self.alive, rows))
                for line in self.process.stdout:
                    line = line.rstrip('\n')
                    kind, _, rest = line.partition('|')
                    uid = rest.split('|')[0]
                    if not uid:
                        continue
                    if kind == 'DELETED':
                        self.alive.pop(uid, None)
                    else:
                        self.alive[uid] = rest
                    out.write(f'{time.time():.3f}\t{line}\n')
                if not self.stopping:
                    self.restarts += 1
                    time.sleep(0.5)

    def stop(self):
        self.stopping = True
        if self.process:
            self.process.kill()
        self.join(10)


def submit_all(api, plan, projects, t0, t_end, path, halt, problems):
    """Submit every job at its time. Runs in its own thread with its own connection."""
    import httpx
    client = httpx.Client(base_url=api.client.base_url, timeout=120, cookies=api.client.cookies)
    speed = plan['settings']['speed']
    with open(path, 'a', encoding='utf-8', buffering=1) as out:
        for job in plan['jobs']:
            while not halt.is_set() and time.time() < t0 + job['arrival'] / speed:
                time.sleep(min(0.2, max(0.0, t0 + job['arrival'] / speed - time.time())))
            body = {'project_id': projects[job['project']], 'template': 'trace-job', 'name': job['name'], 'profile': job['profile'], 'count': job['count'],
                    'pool': NAME, 'kind': job['kind'], 'max_hours': job['sim_seconds'] / 3600 * 1.5 + 0.5, 'params': {'sim_seconds': job['sim_seconds']}}
            while not halt.is_set() and time.time() < t_end:
                found = None
                try:
                    r = client.post('/workloads', json=body)
                    if r.status_code < 300:
                        found = r.json()
                    elif r.status_code < 500:
                        problems.append(f'{job["name"]} was refused: {r.status_code} {r.text[:200]}')
                        break
                except httpx.TransportError:  # it may have arrived: look before sending it again
                    rows = client.get('/workloads', params={'project': projects[job['project']], 'limit': 1000}).json()
                    found = next((w for w in rows if w['name'] == job['name']), None)
                if found:
                    out.write(json.dumps({'name': job['name'], 'id': found['id'], 'at': found['created_at']}) + '\n')
                    break
                time.sleep(0.5)
            if halt.is_set() or time.time() >= t_end:
                return


def cluster_memory():
    r = subprocess.run(['docker', 'stats', '--no-stream', '--format', '{{.MemUsage}}', 'pact-k3s'], capture_output=True, text=True, timeout=30)
    text = r.stdout.split('/')[0].strip()
    number = float(''.join(c for c in text if c.isdigit() or c == '.') or 0)
    return round(number * (1024 if 'GiB' in text else 1))


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def run(a):
    check_target()
    left = {k: len(v) for k, v in owned().items() if v}
    if left:
        sys.exit(f'An earlier replay left objects on the cluster ({left}). Run with --clean first.')
    if free_gb() < a.min_free_gb + 0.3:
        sys.exit(f'Only {free_gb()} GB of memory is free; close some programs first.')
    folder = Path(a.work) / f'{dt.datetime.now():%Y%m%d-%H%M%S}-{a.nodes}n-s{a.seed}'
    folder.mkdir(parents=True)
    plan = make_plan(a.nodes, a.hours, a.seed, a.load, a.projects, a.speed)
    plan['run'] = {'started': dt.datetime.now().astimezone().isoformat(timespec='seconds'), 'commit': git('rev-parse', 'HEAD'),
                   'uncommitted_changes': bool(git('status', '--porcelain')), 'command': 'python scripts/replay_openb_k8s.py ' + ' '.join(sys.argv[1:]),
                   'machine': {'os': platform.platform(), 'cpu': os.getenv('PROCESSOR_IDENTIFIER') or platform.processor(), 'threads': os.cpu_count()},
                   'stop_reason': None}
    say = lambda text: print(f'{dt.datetime.now():%H:%M:%S} {text}', flush=True)
    save = lambda: (folder / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
    save()
    say(f'Run folder: {folder}')
    s = plan['settings']
    say(f'{s["nodes"]} simulated nodes, {s["gpus"]} simulated GPUs, {len(plan["jobs"])} jobs, {s["projects"]} projects, speed {s["speed"]}x')
    stay_awake(True)
    api = watch = None
    halt, reason, problems = threading.Event(), 'window ended', []
    try:
        api = Api(folder)
        dept = api.call('POST', '/departments', json={'slug': NAME, 'name': 'S1 replay (simulated)'})
        projects = []
        for i in range(a.projects):
            pr = api.call('POST', '/projects', json={'department_id': dept['id'], 'slug': f'{NAME}-{i:02d}', 'name': f'Trace tenant {i}',
                                                     'quota': s['quota_per_project']})
            api.call('POST', f'/credits/projects/{pr["id"]}/fund', json={'credits': 99999, 'note': 'simulated replay'})
            projects.append(pr['id'])
        for n in plan['nodes']:
            api.call('POST', '/nodes/simulated', json={'node_id': n['id'], 'pool': NAME, 'gpu': n['gpu'], 'count': n['gpus'], 'sharing': 'fraction'})
        say('Nodes registered; telling the fake GPU operator their shapes')
        import yaml
        values = yaml.safe_load(api.call('GET', '/k8s/fake-gpu-values'))
        values['topology']['nodePools'].setdefault('pact-h100-sxm-x4', {'gpuProduct': 'NVIDIA-H100-80GB-SXM', 'gpuCount': 4, 'gpuMemory': 81920})
        (folder / 'gpu-values.yaml').write_text(yaml.safe_dump(values, sort_keys=False), encoding='utf-8')
        gpu_shapes(folder / 'gpu-values.yaml')
        api.call('PUT', '/settings/cluster', json={'kubernetes_pools': [NAME], 'kube_context': CONTEXT})
        for _ in range(120):
            seen = kubectl('get', 'nodes', '-l', f'pact.io/pool={NAME}', '-o', 'jsonpath={.items[*].status.allocatable.nvidia\\.com/gpu}').split()
            if sum(map(int, seen)) == s['gpus'] and len(owned()['queues']) == a.projects + 1:
                break
            time.sleep(3)
        else:
            raise RuntimeError(f'The cluster offers {sum(map(int, seen))} of {s["gpus"]} GPUs after 6 minutes.')
        watch = Watch(folder / 'pods.tsv')
        watch.start()
        t0 = time.time() + 5
        t_end = t0 + a.hours * 3600 / a.speed
        plan['run'].update(t0=t0, t_end=t_end)
        save()
        say(f'Replay starts; the window ends in {(t_end - t0) / 60:.1f} min')
        sender = threading.Thread(target=submit_all, args=(api, plan, projects, t0, t_end, folder / 'submitted.jsonl', halt, problems), daemon=True)
        sender.start()
        low, beat, memory = 0, 0, None
        with open(folder / 'system.jsonl', 'a', encoding='utf-8', buffering=1) as out:
            while time.time() < t_end:
                free = free_gb()
                if beat % 12 == 0:
                    memory = cluster_memory()
                status = api.call('GET', '/controller/status')
                cluster = next(iter((status['last_summary'] or {}).values()), {}).get('kubernetes') or {}
                out.write(json.dumps({'at': round(time.time(), 1), 'free_gb': free, 'cluster_mib': memory if beat % 12 == 0 else None,
                                      'cycles': status['cycles'], 'cycle_ms': status['last_duration_ms'],
                                      'error': status['last_error'] or cluster.get('error')}) + '\n')
                if beat % 24 == 0:
                    say(f'{(time.time() - t0) * a.speed / 60:6.1f} of {a.hours * 60:g} trace min, free {free} GB, cluster {memory} MiB, '
                        f'last cycle {(status["last_duration_ms"] or 0) / 1000:.1f} s, pods {len(watch.alive)}')
                low = low + 1 if free < a.min_free_gb else 0
                reason = ('less than %g GB of memory was free' % a.min_free_gb if low >= 2 else 'time limit' if time.time() - t0 > a.max_minutes * 60 else
                          'stopped by request' if (folder / 'STOP').exists() else 'the server ended' if api.process.poll() is not None else reason)
                if reason != 'window ended':
                    break
                beat += 1
                time.sleep(max(0.0, min(5.0, t_end - time.time())))
    except KeyboardInterrupt:
        reason = 'stopped by request'
    except Exception as error:  # keep what was measured, clean up, and report it as a failed run
        reason = f'failed: {type(error).__name__}: {error}'[:500]
    halt.set()
    say(f'Closing: {reason}')
    plan['run']['stop_reason'] = reason
    if 't0' in plan['run']:
        plan['run']['t_end'] = min(plan['run']['t_end'], time.time())
        plan['run'].update(problems=problems, reads_refused_by_a_busy_server=api.refused)
        try:
            sender.join(30)
            final = {}
            for pid in projects:
                for w in api.call('GET', '/workloads', params={'project': pid, 'limit': 1000}):
                    final[w['id']] = {'status': w['status'], 'finished_at': w['finished_at'], 'evicted_events': 0}
            for wid in final:
                events = api.call('GET', f'/workloads/{wid}')['events']
                final[wid]['evicted_events'] = sum(1 for e in events if e['kind'] == 'Evicted' and e['at'] <= plan['run']['t_end'])
            (folder / 'final.json').write_text(json.dumps(final), encoding='utf-8')
        except Exception as error:
            plan['run']['problems'].append(f'final states incomplete: {error}')
        try:
            (folder / 'evict-events.txt').write_text(kubectl(
                'get', 'events', '-A', '--field-selector', 'reason=Evict', '-o',
                'jsonpath={range .items[*]}{.metadata.namespace}|{.count}|{.message}{"\\n"}{end}'), encoding='utf-8')
        except Exception as error:
            plan['run']['problems'].append(f'eviction reasons not saved: {error}')
    if watch:
        plan['run']['watch_restarts'] = watch.restarts
        watch.stop()
    save()
    if api:
        api.stop()
    try:
        left = {k: v for k, v in clean().items() if v}
        say(f'Cleanup: {"nothing left" if not left else f"STILL THERE: {left}"}')
        gpu_shapes()
        say('Default GPU shapes restored')
    except Exception as error:
        say(f'CLEANUP PROBLEM: {error}')
    stay_awake(False)
    if 't0' in plan['run']:
        print(json.dumps(results(folder, a.out)['summary'], indent=1))
    return 0 if reason == 'window ended' else 1


def results(folder, out=None):
    """Compute the results of a run folder and write results.json (and the report copy in `out`)."""
    folder = Path(folder)
    plan = json.loads((folder / 'plan.json').read_text(encoding='utf-8'))
    lines = lambda name: (folder / name).read_text(encoding='utf-8').splitlines() if (folder / name).exists() else []
    plan['run']['command'] = re.sub(r'--(work|out) \S+ ?', '', plan['run'].get('command', '')).strip()  # private folders; they do not matter
    submitted = {r['name']: r for r in map(json.loads, lines('submitted.jsonl'))}
    final = json.loads((folder / 'final.json').read_text(encoding='utf-8')) if (folder / 'final.json').exists() else {}
    report = analyse(plan, submitted, read_pods(lines('pods.tsv')), final, plan['run']['t0'], plan['run']['t_end'])
    events = [x.split('|', 1)[1] for x in lines('evict-events.txt') if x.startswith(f'pact-{NAME}-')]
    report['eviction_reasons_logged_by_kai'] = eviction_reasons(events) if (folder / 'evict-events.txt').exists() else None
    report = {'label': report.pop('label'), 'settings': plan['settings'], 'run': {**plan['run'], 'system': system_summary(list(map(json.loads, lines('system.jsonl'))))},
              'credit': CREDIT, 'trace': plan['trace'], **{k: v for k, v in report.items() if k not in ('series', 'jobs')},
              'nodes': plan['nodes'], 'series': report['series'], 'jobs': report['jobs']}
    head = json.dumps({k: v for k, v in report.items() if k not in ('nodes', 'series', 'jobs')}, indent=1)[:-2]
    rows = ''.join(f',\n "{k}": [\n  ' + ',\n  '.join(json.dumps(r) for r in report[k]) + '\n ]' for k in ('nodes', 'series', 'jobs'))
    text = head + rows + '\n}\n'  # one line per node, sample and job, so that the file can be read and compared
    (folder / 'results.json').write_text(text, encoding='utf-8')
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(folder / 'results.json', out)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--nodes', type=int, default=20)
    ap.add_argument('--hours', type=float, default=1.0, help='length of the trace window')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--load', type=float, default=0.85, help='offered load, as in the digital twin')
    ap.add_argument('--projects', type=int, default=8, help='tenants; each may hold at most 200 Jobs on the cluster')
    ap.add_argument('--speed', type=float, default=4.0, help='trace seconds per real second')
    ap.add_argument('--max-minutes', type=float, default=30)
    ap.add_argument('--min-free-gb', type=float, default=1.0)
    ap.add_argument('--work', default=str(Path.home() / '.pact' / 's1-runs'), help='folder for the raw files')
    ap.add_argument('--out', help='also write the results file here, such as ../reports/s1/<name>.json')
    ap.add_argument('--analyse', metavar='FOLDER')
    ap.add_argument('--clean', action='store_true')
    a = ap.parse_args(argv)
    if a.clean:
        left = {k: v for k, v in clean().items() if v}
        gpu_shapes()
        print('Nothing of a replay is left on the cluster.' if not left else f'Still there: {left}')
        return 0 if not left else 1
    if a.analyse:
        print(json.dumps(results(a.analyse, a.out)['summary'], indent=1))
        return 0
    return run(a)


if __name__ == '__main__':
    sys.exit(main())
