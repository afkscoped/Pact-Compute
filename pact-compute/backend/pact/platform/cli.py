"""`pact` command-line client for the GPU platform (python -m pact.platform.cli ..., or scripts/pact.ps1).

    pact login --server https://gpu.example.edu          sign in once; stores a scoped API token in ~/.pact/cli.json
    pact whoami | projects | templates | catalog
    pact fleet [--watch]                                 every node and GPU: state, sharing, utilisation, power, workloads
    pact top                                             live per-GPU utilisation/power/temperature (like nvidia-smi, fleet-wide)
    pact submit resnet50-train --project vision --profile fraction-0.5 --hours 2 --param epochs=5
    pact jobs [--all] | job ID | logs ID [-f] | cancel ID | resume ID
    pact verify ID [--json]                              is this GPU time real? receipts re-checked locally with the node key
    pact verify node NODE [--gpu 0]                      issue a timed proof-of-GPU challenge now and wait for the answer
    pact grants [list|create|request|extend|revoke|approve]
    pact quota [show|set] | credits PROJECT [--fund N] | budgets [set] | usage [--days 30]
    pact users [list|show|create|suspend|activate|reset-password|revoke] | audit [--verify] | monitor | rules [add|check]
    pact nodes enroll NODE --name ... --pool ... | nodes drain|ready|maintenance NODE | gpu sharing GPU MODE [--mig 3g.40gb,...]
    pact twin run|list|show | integrity [--days 7] | settings [show|set GROUP KEY=VALUE ...] | k8s [status|manifests|gpu-values]
    pact offers [list|publish|price|withdraw|audit]      GPU owners' offers, prices and the pricing-automaton audit
    pact agreements [list|check|propose|show|audit|accept|decline|cancel]   contract-grounded agreements, clause by clause
"""
import argparse
import getpass
import json
import os
import socket
import sys
import time
from pathlib import Path

import httpx

HOME = Path(os.getenv('PACT_CLI_HOME') or Path.home() / '.pact')
CONFIG = HOME / 'cli.json'

try:
    from rich.console import Console
    from rich.live import Live
    from rich.table import Table
    CONSOLE = Console()
except ImportError:  # plain output when rich is missing
    CONSOLE = None


class Fail(SystemExit):
    pass


# ---------------------------------------------------------------- client

def config():
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def store(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2))
    try:
        os.chmod(CONFIG, 0o600)
    except OSError:
        pass


class Api:
    def __init__(self, server=None, token=None):
        cfg = config()
        self.server = (server or os.getenv('PACT_SERVER') or cfg.get('server') or 'http://127.0.0.1:8765').rstrip('/')
        token = token or os.getenv('PACT_TOKEN') or cfg.get('token')
        headers = {'Authorization': f'Bearer {token}'} if token else {}
        self.http = httpx.Client(base_url=self.server, headers=headers, timeout=60)

    def call(self, method, path, **kwargs):
        try:
            r = self.http.request(method, '/api/v2' + path, **kwargs)
        except httpx.HTTPError as error:
            raise Fail(f'Cannot reach {self.server}: {error}') from None
        if r.status_code == 401:
            raise Fail('Not signed in or the token expired: run `pact login`.')
        if r.status_code >= 400:
            try:
                body = r.json()
            except ValueError:
                body = {'detail': r.text}
            message = body.get('detail')
            if isinstance(message, list):
                message = '; '.join(f'{".".join(str(x) for x in m.get("loc", [])[1:])}: {m.get("msg")}' for m in message)
            extra = ''
            details = body.get('details') or {}
            if details.get('counterexample'):
                extra = '\n  ' + '\n  '.join(details['counterexample'])
            if details.get('rejected'):  # agreement sentences that did not compile, each with its reason
                extra += ''.join(f'\n  x "{r["text"]}": {r["reason"]}' for r in details['rejected'])
            if details.get('checks'):  # offer checks an agreement failed
                extra += ''.join(f'\n  x {c["message"]}' for c in details['checks'] if not c['ok'])
            raise Fail(f'{r.status_code} {message}{extra}')
        return r.json() if 'json' in r.headers.get('content-type', '') else r.text

    def get(self, path, **params):
        return self.call('GET', path, params={k: v for k, v in params.items() if v is not None})

    def post(self, path, body=None):
        return self.call('POST', path, json=body or {})


# ---------------------------------------------------------------- output helpers

def show(rows, columns, title=None):
    if CONSOLE:
        table = Table(title=title, header_style='bold')
        for col in columns:
            table.add_column(col[0], justify=col[2] if len(col) > 2 else 'left')
        for row in rows:
            table.add_row(*[str(fmt(col[1], row)) for col in columns])
        CONSOLE.print(table)
    else:
        if title:
            print(title)
        print('  '.join(c[0] for c in columns))
        for row in rows:
            print('  '.join(str(fmt(c[1], row)) for c in columns))


def fmt(getter, row):
    value = getter(row) if callable(getter) else row.get(getter)
    if value is None:
        return '-'
    if isinstance(value, float):
        return f'{value:.2f}'
    return value


def say(text):
    (CONSOLE.print if CONSOLE else print)(text)


def ago(ts):
    if not ts:
        return '-'
    d = time.time() - ts
    return f'{d:.0f}s ago' if d < 120 else f'{d / 60:.0f}m ago' if d < 7200 else f'{d / 3600:.1f}h ago'


def dur(seconds):
    seconds = int(seconds or 0)
    return f'{seconds // 3600}h{seconds % 3600 // 60:02d}m' if seconds >= 3600 else f'{seconds // 60}m{seconds % 60:02d}s'


def project_id(api, ref):
    for p in api.get('/projects'):
        if ref in (p['id'], p['slug']):
            return p['id']
    raise Fail(f'No project {ref} among yours: see `pact projects`.')


# ---------------------------------------------------------------- commands

def cmd_login(a):
    server = (a.server or config().get('server') or 'http://127.0.0.1:8765').rstrip('/')
    username = a.username or input('Username: ')
    password = os.getenv('PACT_PASSWORD') or getpass.getpass('Password: ')
    web = httpx.Client(base_url=server, timeout=30)
    body = {'username': username, 'password': password}
    r = web.post('/api/v2/auth/login', json=body)
    if r.status_code == 401 and r.json().get('code') == 'mfa_required':
        body['code'] = input('Authenticator code: ')
        r = web.post('/api/v2/auth/login', json=body)
    if r.status_code != 200:
        raise Fail(f'Sign-in failed: {r.json().get("detail")}')
    role = r.json()['role']
    if role != 'admin':
        web.post('/api/v2/auth/logout')
        raise Fail(f'The pact command line is for administrators. Signed in as {username} ({role}): use the web console at '
                   f'{server} to submit work, check verification reports and download receipts.')
    scopes = ['read', 'workloads:write', 'allocations:write'] + (['admin'] if a.admin else [])
    token = web.post('/api/v2/me/tokens', json={'name': f'cli-{socket.gethostname()}', 'scopes': scopes, 'days': a.days})
    if token.status_code != 200:
        raise Fail(f'Could not create a CLI token: {token.text}')
    web.post('/api/v2/auth/logout')
    store({'server': server, 'token': token.json()['token'], 'username': username, 'scopes': scopes})
    say(f'Signed in to {server} as {username} ({role}); token {token.json()["prefix"]} with scopes {", ".join(scopes)} saved to {CONFIG}.')


