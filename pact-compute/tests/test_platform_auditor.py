"""Auditors read everything and change nothing, also when somebody made them a project lead. The rule follows the role an
account acts with, so an administrator or a student who also audits elsewhere keeps their own access."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-auditor-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from pact.api import app  # noqa: E402
from pact.db import Member, Membership, Organization, session  # noqa: E402
from pact.platform import allocation, identity, inventory, metering, orgtree  # noqa: E402
from pact.platform.models import Gpu, Grant, ProjectMember, Workload  # noqa: E402
from pact.security import password_digest  # noqa: E402

PASSWORD = 'auditor-test-password'


@pytest.fixture(scope='module')
def lab():
    s = str(time.time_ns() % 10 ** 10)
    with TestClient(app):
        pass  # startup: tables
    org, other = f'au{s}', f'av{s}'
    with session(write=True) as db:
        db.add_all([Organization(id=org, name='Audited'), Organization(id=other, name='Elsewhere')])
        db.flush()
        people = {r: Member(org_id=org, username=f'{r}-{s}', password=password_digest(PASSWORD), role=r) for r in ('admin', 'auditor', 'researcher')}
        db.add_all(people.values())
        db.flush()
        admin = identity.Principal(people['admin'].id, people['admin'].username, org, 'admin')
        dept = orgtree.create_department(db, admin, f'd{s}', 'Dept')
        project = orgtree.create_project(db, admin, dept.id, f'p{s}', 'Project', quota=2)
        for who, role in (('auditor', 'lead'), ('researcher', 'member')):
            orgtree.add_member(db, admin, project.id, people[who].id, role)
        metering.fund_project(db, admin, project.id, 100_000)
        inventory.create_simulated_node(db, admin, f'n{s}', f'pool{s}', 'a100-80-pcie', count=1)
        db.flush()
        db.get(Gpu, f'n{s}:0').last_metrics = {'util': 50}
        owner = identity.Principal(people['researcher'].id, people['researcher'].username, org, 'researcher')
        job = allocation.submit(db, owner, project.id, 'gemm-burn', max_seconds=600)
        job.status = 'suspended'
        db.add_all([Membership(member_id=people['admin'].id, org_id=other, role='auditor'),
                    Membership(member_id=people['auditor'].id, org_id=other, role='consumer')])

    class Lab:
        names, project_id, job_id, other_org, pool = {r: m.username for r, m in people.items()}, project.id, job.id, other, f'pool{s}'
        ids = {r: m.id for r, m in people.items()}

        def login(self, role):
            client = TestClient(app)
            assert client.post('/api/v2/auth/login', json={'username': self.names[role], 'password': PASSWORD}).status_code == 200
            return client

        def writes(self):
            project, job = f'/api/v2/projects/{self.project_id}', f'/api/v2/workloads/{self.job_id}'
            grant = {'project_id': self.project_id, 'pool': self.pool, 'hours': 1}
            return [('POST', '/api/v2/workloads', {'project_id': self.project_id, 'template': 'gemm-burn'}), ('POST', job + '/resume', None),
                    ('POST', job + '/cancel', None), ('POST', '/api/v2/grants/request', grant),
                    ('POST', project + '/members', {'username': self.names['admin'], 'role': 'member'}),
                    ('DELETE', f'{project}/members/{self.ids["researcher"]}', None)]
    return Lab()


def rows(lab):
    with session() as db:
        return (sorted((w.id, w.status) for w in db.scalars(select(Workload).where(Workload.project_id == lab.project_id))),
                sorted((m.member_id, m.role) for m in db.scalars(select(ProjectMember).where(ProjectMember.project_id == lab.project_id))),
                [g.id for g in db.scalars(select(Grant).where(Grant.project_id == lab.project_id))])


def test_an_auditor_changes_nothing_even_as_project_lead(lab):
    auditor, before = lab.login('auditor'), rows(lab)
    for method, path, body in lab.writes():
        r = auditor.request(method, path, json=body)
        assert r.status_code == 403 and 'read-only' in r.json()['detail'], (method, path, r.status_code, r.text[:200])
    assert rows(lab) == before
    assert auditor.get(f'/api/v2/workloads/{lab.job_id}').status_code == 200  # reading still works


def test_the_monitoring_token_reads_metrics_and_writes_nothing(lab):
    auditor = lab.login('auditor')
    refused = auditor.post('/api/v2/me/tokens', json={'name': 'prometheus', 'scopes': ['read', 'workloads:write', 'allocations:write'], 'days': 1})
    assert refused.status_code == 403 and refused.json()['code'] == 'cli_admin_only'  # write tokens are for administrators only
    made = auditor.post('/api/v2/me/tokens', json={'name': 'prometheus', 'scopes': ['read'], 'days': 1})
    assert made.status_code == 200
    prometheus = TestClient(app, headers={'Authorization': 'Bearer ' + made.json()['token']})
    r = prometheus.get('/api/v2/metrics')
    assert r.status_code == 200 and f'Hostname="{lab.pool.replace("pool", "n")}"' in r.text
    assert all(prometheus.request(m, p, json=b).status_code == 403 for m, p, b in lab.writes())


def test_accounts_with_another_role_keep_its_access(lab):
    admin, auditor = lab.login('admin'), lab.login('auditor')
    made = admin.post('/api/v2/workloads', json={'project_id': lab.project_id, 'template': 'gemm-burn'})
    assert made.status_code == 200 and admin.post(f'/api/v2/workloads/{made.json()["id"]}/cancel').status_code == 200
    assert admin.get('/api/v1/session').json()['role'] == 'admin'
    # An auditor here who is a student in another workspace can work there.
    draft = {'title': 'My agreement', 'source': 'Jobs require at least 3 GiB VRAM.'}
    assert auditor.post('/api/v1/policies', json=draft).status_code == 403
    assert auditor.post('/api/v1/session/workspace', json={'org_id': lab.other_org}).status_code == 200
    assert auditor.post('/api/v1/policies', json=draft).status_code == 201
