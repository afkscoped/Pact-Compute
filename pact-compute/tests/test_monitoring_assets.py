"""Observability assets in deploy/monitoring (task H6): the Grafana dashboard only queries metrics /api/v2/metrics emits,
the Prometheus scrape job matches the route and keeps its token in a file, and a read-only auditor token can scrape.
(Not a live Prometheus/Grafana run: that needs Docker.)"""
import json
import os
import re
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-monitoring-assets-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from pact import security  # noqa: E402
from pact.api import app  # noqa: E402
from pact.db import Base, Member, engine, session  # noqa: E402
from pact.platform import identity, inventory  # noqa: E402
from pact.platform.models import Gpu  # noqa: E402

ASSETS = Path(__file__).resolve().parents[1] / 'deploy' / 'monitoring'
DASHBOARD = json.loads((ASSETS / 'grafana-pact-gpus.json').read_text(encoding='utf-8'))
SCRAPE = (ASSETS / 'prometheus.yml').read_text(encoding='utf-8')
EMITTED = set(inventory.DCGM.values())
# One Prometheus text-format sample line: name{label="value",...} number
SAMPLE = re.compile(r'^[a-zA-Z_:][a-zA-Z0-9_:]*\{([a-zA-Z_][a-zA-Z0-9_]*="[^"\\\n]*")(,[a-zA-Z_][a-zA-Z0-9_]*="[^"\\\n]*")*\} -?[0-9.]+([eE][-+]?[0-9]+)?$')
S = str(time.time_ns() % 10 ** 9)


def test_dashboard_queries_only_metrics_the_api_emits():
    exprs = [t['expr'] for p in DASHBOARD['panels'] for t in p.get('targets', [])]
    exprs += [v['definition'] for v in DASHBOARD['templating']['list'] if v.get('definition')]
    used = {m for e in exprs for m in re.findall(r'DCGM_[A-Z_]+', e)}
    assert used and used <= EMITTED, used - EMITTED
    assert len({p['id'] for p in DASHBOARD['panels']}) == len(DASHBOARD['panels'])


def test_dashboard_uses_a_datasource_variable_and_the_emitted_labels():
    for panel in DASHBOARD['panels']:
        assert panel['datasource']['uid'] == '${datasource}', panel['title']
        assert all(t['datasource']['uid'] == '${datasource}' for t in panel['targets'])
    names = {v['name'] for v in DASHBOARD['templating']['list']}
    assert {'datasource', 'host', 'provenance'} <= names
    labels = {m for p in DASHBOARD['panels'] for t in p['targets'] for m in re.findall(r'(\w+)=~', t['expr'])}
    assert labels <= {'Hostname', 'provenance', 'gpu', 'UUID', 'modelName'}


def test_scrape_job_matches_the_route_and_keeps_the_token_out_of_the_file():
    path = re.search(r'metrics_path:\s*(\S+)', SCRAPE).group(1)
    assert path == '/api/v2/metrics'
    with TestClient(app) as anon:
        assert anon.get(path).status_code == 401  # the route exists and needs the bearer token (404 would mean a wrong path)
    assert re.search(r'credentials_file:\s*\S+', SCRAPE)
    assert not re.search(r'^\s*credentials:', SCRAPE, re.M) and 'pact_' not in SCRAPE


@pytest.fixture(scope='module')
def tokens():
    Base.metadata.create_all(engine)
    security.bootstrap()
    with session(write=True) as db:
        row = db.scalar(select(Member).where(Member.username == 'admin'))
        admin = identity.Principal(row.id, 'admin', security.ORG_ID, 'admin')
        _, auditor_pw = identity.create_user(db, admin, f'metrics{S}', 'auditor')
        _, consumer_pw = identity.create_user(db, admin, f'viewer{S}', 'consumer')
        inventory.create_simulated_node(db, admin, f'mon{S}', 'monpool', 'a100-80-pcie', count=1)
        db.flush()
        db.get(Gpu, f'mon{S}:0').last_metrics = {'util': 87, 'power_w': 212.5, 'temp_c': 61, 'mem_used_mib': 30000}
    out = {}
    for name, password in ((f'metrics{S}', auditor_pw), (f'viewer{S}', consumer_pw)):
        c = TestClient(app)
        assert c.post('/api/v2/auth/login', json={'username': name, 'password': password}).status_code == 200
        r = c.post('/api/v2/me/tokens', json={'name': 'prometheus', 'scopes': ['read'], 'days': 30})
        assert r.status_code == 200, r.text
        out[name.removesuffix(S)] = r.json()['token']
    return out


def test_a_read_only_auditor_token_can_scrape_valid_lines(tokens):
    with TestClient(app) as prometheus:
        r = prometheus.get('/api/v2/metrics', headers={'Authorization': 'Bearer ' + tokens['metrics']})
    assert r.status_code == 200 and r.headers['content-type'].startswith('text/plain')
    lines = [line for line in r.text.splitlines() if line]
    assert lines and all(SAMPLE.match(line) for line in lines), [line for line in lines if not SAMPLE.match(line)][:3]
    mine = [line for line in lines if f'Hostname="mon{S}"' in line]
    assert any(line.startswith('DCGM_FI_DEV_GPU_UTIL{') and line.endswith(' 87') for line in mine)
    assert all('provenance="simulated"' in line for line in mine)


def test_a_consumer_token_cannot_scrape(tokens):
    with TestClient(app) as other:
        assert other.get('/api/v2/metrics', headers={'Authorization': 'Bearer ' + tokens['viewer']}).status_code == 403