def cmd_logout(_a):
    cfg = config()
    if cfg.get('token'):
        try:
            api = Api()
            mine = [t for t in api.get('/me/tokens') if cfg['token'].startswith(f'pact_{t["prefix"]}')]
            for t in mine:
                api.call('DELETE', f'/me/tokens/{t["id"]}')
        except SystemExit:
            pass
    store({'server': cfg.get('server')})
    say('Signed out; the CLI token was revoked.')


def cmd_whoami(a):
    me = Api().get('/me')
    say(f'{me["username"]} ({me["role"]}) {me.get("full_name") or ""}  MFA: {"on" if me["mfa"] else "off"}  via {me["via"]}  scopes: {", ".join(me["scopes"])}')
    for p in me['projects']:
        say(f'  project {p["slug"]:<20} role {p["role"] or "-"}')
    for n in me['nodes']:
        say(f'  node {n["id"]:<20} {n["state"]:<10} {len(n["gpus"])} GPU')


def cmd_projects(_a):
    rows = Api().get('/projects')
    show(rows, [('project', 'slug'), ('role', 'role'), ('quota', lambda r: r['queue']['quota'], 'right'), ('limit', lambda r: r['queue']['limit'], 'right'),
                ('using', lambda r: r['queue']['used'], 'right'), ('credits', lambda r: r['credits']['available_cents'] / 100, 'right'),
                ('burn/h', lambda r: r['credits']['burn_cents_per_hour'] / 100, 'right'), ('hours left', lambda r: r['credits']['hours_left'], 'right')],
         'Projects (GPU units; credits = reference-GPU hours)')


def cmd_templates(_a):
    show(Api().get('/templates'), [('template', 'id'), ('kind', 'kind'), ('min VRAM MiB', 'min_vram_mib', 'right'), ('metric', 'metric'),
                                   ('what it does', 'description')])


def cmd_catalog(_a):
    data = Api().get('/catalog')
    show(data['gpus'], [('id', 'id'), ('name', 'name'), ('class', 'class'), ('VRAM GB', 'vram_gb', 'right'), ('FP32 TF', 'fp32_tflops', 'right'),
                        ('FP16 TC TF', 'tensor_fp16_tflops', 'right'), ('W', 'power_w', 'right'), ('MIG', lambda r: 'yes' if r['id'] in data['mig'] else '')],
         f'GPU catalogue (reference for credits: {data["reference"]})')


def fleet_table(data):
    rows = []
    for n in data['nodes']:
        for g in n['gpus'] or [{}]:
            m = g.get('metrics') or {}
            rows.append({'node': n['id'], 'state': n['state'], 'kind': n['provenance'], 'gpu': g.get('index'), 'model': g.get('model'),
                         'sharing': g.get('sharing'), 'health': g.get('health'), 'util': m.get('util'), 'power': m.get('power_w'),
                         'temp': m.get('temp_c'), 'mem': m.get('mem_used_mib'), 'rep': g.get('reputation'),
                         'work': ', '.join(f'{w["name"]}({w["units"]:g})' for w in g.get('workloads', []))})
    s = data['summary']
    title = (f'{s["nodes"]} nodes, {s["gpus"]} GPUs ({s["real_gpus"]} real, {s["simulated_gpus"]} simulated), '
             f'{s["allocated_units"]:g} GPU units allocated')
    cols = [('node', 'node'), ('state', 'state'), ('src', 'kind'), ('gpu', 'gpu', 'right'), ('model', 'model'), ('share', 'sharing'),
            ('health', 'health'), ('util%', 'util', 'right'), ('W', 'power', 'right'), ('C', 'temp', 'right'), ('MiB', lambda r: round(r['mem']) if r['mem'] is not None else None, 'right'),
            ('trust', 'rep', 'right'), ('workloads', 'work')]
    return rows, cols, title


def cmd_fleet(a):
    api = Api()
    if not a.watch:
        show(*fleet_table(api.get('/fleet')))
        return
    if not CONSOLE:
        raise Fail('--watch needs the rich package.')
    with Live(console=CONSOLE, refresh_per_second=1) as live:
        while True:
            rows, cols, title = fleet_table(api.get('/fleet'))
            table = Table(title=title + time.strftime('   %H:%M:%S'), header_style='bold')
            for c in cols:
                table.add_column(c[0], justify=c[2] if len(c) > 2 else 'left')
            for r in rows:
                table.add_row(*[str(fmt(c[1], r)) for c in cols])
            live.update(table)
            time.sleep(a.interval)


def cmd_top(a):
    a.watch = True
    cmd_fleet(a)


def parse_params(items):
    out = {}
    for item in items or []:
        key, _, value = item.partition('=')
        try:
            out[key] = json.loads(value)
        except ValueError:
            out[key] = value
    return out


def cmd_experiment(a):
    from .experiments import report, submit_mix
    api = Api()
    try:
        if a.command == 'load-mix':
            submit_mix(api, project_id(api, a.project), a.nodes, a.pool)
        else:
            rows = [api.get(f'/workloads/{resolve_job(api, job)}/verify') for job in a.jobs]
            print(json.dumps(report(rows), indent=2))
    except ValueError as exc:
        raise Fail(str(exc)) from None


def cmd_submit(a):
    api = Api()
    body = {'project_id': project_id(api, a.project), 'template': a.template, 'name': a.name, 'profile': a.profile, 'count': a.count,
            'pool': a.pool, 'node_id': a.node, 'verify_on': a.verify_on, 'grant_id': a.grant, 'max_hours': a.hours, 'params': parse_params(a.param), 'preemptible': a.preemptible}
    w = api.post('/workloads', {k: v for k, v in body.items() if v is not None})
    say(f'Submitted {w["name"]} as {w["id"]} to queue {w["queue"]}: {w["units"]:g} GPU ({w["profile"]}), up to '
        f'{w["hold_cents"] / 100:.2f} credits held. Follow it with `pact job {w["id"]}` or `pact logs {w["id"]} -f`.')


def job_rows(rows):
    return rows, [('id', lambda r: r['id'][:10]), ('name', 'name'), ('project', 'project'), ('user', 'member'), ('status', 'status'),
                  ('GPU', lambda r: f'{r["units"]:g}', 'right'), ('where', lambda r: ','.join(p['gpu_id'] for p in r['placement']) or
                                                                  (r['pending_reason'] or {}).get('code')),
                  ('runtime', lambda r: dur(r['runtime_s']), 'right'), ('progress', lambda r: f'{(r["progress"] or {}).get("fraction", 0) * 100:.0f}%' if r['progress'] else '-', 'right'),
                  ('credits', lambda r: r['charged_cents'] / 100, 'right'), ('src', 'provenance')]


