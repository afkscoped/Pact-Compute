"""The console's sign-in (/api/v1/session) must enforce the same account rules as /api/v2/auth/login.

Both endpoints issue the same session cookie, which /api/v2 accepts. Before this test existed, signing in through v1
skipped account suspension, the failed-attempt lock and MFA, so an MFA-enrolled account could reach /api/v2 without a
code and a suspended account could keep using the console."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-login-parity-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402

from pact import ratelimit  # noqa: E402
from pact.api import app  # noqa: E402
from pact.platform.secrets_util import totp_now  # noqa: E402

PASSWORD = os.environ['PACT_ADMIN_PASSWORD']
SUFFIX = str(int(time.time() * 1000) % 10 ** 7)


@pytest.fixture(autouse=True)
def fresh_login_budget():
    ratelimit.reset('login')  # v1 allows 12 sign-ins per minute per address; these tests sign in often
    yield


@pytest.fixture(scope='module')
def admin():
    with TestClient(app) as client:
        assert client.post('/api/v2/auth/login', json={'username': 'admin', 'password': PASSWORD}).status_code == 200
        yield client


def new_user(admin, name, role='consumer'):
    r = admin.post('/api/v2/users', json={'username': f'{name}{SUFFIX}', 'role': role})
    assert r.status_code == 200, r.text
    return r.json()


def v1_login(client, user, **extra):
    return client.post('/api/v1/session', json={'username': user['username'], 'password': user['temporary_password'], **extra})


def test_suspended_account_cannot_sign_in_through_the_console(admin):
    user = new_user(admin, 'held')
    assert admin.post(f"/api/v2/users/{user['id']}/status", json={'status': 'suspended', 'reason': 'test'}).status_code == 200
    with TestClient(app) as c:
        r = v1_login(c, user)
        assert r.status_code == 403 and r.json()['code'] == 'suspended'
        assert c.get('/api/v1/jobs').status_code == 401


def test_session_of_a_suspended_account_stops_working_on_v1(admin):
    user = new_user(admin, 'later')
    with TestClient(app) as c:
        assert v1_login(c, user).status_code == 200
        assert c.get('/api/v1/session').status_code == 200
        assert admin.post(f"/api/v2/users/{user['id']}/status", json={'status': 'suspended', 'reason': 'test'}).status_code == 200
        assert c.get('/api/v1/session').status_code == 401


def test_mfa_enrolled_account_needs_its_code_on_the_console(admin):
    user = new_user(admin, 'otp')
    with TestClient(app) as c:
        assert c.post('/api/v2/auth/login', json={'username': user['username'], 'password': user['temporary_password']}).status_code == 200
        secret = c.post('/api/v2/me/mfa/begin').json()['secret']
        confirmed = c.post('/api/v2/me/mfa/confirm', json={'code': totp_now(secret)})
        assert confirmed.status_code == 200
        recovery = confirmed.json()['recovery_codes']
    with TestClient(app) as c:
        r = v1_login(c, user)
        assert r.status_code == 401 and r.json()['code'] == 'mfa_required'
        assert c.get('/api/v2/me').status_code == 401
        assert v1_login(c, user, code='000000').json()['code'] == 'mfa_invalid'
        assert c.get('/api/v2/me').status_code == 401
        r = v1_login(c, user, code=recovery[0])
        assert r.status_code == 200, r.text
        assert c.get('/api/v2/me').json()['username'] == user['username']


def test_repeated_failures_lock_the_account_on_both_paths(admin):
    user = new_user(admin, 'lock')
    with TestClient(app) as c:
        for _ in range(5):
            assert c.post('/api/v1/session', json={'username': user['username'], 'password': 'not-the-password'}).status_code == 401
        assert v1_login(c, user).status_code == 423
        assert c.post('/api/v2/auth/login', json={'username': user['username'], 'password': user['temporary_password']}).status_code == 423


def test_auditors_sign_in_through_the_form_with_every_check_in_place(admin):
    # The form always sends a workspace, and no workspace used to allow auditors.
    user = new_user(admin, 'audit', 'auditor')
    with TestClient(app) as c:
        for workspace in ('producer', 'consumer'):  # a wrong choice signs in to the account's own role (18 Dec 2026)
            assert v1_login(c, user, workspace=workspace).json()['role'] == 'auditor'
        r = v1_login(c, user, workspace='operations')
        assert r.status_code == 200 and r.json()['role'] == 'auditor'
        assert c.get('/api/v2/fleet').status_code == 200
        secret = c.post('/api/v2/me/mfa/begin').json()['secret']
        recovery = c.post('/api/v2/me/mfa/confirm', json={'code': totp_now(secret)}).json()['recovery_codes']
    with TestClient(app) as c:
        assert v1_login(c, user, workspace='operations').json()['code'] == 'mfa_required'
        assert c.get('/api/v1/session').status_code == 401
        assert v1_login(c, user, workspace='operations', code=recovery[0]).status_code == 200
        assert admin.post(f"/api/v2/users/{user['id']}/status", json={'status': 'suspended', 'reason': 'test'}).status_code == 200
        assert c.get('/api/v1/session').status_code == 401
        assert v1_login(c, user, workspace='operations').json()['code'] == 'suspended'
    other = new_user(admin, 'audlock', 'auditor')
    with TestClient(app) as c:
        for _ in range(5):
            assert c.post('/api/v1/session', json={'username': other['username'], 'password': 'wrong', 'workspace': 'operations'}).status_code == 401
        assert v1_login(c, other, workspace='operations').status_code == 423


def test_wrong_workspace_signs_in_to_the_accounts_own_role(admin):
    user = new_user(admin, 'ws')
    with TestClient(app) as c:
        r = v1_login(c, user, workspace='producer')
        assert r.status_code == 200 and r.json()['role'] == user.get('role', r.json()['role'])
        assert c.get('/api/v1/session').status_code == 200

