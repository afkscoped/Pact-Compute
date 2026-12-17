"""The command line is for administrators only (teachers' requirement, 17 Dec 2026). Other roles work in the web console;
they may still create read-only tokens for dashboards. The server enforces this, so a hand-made request cannot get round
it, and `pact login` explains it in words."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-cli-admin-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402

from pact.api import app  # noqa: E402
from pact.db import Member, Organization, session  # noqa: E402
from pact.platform import cli  # noqa: E402
from pact.security import password_digest  # noqa: E402

PASSWORD = 'cli-admin-only-password'
WRITE = ['read', 'workloads:write', 'allocations:write']


@pytest.fixture(scope='module')
def people():
    s = str(time.time_ns() % 10 ** 10)
    with TestClient(app):
        pass  # startup: tables
    org = f'ca{s}'
    with session(write=True) as db:
        db.add(Organization(id=org, name='CLI rules'))
        db.flush()
        names = {r: f'{r}-{s}' for r in ('admin', 'consumer', 'producer', 'researcher')}
        db.add_all(Member(org_id=org, username=n, password=password_digest(PASSWORD), role=r) for r, n in names.items())
    return names


def signed_in(username):
    client = TestClient(app)
    assert client.post('/api/v2/auth/login', json={'username': username, 'password': PASSWORD}).status_code == 200
    return client


@pytest.mark.parametrize('role', ['consumer', 'producer', 'researcher'])
def test_other_roles_get_read_only_tokens_but_no_write_tokens(people, role):
    client = signed_in(people[role])
    refused = client.post('/api/v2/me/tokens', json={'name': 'cli', 'scopes': WRITE})
    assert refused.status_code == 403 and refused.json()['code'] == 'cli_admin_only'
    assert 'web console' in refused.json()['detail']
    assert client.post('/api/v2/me/tokens', json={'name': 'dashboard', 'scopes': ['read']}).status_code == 200


def test_administrators_still_get_command_line_tokens(people):
    made = signed_in(people['admin']).post('/api/v2/me/tokens', json={'name': 'cli', 'scopes': WRITE + ['admin']})
    assert made.status_code == 200 and 'workloads:write' in made.json()['scopes']


@pytest.fixture
def via_test_server(monkeypatch, tmp_path):
    monkeypatch.setattr(cli.httpx, 'Client', lambda base_url=None, timeout=None: TestClient(app))
    monkeypatch.setenv('PACT_PASSWORD', PASSWORD)
    saved = []
    monkeypatch.setattr(cli, 'store', saved.append)
    return saved


def test_pact_login_refuses_a_student_and_points_to_the_console(people, via_test_server):
    with pytest.raises(cli.Fail, match='command line is for administrators'):
        cli.main(['login', '--server', 'http://testserver', '-u', people['consumer']])
    assert via_test_server == []  # no token was saved


def test_pact_login_works_for_an_administrator(people, via_test_server, capsys):
    assert cli.main(['login', '--server', 'http://testserver', '-u', people['admin'], '--admin']) == 0
    assert via_test_server and 'admin' in via_test_server[0]['scopes']
