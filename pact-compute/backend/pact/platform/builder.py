"""Cluster builder: turn a set of nodes into a pool with a GPU layout and project quotas, all in one step.

`build` makes every change in the caller's write transaction, so either all of it is saved or none of it. The preview
runs exactly the same code and is then rolled back. It returns a mark of the state it was based on; applying needs that
mark, so a plan made from outdated information is refused instead of overwriting somebody else's change. Kubernetes is
never called from here: the controller syncs the saved state (k8s/backend.py).
"""
import hashlib
import json
import re
import time

from sqlalchemy import select

from . import allocation, audit_chain, inventory, orgtree, settings
from .models import Gpu, Node, NodePool, Project, Queue, Workload

POOL = re.compile(r'^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?$')
KNOWN_SHAPES = ('pact-a100-80-pcie-x8', 'pact-h100-sxm-x4')  # what deploy/k8s/dev-cluster.ps1 sets up by default


class BuildError(Exception):
    def __init__(self, status, message, code=None):
        super().__init__(message)
        self.status, self.message, self.code = status, message, code


def state_mark(db, org_id, plan):
    """Digest of everything a plan depends on (nodes, GPUs, quotas, Kubernetes settings) and of the plan itself."""
    cfg = settings.get(db, org_id, 'cluster')
    nodes = list(db.scalars(select(Node).where(Node.org_id == org_id).order_by(Node.id)))
    gpus = db.scalars(select(Gpu).join(Node, Gpu.node_id == Node.id).where(Node.org_id == org_id).order_by(Gpu.id))
    queues = db.scalars(select(Queue).where(Queue.org_id == org_id, Queue.kind != 'grant').order_by(Queue.name))
    state = [plan, cfg['backend'], cfg['kubernetes_pools'], cfg['namespace_prefix'], [(n.id, n.pool, n.lifecycle) for n in nodes],
             [(g.id, g.sharing, g.mig_layout, g.health) for g in gpus], [(q.name, q.gpu_quota, q.gpu_limit, q.over_quota_weight) for q in queues]]
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def _layout(mode, mig):
    return f'MIG {" + ".join(mig)}' if mode == 'mig' and mig else {'mig': 'MIG, any slices', 'whole': 'whole GPU', 'fraction': 'fractions'}.get(mode, mode)


def _amount(value):
    return 'unlimited' if value < 0 else f'{value:g}'


def _quota(quota, limit, weight):
    return f'quota {_amount(quota)}, limit {_amount(limit)}, weight {weight:g}'


