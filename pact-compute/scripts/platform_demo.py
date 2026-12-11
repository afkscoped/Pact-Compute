"""Fill a LOCAL PACT server with a small demo organisation for the GPU platform console.

    python scripts/platform_demo.py --server http://127.0.0.1:8765 --username admin
    (password from PACT_ADMIN_PASSWORD or a prompt)

Creates a department with two projects, three researchers, credits, two simulated nodes (8 x A100, 4 x H100), a
budget, a time-bound grant, a plain-English rule, seven workloads and a digital-twin comparison. Everything it adds
to the fleet is simulated capacity and labelled so. Use a fresh, disposable database: refuses non-loopback servers
unless --allow-remote is given. Temporary passwords of the created users are printed once.
"""
import argparse
import getpass
import os
import sys
import time
from urllib.parse import urlparse

import httpx


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--server', default='http://127.0.0.1:8765')
    ap.add_argument('--username', default='admin')
    ap.add_argument('--allow-remote', action='store_true', help='allow a server that is not on this machine')
    a = ap.parse_args(argv)
    host = urlparse(a.server).hostname or ''
    if host not in ('127.0.0.1', 'localhost', '::1') and not a.allow_remote:
        sys.exit(f'{a.server} is not a local server; pass --allow-remote if you really mean to seed it.')
    password = os.getenv('PACT_ADMIN_PASSWORD') or getpass.getpass(f'Password for {a.username}: ')
    c = httpx.Client(base_url=a.server.rstrip('/') + '/api/v2', timeout=60)

    def ok(r):
        if r.status_code >= 300:
            sys.exit(f'{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:300]}')
        return r.json()

    ok(c.post('/auth/login', json={'username': a.username, 'password': password}))
    me = ok(c.get('/me'))['username']
    dept = ok(c.post('/departments', json={'slug': 'cse', 'name': 'Computer Science', 'quota': 12}))
    vis = ok(c.post('/projects', json={'department_id': dept['id'], 'slug': 'vision-lab', 'name': 'Vision lab', 'quota': 6, 'limit': 10, 'pool': 'twin'}))
    nlp = ok(c.post('/projects', json={'department_id': dept['id'], 'slug': 'nlp-lab', 'name': 'NLP lab', 'quota': 4, 'weight': 2, 'pool': 'twin'}))
    for user, name, proj in (('asha', 'Asha Rao', vis), ('ravi', 'Ravi Kumar', nlp), ('meera', 'Meera Iyer', vis)):
        made = ok(c.post('/users', json={'username': user, 'role': 'researcher', 'full_name': name, 'email': f'{user}@example.edu'}))
        print(f'user {user}: temporary password {made.get("temporary_password")}')
        ok(c.post(f'/projects/{proj["id"]}/members', json={'username': user, 'role': 'member'}))
    for proj in (vis, nlp):
        ok(c.post(f'/projects/{proj["id"]}/members', json={'username': me, 'role': 'lead'}))
        ok(c.post(f'/credits/projects/{proj["id"]}/fund', json={'credits': 800, 'note': 'demo semester allocation'}))
    ok(c.post('/nodes/simulated', json={'node_id': 'dgx-a', 'pool': 'twin', 'gpu': 'a100-80-pcie', 'count': 8, 'sharing': 'fraction'}))
    ok(c.post('/nodes/simulated', json={'node_id': 'dgx-b', 'pool': 'twin', 'gpu': 'h100-sxm', 'count': 4, 'sharing': 'whole'}))
    ok(c.post('/budgets', json={'scope_type': 'project', 'scope': nlp['id'], 'limit_credits': 300}))
    ok(c.post('/grants', json={'project_id': nlp['id'], 'pool': 'twin', 'count': 2, 'hours': 6, 'reason': 'conference deadline (demo)'}))
    ok(c.post('/rules', json={'source': 'batch workloads must finish within 4 hours', 'activate': True}))
    for proj, template, profile, count in ((vis, 'resnet50-train', 'whole', 2), (vis, 'llm-inference', 'fraction-0.5', 1),
                                           (vis, 'embeddings', 'fraction-0.25', 1), (nlp, 'bert-finetune', 'whole', 1),
                                           (nlp, 'lora-finetune', 'whole', 1), (vis, 'distributed-train', 'whole', 4),
                                           (nlp, 'gemm-burn', 'whole', 2)):
        ok(c.post('/workloads', json={'project_id': proj['id'], 'template': template, 'profile': profile, 'count': count,
                                      'pool': 'twin', 'max_hours': 3}))
    ok(c.post('/twin/runs', json={'base': {'trace': 'synthetic', 'nodes': 8, 'hours': 24},
                                  'variants': [{'name': 'spread', 'overrides': {'strategy': 'spread'}},
                                               {'name': 'no reclaim', 'overrides': {'reclaim': False}}]}))
    ok(c.post('/controller/tick'))
    time.sleep(2)
    summary = ok(c.get('/fleet'))['summary']
    print(f'Seeded: {summary["gpus"]} simulated GPUs, {summary["allocated_units"]:g} GPU units allocated. Open {a.server}/#/platform/fleet')


if __name__ == '__main__':
    main()
