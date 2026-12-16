"""Docker Compose deployment (task H3): start order, loopback ports, no secret values in git, every setting documented.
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
                     'PACT_K8S_WEBHOOK_KEY', 'GROQ_API_KEY'}}
    secrets = {k for k in settings(EXAMPLE) if SECRET.search(k)}
    for name, service in SERVICES.items():
        if 'env_file' in service:
            assert service['env_file'] == ENV_FILE  # the short form: compose refuses to start when the file is missing
            received = {k for k in secrets if service.get('environment', {}).get(k) != ''}
            assert received == needs[name], name


def test_example_documents_every_setting_with_placeholders_only():
    values = settings(EXAMPLE)
    assert {'POSTGRES_USER', 'POSTGRES_PASSWORD', 'PACT_DATABASE_URL', 'PACT_URL', 'PACT_SECURE_COOKIE', 'PACT_ADMIN_PASSWORD',
            'PACT_SIGNING_SECRET', 'PACT_RUNNER_TOKEN', 'PACT_K8S_WEBHOOK_KEY'} <= set(values)
    for key, value in values.items():
        if SECRET.search(key):
            assert value == '' or re.search(r'<[a-z0-9-]+>', value), key
    assert values['PACT_DATABASE_URL'] == f'postgresql+pg8000://{values["POSTGRES_USER"]}:{values["POSTGRES_PASSWORD"]}@db:5432/pact'


def test_the_real_env_file_is_gitignored():
    def ignored(path):
        return subprocess.run(['git', 'check-ignore', '-q', path], cwd=REPO).returncode == 0
    if not (REPO / '.git').exists():
        pytest.skip('not a git checkout')
    assert ignored('deploy/compose.env') and not ignored('deploy/compose.env.example')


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
