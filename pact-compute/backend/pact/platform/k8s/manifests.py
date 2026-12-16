"""Pure renderers: platform objects -> Kubernetes manifests (dicts) for KAI Scheduler, KWOK and the fake GPU operator.

Conventions (checked against KAI Scheduler v0.x docs; re-check field names when upgrading KAI):
  * Queue CRD  scheduling.run.ai/v2 Queue, spec.parentQueue, spec.priority, spec.resources.gpu.{quota,limit,overQuotaWeight}
    (-1 = unlimited quota/limit).
  * Pods are scheduled by KAI with schedulerName: kai-scheduler and the label kai.scheduler/queue: <leaf queue>.
  * GPU sharing: annotation gpu-fraction: "0.5" (or gpu-memory: "<MiB>") instead of an nvidia.com/gpu limit.
  * Gang scheduling: the Job annotation kai.scheduler/batch-min-member: <count>; KAI's pod-grouper then creates a
    PodGroup (scheduling.run.ai/v2alpha2) whose pods are placed all together or not at all.
  * Simulated GPU nodes: KWOK fake nodes labelled run.ai/simulated-gpu-node-pool: <shape> (GPU model x count) for the
    run-ai fake-gpu-operator, which then advertises nvidia.com/gpu and DCGM-style metrics; pods select the platform
    pool with pact.io/pool; utilisation per pod comes from the annotation run.ai/simulated-gpu-utilization.
    Verified on a live k3s v1.35 cluster with KAI v0.19.2, KWOK v0.7.0 and fake-gpu-operator 0.2.1.
"""
import json

from .. import catalog
from ..workloads import TEMPLATES

PRIORITY_CLASSES = {  # KAI treats priority >= 100 as non-preemptible
    'batch': 20, 'train': 50, 'distributed': 50, 'interactive': 100, 'inference': 125,
}
SIM_UTILISATION = {'burn': '95-100', 'training': '80-95', 'inference': '30-70', 'idle': '0-5'}
LABEL = 'pact.io'


def name_of(workload_id):
    return f'w-{workload_id[:16]}'


def namespace_of(project_slug, prefix='pact-'):
    return f'{prefix}{project_slug}'


def namespace(project_slug, department_slug, prefix='pact-'):
    return {'apiVersion': 'v1', 'kind': 'Namespace',
            'metadata': {'name': namespace_of(project_slug, prefix), 'labels': {f'{LABEL}/project': project_slug, f'{LABEL}/department': department_slug,
                                                                              'pod-security.kubernetes.io/enforce': 'baseline'}}}


def network_policy(project_slug, prefix='pact-'):
    """Default deny between tenants: pods talk only within their project namespace (plus DNS)."""
    ns = namespace_of(project_slug, prefix)
    return {'apiVersion': 'networking.k8s.io/v1', 'kind': 'NetworkPolicy', 'metadata': {'name': 'tenant-isolation', 'namespace': ns},
            'spec': {'podSelector': {}, 'policyTypes': ['Ingress', 'Egress'],
                     'ingress': [{'from': [{'podSelector': {}}]}],
                     'egress': [{'to': [{'podSelector': {}}]},
                                {'to': [{'namespaceSelector': {'matchLabels': {'kubernetes.io/metadata.name': 'kube-system'}}}],
                                 'ports': [{'protocol': 'UDP', 'port': 53}, {'protocol': 'TCP', 'port': 53}]}]}}


def resource_quota(project_slug, gpu_limit, prefix='pact-'):
    """Hard ceiling as a second line of defence (KAI enforces the queue limit; this caps whole-GPU requests)."""
    hard = {'count/jobs.batch': '200', 'pods': '400'}
    if gpu_limit is not None and gpu_limit >= 0:
        hard['requests.nvidia.com/gpu'] = str(int(gpu_limit))
    return {'apiVersion': 'v1', 'kind': 'ResourceQuota', 'metadata': {'name': 'pact-limits', 'namespace': namespace_of(project_slug, prefix)},
            'spec': {'hard': hard}}