def build(db, actor, plan, preview=None):
    """Apply `plan` (node_ids, pool, gpus, quotas, kubernetes). Without `preview` this is the dry run: the caller must roll back."""
    if plan['quotas'] and actor.role != 'admin':
        raise BuildError(403, 'Only an administrator can change quotas.')
    if plan['kubernetes'] is not None and actor.role != 'admin':
        raise BuildError(403, 'Only an administrator can choose whether Kubernetes schedules a pool.')
    mark = state_mark(db, actor.org_id, plan)
    if preview is not None and preview != mark:
        raise BuildError(409, 'The nodes, GPUs or quotas changed since this preview. Nothing was applied; make a new preview.', 'preview_outdated')
    changes, warnings = [], []

    def changed(kind, target, before, after):
        changes.append({'kind': kind, 'target': target, 'before': before, 'after': after})

    pool, nodes = plan['pool'], []
    for node_id in dict.fromkeys(plan['node_ids']):
        node = db.get(Node, node_id)
        if not node or node.org_id != actor.org_id:
            raise BuildError(404, f'Node {node_id} was not found.')
        if node.lifecycle == 'retired':
            raise BuildError(409, f'Node {node_id} is retired.')
        nodes.append(node)

    # Pool
    if not db.scalar(select(NodePool.id).where(NodePool.org_id == actor.org_id, NodePool.name == pool)):
        if not POOL.match(pool):
            raise BuildError(400, 'Use 1 to 40 lowercase letters, digits or dashes for a pool name, starting and ending with a letter or digit.')
        inventory.ensure_pool(db, actor.org_id, pool, provenance='simulated' if all(n.kind == 'simulated' for n in nodes) else 'real')
        audit_chain.append(db, actor.org_id, actor, 'pool.create', 'pool', pool)
        changed('pool', pool, 'does not exist', 'created')
    left = {}
    for node in nodes:
        if node.pool != pool:
            left.setdefault(node.pool, []).append(node.id)
            changed('node', node.id, f'pool {node.pool}', f'pool {pool}')
            inventory.move_node(db, actor, node.id, pool)
    db.flush()
    now = time.time()
    for old, moved in left.items():  # GPUs already promised to somebody must stay
        grants = allocation.overlapping_grants(db, actor.org_id, old, now, float('inf'))
        reserved, capacity = allocation.peak_reserved(grants, now, float('inf')), allocation.pool_capacity_units(db, actor.org_id, old)
        if reserved > capacity + 1e-9:
            raise BuildError(409, f'Pool {old} has grants for {reserved:g} GPU, but moving {", ".join(moved)} leaves it {capacity:g}. '
                                  'Revoke or shorten those grants first.')

    # Kubernetes switch
    cfg = settings.get(db, actor.org_id, 'cluster')
    listed = list(cfg.get('kubernetes_pools') or [])
    everywhere = cfg['backend'] == 'kubernetes' and not listed
    if plan['kubernetes'] is not None and not everywhere and plan['kubernetes'] != (pool in listed):
        if plan['kubernetes'] and not POOL.match(pool):
            raise BuildError(400, f'Kubernetes cannot use the pool name "{pool}". Move the nodes to a pool named with lowercase letters, digits and dashes.')
        busy = [w.name for w in db.scalars(select(Workload).where(Workload.org_id == actor.org_id, Workload.status.notin_(allocation.FINAL)))
                if w.spec.get('pool') == pool]
        for member in db.scalars(select(Node).where(Node.org_id == actor.org_id, Node.pool == pool)):
            busy += [w.name for w in inventory.running_on(db, member.id)]
        if busy:
            raise BuildError(409, f'Pool {pool} has unfinished work ({", ".join(sorted(set(busy))[:3])}). Changing its scheduler needs an empty pool: '
                                  'wait for the work to finish or cancel it.')
        changed('kubernetes', pool, 'Kubernetes (KAI)' if pool in listed else 'built-in scheduler', 'Kubernetes (KAI)' if plan['kubernetes'] else 'built-in scheduler')
        listed = [*listed, pool] if plan['kubernetes'] else [name for name in listed if name != pool]
        settings.put(db, actor, 'cluster', {'kubernetes_pools': listed})
    elif plan['kubernetes'] is False and everywhere:
        raise BuildError(409, 'The cluster settings send every pool to Kubernetes, so one pool cannot be taken out here.')
    on_kubernetes = everywhere or pool in listed
    members = list(db.scalars(select(Node).where(Node.org_id == actor.org_id, Node.pool == pool)))
    if on_kubernetes:
        real = [n.id for n in members if n.kind != 'simulated']
        if real:
            raise BuildError(409, f'{", ".join(real[:3])} runs through the PACT agent, which Kubernetes cannot schedule. Use a separate pool for it, '
                                  'or leave this pool on the built-in scheduler.')
    elif len({n.provenance for n in members}) > 1:
        warnings.append(f'Pool {pool} mixes real and simulated GPUs. Jobs may land on either; consider separate pools.')

    # GPU layout
    ids = {n.id for n in nodes}
    for item in plan['gpus']:
        gpu = db.get(Gpu, item['gpu_id'])
        if not gpu or gpu.node_id not in ids:
            raise BuildError(400, f'GPU {item["gpu_id"]} is not on one of the chosen nodes.')
        wanted = list(item['mig_layout'] or []) if item['mode'] == 'mig' else []
        if item['mode'] == 'mig' and not wanted:
            raise BuildError(400, f'Choose at least one MIG slice for {gpu.id}.')
        if (gpu.sharing, list(gpu.mig_layout or [])) != (item['mode'], wanted):
            changed('gpu', gpu.id, _layout(gpu.sharing, gpu.mig_layout), _layout(item['mode'], wanted))
            inventory.set_sharing(db, actor, gpu.id, item['mode'], wanted)
    if on_kubernetes:
        if any(g.sharing == 'mig' for n in members for g in db.scalars(select(Gpu).where(Gpu.node_id == n.id))):
            warnings.append('On simulated Kubernetes nodes a MIG slice is modelled as the same share of a GPU.')
        warnings.append('Kubernetes (KAI) packs fractions on any GPU of this pool; it does not enforce the layout of single GPUs.')
        from .k8s import manifests
        shapes = {manifests.shape_pool(list(db.scalars(select(Gpu).where(Gpu.node_id == n.id).order_by(Gpu.index)))) for n in members}
        new = sorted(shapes - set(KNOWN_SHAPES))
        if new:
            warnings.append(f'The development cluster has no simulated GPUs of shape {", ".join(new)} by default. Refresh it with `pact k8s gpu-values` '
                            '(deploy/k8s/README.md), or jobs will wait there.')

    # Quotas
    total = 0.0
    for item in plan['quotas']:
        project = db.get(Project, item['project_id'])
        if not project or project.org_id != actor.org_id:
            raise BuildError(404, 'Project not found.')
        queue = orgtree.project_queue(db, project.id)
        before = (queue.gpu_quota, queue.gpu_limit, queue.over_quota_weight)
        after = (item['quota'], item['limit'], item['weight'])
        if before != after:
            changed('quota', project.slug, _quota(*before), _quota(*after))
            orgtree.set_quota(db, actor, project.id, *after)
    for queue in db.scalars(select(Queue).where(Queue.org_id == actor.org_id, Queue.kind == 'project')):
        total += max(0.0, queue.gpu_quota)
    have = len(list(db.scalars(select(Gpu.id).join(Node, Gpu.node_id == Node.id).where(Node.org_id == actor.org_id, Node.lifecycle != 'retired'))))
    if plan['quotas'] and total > have:
        warnings.append(f'Project quotas add up to {total:g} GPU, but there are {have}. Guaranteed quotas cannot all be met at once.')
    db.flush()
    from .k8s import backend
    return {'preview': mark, 'pool': pool, 'kubernetes': on_kubernetes, 'changes': changes, 'warnings': warnings,
            'manifests': backend.render(db, actor.org_id)}
