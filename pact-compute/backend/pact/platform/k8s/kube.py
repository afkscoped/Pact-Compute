"""Minimal kubectl client (subprocess, JSON output). No Python Kubernetes client dependency: kubectl is installed
with every cluster anyway, honours kubeconfig/contexts, and is easy to reason about. A FakeKube with the same
methods is used in tests."""
import json
import re
import shutil
import subprocess
from typing import NamedTuple

from .manifests import to_yaml

DEBUG_LINE = re.compile(r'[IWEF]\d{4} \d\d:')  # kubectl's own log lines, such as: E1216 18:35:00.80 ... memcache.go:265]
WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class KubeError(RuntimeError):
    pass


class KubeTimeout(KubeError):
    """kubectl did not answer: nothing is known about the cluster."""


MANAGER = 'pact-platform'  # server-side apply field manager: how the platform recognises the objects it created


class Seen(NamedTuple):
    """One object found on the cluster."""
    ours: bool  # applied by this platform (field manager), so it may be updated
    pool: str | None = None  # pact.io/pool label (nodes)
    cordoned: bool = False  # spec.unschedulable (nodes): KAI places nothing new there


class Kubectl:
    def __init__(self, context=None, binary=None, timeout=20):
        self.binary = binary or shutil.which('kubectl')
        self.context = context
        self.timeout = timeout

    def available(self):
        return bool(self.binary)

    def run(self, *args, stdin=None, timeout=None):
        if not self.binary:
            raise KubeError('kubectl is not installed or not on PATH.')
        cmd = [self.binary] + (['--context', self.context] if self.context else []) + list(args)
        limit = timeout or self.timeout
        try:
            result = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=limit, creationflags=WINDOW)
        except subprocess.TimeoutExpired as error:
            raise KubeTimeout(f'kubectl {args[0]} got no answer from the cluster within {limit} s.') from error
        except OSError as error:
            raise KubeError(f'kubectl could not be started: {error}') from error
        if result.returncode != 0:
            lines = result.stderr.strip().splitlines()
            lines = [line for line in lines if not DEBUG_LINE.match(line)] or lines
            raise KubeError('\n'.join(lines)[:500] or f'kubectl {args[0]} failed')
        return result.stdout

    def apply(self, docs):
        return self.run('apply', '--server-side', '--force-conflicts', f'--field-manager={MANAGER}', '-f', '-', stdin=to_yaml(docs))

    def inventory(self, timeout=5):
        """Every node, namespace, priority class and KAI queue on the cluster: {(kind, name): Seen}. Raises KubeError
        when the cluster does not answer fully, so "no answer" can never be mistaken for "nothing there"."""
        text = self.run('get', 'nodes,namespaces,priorityclasses,queues.scheduling.run.ai', '-o',
                        'jsonpath={range .items[*]}{.kind}{"\\t"}{.metadata.name}{"\\t"}{.metadata.labels.pact\\.io/pool}{"\\t"}'
                        '{.metadata.managedFields[*].manager}{"\\t"}{.spec.unschedulable}{"\\n"}{end}', timeout=timeout)
        found = {}
        for line in text.splitlines():
            parts = line.split('\t')
            if len(parts) != 5 or not parts[0] or not parts[1]:
                raise KubeError('kubectl returned an unexpected list of cluster objects.')
            found[parts[0], parts[1]] = Seen(MANAGER in parts[3].split(), parts[2] or None, parts[4] == 'true')
        if ('Namespace', 'kube-system') not in found:  # every cluster has it
            raise KubeError('kubectl returned an incomplete list of cluster objects.')
        return found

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
        return json.loads(self.run('version', '-o', 'json', timeout=5))


class FakeKube:
    """In-memory stand-in that behaves like KAI on a small cluster: pods start Pending, the test (or `bind`) binds them."""

    def __init__(self):
        self.objects, self.pod_list, self.deleted = [], [], []
        self.foreign = set()  # (kind, name) of objects somebody else created

    def inventory(self):
        found = {(o['kind'], o['metadata']['name']): Seen(True, o['metadata'].get('labels', {}).get('pact.io/pool'),
                                                                o.get('spec', {}).get('unschedulable', False)) for o in self.objects
                 if o['kind'] in ('Node', 'Namespace', 'PriorityClass', 'Queue')}
        return {**found, **{key: Seen(False) for key in self.foreign}}

    def available(self):
        return True

    def version(self):
        return {'serverVersion': {'gitVersion': 'fake'}}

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