def cmd_jobs(a):
    rows = Api().get('/workloads', status=None if a.all else 'active', mine=not a.everyone)
    show(*job_rows(rows))


def resolve_job(api, ref):
    if len(ref) >= 24:
        return ref
    for w in api.get('/workloads', limit=1000):
        if w['id'].startswith(ref) or w['name'] == ref:
            return w['id']
    raise Fail(f'No workload matching {ref}.')


def cmd_job(a):
    api = Api()
    w = api.get(f'/workloads/{resolve_job(api, a.id)}')
    say(f'[bold]{w["name"]}[/bold] {w["id"]}  {w["template"]} ({w["kind"]})  status [bold]{w["status"]}[/bold]' if CONSOLE else f'{w["name"]} {w["status"]}')
    say(f'  project {w["project"]}  user {w["member"]}  queue {w["queue"]}  {w["units"]:g} GPU {w["profile"]}  preemptible {w["preemptible"]}  over quota {w["over_quota"]}')
    say(f'  placement {", ".join(p["gpu_id"] for p in w["placement"]) or "-"}  provenance {w["provenance"]}  attempt {w["attempts"]} (fence {w["fence"]})')
    if w['pending_reason']:
        say(f'  waiting: {w["pending_reason"]["code"]}: {w["pending_reason"]["message"]}')
    say(f'  runtime {dur(w["runtime_s"])}  progress {json.dumps(w["progress"]) if w["progress"] else "-"}')
    say(f'  credits held {w["hold_cents"] / 100:.2f}  charged {w["charged_cents"] / 100:.2f}  disputed {w["disputed_cents"] / 100:.2f}')
    if w['message']:
        say(f'  {w["message"]}')
    for e in w['events'][:12]:
        say(f'  {time.strftime("%H:%M:%S", time.localtime(e["at"]))}  {e["kind"]:<16} {e["message"]}')


def cmd_logs(a):
    api = Api()
    wid = resolve_job(api, a.id)
    seen = 0
    while True:
        lines = api.get(f'/workloads/{wid}/logs', lines=2000)['lines']
        for line in lines[seen:] if seen <= len(lines) else lines:
            print(line)
        seen = len(lines)
        if not a.follow:
            return
        status = api.get(f'/workloads/{wid}')['status']
        if status in ('succeeded', 'failed', 'cancelled', 'expired'):
            print(f'-- workload {status} --')
            return
        time.sleep(2)


def cmd_cancel(a):
    api = Api()
    w = api.post(f'/workloads/{resolve_job(api, a.id)}/cancel')
    say(f'{w["name"]}: {w["status"]}')


def cmd_resume(a):
    api = Api()
    w = api.post(f'/workloads/{resolve_job(api, a.id)}/resume')
    say(f'{w["name"]}: {w["status"]}')


def cmd_verify(a):
    api = Api()
    if a.id == 'node':
        return verify_node(api, a)
    report = api.get(f'/workloads/{resolve_job(api, a.id)}/verify')
    local = None
    if report['receipts']['count']:
        from . import verification
        receipts = api.get(f'/workloads/{report["workload"]["id"]}/receipts')
        keys = report.get('node_public_keys') or {}
        key = next(iter(keys.values())) if len(keys) == 1 else None
        local = verification.verify_receipts(receipts, key, workload_id=report['workload']['id'])
    if a.json:
        print(json.dumps({**report, 'local_receipt_check': local}, indent=2))
        return
    w = report['workload']
    colour = {'verified': 'green', 'suspect': 'yellow', 'failed': 'red', 'unverified': 'yellow', 'simulated': 'cyan'}.get(report['verdict'], 'white')
    say(f'[bold {colour}]{report["verdict"].upper()}[/]  {w["name"]} ({w["template"]}) on {", ".join(p["gpu_id"] for p in w["placement"]) or "-"}, provenance {report["provenance"]}'
        if CONSOLE else f'{report["verdict"].upper()} {w["name"]}')
    r = report['receipts']
    say(f'  receipts     {r["count"]} from the node agent; server check: {r.get("detail")}')
    if local is not None:
        say(f'               re-checked here with the node public key: {"OK" if local["ok"] else "FAILED"}: {local["detail"]}')
    if r.get('last'):
        say(f'               last signed progress: {json.dumps(r["last"])[:160]}')
    for c in report['challenges']:
        say(f'  challenge    {c["gpu_id"]} {c["size"]}x{c["size"]} GEMM, deadline {c["deadline_ms"]:.0f} ms: {c["status"]}  {c["detail"] or ""}')
    if not report['challenges']:
        say('  challenge    none during this workload yet')
    say(f'  physics      {report["physics"]["status"]}: {"; ".join(report["physics"]["findings"])}')
    fp = report['fingerprint']
    say(f'  fingerprint  {fp.get("status")}: {fp.get("detail", "no telemetry yet")}')
    process = report.get('process', {})
    say(f'  GPU process  {process.get("status", "unknown")}: {process.get("detail", "No process evidence.")}')
    l6 = report.get('reexecution', {})
    say(f'  L6 rerun     {l6.get("status", "not_sampled")}; node={l6.get("node", "-")}; max relative difference={l6.get("rel_diff", "-")}')
    for g in report['gpus']:
        passport = g.get('passport') or {}
        say(f'  gpu          {g["id"]} {g["model"]}: trust {g["reputation"]:.2f}; passport {passport.get("status", "none")} {passport.get("detail", "")}')
    iv = report['intervals']
    say(f'  metering     {sum(iv.values())} x 10 s intervals: ' + ', '.join(f'{k} {v}' for k, v in sorted(iv.items())))
    say(f'  billing      charged {report["charged_cents"] / 100:.2f} credits; {report["disputed_cents"] / 100:.2f} held back for review (only verified time is charged)')


def verify_node(api, a):
    if not a.node:
        raise Fail('Usage: pact verify node NODE [--gpu 0]')
    ch = api.post(f'/nodes/{a.node}/challenge?gpu_index={a.gpu}')
    say(f'Challenge {ch["id"][:10]}: multiply two {ch["size"]}x{ch["size"]} matrices and commit a Merkle root within {ch["deadline_ms"]:.0f} ms ...')
    for _ in range(int(a.wait)):
        time.sleep(1)
        state = api.get(f'/challenges/{ch["id"]}')
        if state['status'] in ('passed', 'failed'):
            say(f'{state["status"].upper()}: {state["detail"]}')
            return 0 if state['status'] == 'passed' else 2
    say(f'No answer within {a.wait:.0f} s (status {state["status"]}): is the agent running on {a.node}?')
    return 3


