"""Docker Compose deployment (tasks H3 and H6): start order, loopback ports, no secret values in git, every setting documented.
(Static checks; the live run is recorded in HANDOFF.md.)"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
TEXT = (REPO / 'docker-compose.yml').read_text(encoding='utf-8')
COMPOSE = yaml.safe_load(TEXT)
SERVICES = COMPOSE['services']
EXAMPLE = (REPO / 'deploy' / 'compose.env.example').read_text(encoding='utf-8')
SECRET = re.compile(r'PASSWORD|SECRET|TOKEN|KEY|DATABASE_URL')
ENV_FILE = 'deploy/compose.env'
MONITORING = 'pact-compute/deploy/monitoring'


def settings(text):
    return dict(line.split('=', 1) for line in text.splitlines() if line and not line.startswith('#'))


def test_api_waits_for_a_healthy_database():
    assert SERVICES['api']['depends_on']['db']['condition'] == 'service_healthy'
    check = SERVICES['db']['healthcheck']['test'][-1]
    assert 'pg_isready' in check and '-h 127.0.0.1' in check  # not the socket-only server that initialises the volume
    assert '/api/health' in SERVICES['api']['healthcheck']['test'][-1]


def test_every_published_port_is_loopback_and_the_database_has_none():
    ports = [p for s in SERVICES.values() for p in s.get('ports', [])]
    assert ports and all(str(p).startswith('127.0.0.1:') for p in ports), ports
    assert 'ports' not in SERVICES['db']


def test_database_and_state_are_in_named_volumes():
    assert 'pact-pg:/var/lib/postgresql/data' in SERVICES['db']['volumes']
    assert 'pact-data:/data' in SERVICES['api']['volumes']
    assert {'pact-pg', 'pact-data'} <= set(COMPOSE['volumes'])


def test_no_secret_values_and_no_substitution_in_the_compose_file():
    for name, service in SERVICES.items():
        for key, value in service.get('environment', {}).items():
            assert not SECRET.search(key) or value == '', f'{name}: {key} must come from {ENV_FILE}'
    # ${...} would let a root .env or a shell variable (for example another PACT_DATABASE_URL) reach this stack.
    code = '\n'.join(line.split('#', 1)[0] for line in TEXT.splitlines())
    assert '$' not in code.replace('$$', '')


def test_containers_do_not_receive_secrets_they_do_not_use():
    needs = {'db': {'POSTGRES_PASSWORD'},
             'api': {'PACT_DATABASE_URL', 'PACT_ADMIN_PASSWORD', 'PACT_SIGNING_SECRET', 'PACT_RUNNER_TOKEN',
                     'PACT_K8S_WEBHOOK_KEY', 'GROQ_API_KEY'},
             'grafana': {'GF_SECURITY_ADMIN_PASSWORD'}}
    secrets = {k for k in settings(EXAMPLE) if SECRET.search(k)}
    for name, service in SERVICES.items():
        if 'env_file' in service:
            assert service['env_file'] == ENV_FILE  # the short form: compose refuses to start when the file is missing
            received = {k for k in secrets if service.get('environment', {}).get(k) != ''}
            assert received == needs[name], name


def test_example_documents_every_setting_with_placeholders_only():
    values = settings(EXAMPLE)
    assert {'POSTGRES_USER', 'POSTGRES_PASSWORD', 'PACT_DATABASE_URL', 'PACT_URL', 'PACT_SECURE_COOKIE', 'PACT_ADMIN_PASSWORD',
            'PACT_SIGNING_SECRET', 'PACT_RUNNER_TOKEN', 'PACT_K8S_WEBHOOK_KEY', 'GF_SECURITY_ADMIN_PASSWORD'} <= set(values)
    for key, value in values.items():
        if SECRET.search(key):
            assert value == '' or re.search(r'<[a-z0-9-]+>', value), key
    assert values['PACT_DATABASE_URL'] == f'postgresql+pg8000://{values["POSTGRES_USER"]}:{values["POSTGRES_PASSWORD"]}@db:5432/pact'


def test_the_real_env_file_and_the_metrics_token_are_gitignored():
    def ignored(path):
        return subprocess.run(['git', 'check-ignore', '-q', path], cwd=REPO).returncode == 0
    if not (REPO / '.git').exists():
        pytest.skip('not a git checkout')
    assert ignored(MONITORING + '/secrets/pact-token')
    assert ignored('deploy/compose.env') and not ignored('deploy/compose.env.example')


def test_monitoring_is_optional_and_grafana_has_no_default_password():
    assert all(SERVICES[s]['profiles'] == ['monitoring'] for s in ('prometheus', 'grafana'))
    assert not any('profiles' in SERVICES[s] for s in ('db', 'api'))
    assert '[ -n "$$GF_SECURITY_ADMIN_PASSWORD" ] ||' in SERVICES['grafana']['entrypoint'][-1]


def test_monitoring_mounts_exist_and_a_missing_token_stops_the_start():
    binds = [v for s in ('prometheus', 'grafana') for v in SERVICES[s]['volumes'] if isinstance(v, str) and v.startswith('./')]
    secrets = f'./{MONITORING}/secrets:/etc/prometheus/secrets:ro'  # the folder: Docker turns a missing FILE into a folder
    assert secrets in binds and all(b.endswith(':ro') for b in binds)
    assert len(binds) == 5 and all((REPO / b.split(':')[0]).exists() for b in binds if b != secrets)
    assert '[ -s /etc/prometheus/secrets/pact-token ] ||' in SERVICES['prometheus']['entrypoint'][-1]


def test_both_prometheus_files_are_the_same_job_with_a_different_target():
    def load(name):
        config = yaml.safe_load((REPO / MONITORING / name).read_text(encoding='utf-8'))
        job, = config['scrape_configs']
        return job.pop('static_configs'), job['authorization'].pop('credentials_file'), config
    (target, token, rest), (compose_target, compose_token, compose_rest) = load('prometheus.yml'), load('prometheus.compose.yml')
    assert rest == compose_rest
    assert target == [{'targets': ['127.0.0.1:8765']}] and token == '/etc/prometheus/pact-metrics-token'  # a Prometheus outside Compose
    assert compose_target == [{'targets': ['api:8765']}] and compose_token == '/etc/prometheus/secrets/pact-token'


def test_grafana_is_provisioned_with_the_compose_prometheus_and_the_dashboard_folder():
    provisioning = REPO / MONITORING / 'grafana' / 'provisioning'
    source, = yaml.safe_load((provisioning / 'datasources' / 'prometheus.yml').read_text(encoding='utf-8'))['datasources']
    assert source['type'] == 'prometheus' and source['url'] == 'http://prometheus:9090' and source['isDefault']
    provider, = yaml.safe_load((provisioning / 'dashboards' / 'pact.yml').read_text(encoding='utf-8'))['providers']
    assert f'{provider["options"]["path"]}/grafana-pact-gpus.json:ro' in ' '.join(v for v in SERVICES['grafana']['volumes'] if isinstance(v, str))


@pytest.mark.skipif(os.name != 'nt', reason='Windows PowerShell script')
def test_windows_command_generates_secrets_once(tmp_path):
    target = tmp_path / 'compose.env'
    command = [shutil.which('powershell'), '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
               str(REPO / 'deploy' / 'new-compose-env.ps1'), '-Output', str(target)]
    first = subprocess.run(command, capture_output=True, text=True)
    assert first.returncode == 0, first.stderr
    raw = target.read_bytes()
    values = settings(raw.decode('utf-8'))
    assert b'\r' not in raw and not raw.startswith(b'\xef\xbb\xbf')  # docker would keep either in the values
    assert set(values) == set(settings(EXAMPLE)) and not any('<' in v for v in values.values())
    assert values['POSTGRES_PASSWORD'] in values['PACT_DATABASE_URL']
    generated = [values[k] for k, v in settings(EXAMPLE).items() if re.fullmatch(r'<[a-z0-9-]+>', v)]
    assert len(set(generated)) == len(generated) and all(re.fullmatch('[0-9a-f]{64}', v) for v in generated)
    assert not any(v in first.stdout + first.stderr for v in generated)
    assert subprocess.run(command, capture_output=True).returncode == 1 and target.read_bytes() == raw  # never overwritten