def queue(q, parent_name=None):
    unlimited = {'quota': -1, 'limit': -1, 'overQuotaWeight': 1}
    spec = {'priority': int(q.priority or 0),
            'resources': {'gpu': {'quota': float(q.gpu_quota), 'limit': float(q.gpu_limit), 'overQuotaWeight': float(q.over_quota_weight)},
                          'cpu': unlimited, 'memory': unlimited}}
    if parent_name:
        spec['parentQueue'] = parent_name
    return {'apiVersion': 'scheduling.run.ai/v2', 'kind': 'Queue', 'metadata': {'name': q.name, 'labels': {f'{LABEL}/kind': q.kind}}, 'spec': spec}


def priority_classes():
    return [{'apiVersion': 'scheduling.k8s.io/v1', 'kind': 'PriorityClass', 'metadata': {'name': f'pact-{kind}'}, 'value': value,
             'preemptionPolicy': 'PreemptLowerPriority' if value >= 100 else 'Never', 'globalDefault': False,
             'description': f'PACT {kind} workloads' + (' (non-preemptible)' if value >= 100 else ' (preemptible)')}
            for kind, value in PRIORITY_CLASSES.items()]


def product_label(spec, fallback='GPU'):
    """nvidia.com/gpu.product style name, e.g. NVIDIA-A100-80GB-PCIe."""
    name = (spec or {}).get('name', fallback).replace(' ', '-')
    return name if name.upper().startswith('NVIDIA') else 'NVIDIA-' + name


def shape_pool(gpus):
    """fake-gpu-operator pool name for one node shape (GPU model x count). The operator gives every node of a pool the
    same GPUs, so PACT labels each KWOK node with its shape rather than its platform pool (pods select pact.io/pool)."""
    if not gpus:
        return 'pact-none'
    return f'pact-{gpus[0].catalog_id or "gpu"}-x{len(gpus)}'.lower().replace('_', '-')[:63]


