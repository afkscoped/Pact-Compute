"""Helm chart (task H7): one pod, migrations in their own Job, secrets by reference only, least privilege.
The rendering tests need `helm`, or Docker with the image the dev cluster already uses; they never contact a cluster. The live
run is recorded in HANDOFF.md."""
import functools
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
HELM = REPO / 'deploy' / 'helm'
CHART = HELM / 'pact'
IMAGE = 'alpine/helm:3.19.0'
SECRET = 'my-secret'
KEYS = {'PACT_DATABASE_URL', 'PACT_ADMIN_PASSWORD', 'PACT_SIGNING_SECRET', 'PACT_RUNNER_TOKEN'}
OPTIONAL = {'PACT_K8S_WEBHOOK_KEY', 'GROQ_API_KEY', 'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY'}


@functools.lru_cache(maxsize=1)
def helm_command():
    if shutil.which('helm'):
        return ['helm'], str(CHART)
    docker = shutil.which('docker')
    try:
        if docker and subprocess.run([docker, 'image', 'inspect', IMAGE], capture_output=True, timeout=20).returncode == 0:
            return [docker, 'run', '--rm', '--network', 'none', '-v', f'{CHART}:/chart:ro', IMAGE], '/chart'
    except subprocess.TimeoutExpired:
        pass
    return None, None


def helm(action, *arguments, name=True):
    command, chart = helm_command()
    if not command:
        pytest.skip(f'needs helm, or Docker with the image {IMAGE}')
    release = ['pact-test'] if name else []
    return subprocess.run([*command, action, *release, chart, *arguments], capture_output=True, text=True, encoding='utf-8', timeout=120)


def render(*arguments, secret=True):
    done = helm('template', '-n', 'team', *(['--set', f'existingSecret={SECRET}'] if secret else []), *arguments)
    assert done.returncode == 0, done.stderr
    return [d for d in yaml.safe_load_all(done.stdout) if d]


def one(docs, kind):
    found = [d for d in docs if d['kind'] == kind]
    assert len(found) == 1, f'{len(found)} x {kind}'
    return found[0]


def pods(docs):
    return {d['kind']: d['spec']['template']['spec'] for d in docs if d['kind'] in ('Deployment', 'Job')}


def containers(pod):
    return pod.get('initContainers', []) + pod['containers']


# ---------------------------------------------------------------- without helm

def test_no_secret_value_in_the_chart_or_its_test_files():
    for path in [*HELM.rglob('*'), REPO / 'deploy' / 'HELM.md']:
        if not path.is_file():
            continue
        text = path.read_text(encoding='utf-8')
        assert not re.search(r'^kind: Secret\b|^\s*(stringData|data):\s*\n\s+\w*(PASSWORD|SECRET|TOKEN)\w*:', text, re.M), path
        assert not re.search(r'://[^:/\s"\'<$]+:[^@\s<$]+@', text), f'{path}: an address with a password'
        assert 'neon.tech' not in text
    values = yaml.safe_load((CHART / 'values.yaml').read_text(encoding='utf-8'))
    assert values['existingSecret'] == '' and values['env'] == {}


def test_cluster_permissions_match_the_platform_rbac_file():
    text = (CHART / 'templates' / 'rbac.yaml').read_text(encoding='utf-8')
    rules = yaml.safe_load(re.search(r'^rules:\n(?:[ ]+.*\n)+', text, re.M).group())['rules']
    source = yaml.safe_load_all((REPO / 'pact-compute/deploy/k8s/platform-rbac.yaml').read_text(encoding='utf-8'))
    assert rules == next(d for d in source if d['kind'] == 'ClusterRole')['rules']
    assert not any('secrets' in r['resources'] or '*' in r['verbs'] + r['resources'] for r in rules)


def test_kubectl_is_only_in_the_cluster_image():
    stages = re.split(r'^FROM ', (REPO / 'Dockerfile').read_text(encoding='utf-8'), flags=re.M)
    named = {s.splitlines()[0].split(' AS ')[-1].strip(): s for s in stages}
    assert re.search(r'registry\.k8s\.io/kubectl:v[\d.]+@sha256:[0-9a-f]{64}', named['cluster'])
    assert sum('COPY --from=registry.k8s.io/kubectl' in s for s in stages) == 1
    assert stages[-1].strip() == 'app'  # what Compose builds: the last stage, unchanged


# ---------------------------------------------------------------- rendered, no cluster needed

