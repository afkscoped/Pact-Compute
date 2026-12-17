"""`pact offers` and `pact agreements`: the contract-grounded agreement loop from the command line, run against the real
API through a test client (publish an offer, check and propose an agreement, accept it, show the protocol trace and the
clause audit, reprice, withdraw, and the pricing-automaton audit)."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-cli-agreements-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from pact import security  # noqa: E402
from pact.api import app  # noqa: E402
from pact.db import Member, session  # noqa: E402
from pact.platform import cli, identity, inventory, metering, orgtree  # noqa: E402

SUFFIX = str(int(time.time() * 1000) % 10 ** 7)
TEXT = 'Jobs must use 1 GPU. Maximum rate is 3 credits per GPU-hour. Jobs must finish within 2 hours.'


@pytest.fixture(scope='module')
def world():
    with TestClient(app) as client:
        r = client.post('/api/v2/auth/login', json={'username': 'admin', 'password': os.environ['PACT_ADMIN_PASSWORD']})
        assert r.status_code == 200, r.text
        with session(write=True) as db:
            row = db.scalar(select(Member).where(Member.username == 'admin'))
            admin = identity.Principal(row.id, 'admin', security.ORG_ID, 'admin')
            dept = orgtree.create_department(db, admin, f'clid{SUFFIX}', 'CLI dept')
            project = orgtree.create_project(db, admin, dept.id, f'clip{SUFFIX}', 'CLI project', quota=0, limit=-1, lead_member_id=row.id)
            pool = f'clipool{SUFFIX}'
            inventory.create_simulated_node(db, admin, f'clinode{SUFFIX}', pool, 'a100-80-pcie', count=2)
            metering.fund_project(db, admin, project.id, 50_000)
            slug = project.slug
        yield {'client': client, 'pool': pool, 'project': slug}


@pytest.fixture
def pact(world, monkeypatch, capsys):
    def init(self, server=None, token=None):
        self.server, self.http = 'http://testserver', world['client']
    monkeypatch.setattr(cli.Api, '__init__', init)
    monkeypatch.setattr(cli, 'CONSOLE', None)  # plain output, no terminal wrapping

    def run(*argv):
        capsys.readouterr()
        assert cli.main(list(argv)) == 0
        return capsys.readouterr().out
    return run


def offer_id(out):
    return out.split('Offer ', 1)[1].split(':', 1)[0].split(' ', 1)[0]


def test_offer_agreement_loop_from_the_cli(world, pact):
    oid = offer_id(pact('offers', 'publish', '--pool', world['pool'], '--rate', '2', '--hours', '48', '--count', '1'))
    assert oid in pact('offers')

    out = pact('agreements', 'check', '--offer', oid, '--hours', '4', '--text', TEXT + ' The provider should be nice.')
    assert '3 clause(s) compiled' in out and '"Jobs must finish within 2 hours"' in out and 'G(' in out
    assert 'x   "The provider should be nice"' in out and 'Not ready' in out

    with pytest.raises(SystemExit) as stop:  # nothing is guessed: the rejected sentence and its reason are shown
        cli.main(['agreements', 'propose', '--offer', oid, '--project', world['project'], '--hours', '4',
                  '--text', TEXT + ' The provider should be nice.'])
    assert '400' in str(stop.value) and 'The provider should be nice' in str(stop.value)

    out = pact('agreements', 'propose', '--offer', oid, '--project', world['project'], '--hours', '4', '--text', TEXT)
    aid = out.split('Agreement ', 1)[1].split(' ', 1)[0]
    assert '[Clauses compiled' in out and 'protocol replay: ok' in out and 'pact agreements accept ' + aid in out

    out = pact('agreements', 'accept', aid)
    assert 'grant -' not in out and ('[Active' in out or '[Accepted' in out)
    out = pact('agreements', 'show', aid)
    assert 'trace: Drafted -> Compiled -> Accepted' in out and 'protocol error' not in out
    out = pact('agreements', 'audit', aid)
    assert out.startswith('Verdict: ') and 'Clause c1 "Jobs must use 1 GPU"' in out
    assert aid in pact('agreements')

    out = pact('offers', 'price', oid, '--rate', '2.5')
    assert '2.50 credits per GPU-hour' in out and 'pinned price' in out
    assert 'agreement' in pact('agreements', 'cancel', aid, '--reason', 'done').lower()
    assert 'withdrawn' in pact('offers', 'withdraw', oid)
    pact('offers', 'audit')  # runs the pricing-automaton audit end to end


def test_usage_errors_name_the_missing_options(pact):
    for argv, needed in ((['offers', 'publish'], '--pool'), (['agreements', 'check'], '--offer'), (['agreements', 'audit'], 'AGREEMENT_ID')):
        with pytest.raises(SystemExit) as stop:
            cli.main(argv)
        assert needed in str(stop.value)
