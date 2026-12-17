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
# One Prometheus text-format sample line: name{label="value",...} number. A label value may hold any character except a
# raw quote, backslash or newline; those three must be escaped as \", \\ and \n.
VALUE = r'"(?:[^"\\\n]|\\["\\n])*"'
SAMPLE = re.compile(r'^[a-zA-Z_:][a-zA-Z0-9_:]*\{[a-zA-Z_][a-zA-Z0-9_]*=' + VALUE + r'(,[a-zA-Z_][a-zA-Z0-9_]*=' + VALUE + r')*\} -?[0-9.]+([eE][-+]?[0-9]+)?$')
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


def test_memory_is_shown_in_the_unit_the_api_reports():
    assert '(in MiB)' in inventory.DCGM_HELP['DCGM_FI_DEV_FB_USED'][1]
    panel, = [p for p in DASHBOARD['panels'] if 'DCGM_FI_DEV_FB_USED' in p['targets'][0]['expr']]
    assert panel['fieldConfig']['defaults']['unit'] == 'mbytes'  # Grafana's MiB; decmbytes is decimal MB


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
        inventory.create_simulated_node(db, admin, f'odd{S}', 'monpool', 'a100-80-pcie', count=1)
        db.flush()
        odd = db.get(Gpu, f'odd{S}:0')
        odd.model, odd.last_metrics = 'Lab "spare" card \\ rev\n2', {'util': 5, 'energy_mj': 1234}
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
    lines = [line for line in r.text.splitlines() if line and not line.startswith('#')]
    assert lines and all(SAMPLE.match(line) for line in lines), [line for line in lines if not SAMPLE.match(line)][:3]
    mine = [line for line in lines if f'Hostname="mon{S}"' in line]
    assert any(line.startswith('DCGM_FI_DEV_GPU_UTIL{') and line.endswith(' 87') for line in mine)
    assert all('provenance="simulated"' in line for line in mine)


def test_label_values_are_escaped_and_families_have_help_and_type(tokens):
    with TestClient(app) as prometheus:
        text = prometheus.get('/api/v2/metrics', headers={'Authorization': 'Bearer ' + tokens['metrics']}).text
    assert 'modelName="Lab \\"spare\\" card \\\\ rev\\n2"' in text  # quote, backslash and newline escaped
    families, seen, current = {}, [], None
    for line in text.splitlines():
        if line.startswith('# HELP '):
            current = line.split()[2]
            families.setdefault(current, {'help': 0, 'type': None, 'samples': 0})['help'] += 1
            seen.append(current)
        elif line.startswith('# TYPE '):
            name, kind = line.split()[2:4]
            assert name == current and kind in ('gauge', 'counter'), line
            families[name]['type'] = kind
        elif line:
            name = line.split('{')[0]
            assert name == current, f'{name} sample outside its family block'
            families[name]['samples'] += 1
    assert len(seen) == len(set(seen)), 'a family appears twice'
    assert all(f['help'] == 1 and f['type'] and f['samples'] for f in families.values()), families
    assert families['DCGM_FI_DEV_TOTAL_ENERGY_CONSUMPTION']['type'] == 'counter'
    assert families['DCGM_FI_DEV_GPU_UTIL']['type'] == 'gauge'
    assert set(families) <= EMITTED


def test_a_consumer_token_cannot_scrape(tokens):
    with TestClient(app) as other:
        assert other.get('/api/v2/metrics', headers={'Authorization': 'Bearer ' + tokens['viewer']}).status_code == 403