def test_lint_and_template_work_without_a_cluster():
    done = helm('lint', '--strict', name=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert {d['kind'] for d in render()} == {'ServiceAccount', 'ConfigMap', 'PersistentVolumeClaim', 'Service', 'Deployment', 'Job'}


def test_refuses_to_render_without_a_secret_name():
    done = helm('template')
    assert done.returncode != 0 and 'existingSecret is not set' in done.stderr


def test_one_pod_with_the_controller_and_no_way_to_add_replicas():
    deployment = one(render(), 'Deployment')
    assert deployment['spec']['replicas'] == 1 and deployment['spec']['strategy'] == {'type': 'Recreate'}
    container, = deployment['spec']['template']['spec']['containers']
    env = {e['name']: e.get('value') for e in container['env']}
    assert env['PACT_CONTROLLER'] == '1' and env['PACT_RUN_MIGRATIONS'] == '0'
    done = helm('template', '--set', f'existingSecret={SECRET}', '--set', 'replicaCount=2')
    assert done.returncode != 0 and 'replicaCount' in done.stderr


def test_migration_runs_first_once_and_needs_only_the_existing_secret():
    docs = render()
    job = one(docs, 'Job')
    notes = job['metadata']['annotations']
    assert notes['helm.sh/hook'] == 'pre-install,pre-upgrade'
    assert 'before-hook-creation' in notes['helm.sh/hook-delete-policy']  # a failed Job never blocks the next attempt
    assert job['spec']['backoffLimit'] == 0 and 0 < job['spec']['activeDeadlineSeconds'] < 300  # helm waits 300 s by default
    pod = job['spec']['template']['spec']
    assert pod['containers'][0]['command'] == ['python', '-m', 'alembic', 'upgrade', 'head'] and pod['restartPolicy'] == 'Never'
    ours = {d['metadata']['name'] for d in docs if d['kind'] != 'Job'}
    text = yaml.safe_dump(pod)
    assert 'serviceAccountName' not in pod and 'configMap' not in text and 'persistentVolumeClaim' not in text
    assert not any(f'name: {name}\n' in text for name in ours)
    secrets = [(e['valueFrom']['secretKeyRef']['name'], e['name']) for e in pod['containers'][0]['env'] if 'valueFrom' in e]
    assert secrets == [(SECRET, 'PACT_DATABASE_URL')]


def test_secrets_come_only_from_the_existing_secret():
    docs = render()
    for pod in pods(docs).values():
        for container in containers(pod):
            for e in container['env']:
                if re.search(r'PASSWORD|SECRET|TOKEN|KEY|DATABASE_URL', e['name']):
                    assert 'value' not in e and e['valueFrom']['secretKeyRef']['name'] == SECRET, e['name']
    main, = pods(docs)['Deployment']['containers']
    refs = {e['name']: e['valueFrom']['secretKeyRef'].get('optional', False) for e in main['env'] if 'valueFrom' in e}
    assert refs == {**dict.fromkeys(KEYS, False), **dict.fromkeys(OPTIONAL, True)}
    done = helm('template', '--set', f'existingSecret={SECRET}', '--set-string', 'env.MY_PASSWORD=x')
    assert done.returncode != 0 and 'looks like a secret' in done.stderr


def test_pods_run_with_as_little_as_possible():
    for kind, pod in pods(render('--set', 'kubernetes.enabled=true')).items():
        assert pod['securityContext']['runAsNonRoot'] is True and pod['securityContext']['runAsUser'] > 0
        assert not pod.get('hostNetwork')
        for container in containers(pod):
            assert container['securityContext'] == {'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True,
                                                    'capabilities': {'drop': ['ALL']}}
            assert container['resources']['limits']['memory'] and container['resources']['requests']['memory']
            mounts = {m['mountPath'] for m in container['volumeMounts']}
            assert mounts == ({'/data', '/tmp'} if container['name'] == 'pact' else {'/tmp'}), kind


def test_a_database_outage_cannot_restart_the_pod():
    main, = pods(render())['Deployment']['containers']
    for probe in ('livenessProbe', 'startupProbe'):
        assert main[probe]['tcpSocket'] == {'port': 'http'} and 'httpGet' not in main[probe]
    assert main['readinessProbe']['httpGet']['path'] == '/api/health'


def test_cluster_access_is_off_unless_asked_for():
    docs = render()
    assert all(p['automountServiceAccountToken'] is False for p in pods(docs).values())
    docs = render('--set', 'kubernetes.enabled=true')
    assert one(docs, 'ClusterRoleBinding')['subjects'] == [{'kind': 'ServiceAccount', 'name': 'pact-test', 'namespace': 'team'}]
    assert one(docs, 'ClusterRoleBinding')['roleRef']['name'] == one(docs, 'ClusterRole')['metadata']['name']
    assert pods(docs)['Deployment']['automountServiceAccountToken'] is True
    assert pods(docs)['Job']['automountServiceAccountToken'] is False


def test_reachable_only_inside_the_cluster_unless_an_ingress_is_asked_for():
    assert one(render(), 'Service')['spec']['type'] == 'ClusterIP'
    docs = render('--set', 'ingress.enabled=true,ingress.host=pact.example.org,url=https://pact.example.org')
    assert one(docs, 'Ingress')['spec']['rules'][0]['host'] == 'pact.example.org'
    assert one(docs, 'ConfigMap')['data']['PACT_SECURE_COOKIE'] == '1'
    assert one(render(), 'ConfigMap')['data']['PACT_SECURE_COOKIE'] == '0'


def test_the_data_volume_outlives_the_release():
    assert one(render(), 'PersistentVolumeClaim')['metadata']['annotations']['helm.sh/resource-policy'] == 'keep'
    docs = render('--set', 'persistence.existingClaim=mine')
    assert not [d for d in docs if d['kind'] == 'PersistentVolumeClaim']
    data, = [v for v in pods(docs)['Deployment']['volumes'] if v['name'] == 'data']
    assert data['persistentVolumeClaim']['claimName'] == 'mine'
