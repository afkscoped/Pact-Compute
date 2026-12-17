"""Browser changes are accepted from the configured URL and from origins named in PACT_EXTRA_ORIGINS (for example the
https://<machine>.<tailnet>.ts.net address `tailscale serve` publishes), and from nowhere else."""
import os
import tempfile
from pathlib import Path

state = tempfile.TemporaryDirectory(prefix='pact-origins-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402

import pact.api as api  # noqa: E402

TAILNET = 'https://demo-laptop.example-tailnet.ts.net'
BAD = {'username': 'nobody', 'password': 'wrong-password'}


def attempt(origin):
    with TestClient(api.app) as client:
        return client.post('/api/v2/auth/login', headers={'Origin': origin}, json=BAD)


def test_an_unlisted_origin_cannot_make_changes(monkeypatch):
    monkeypatch.setattr(api, 'EXTRA_ORIGINS', frozenset())
    r = attempt(TAILNET)
    assert r.status_code == 403 and r.json()['detail'] == 'Cross-site write denied.'


def test_a_listed_tailnet_origin_reaches_the_api(monkeypatch):
    monkeypatch.setattr(api, 'EXTRA_ORIGINS', frozenset({TAILNET}))
    assert attempt(TAILNET).status_code == 401  # past the guard: the (wrong) password is what fails
    assert attempt('https://evil.example').status_code == 403  # only exact listed origins