def cmd_grants(a):
    api = Api()
    if a.action == 'list':
        rows = api.get('/grants', status=a.status)
        show(rows, [('id', lambda r: r['id'][:10]), ('project', 'project'), ('user', 'member'), ('pool', 'pool'), ('GPU', lambda r: f'{r["count"]} x {r["profile"]}'),
                    ('from', lambda r: time.strftime('%d %b %H:%M', time.localtime(r['starts_at']))),
                    ('to', lambda r: time.strftime('%d %b %H:%M', time.localtime(r['ends_at']))), ('status', 'status'),
                    ('left', lambda r: dur(r['seconds_left']) if r['seconds_left'] else '-', 'right'), ('reason', 'reason')], 'GPU grants (reservations)')
        return
    if a.action in ('create', 'request'):
        if not (a.project and a.pool and a.hours):
            raise Fail('Give --project, --pool and --hours.')
        starts = time.mktime(time.strptime(a.start, '%Y-%m-%d %H:%M')) if a.start else None
        body = {'project_id': project_id(api, a.project), 'pool': a.pool, 'profile': a.profile, 'count': a.count, 'hours': a.hours, 'starts_at': starts,
                'member': a.user, 'preemptible': a.preemptible, 'reason': a.reason or ''}
        g = api.post('/grants' if a.action == 'create' else '/grants/request', {k: v for k, v in body.items() if v is not None})
        say(f'Grant {g["id"][:10]} {g["status"]}: {g["count"]} x {g["profile"]} in {g["pool"]} for {g["project"]} '
            f'until {time.strftime("%d %b %H:%M", time.localtime(g["ends_at"]))} (queue {g["queue"]}).')
        return
    if not a.id:
        raise Fail('Give the grant id.')
    gid = next((g['id'] for g in api.get('/grants') if g['id'].startswith(a.id)), a.id)
    if a.action == 'extend':
        g = api.post(f'/grants/{gid}/extend', {'hours': a.hours or 1})
    elif a.action == 'approve':
        g = api.post(f'/grants/{gid}/approve')
    else:
        g = api.post(f'/grants/{gid}/revoke', {'reason': a.reason or ''})
    say(f'Grant {g["id"][:10]}: {g["status"]}, ends {time.strftime("%d %b %H:%M", time.localtime(g["ends_at"]))}')


def cmd_quota(a):
    api = Api()
    if a.action == 'set':
        body = {'quota': a.quota, 'limit': a.limit, 'weight': a.weight, 'priority': a.priority}
        q = api.call('PATCH', f'/projects/{project_id(api, a.project)}/quota', json={k: v for k, v in body.items() if v is not None})
        say(f'{q["name"]}: quota {q["quota"]:g}, limit {q["limit"]:g}, over-quota weight {q["weight"]:g}, priority {q["priority"]}')
        return
    rows = []
    for d in api.get('/org'):
        q = d['queue']
        rows.append({'queue': q['name'], 'kind': 'department', 'quota': q['quota'], 'limit': q['limit'], 'weight': q['weight'], 'used': q['used']})
        for p in d['projects']:
            for q in [p['queue']] + p['grants']:
                rows.append({'queue': '  ' + q['name'], 'kind': q['kind'], 'quota': q['quota'], 'limit': q['limit'], 'weight': q['weight'], 'used': q['used']})
    show(rows, [('queue', 'queue'), ('kind', 'kind'), ('quota', 'quota', 'right'), ('limit', 'limit', 'right'), ('weight', 'weight', 'right'),
                ('using', 'used', 'right')], 'Queues (KAI semantics: quota is guaranteed; above it, idle capacity is borrowed by weight up to the limit; -1 = unlimited)')


def cmd_credits(a):
    api = Api()
    pid = project_id(api, a.project)
    if a.fund is not None:
        api.post(f'/credits/projects/{pid}/fund', {'credits': a.fund, 'note': a.note or ''})
    c = api.get(f'/credits/projects/{pid}')
    say(f'{c["project"]}: balance {c["balance_cents"] / 100:.2f}, held {c["held_cents"] / 100:.2f}, available {c["available_cents"] / 100:.2f} credits; '
        f'burning {c["burn_cents_per_hour"] / 100:.2f}/h' + (f', about {c["hours_left"]:.1f} h left' if c['hours_left'] else ''))
    show(c['ledger'][:a.lines], [('when', lambda r: time.strftime('%d %b %H:%M:%S', time.localtime(r['at']))), ('kind', 'kind'),
                                  ('amount', lambda r: r['amount'] / 100, 'right'), ('held', lambda r: r['held_delta'] / 100, 'right'), ('note', 'note')])


def cmd_budgets(a):
    api = Api()
    if a.action == 'set':
        body = {'scope_type': a.scope_type, 'scope': a.scope, 'period': a.period, 'limit_credits': a.limit, 'burn_limit_credits_hour': a.burn,
                'max_concurrent_gpus': a.max_gpus, 'hard_action': a.hard}
        api.post('/budgets', {k: v for k, v in body.items() if v is not None})
    show(api.get('/budgets'), [('scope', lambda r: f'{r["scope_type"]}:{r["scope_id"][:10]}'), ('period', 'period'),
                               ('limit', lambda r: r['limit_cents'] / 100, 'right'), ('spent', lambda r: r['spent_cents'] / 100, 'right'),
                               ('burn/h', lambda r: r['burn_cents_hour'] / 100, 'right'), ('max GPU', 'max_concurrent_units', 'right'), ('at limit', 'hard_action')])


def cmd_usage(a):
    show(Api().get('/usage', days=a.days, group=a.group), [(a.group, 'name'), ('allocated GPU-h', 'allocated_gpu_hours', 'right'),
                                                           ('busy GPU-h', 'used_gpu_hours', 'right'), ('idle GPU-h', 'idle_gpu_hours', 'right'),
                                                           ('verified GPU-h', 'verified_gpu_hours', 'right'), ('kWh', 'energy_kwh', 'right'),
                                                           ('charged', 'charged_credits', 'right')], f'Usage, last {a.days:g} days')