def workload(w, project_slug, queue_name, image, pool=None, simulated_pool=False, prefix='pact-', server_url=None):
    """A Job for one workload attempt (fence). Multi-GPU gangs carry `kai.scheduler/batch-min-member`, so KAI's
    pod-grouper creates one PodGroup that must place all pods together (KAI's documented contract for Jobs)."""
    tpl = TEMPLATES[w.template]
    profile = w.spec.get('profile', 'whole')
    count = int(w.spec.get('count', 1))
    ns = namespace_of(project_slug, prefix)
    name = name_of(w.id)
    labels = {'kai.scheduler/queue': queue_name, f'{LABEL}/workload': w.id, f'{LABEL}/fence': str(w.fence), f'{LABEL}/project': project_slug,
              f'{LABEL}/template': w.template}
    annotations = {}
    resources = {'requests': {'cpu': '1', 'memory': '2Gi'}, 'limits': {'memory': '16Gi'}}
    if profile == 'whole':
        resources['limits']['nvidia.com/gpu'] = 1
    elif profile.startswith('fraction-'):
        annotations['gpu-fraction'] = profile.split('-', 1)[1]
    elif profile.startswith('mig-') and simulated_pool:
        # fake-gpu-operator offers no MIG devices on KWOK nodes: model the slice as the equivalent KAI fraction.
        from .. import catalog as cat
        annotations['gpu-fraction'] = f'{cat.profile_units(None, profile):.3f}'
    elif profile.startswith('mig-'):
        resources['limits'][f'nvidia.com/mig-{profile[4:]}'] = 1
    if simulated_pool:
        annotations['run.ai/simulated-gpu-utilization'] = SIM_UTILISATION.get(tpl['model']['class'], '60-90')
    env = [{'name': 'PACT_PARAMS', 'value': json.dumps(w.spec.get('params') or {})}, {'name': 'PACT_WORKLOAD_ID', 'value': w.id},
           {'name': 'PACT_WORKDIR', 'value': '/work'}, {'name': 'PACT_CHECKPOINT_MINUTES', 'value': '10'},
           {'name': 'PACT_MAX_SECONDS', 'value': str(int(w.spec.get('max_seconds') or 3600))}]
    if profile.startswith('fraction-'):
        env.append({'name': 'PACT_MEMORY_FRACTION', 'value': profile.split('-', 1)[1]})
    if server_url:
        env.append({'name': 'PACT_SERVER', 'value': server_url})
    if count > 1:
        env += [{'name': 'WORLD_SIZE', 'value': str(count)},
                {'name': 'RANK', 'valueFrom': {'fieldRef': {'fieldPath': "metadata.annotations['batch.kubernetes.io/job-completion-index']"}}},
                {'name': 'MASTER_ADDR', 'value': f'{name}-0.{name}'}, {'name': 'MASTER_PORT', 'value': '29500'}]
    pod_spec = {'schedulerName': 'kai-scheduler', 'priorityClassName': f'pact-{w.kind}', 'restartPolicy': 'Never',
                'terminationGracePeriodSeconds': 30, 'subdomain': name if count > 1 else None,
                'containers': [{'name': 'workload', 'image': image, 'command': ['python', '-m', tpl['module'] or 'pact.platform.workloads.gemm_burn'],
                                'env': env, 'resources': resources, 'volumeMounts': [{'name': 'work', 'mountPath': '/work'}],
                                'securityContext': {'allowPrivilegeEscalation': False, 'runAsNonRoot': True, 'runAsUser': 1000}}],
                'volumes': [{'name': 'work', 'emptyDir': {}}]}
    if count == 1:
        pod_spec.pop('subdomain')
    if pool:
        pod_spec['nodeSelector'] = {f'{LABEL}/pool': pool}
    if simulated_pool:
        pod_spec['tolerations'] = [{'key': 'kwok.x-k8s.io/node', 'operator': 'Exists', 'effect': 'NoSchedule'}]
    job_annotations = {'kai.scheduler/batch-min-member': str(count)} if count > 1 else {}
    job = {'apiVersion': 'batch/v1', 'kind': 'Job', 'metadata': {'name': name, 'namespace': ns, 'labels': labels, 'annotations': job_annotations},
           'spec': {'backoffLimit': 2, 'parallelism': count, 'completions': count, 'completionMode': 'Indexed' if count > 1 else 'NonIndexed',
                    'activeDeadlineSeconds': int(w.spec.get('max_seconds') or 3600) * 3, 'ttlSecondsAfterFinished': 3600,
                    # A pod evicted by KAI reclaim/preemption is not a failure: the Job recreates it and KAI requeues it.
                    'podFailurePolicy': {'rules': [{'action': 'Ignore', 'onPodConditions': [{'type': 'DisruptionTarget'}]},
                                                   {'action': 'FailJob', 'onExitCodes': {'containerName': 'workload', 'operator': 'NotIn', 'values': [0]}}]},
                    'template': {'metadata': {'labels': labels, 'annotations': annotations}, 'spec': pod_spec}}}
    docs = [job]
    if count > 1:  # stable DNS names for torch.distributed rendezvous
        docs.append({'apiVersion': 'v1', 'kind': 'Service', 'metadata': {'name': name, 'namespace': ns, 'labels': labels},
                     'spec': {'clusterIP': 'None', 'selector': {f'{LABEL}/workload': w.id}, 'ports': [{'name': 'dist', 'port': 29500}]}})
    return docs


