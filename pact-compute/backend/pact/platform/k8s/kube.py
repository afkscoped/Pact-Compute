"""Minimal kubectl client (subprocess, JSON output). No Python Kubernetes client dependency: kubectl is installed
with every cluster anyway, honours kubeconfig/contexts, and is easy to reason about. A FakeKube with the same
methods is used in tests."""
import json
import shutil
import subprocess

from .manifests import to_yaml

WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class KubeError(RuntimeError):
    pass


class Kubectl:
    def __init__(self, context=None, binary=None, timeout=20):
        self.binary = binary or shutil.which('kubectl')
        self.context = context
        self.timeout = timeout

    def available(self):
        return bool(self.binary)

    def run(self, *args, stdin=None):
        if not self.binary:
            raise KubeError('kubectl is not installed or not on PATH.')
        cmd = [self.binary] + (['--context', self.context] if self.context else []) + list(args)
        result = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=self.timeout, creationflags=WINDOW)
        if result.returncode != 0:
            raise KubeError(result.stderr.strip()[:500] or f'kubectl {args[0]} failed')
        return result.stdout

    def apply(self, docs):
        return self.run('apply', '--server-side', '--force-conflicts', '--field-manager=pact-platform', '-f', '-', stdin=to_yaml(docs))

    def pods(self):
        return json.loads(self.run('get', 'pods', '-A', '-l', 'pact.io/workload', '-o', 'json'))['items']

    def events(self, namespace, name):
        out = json.loads(self.run('get', 'events', '-n', namespace, '--field-selector', f'involvedObject.name={name}', '-o', 'json'))
        return out['items']

    def delete_workload(self, namespace, workload_id):
        return self.run('delete', 'job,podgroup,service', '-n', namespace, '-l', f'pact.io/workload={workload_id}', '--ignore-not-found',
                        '--wait=false')

    def logs(self, namespace, pod, tail=50):
        return self.run('logs', '-n', namespace, pod, f'--tail={tail}')

    def version(self):
        return json.loads(self.run('version', '-o', 'json'))


class FakeKube:
    """In-memory stand-in that behaves like KAI on a small cluster: pods start Pending, the test (or `bind`) binds them."""

    def __init__(self):
        self.objects, self.pod_list, self.deleted = [], [], []

    def available(self):
        return True

    def apply(self, docs):
        for d in docs:
            key = (d['kind'], d['metadata'].get('namespace'), d['metadata']['name'])
            self.objects = [o for o in self.objects if (o['kind'], o['metadata'].get('namespace'), o['metadata']['name']) != key] + [d]
            if d['kind'] == 'Job' and not any(p['metadata']['labels'].get('pact.io/workload') == d['metadata']['labels']['pact.io/workload']
                                              and p['metadata']['labels'].get('pact.io/fence') == d['metadata']['labels']['pact.io/fence']
                                              for p in self.pod_list):
                for i in range(d['spec']['parallelism']):
                    self.pod_list.append({'metadata': {'name': f'{d["metadata"]["name"]}-{i}', 'namespace': d['metadata']['namespace'],
                                                       'labels': dict(d['spec']['template']['metadata']['labels']),
                                                       'annotations': dict(d['spec']['template']['metadata']['annotations'])},
                                          'spec': {}, 'status': {'phase': 'Pending', 'conditions': [
                                              {'type': 'PodScheduled', 'status': 'False', 'reason': 'Unschedulable',
                                               'message': 'NonPreemptibleOverQuota: queue would exceed its quota'}]}})
        return 'ok'

    def pods(self):
        return self.pod_list

    def bind(self, workload_id, node, phase='Running', start=0.0):
        for p in self.pod_list:
            if p['metadata']['labels']['pact.io/workload'] == workload_id:
                p['spec']['nodeName'] = node
                p['status'] = {'phase': phase, 'startTime': start, 'conditions': [{'type': 'PodScheduled', 'status': 'True'}]}

    def delete_workload(self, namespace, workload_id):
        self.deleted.append(workload_id)
        self.pod_list = [p for p in self.pod_list if p['metadata']['labels']['pact.io/workload'] != workload_id]
        self.objects = [o for o in self.objects if o['metadata'].get('labels', {}).get('pact.io/workload') != workload_id]
        return 'deleted'

    def logs(self, namespace, pod, tail=50):
        return ''

    def events(self, namespace, name):
        return []