def cmd_users(a):
    api = Api()
    if a.action == 'list':
        show(api.get('/users', q=a.query), [('username', 'username'), ('name', 'full_name'), ('role', 'role'), ('status', 'status'), ('MFA', 'mfa'),
                                            ('last sign-in', lambda r: ago(r['last_login_at'])), ('from', 'last_login_ip'), ('failed', 'failed_logins', 'right')])
        return
    users = {u['username']: u for u in api.get('/users')}
    if a.action == 'create':
        u = api.post('/users', {'username': a.username, 'role': a.role, 'full_name': a.name or '', 'email': a.email})
        say(f'Created {u["username"]} ({u["role"]}). Temporary password (shown once): {u["temporary_password"]}')
        return
    user = users.get(a.username)
    if not user:
        raise Fail(f'No user {a.username}.')
    if a.action == 'show':
        d = api.get(f'/users/{user["id"]}')
        say(f'{d["username"]} ({d["role"]}, {d["status"]}) {d["full_name"]} <{d["email"] or "-"}>  MFA {d["mfa_detail"]}')
        say(f'  sign-in methods {", ".join(d["sign_in_methods"])}; last sign-in {ago(d["last_login_at"])} from {d["last_login_ip"]}; failed in 24 h: {d["failed_logins_24h"]}')
        for s in d['sessions'][:5]:
            say(f'  session {s["id"]} {"active" if s["active"] else "ended"} from {s["ip"]} {ago(s["last_seen"])} mfa={s["mfa"]}')
        for t in d['tokens']:
            say(f'  token {t["prefix"]} {t["name"]} scopes {",".join(t["scopes"])} last used {ago(t["last_used_at"])} {"REVOKED" if t["revoked"] else ""}')
        for p in d['projects']:
            say(f'  project {p["slug"]} ({p["role"]})')
        for e in d['auth_events'][:8]:
            say(f'  {time.strftime("%d %b %H:%M", time.localtime(e["at"]))} {e["kind"]} {e["ip"] or ""}')
    elif a.action in ('suspend', 'activate'):
        u = api.post(f'/users/{user["id"]}/status', {'status': 'suspended' if a.action == 'suspend' else 'active', 'reason': a.reason or ''})
        say(f'{u["username"]}: {u["status"]}')
    elif a.action == 'reset-password':
        say(f'Temporary password for {a.username}: {api.post(f"/users/{user['id']}/reset-password")["temporary_password"]}')
    elif a.action == 'revoke':
        say(f'Revoked {api.post(f"/users/{user['id']}/revoke-sessions")["revoked"]} sessions of {a.username}.')


def cmd_audit(a):
    api = Api()
    if a.verify:
        r = api.get('/audit/verify')
        say(f'Audit chain {"intact" if r["ok"] else "BROKEN"}: {r}')
        return
    show(api.get('/audit', limit=a.limit), [('#', 'seq', 'right'), ('when', lambda r: time.strftime('%d %b %H:%M:%S', time.localtime(r['at']))),
                                            ('who', 'actor'), ('action', 'action'), ('target', lambda r: f'{r["target_type"]}:{r["target_id"][:14]}'),
                                            ('hash', 'hash')])


def cmd_monitor(_a):
    data = Api().get('/monitoring')
    say('Checks: ' + ', '.join(f'{k} {v}' for k, v in sorted(data['counts'].items())))
    show(data['problems'], [('host', 'host'), ('service', 'service'), ('state', 'state'), ('type', 'state_type'), ('attempt', lambda r: f'{r["attempt"]}/{r["max_attempts"]}'),
                            ('flapping', 'flapping'), ('ack', 'ack_by'), ('output', 'output')], 'Problems')
    show(data['alerts'][:15], [('when', lambda r: time.strftime('%d %b %H:%M:%S', time.localtime(r['at']))), ('kind', 'kind'), ('host', 'host'),
                               ('service', 'service'), ('state', 'state'), ('suppressed', 'suppressed'), ('message', 'message')], 'Recent notifications')


def cmd_rules(a):
    api = Api()
    if a.action == 'add':
        r = api.post('/rules', {'source': a.text, 'activate': a.activate})
        say(f'Rule {r["id"][:10]} ({r["status"]}): {r["pattern"]} {r["params"]}\n  LTLf: {r["ltlf"]}')
        return
    if a.action == 'check':
        v = api.post('/rules/check', {'action': json.loads(a.text)})['violation']
        say('Allowed.' if not v else f'Blocked by {v["rule"]}: {v["message"]}\n  ' + '\n  '.join(v['counterexample']))
        return
    data = api.get('/rules')
    show(data['rules'], [('id', lambda r: r['id'][:10]), ('status', 'status'), ('rule', 'source'), ('LTLf', 'ltlf'), ('blocked', 'blocked_count', 'right')])


def cmd_nodes(a):
    api = Api()
    if a.action == 'enroll':
        r = api.post('/nodes/enrollments', {'node_id': a.node, 'name': a.name or a.node, 'pool': a.pool, 'owner': a.owner, 'site': a.site})
        say(f'Enrollment token for {r["node_id"]} (single use):\n  {r["enrollment_token"]}\nOn the GPU machine run:\n  {r["command"].replace("<server-url>", api.server)}')
    elif a.action == 'simulate':
        r = api.post('/nodes/simulated', {'node_id': a.node, 'pool': a.pool, 'gpu': a.gpu_model, 'count': a.count, 'sharing': a.sharing})
        say(f'Simulated node {r["id"]}: {len(r["gpus"])} x {r["gpus"][0]["model"]} in pool {r["pool"]}')
    elif a.action == 'show':
        n = api.get(f'/nodes/{a.node}')
        say(f'{n["id"]} {n["name"]} [{n["kind"]}/{n["provenance"]}] {n["state"]} pool {n["pool"]} site {n["site"]}; {n["os"]}, driver {n["driver_version"]}, '
            f'CUDA {n["cuda_version"]}; seen {ago(n["last_seen"])}, RTT {n["rtt_ms"]} ms; earned {n["earned_cents"] / 100:.2f} credits')
        for c in n['checks']:
            say(f'  {c["service"]:<26} {c["state"]:<8} {c["state_type"]:<4} {c["output"]}')
    else:
        n = api.post(f'/nodes/{a.node}/lifecycle', {'target': {'drain': 'draining'}.get(a.action, a.action), 'reason': a.reason or ''})
        say(f'{n["id"]}: {n["lifecycle"]}')


def cmd_gpu(a):
    api = Api()
    g = api.post(f'/gpus/{a.gpu}/sharing', {'mode': a.mode, 'mig_layout': a.mig.split(',') if a.mig else None})
    say(f'{g["id"]}: sharing {g["sharing"]} {g["mig_layout"] or ""}')


def _overrides(pairs):
    out = {}
    for pair in pairs or []:
        key, _, value = pair.partition('=')
        try:
            out[key.strip()] = json.loads(value)
        except ValueError:
            out[key.strip()] = value
    return out