def kwok_node(node, gpus):
    """A KWOK fake node standing in for a simulated platform node (fake-gpu-operator adds GPU resources by pool label)."""
    spec = catalog.gpus().get(gpus[0].catalog_id, {}) if gpus else {}
    count = len(gpus)
    return {'apiVersion': 'v1', 'kind': 'Node',
            'metadata': {'name': node.id, 'annotations': {'node.alpha.kubernetes.io/ttl': '0', 'kwok.x-k8s.io/node': 'fake'},
                         'labels': {'type': 'kwok', 'kubernetes.io/hostname': node.id, 'kubernetes.io/os': 'linux', 'kubernetes.io/arch': 'amd64',
                                    'node-role.kubernetes.io/agent': '', 'run.ai/simulated-gpu-node-pool': shape_pool(gpus), f'{LABEL}/pool': node.pool,
                                    'nvidia.com/gpu.product': product_label(spec), 'nvidia.com/gpu.count': str(count),
                                    'nvidia.com/gpu.memory': str(int(spec.get('vram_gb', 0) * 1024))}},
            'spec': {'unschedulable': node.lifecycle != 'ready',  # draining, maintenance, retired: no new pods
                     'taints': [{'key': 'kwok.x-k8s.io/node', 'value': 'fake', 'effect': 'NoSchedule'}]},
            'status': {'allocatable': {'cpu': str(node.cpu_cores or 32), 'memory': f'{int(node.ram_gb or 256)}Gi', 'pods': '110'},
                       'capacity': {'cpu': str(node.cpu_cores or 32), 'memory': f'{int(node.ram_gb or 256)}Gi', 'pods': '110'},
                       'nodeInfo': {'kubeletVersion': 'fake', 'operatingSystem': 'linux', 'architecture': 'amd64'}}}


def fake_gpu_operator_values(pools):
    """Helm values for run-ai/fake-gpu-operator (tested with chart 0.2.1 and KAI v0.19): one operator pool per node
    shape. pools: {shape_pool_name: (catalog_id, gpus_per_node)}. The device plugin and runtime class for real nodes
    are off so only KWOK nodes get fake GPUs; reservation pods are faked in KAI's own namespace so fractions bind."""
    node_pools = {}
    for name, (catalog_id, per_node) in pools.items():
        spec = catalog.gpus().get(catalog_id, {})
        node_pools[name] = {'gpuProduct': product_label(spec, catalog_id), 'gpuCount': per_node,
                            'gpuMemory': int(spec.get('vram_gb', 16) * 1024)}
    return {'environment': {'resourceReservationNamespace': 'kai-resource-reservation'},
            'topology': {'nodePools': node_pools, 'nodePoolLabelKey': 'run.ai/simulated-gpu-node-pool', 'migStrategy': 'none'},
            'devicePlugin': {'enabled': False}, 'runtimeClass': {'enabled': False}, 'migFaker': {'enabled': False},
            'kwokGpuDevicePlugin': {'enabled': True}}


def admission_webhook(url, ca_bundle_b64='<base64 CA bundle>', key='<PACT_K8S_WEBHOOK_KEY>'):
    """ValidatingWebhookConfiguration: the platform checks credits, account status and policy-shield rules for every pod
    created in a pact-* namespace, and every binding of such a pod to a node (placement shield)."""
    common = {'admissionReviewVersions': ['v1'], 'sideEffects': 'None', 'timeoutSeconds': 5, 'failurePolicy': 'Fail',
              'namespaceSelector': {'matchExpressions': [{'key': f'{LABEL}/project', 'operator': 'Exists'}]},
              'clientConfig': {'url': url.rstrip('/') + '/api/v2/k8s/admission/' + key, 'caBundle': ca_bundle_b64}}
    return {'apiVersion': 'admissionregistration.k8s.io/v1', 'kind': 'ValidatingWebhookConfiguration', 'metadata': {'name': 'pact-platform'},
            'webhooks': [{'name': 'pods.pact.io', 'rules': [{'apiGroups': [''], 'apiVersions': ['v1'], 'operations': ['CREATE'], 'resources': ['pods']}], **common},
                         {'name': 'bindings.pact.io', 'rules': [{'apiGroups': [''], 'apiVersions': ['v1'], 'operations': ['CREATE'],
                                                                  'resources': ['pods/binding']}], **common}]}


def to_yaml(docs):
    import yaml
    return '\n---\n'.join(yaml.safe_dump(d, sort_keys=False) for d in docs)
