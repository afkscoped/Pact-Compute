"""/api/v2 authorization matrix, the platform counterpart of test_authorization_matrix.

Every v2 route is classified in v2_policy.py. Each authenticated route is called: without a login (401), by every
role that is not allowed (403) and by every role that is (never 401/403), all with harmless placeholder ids. Then every
role of a second tenant calls every route with the first tenant's real ids and must learn nothing: 403/404 on object
routes and none of the first tenant's ids or names in any response."""
import os
import re
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-platform-authz-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from pact.api import app  # noqa: E402
from pact.db import Member, Organization, session  # noqa: E402
from pact.security import password_digest  # noqa: E402
from v2_policy import AGENT, AUTHED, BODIES, V2_POLICY, WEBHOOK  # noqa: E402

PASSWORD = 'v2-authz-matrix-password'
ROLES = ('admin', 'operator', 'auditor', 'researcher')
S = str(int(time.time() * 1000) % 10 ** 7)


def v2_routes():
    found = set()

    def walk(routes):
        for route in routes:
            if type(route).__name__ == '_IncludedRouter':
                walk(route.original_router.routes)
            elif isinstance(route, APIRoute) and route.path.startswith('/api/v2/'):
                found.update((m, route.path) for m in route.methods if m != 'HEAD')
    walk(app.routes)
    return found


def test_every_v2_route_is_classified():
    actual = v2_routes()
    assert actual - set(V2_POLICY) == set(), f'Unclassified v2 routes: {sorted(actual - set(V2_POLICY))}'
    assert set(V2_POLICY) - actual == set(), f'Stale v2 policy entries: {sorted(set(V2_POLICY) - actual)}'


def member(org_id, username, role):
    with session(write=True) as db:
        db.add(Member(org_id=org_id, username=username, password=password_digest(PASSWORD), role=role))


def login(username, password=PASSWORD):
    client = TestClient(app)
    r = client.post('/api/v2/auth/login', json={'username': username, 'password': password})
    assert r.status_code == 200, (username, r.text)
    return client