def cmd_twin(a):
    api = Api()
    if a.action == 'run':
        variants = [{'name': v, 'overrides': _overrides(v.split(','))} for v in a.variant or []]
        r = api.post('/twin/runs', {'base': _overrides(a.set), 'variants': variants, 'fleet': a.fleet})
        say(f'Twin run {r["id"]} started ({1 + len(r["variants"])} simulations). Follow with: pact twin show {r["id"]}')
        if not a.wait:
            return
        while (r := api.get(f'/twin/runs/{r["id"]}'))['status'] == 'running':
            time.sleep(2)
        a.id = r['id']
    if a.action in ('run', 'show'):
        r = api.get(f'/twin/runs/{a.id}')
        say(f'Run {r["id"]}: {r["status"]}' + (f' ({r["error"]})' if r.get('error') else '') + ' [simulated results]')
        for res in r.get('results', []):
            s = res['summary']
            say(f'\n{res["name"]}: {res["trace"]["trace"]}; {res["capacity_gpus"]:g} GPUs, {res["config"]["hours"]:g} h, seed {res["config"]["seed"]}')
            say(f'  allocated {s["allocation_rate"]:.1%}, busy {s["busy_rate"]:.1%}, fragmentation {s["mean_fragmentation"]:.1%}, '
                f'{s["jobs_completed"]}/{s["jobs_arrived"]} jobs done, {s["preemptions"]} preemptions, {s["lost_gpu_hours"]} GPU-h lost')
            say(f'  energy {s["energy_kwh"]} kWh, {s["carbon_kg"]} kg CO2, Jain fairness {s["jain_fairness"]}')
            say('  wait p50/p95 (s): ' + ', '.join(f'{k} {w["p50"]}/{w["p95"]}' for k, w in res['wait_seconds'].items()))
            if 'integrity' in res:
                i = res['integrity']
                say(f'  integrity: {i["nodes_caught"]}/{i["dishonest_nodes"]} dishonest nodes caught (mean {i["mean_hours_to_catch"]} h), '
                    f'fake share of billing {i["fake_share_of_billing"]:.2%}')
        if r.get('comparison'):
            keys = ['allocation_rate', 'busy_rate', 'mean_fragmentation', 'preemptions', 'lost_gpu_hours', 'energy_kwh', 'jain_fairness']
            show(r['comparison'], [('variant', 'name')] + [(k, k, 'right') for k in keys], 'What-if comparison')
        return
    show(api.get('/twin/runs'), [('id', 'id'), ('status', 'status'), ('when', lambda r: ago(r['created_at'])), ('by', 'created_by'),
                                 ('trace', lambda r: 'fleet' if r['fleet'] else r['base']['trace']), ('variants', lambda r: len(r['variants'])),
                                 ('done', 'completed', 'right')], 'Twin runs')


def cmd_integrity(a):
    r = Api().get('/integrity', days=a.days, **({'only': a.only} if a.only else {}))
    say(f'Integrity scan over the last {r["window_days"]:g} days: ' + (', '.join(f'{k} {v}' for k, v in sorted(r['counts'].items())) or 'no findings'))
    for name, err in r['errors'].items():
        say(f'  detector {name} failed: {err}')
    show(r['findings'], [('severity', 'severity'), ('kind', 'kind'), ('subject', 'subject'), ('finding', 'summary')])
    if a.json:
        print(json.dumps(r['findings'], indent=2))


def cmd_k8s(a):
    api = Api()
    if a.action == 'manifests':
        print(api.get('/k8s/manifests', server_url=a.server_url))
    elif a.action == 'gpu-values':
        print(api.get('/k8s/fake-gpu-values'))
    else:
        s = api.get('/k8s/status')
        say(f'mode {s["mode"]} · kubernetes pools {", ".join(s["kubernetes_pools"]) or "none"} · kubectl {"found" if s["kubectl"] else "NOT found"}'
            + (f' · cluster {s["server_version"]}' if s.get('server_version') else '') + f' · {s["pods"]} platform pods')
        if s.get('error') or s.get('cluster_error'):
            say(f'  error: {s.get("error") or s.get("cluster_error")}')


def cmd_settings(a):
    api = Api()
    if a.action == 'set':
        if not a.group or not a.pairs:
            raise Fail('Usage: pact settings set GROUP KEY=VALUE [KEY=VALUE ...]  (values are JSON when they parse, e.g. kubernetes_pools=\'["gpu"]\')')
        r = api.call('PUT', f'/settings/{a.group}', json=_overrides(a.pairs))
        say(f'{a.group} updated (recorded in the audit chain):')
        print(json.dumps(r, indent=2))
        return
    r = api.get('/settings')
    print(json.dumps(r.get(a.group) if a.group else r, indent=2))


# ---------------------------------------------------------------- offers and agreements (the Phase-1 governance loop)

def _offer_rows(rows):
    show(rows, [('id', 'id'), ('owner', 'producer'), ('pool', 'pool'), ('profile', 'profile'), ('max GPUs', 'max_count', 'right'),
                ('credits/GPU-h', 'rate_credits_hour', 'right'), ('until', lambda o: time.strftime('%Y-%m-%d %H:%M', time.localtime(o['available_until']))),
                ('status', 'status'), ('price changes', 'price_changes', 'right')], 'GPU offers')


def _clauses(clauses):
    for c in clauses:
        rule = c.get('ltlf') or f'{c["kind"]} = {c.get("value")}'
        say(f'  {c["id"]:<3} "{c["text"]}"\n      -> {rule}  (enforced by {c["enforced_by"]}; {c["engine"]} grammar)')


def cmd_offers(a):
    api = Api()
    if a.action == 'publish':
        if not (a.pool and a.rate and a.hours):
            raise Fail('Usage: pact offers publish --pool POOL --rate CREDITS_PER_GPU_HOUR --hours H [--count N] [--profile whole] [--terms TEXT]')
        o = api.post('/offers', {'pool': a.pool, 'profile': a.profile, 'max_count': a.count, 'rate_credits_hour': a.rate, 'hours': a.hours,
                                 'terms': a.terms or ''})
        say(f'Offer {o["id"]}: up to {o["max_count"]} x {o["profile"]} GPU in pool {o["pool"]} ({o["gpus"]} GPUs) at {o["rate_credits_hour"]:.2f} credits per GPU-hour.')
    elif a.action == 'price':
        if not (a.id and a.rate):
            raise Fail('Usage: pact offers price OFFER_ID --rate CREDITS_PER_GPU_HOUR')
        o = api.post(f'/offers/{a.id}/price', {'rate_credits_hour': a.rate})
        say(f'Offer {o["id"]} now {o["rate_credits_hour"]:.2f} credits per GPU-hour ({o["price_changes"]} price changes recorded). '
            'Agreements already accepted keep their pinned price.')
    elif a.action == 'withdraw':
        if not a.id:
            raise Fail('Usage: pact offers withdraw OFFER_ID')
        o = api.post(f'/offers/{a.id}/withdraw')
        say(f'Offer {o["id"]}: {o["status"]}.')
    elif a.action == 'audit':
        data = api.get('/offers/pricing-audit', days=a.days)['producers']
        if not data:
            say('No price history to audit yet.')
        for row in data:
            say(f'{row.get("producer")} in pool {row.get("pool")}: {row.get("status")} - {row.get("summary") or ""}')
            if a.json:
                print(json.dumps(row, indent=2))
    else:
        _offer_rows(api.get('/offers', status=a.status))


