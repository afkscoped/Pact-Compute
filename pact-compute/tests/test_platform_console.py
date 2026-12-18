"""The web command console: administrators only, signed in through the web session; login, --server and endless
modes are refused before anything runs; a command runs with a short-lived token of the administrator's own that is
revoked afterwards, and the command line (not its output) is recorded in the audit chain."""
import os
import tempfile
from pathlib import Path

state = tempfile.TemporaryDirectory(prefix='pact-console-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from pact import security  # noqa: E402
from pact.api import app  # noqa: E402
from pact.db import Member, session  # noqa: E402
from pact.platform import identity  # noqa: E402
from pact.platform.models import ApiToken  # noqa: E402


def test_console_is_admin_only_refuses_risky_commands_and_revokes_its_token():
    with TestClient(app) as client:
        assert client.post('/api/v2/auth/login', json={'username': 'admin', 'password': os.environ['PACT_ADMIN_PASSWORD']}).status_code == 200
        for line, words in (('pact login', 'already signed in'), ('fleet --server http://elsewhere', '--server'),
                            ('logs abc -f', 'never ends'), ('top', 'refreshes forever')):
            r = client.post('/api/v2/console', json={'line': line})
            assert r.status_code == 400 and words in r.json()['detail'], (line, r.text)
        r = client.post('/api/v2/console', json={'line': 'pact whoami'})  # the test server is not reachable over HTTP
        assert r.status_code == 200 and r.json()['line'] == 'pact whoami' and r.json()['exit_code'] != 0
        with session() as db:
            tokens = list(db.scalars(select(ApiToken).where(ApiToken.name == 'web-console')))
            assert tokens and all(t.revoked_at for t in tokens)
        with session(write=True) as db:
            admin = db.scalar(select(Member).where(Member.username == 'admin'))
            principal = identity.Principal(admin.id, 'admin', security.ORG_ID, 'admin')
            person, password = identity.create_user(db, principal, 'consoleresearcher', 'researcher', 'R')
    with TestClient(app) as other:
        assert other.post('/api/v2/auth/login', json={'username': 'consoleresearcher', 'password': password}).status_code == 200
        assert other.post('/api/v2/console', json={'line': 'fleet'}).status_code == 403