@pytest.fixture(scope='module')
def world():
    with TestClient(app) as boot:  # startup: admin provisioning
        admin = login('admin', os.environ['PACT_ADMIN_PASSWORD'])
        with session() as db:
            org_a = db.scalar(select(Member.org_id).where(Member.username == 'admin'))
        org_b = f'v2-tenant-b-{S}'
        with session(write=True) as db:
            db.add(Organization(id=org_b, name='V2 tenant B'))
        for role in ROLES:
            if role != 'admin':
                member(org_a, f'v2a-{role}-{S}', role)
            member(org_b, f'v2b-{role}-{S}', role)
        a = {r: admin if r == 'admin' else login(f'v2a-{r}-{S}') for r in ROLES}
        b = {r: login(f'v2b-{r}-{S}') for r in ROLES}
        # Tenant A's objects, with recognisable names.
        dept = admin.post('/api/v2/departments', json={'slug': f'secretdept{S}', 'name': f'Secret department {S}'}).json()
        proj = admin.post('/api/v2/projects', json={'department_id': dept['id'], 'slug': f'secretproj{S}', 'name': f'Secret project {S}',
                                                    'quota': 2, 'pool': f'secretpool{S}'}).json()
        assert admin.post(f'/api/v2/credits/projects/{proj["id"]}/fund', json={'credits': 100}).status_code == 200
        node = admin.post('/api/v2/nodes/simulated', json={'node_id': f'secretnode{S}', 'pool': f'secretpool{S}', 'count': 1}).json()
        work = admin.post('/api/v2/workloads', json={'project_id': proj['id'], 'template': 'gemm-burn', 'name': f'secretjob{S}',
                                                     'pool': f'secretpool{S}', 'max_hours': 1})
        assert work.status_code == 200, work.text
        grant = admin.post('/api/v2/grants', json={'project_id': proj['id'], 'pool': f'secretpool{S}', 'hours': 1, 'starts_at': time.time() + 86400})
        assert grant.status_code == 200, grant.text
        budget = admin.post('/api/v2/budgets', json={'scope_type': 'project', 'scope': proj['id'], 'limit_credits': 50}).json()
        rule = admin.post('/api/v2/rules', json={'source': 'batch workloads must finish within 4 hours'}).json()
        offer = admin.post('/api/v2/offers', json={'pool': f'secretpool{S}', 'rate_credits_hour': 1.5, 'hours': 96}).json()
        agreement = admin.post('/api/v2/agreements', json={'offer_id': offer['id'], 'project_id': proj['id'], 'hours': 1,
                                                           'starts_at': time.time() + 2 * 86400, 'text': 'Jobs must use 1 GPU.'})
        assert agreement.status_code == 200, agreement.text
        token = a['researcher'].post('/api/v2/me/tokens', json={'name': f'secrettoken{S}', 'scopes': ['read']}).json()  # owner = member_id below
        twin = admin.post('/api/v2/twin/runs', json={'base': {'trace': 'synthetic', 'nodes': 1, 'hours': 0.5}})
        assert twin.status_code == 202, twin.text
        challenge = admin.post(f'/api/v2/nodes/{node["id"]}/challenge')
        watch = admin.post('/api/v2/collusion/watch', json={'cast': 'competitive'})
        assert watch.status_code == 200, watch.text
        contract = admin.post('/api/v2/work/contracts', json={'project_id': proj['id'], 'producer_member_id': admin.get('/api/v2/me').json()['id'],
                                                              'request_id': 'e' * 32})
        assert contract.status_code == 200, contract.text
        images = admin.post('/api/v2/inputs', json={'project_id': proj['id'], 'request_id': 'f' * 32})
        assert images.status_code == 200, images.text
        with session() as db:
            researcher_id = db.scalar(select(Member.id).where(Member.username == f'v2a-researcher-{S}'))
        ids = {'member_id': researcher_id, 'token_id': token['id'], 'department_id': dept['id'], 'project_id': proj['id'],
               'grant_id': grant.json()['id'], 'workload_id': work.json()['id'], 'node_id': node['id'], 'gpu_id': node['gpus'][0]['id'],
               'challenge_id': challenge.json().get('id', 'none') if challenge.status_code == 200 else 'none', 'budget_id': budget['id'],
               'rule_id': rule['id'], 'run_id': twin.json()['id'],
               'offer_id': offer['id'], 'agreement_id': agreement.json()['id'], 'key': 'monitoring', 'check_id': 'none', 'dispute_id': 'none',
               'watch_id': watch.json()['id'], 'contract_id': contract.json()['id'], 'evidence_id': 'none', 'set_id': images.json()['id'], 'row': '0', 'name': 'energy'}
        secrets = [ids[k] for k in ('department_id', 'project_id', 'grant_id', 'workload_id', 'node_id', 'budget_id', 'rule_id', 'run_id', 'token_id', 'offer_id', 'agreement_id', 'contract_id', 'set_id')]
        secrets += [f'Secret department {S}', f'Secret project {S}', f'secretjob{S}', f'secretpool{S}', f'secrettoken{S}', f'secretproj{S}']
        yield {'a': a, 'b': b, 'ids': ids, 'secrets': secrets, 'boot': boot}


def fill(template, ids):
    return re.sub(r'\{(\w+)\}', lambda m: ids[m.group(1)], template)


def body(template, ids=None):
    raw = BODIES.get(template.replace('/api/v2', '/api/v2'))
    if raw is None or ids is None:
        return raw
    out = dict(raw)
    for field, key in (('project_id', 'project_id'), ('department_id', 'department_id'), ('scope', 'project_id'), ('host', 'node_id'), ('offer_id', 'offer_id')):
        if out.get(field) == 'nope':
            out[field] = ids[key]
    return out


STREAMS = {'/api/v2/stream'}


def call(client, method, template, ids, use_ids_in_body=False):
    kwargs = {}
    b = body(template, ids if use_ids_in_body else None)
    if b is not None:
        kwargs['json'] = b
    if template in STREAMS:  # read only the status line: never wait for the stream (its content is tested in test_live_stream)
        with client.stream(method, fill(template, ids), **kwargs) as response:
            return response.status_code, ''
    r = client.request(method, fill(template, ids), **kwargs)
    return r.status_code, r.text