def _agreement(r):
    say(f'Agreement {r["id"]} [{r["state_label"]}] project {r["project"]}: {r["consumer"]} with {r["producer"]}; grant {r.get("grant_id") or "-"}')
    t = r.get('terms') or {}
    if t:
        say(f'  terms: {t.get("count")} x {t.get("profile")} in {t.get("pool")} at {t.get("rate_cents_hour", 0) / 100:.2f} credits/GPU-h, '
            f'{t.get("hours")} h from {time.strftime("%Y-%m-%d %H:%M", time.localtime(t.get("starts_at", 0)))}; digest {r["terms_digest"][:16]}')
    say(f'  protocol replay: {"ok" if r.get("protocol_ok") else "MISMATCH"}')


def cmd_agreements(a):
    api = Api()
    if a.action in ('check', 'propose'):
        text = a.text if a.text is not None else (open(a.file, encoding='utf-8').read() if a.file else None)
        if not (a.offer and text and a.hours):
            raise Fail(f'Usage: pact agreements {a.action} --offer OFFER_ID --hours H (--text "..." | --file agreement.txt)'
                       + (' --project PROJECT' if a.action == 'propose' else ''))
        body = {'offer_id': a.offer, 'text': text, 'hours': a.hours, 'count': a.count}
        if a.action == 'check':
            r = api.post('/agreements/compile', body)
            say(f'{len(r["clauses"])} clause(s) compiled:')
            _clauses(r['clauses'])
            for x in r['rejected']:
                say(f'  x   "{x["text"]}": {x["reason"]}')
            for c in r['checks']:
                say(f'  {"ok" if c["ok"] else "FAIL"}{" (warning)" if c.get("warning") else ""}: {c["message"]}')
            say('Ready to propose.' if r['ok'] else 'Not ready: fix the sentences or checks marked above.')
            return
        if not a.project:
            raise Fail('pact agreements propose needs --project')
        r = api.post('/agreements', {**body, 'project_id': project_id(api, a.project)})
        _agreement(r)
        _clauses(r['clauses'])
        say('Waiting for the GPU owner to accept: pact agreements accept ' + r['id'])
    elif a.action in ('accept', 'decline', 'cancel'):
        if not a.id:
            raise Fail(f'Usage: pact agreements {a.action} AGREEMENT_ID')
        r = api.post(f'/agreements/{a.id}/{a.action}', None if a.action == 'accept' else {'reason': a.reason or ''})
        _agreement(r)
    elif a.action == 'show':
        if not a.id:
            raise Fail('Usage: pact agreements show AGREEMENT_ID')
        r = api.get(f'/agreements/{a.id}')
        _agreement(r)
        _clauses(r['clauses'])
        say('  trace: ' + ' -> '.join(f'{e["kind"]}' for e in r['trace']))
        for err in r['protocol'].get('errors', []):
            say(f'  protocol error: {err}')
    elif a.action == 'audit':
        if not a.id:
            raise Fail('Usage: pact agreements audit AGREEMENT_ID')
        r = api.get(f'/agreements/{a.id}/audit')
        say(f'Verdict: {r["verdict"]} ({r["workloads"]} workload(s); verified share {r.get("verified_share")})')
        show(r['findings'], [('clause', 'clause'), ('status', 'status'), ('observed', 'observed', 'right'), ('agreed', 'expected', 'right'),
                             ('sentence', 'text')])
        for line in r['explanation']:
            say('  ' + line)
    else:
        show(api.get('/agreements', state=a.state), [('id', 'id'), ('state', 'state_label'), ('project', 'project'), ('consumer', 'consumer'),
                                                    ('producer', 'producer'), ('clauses', 'clauses', 'right'), ('verdict', 'verdict'),
                                                    ('protocol', lambda r: 'ok' if r['protocol_ok'] else 'MISMATCH')], 'Agreements')


# ---------------------------------------------------------------- parser