FAKE = {k: 'probe-missing-id' for k in ('member_id', 'token_id', 'department_id', 'project_id', 'grant_id', 'workload_id', 'node_id', 'gpu_id',
                                         'challenge_id', 'budget_id', 'rule_id', 'run_id', 'check_id', 'dispute_id', 'offer_id', 'agreement_id', 'watch_id', 'contract_id', 'evidence_id', 'set_id')} | {'key': 'monitoring'}
AUTHED_ROUTES = sorted(k for k, (kind, _) in V2_POLICY.items() if kind == AUTHED)
GATED = [k for k in AUTHED_ROUTES if V2_POLICY[k][1]]


@pytest.mark.parametrize('method,template', AUTHED_ROUTES)
def test_anonymous_callers_are_refused(world, method, template):
    status, text = call(TestClient(app), method, template, world['ids'])
    assert status == 401, (method, template, status, text[:200])


@pytest.mark.parametrize('method,template', GATED)
def test_wrong_roles_are_forbidden_and_allowed_roles_are_not(world, method, template):
    allowed = V2_POLICY[(method, template)][1]
    for role in ROLES:
        status, text = call(world['a'][role], method, template, FAKE)
        if role in allowed:
            assert status not in (401, 403), (method, template, role, status, text[:200])
            assert status < 500, (method, template, role, status, text[:300])
        else:
            assert status == 403, (method, template, role, status, text[:200])


@pytest.mark.parametrize('method,template', AUTHED_ROUTES)
def test_other_tenants_learn_nothing(world, method, template):
    if template in ('/api/v2/me/password', '/api/v2/me/mfa/begin', '/api/v2/me/mfa/confirm'):
        pytest.skip('self-service routes act only on the caller')
    by_id = '{' in template and template not in ('/api/v2/settings/{key}', '/api/v2/lab/studies/{name}') and '/me/' not in template
    for role in ROLES:
        status, text = call(world['b'][role], method, template, world['ids'], use_ids_in_body=True)
        assert status < 500, (method, template, role, status, text[:300])
        if by_id:
            assert status in (403, 404), (method, template, role, status, text[:200])
        if template in ('/api/v2/workloads', '/api/v2/grants', '/api/v2/grants/request', '/api/v2/budgets', '/api/v2/agreements',
                        '/api/v2/agreements/compile') and method == 'POST':
            assert status in (403, 404), (method, template, role, status, text[:200])  # A's project id in the body
        leaked = [s for s in world['secrets'] if s in text]
        assert not leaked, (method, template, role, leaked)


def test_no_study_carries_another_tenants_data(world):
    from pact.platform.api_lab import STUDIES
    for name in STUDIES:
        answers = [world[side]['admin'].get(f'/api/v2/lab/studies/{name}') for side in 'ab']
        assert [r.status_code for r in answers] == [200, 200], name
        assert answers[0].json() == answers[1].json(), name  # the same for everyone, so it cannot depend on a tenant
        assert not [s for s in world['secrets'] if s in answers[1].text], name


def test_agent_and_webhook_routes_need_their_own_credentials(world):
    anon = TestClient(app)
    for (method, template), (kind, _) in V2_POLICY.items():
        if kind == AGENT:
            r = anon.request(method, fill(template, world['ids']), json={'token': 'x' * 12, 'inventory': {}, 'root': '0' * 64, 'reveals': []}
                             if template.endswith(('enroll', 'commit', 'reveal')) else {})
            assert r.status_code == 401, (template, r.status_code, r.text[:200])
            # A user's session is not a node credential.
            r = world['a']['admin'].request(method, fill(template, world['ids']), json={'token': 'x' * 12, 'inventory': {}} if template.endswith('enroll') else {})
            assert r.status_code in (401, 422) and r.status_code != 200, (template, r.status_code)
        elif kind == WEBHOOK:
            review = {'request': {'uid': 'u', 'object': {'metadata': {'labels': {'pact.io/workload': world['ids']['workload_id']}}}}}
            assert anon.post('/api/v2/k8s/admission/guess', json=review).status_code == 404
            assert world['a']['admin'].post('/api/v2/k8s/admission/guess', json=review).status_code == 404