def build():
    parser = argparse.ArgumentParser(prog='pact', description='PACT GPU platform client')
    sub = parser.add_subparsers(dest='command', required=True)
    s = sub.add_parser('login')
    s.add_argument('--server')
    s.add_argument('--username', '-u')
    s.add_argument('--admin', action='store_true', help='include the admin scope (administrators only)')
    s.add_argument('--days', type=int, default=30)
    for name in ('logout', 'whoami', 'projects', 'templates', 'catalog', 'monitor'):
        sub.add_parser(name)
    for name in ('fleet', 'top'):
        s = sub.add_parser(name)
        s.add_argument('--watch', '-w', action='store_true')
        s.add_argument('--interval', type=float, default=2)
    s = sub.add_parser('load-mix', help='Submit compute, memory, BERT, inference and idle probes on five physical nodes')
    s.add_argument('--project', required=True)
    s.add_argument('--pool', default='campus')
    s.add_argument('nodes', nargs=5)
    s = sub.add_parser('l6-report', help='Compare two completed jobs with reversed physical verification nodes')
    s.add_argument('jobs', nargs=2)
    s = sub.add_parser('submit')
    s.add_argument('template')
    s.add_argument('--project', '-p', required=True)
    s.add_argument('--name')
    s.add_argument('--profile', default='whole', help='whole | fraction-0.5 | mig-3g.40gb')
    s.add_argument('--count', type=int, default=1)
    s.add_argument('--pool')
    s.add_argument('--node', help='Require this node ID in the selected embedded pool')
    s.add_argument('--verify-on', help='Admin: force L6 replay on a second real node in the same pool')
    s.add_argument('--grant')
    s.add_argument('--hours', type=float)
    s.add_argument('--param', action='append', help='key=value (JSON values allowed)')
    s.add_argument('--preemptible', action=argparse.BooleanOptionalAction, default=None)
    s = sub.add_parser('jobs')
    s.add_argument('--all', action='store_true', help='include finished')
    s.add_argument('--everyone', action='store_true', help='all visible users, not just mine')
    for name in ('job', 'cancel', 'resume'):
        sub.add_parser(name).add_argument('id')
    s = sub.add_parser('logs')
    s.add_argument('id')
    s.add_argument('--follow', '-f', action='store_true')
    s = sub.add_parser('verify')
    s.add_argument('id', help='workload id/name, or the word "node"')
    s.add_argument('node', nargs='?')
    s.add_argument('--gpu', type=int, default=0)
    s.add_argument('--wait', type=float, default=60)
    s.add_argument('--json', action='store_true')
    s = sub.add_parser('grants')
    s.add_argument('action', nargs='?', default='list', choices=['list', 'create', 'request', 'extend', 'revoke', 'approve'])
    s.add_argument('id', nargs='?')
    s.add_argument('--project')
    s.add_argument('--pool')
    s.add_argument('--profile', default='whole')
    s.add_argument('--count', type=int, default=1)
    s.add_argument('--hours', type=float)
    s.add_argument('--start', help='"YYYY-MM-DD HH:MM" local time')
    s.add_argument('--user')
    s.add_argument('--preemptible', action='store_true')
    s.add_argument('--reason')
    s.add_argument('--status')
    s = sub.add_parser('quota')
    s.add_argument('action', nargs='?', default='show', choices=['show', 'set'])
    s.add_argument('--project')
    s.add_argument('--quota', type=float)
    s.add_argument('--limit', type=float)
    s.add_argument('--weight', type=float)
    s.add_argument('--priority', type=int)
    s = sub.add_parser('credits')
    s.add_argument('project')
    s.add_argument('--fund', type=float)
    s.add_argument('--note')
    s.add_argument('--lines', type=int, default=15)
    s = sub.add_parser('budgets')
    s.add_argument('action', nargs='?', default='list', choices=['list', 'set'])
    s.add_argument('--scope-type', choices=['project', 'member'], default='project')
    s.add_argument('--scope')
    s.add_argument('--period', choices=['week', 'month', 'total'], default='month')
    s.add_argument('--limit', type=float)
    s.add_argument('--burn', type=float)
    s.add_argument('--max-gpus', type=float)
    s.add_argument('--hard', choices=['suspend', 'block'], default='suspend')
    s = sub.add_parser('usage')
    s.add_argument('--days', type=float, default=30)
    s.add_argument('--group', choices=['project', 'member'], default='project')
    s = sub.add_parser('users')
    s.add_argument('action', nargs='?', default='list', choices=['list', 'show', 'create', 'suspend', 'activate', 'reset-password', 'revoke'])
    s.add_argument('username', nargs='?')
    s.add_argument('--role', default='consumer')
    s.add_argument('--name')
    s.add_argument('--email')
    s.add_argument('--reason')
    s.add_argument('--query', '-q')
    s = sub.add_parser('audit')
    s.add_argument('--verify', action='store_true')
    s.add_argument('--limit', type=int, default=40)
    s = sub.add_parser('rules')
    s.add_argument('action', nargs='?', default='list', choices=['list', 'add', 'check'])
    s.add_argument('text', nargs='?')
    s.add_argument('--activate', action='store_true')
    s = sub.add_parser('nodes')
    s.add_argument('action', choices=['enroll', 'simulate', 'show', 'drain', 'ready', 'maintenance', 'retired'])
    s.add_argument('node')
    s.add_argument('--name')
    s.add_argument('--pool', default='campus')
    s.add_argument('--owner')
    s.add_argument('--site', default='campus')
    s.add_argument('--gpu-model', default='a100-80-pcie')
    s.add_argument('--count', type=int, default=8)
    s.add_argument('--sharing', default='whole')
    s.add_argument('--reason')
    s = sub.add_parser('twin', help='digital twin: simulate the platform on a real trace and compare what-if variants')
    s.add_argument('action', choices=['run', 'list', 'show'])
    s.add_argument('id', nargs='?')
    s.add_argument('--set', action='append', metavar='KEY=VALUE', help='base setting, e.g. trace=openb nodes=48 hours=48')
    s.add_argument('--variant', action='append', metavar='K=V[,K=V]', help='what-if variant, e.g. strategy=spread or reclaim=false')
    s.add_argument('--fleet', action='store_true', help='simulate on the current inventory instead of a trace sample')
    s.add_argument('--wait', action='store_true')
    s = sub.add_parser('integrity', help='abuse detectors: hoarding, self-dealing, credit rings, duties, challenge gaming')
    s.add_argument('--days', type=float, default=7)
    s.add_argument('--only', help='comma-separated detectors')
    s.add_argument('--json', action='store_true', help='also print the evidence')
    s = sub.add_parser('k8s', help='Kubernetes backend: status, everything the platform applies, fake-GPU operator values')
    s.add_argument('action', nargs='?', choices=['status', 'manifests', 'gpu-values'], default='status')
    s.add_argument('--server-url', help='include the admission webhook pointing at this HTTPS URL')
    s = sub.add_parser('settings', help='show or change platform settings (rate card, cluster backend, energy, ...)')
    s.add_argument('action', nargs='?', choices=['show', 'set'], default='show')
    s.add_argument('group', nargs='?', help='settings group, e.g. cluster, energy, rate_card, verification')
    s.add_argument('pairs', nargs='*', help='KEY=VALUE pairs for set')
    s = sub.add_parser('gpu')
    s.add_argument('action', choices=['sharing'])
    s.add_argument('gpu')
    s.add_argument('mode', choices=['whole', 'fraction', 'mig', 'timeslice'])
    s.add_argument('--mig', help='comma-separated MIG profiles, e.g. 3g.40gb,2g.20gb,1g.10gb')
    s = sub.add_parser('offers', help="GPU owners' offers: list, publish, reprice, withdraw, and the pricing-automaton audit")
    s.add_argument('action', nargs='?', default='list', choices=['list', 'publish', 'price', 'withdraw', 'audit'])
    s.add_argument('id', nargs='?')
    s.add_argument('--pool')
    s.add_argument('--profile', default='whole')
    s.add_argument('--count', type=int, default=1)
    s.add_argument('--rate', type=float, help='credits per GPU-hour')
    s.add_argument('--hours', type=float, help='how long the offer is open')
    s.add_argument('--terms')
    s.add_argument('--status')
    s.add_argument('--days', type=float, default=30)
    s.add_argument('--json', action='store_true')
    s = sub.add_parser('agreements', help='contract-grounded agreements: compile, propose, accept, audit clause by clause')
    s.add_argument('action', nargs='?', default='list', choices=['list', 'check', 'propose', 'show', 'audit', 'accept', 'decline', 'cancel'])
    s.add_argument('id', nargs='?')
    s.add_argument('--offer')
    s.add_argument('--project', '-p')
    s.add_argument('--text', help='the agreement, one requirement per sentence')
    s.add_argument('--file', help='read the agreement text from a file')
    s.add_argument('--hours', type=float)
    s.add_argument('--count', type=int, default=1, help='GPUs, when the text has no GPU-count clause')
    s.add_argument('--reason')
    s.add_argument('--state')
    return parser


COMMANDS = {'load-mix': cmd_experiment, 'l6-report': cmd_experiment, 'login': cmd_login, 'logout': cmd_logout, 'whoami': cmd_whoami, 'projects': cmd_projects, 'templates': cmd_templates, 'catalog': cmd_catalog,
            'fleet': cmd_fleet, 'top': cmd_top, 'submit': cmd_submit, 'jobs': cmd_jobs, 'job': cmd_job, 'logs': cmd_logs, 'cancel': cmd_cancel,
            'resume': cmd_resume, 'verify': cmd_verify, 'grants': cmd_grants, 'quota': cmd_quota, 'credits': cmd_credits, 'budgets': cmd_budgets,
            'usage': cmd_usage, 'users': cmd_users, 'audit': cmd_audit, 'monitor': cmd_monitor, 'rules': cmd_rules, 'nodes': cmd_nodes, 'gpu': cmd_gpu,
            'twin': cmd_twin, 'integrity': cmd_integrity, 'settings': cmd_settings, 'k8s': cmd_k8s,
            'offers': cmd_offers, 'agreements': cmd_agreements}


def main(argv=None):
    args = build().parse_args(argv)
    try:
        return COMMANDS[args.command](args) or 0
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
