"""Nodes, GPUs, node pools, lifecycle and telemetry.

Node lifecycle (in the spirit of a bare-metal provider such as servers.com):
    requested -> burn-in -> ready <-> draining -> maintenance -> ready ... -> retired
'allocated' and 'offline' are derived views (running work; no heartbeat), not stored states.
"""
import secrets
import threading
import time
from collections import deque

from sqlalchemy import select

from ..db import sha
from . import audit_chain, catalog
from .models import Gpu, Node, NodePool, TelemetrySample, Workload

LIFECYCLE = ('requested', 'burn-in', 'ready', 'draining', 'maintenance', 'retired')
MOVES = {
    'requested': {'burn-in', 'retired'},
    'burn-in': {'ready', 'maintenance', 'retired'},
    'ready': {'draining', 'maintenance', 'burn-in'},
    'draining': {'ready', 'maintenance'},
    'maintenance': {'burn-in', 'ready', 'retired'},
    'retired': set(),
}
OFFLINE_AFTER = 30.0  # seconds without a heartbeat
SHARING = ('whole', 'fraction', 'timeslice', 'mig')
ACTIVE = ('admitted', 'starting', 'running', 'preempting', 'suspending', 'stopping')
DCGM = {  # internal metric -> DCGM exporter field name (units match dcgm-exporter)
    'util': 'DCGM_FI_DEV_GPU_UTIL', 'mem_used_mib': 'DCGM_FI_DEV_FB_USED', 'mem_free_mib': 'DCGM_FI_DEV_FB_FREE',
    'power_w': 'DCGM_FI_DEV_POWER_USAGE', 'temp_c': 'DCGM_FI_DEV_GPU_TEMP', 'sm_clock_mhz': 'DCGM_FI_DEV_SM_CLOCK',
    'mem_clock_mhz': 'DCGM_FI_DEV_MEM_CLOCK', 'mem_util': 'DCGM_FI_DEV_MEM_COPY_UTIL', 'sm_active': 'DCGM_FI_PROF_SM_ACTIVE',
    'energy_mj': 'DCGM_FI_DEV_TOTAL_ENERGY_CONSUMPTION', 'xid': 'DCGM_FI_DEV_XID_ERRORS', 'pcie_tx_kbs': 'DCGM_FI_PROF_PCIE_TX_BYTES',
}
DCGM_HELP = {  # DCGM field -> (Prometheus type, help text), following dcgm-exporter's descriptions
    'DCGM_FI_DEV_GPU_UTIL': ('gauge', 'GPU utilization (in %).'),
    'DCGM_FI_DEV_FB_USED': ('gauge', 'Framebuffer memory used (in MiB).'),
    'DCGM_FI_DEV_FB_FREE': ('gauge', 'Framebuffer memory free (in MiB).'),
    'DCGM_FI_DEV_POWER_USAGE': ('gauge', 'Power draw (in W).'),
    'DCGM_FI_DEV_GPU_TEMP': ('gauge', 'GPU temperature (in C).'),
    'DCGM_FI_DEV_SM_CLOCK': ('gauge', 'SM clock frequency (in MHz).'),
    'DCGM_FI_DEV_MEM_CLOCK': ('gauge', 'Memory clock frequency (in MHz).'),
    'DCGM_FI_DEV_MEM_COPY_UTIL': ('gauge', 'Memory utilization (in %).'),
    'DCGM_FI_PROF_SM_ACTIVE': ('gauge', 'Ratio of cycles an SM has at least 1 warp assigned (0 to 1).'),
    'DCGM_FI_DEV_TOTAL_ENERGY_CONSUMPTION': ('counter', 'Total energy consumption since boot (in mJ).'),
    'DCGM_FI_DEV_XID_ERRORS': ('gauge', 'Value of the last XID error encountered.'),
    'DCGM_FI_PROF_PCIE_TX_BYTES': ('gauge', 'PCIe transmit rate reported by the agent (in KB/s).'),
}


class InventoryError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


# ---------------------------------------------------------------- live telemetry hub (in memory)

class Hub:
    """Latest 1 Hz samples per GPU for live views, plus 10-second aggregation into the database."""

    def __init__(self, keep=600):
        self.lock = threading.Lock()
        self.samples = {}
        self.pending = {}
        self.keep = keep
        self.version = 0

    def add(self, gpu_id, at, metrics, persist=True):
        with self.lock:
            self.samples.setdefault(gpu_id, deque(maxlen=self.keep)).append((at, metrics))
            if persist:
                self.pending.setdefault(gpu_id, []).append((at, metrics))
            self.version += 1

    def series(self, gpu_id, since=0.0):
        with self.lock:
            return [(t, m) for t, m in self.samples.get(gpu_id, ()) if t >= since]

    def latest(self, gpu_id):
        with self.lock:
            buf = self.samples.get(gpu_id)
            return buf[-1] if buf else None

    def drain(self, gpu_id, before):
        with self.lock:
            rows = self.pending.get(gpu_id, [])
            ready = [r for r in rows if r[0] < before]
            self.pending[gpu_id] = [r for r in rows if r[0] >= before]
            return ready

    def clear(self):
        with self.lock:
            self.samples.clear()
            self.pending.clear()


HUB = Hub()


def aggregate(samples):
    """Mean of numeric metrics, max of temperature and XID, last value of energy counters."""
    if not samples:
        return {}
    out, keys = {}, set().union(*(m.keys() for _, m in samples))
    for key in keys:
        values = [m[key] for _, m in samples if isinstance(m.get(key), (int, float)) and not isinstance(m.get(key), bool)]
        if not values:
            continue
        if key in ('energy_mj', 'energy_j'):
            out[key] = values[-1]
        elif key in ('temp_c', 'xid'):
            out[key] = max(values)
        else:
            out[key] = round(sum(values) / len(values), 3)
    out['samples'] = len(samples)
    throttles = sorted({t for _, m in samples for t in (m.get('throttle') or [])})
    if throttles:
        out['throttle'] = throttles
    # Preserve individual observations: averaging/unioning PIDs fabricates coverage and
    # loses the execution fence after a controller restart. No new schema is required.
    process_samples = []
    for at, metrics in samples:
        if 'processes_supported' in metrics:
            process_samples.append({'at': at, **{k: metrics.get(k) for k in (
                'processes_supported', 'ownership_supported', 'processes', 'mem_used_mib')}})
    if process_samples:
        out['process_samples'] = process_samples
    return out


# ---------------------------------------------------------------- pools and nodes

def ensure_pool(db, org_id, name, description='', provenance='real'):
    pool = db.scalar(select(NodePool).where(NodePool.org_id == org_id, NodePool.name == name))
    if not pool:
        pool = NodePool(org_id=org_id, name=name, description=description, provenance=provenance)
        db.add(pool)
        db.flush()
    return pool


def create_enrollment(db, actor, node_id, name, pool, owner_member_id=None, site='campus', kind='bridge', owner_limits=None):
    """Admin step: reserve a node record and return a one-time enrollment token for the agent."""
    if not node_id or not node_id.replace('-', '').isalnum() or node_id != node_id.lower() or len(node_id) > 63:
        raise InventoryError(400, 'Node ids are lowercase letters, digits and dashes (they become Kubernetes node names).')
    if db.get(Node, node_id):
        raise InventoryError(409, 'A node with this id exists.')
    ensure_pool(db, actor.org_id, pool)
    token = 'enroll_' + secrets.token_urlsafe(24)
    node = Node(id=node_id, org_id=actor.org_id, owner_member_id=owner_member_id, name=name, kind=kind, provenance='real',
                lifecycle='requested', pool=pool, site=site, token_digest=sha(token), owner_limits=owner_limits or {})
    db.add(node)
    audit_chain.append(db, actor.org_id, actor, 'node.enrollment', 'node', node_id, pool=pool, kind=kind)
    return node, token


def create_simulated_node(db, actor, node_id, pool, catalog_id, count=1, site='twin', sharing='whole', mig_layout=None, owner_member_id=None):
    """A KWOK-style simulated node: ready immediately, GPUs from the catalogue, telemetry from the twin's models."""
    spec = catalog.gpus().get(catalog_id)
    if not spec:
        raise InventoryError(400, f'Unknown GPU model {catalog_id}.')
    if db.get(Node, node_id):
        raise InventoryError(409, 'A node with this id exists.')
    if not 1 <= count <= 16:
        raise InventoryError(400, 'A node holds 1 to 16 GPUs.')
    ensure_pool(db, actor.org_id, pool, provenance='simulated')
    node = Node(id=node_id, org_id=actor.org_id, owner_member_id=owner_member_id, name=node_id, kind='simulated', provenance='simulated',
                lifecycle='ready', pool=pool, site=site, labels={'run.ai/simulated-gpu-node-pool': pool, 'kwok.x-k8s.io/node': 'fake'},
                last_seen=time.time(), os='simulated', driver_version='simulated', cpu_cores=8 * count, ram_gb=64.0 * count)
    db.add(node)
    db.flush()
    for i in range(count):
        db.add(Gpu(id=f'{node_id}:{i}', node_id=node_id, index=i, model=spec['name'], catalog_id=catalog_id, vram_mib=int(spec['vram_gb'] * 1024),
                   compute_capability=str(spec.get('cc', '')), sharing=sharing, mig_layout=list(mig_layout or []),
                   perf_factor=catalog.estimated_perf_factor(catalog_id), rep_alpha=20.0, rep_beta=1.0))
    audit_chain.append(db, actor.org_id, actor, 'node.simulated', 'node', node_id, pool=pool, gpu=catalog_id, count=count)
    db.flush()
    return node


def enroll(db, token, inventory, public_key=None, agent_version=None):
    """Agent step: exchange the enrollment token for a node token and register the GPUs it found."""
    node = db.scalar(select(Node).where(Node.token_digest == sha(token)))
    if not node or node.lifecycle != 'requested':
        raise InventoryError(401, 'Enrollment token is not valid or was already used.')
    node_token = 'node_' + secrets.token_urlsafe(32)
    node.token_digest, node.public_key, node.agent_version = sha(node_token), public_key, agent_version
    node.lifecycle = 'burn-in'
    update_inventory(db, node, inventory)
    audit_chain.append(db, node.org_id, f'agent:{node.id}', 'node.enrolled', 'node', node.id, gpus=len(inventory.get('gpus', [])))
    return node, node_token


def node_for_token(db, raw):
    if not raw:
        return None
    node = db.scalar(select(Node).where(Node.token_digest == sha(raw)))
    return node if node and node.lifecycle not in ('requested', 'retired') else None


def update_inventory(db, node, inventory):
    mix_limit = inventory.get('guarded_mix')
    node.labels = {**node.labels, 'guarded_mix': mix_limit if type(mix_limit) in (float,int) and 0 < mix_limit < 100 else None}
    limit = inventory.get('guarded_embeddings')
    node.labels = {**node.labels, 'guarded_embeddings': limit if type(limit) in (float, int) and 0 < limit < 100 else None}
    node.labels = {**node.labels, 'private_files': inventory.get('private_files') is True}
    if inventory.get('fraction_mode') == 'memory-limit + time-slicing':
        node.labels = {**node.labels, 'fraction_mode': inventory['fraction_mode']}
    node.os = (inventory.get('os') or '')[:80] or node.os
    node.driver_version = inventory.get('driver_version') or node.driver_version
    node.cuda_version = inventory.get('cuda_version') or node.cuda_version
    node.cpu_cores = int(inventory.get('cpu_cores') or node.cpu_cores or 0)
    node.ram_gb = float(inventory.get('ram_gb') or node.ram_gb or 0)
    seen = set()
    for item in inventory.get('gpus', []):
        index = int(item['index'])
        gid = f'{node.id}:{index}'
        seen.add(gid)
        gpu = db.get(Gpu, gid)
        catalog_id = item.get('catalog_id') or catalog.match(item.get('name', ''))
        if not gpu:
            gpu = Gpu(id=gid, node_id=node.id, index=index, model=item.get('name', 'Unknown GPU')[:80],
                      perf_factor=catalog.estimated_perf_factor(catalog_id))
            db.add(gpu)
        gpu.uuid = item.get('uuid') or gpu.uuid
        gpu.model = item.get('name', gpu.model)[:80]
        gpu.catalog_id = catalog_id
        gpu.vram_mib = int(item.get('memory_mib') or gpu.vram_mib or 0)
        gpu.compute_capability = item.get('compute_capability') or gpu.compute_capability
        if item.get('mig_layout') is not None and gpu.catalog_id in catalog.MIG:
            gpu.sharing, gpu.mig_layout = 'mig', list(item['mig_layout'])
    db.flush()
    return seen


def transition(db, actor, node_id, target, reason=''):
    node = db.get(Node, node_id)
    if not node or node.org_id != actor.org_id:
        raise InventoryError(404, 'Node not found.')
    if target not in MOVES.get(node.lifecycle, set()):
        raise InventoryError(409, f'A node cannot move from {node.lifecycle} to {target}.')
    if target in ('maintenance', 'retired') and running_on(db, node.id):
        raise InventoryError(409, 'Drain the node first: workloads are still running on it.')
    before, node.lifecycle = node.lifecycle, target
    audit_chain.append(db, node.org_id, actor, f'node.{target}', 'node', node.id, previous=before, reason=reason)
    return node


def move_node(db, actor, node_id, pool):
    """Put a node in another pool. Its running work was admitted for the old pool, so the node must be idle."""
    node = db.get(Node, node_id)
    if not node or node.org_id != actor.org_id:
        raise InventoryError(404, 'Node not found.')
    if running_on(db, node.id):
        raise InventoryError(409, f'Node {node.id} has running work. Drain it first, or wait until its work has finished.')
    before, node.pool = node.pool, pool
    audit_chain.append(db, node.org_id, actor, 'node.pool', 'node', node.id, previous=before, pool=pool)
    return node


def running_on(db, node_id):
    rows = db.scalars(select(Workload).where(Workload.status.in_(ACTIVE)))
    return [w for w in rows if any(p.get('node_id') == node_id for p in (w.placement or []))]


def set_sharing(db, actor, gpu_id, mode, mig_layout=None):
    gpu = db.get(Gpu, gpu_id)
    if not gpu:
        raise InventoryError(404, 'GPU not found.')
    node = db.get(Node, gpu.node_id)
    if node.org_id != actor.org_id:
        raise InventoryError(404, 'GPU not found.')
    if mode not in SHARING:
        raise InventoryError(400, f'Sharing mode must be one of {", ".join(SHARING)}.')
    if any(p.get('gpu_id') == gpu_id for w in running_on(db, node.id) for p in w.placement):
        raise InventoryError(409, f'GPU {gpu_id} has running work. Changing its layout needs an idle GPU: drain the node first, or wait for its workloads.')
    if mode == 'mig':
        if gpu.catalog_id not in catalog.MIG:
            raise InventoryError(400, f'{gpu.model} does not support MIG. MIG needs an A100 or H100 class GPU.')
        layout = []
        for name in mig_layout or []:
            start = catalog.place_mig(gpu.catalog_id, layout, name) if name in catalog.MIG[gpu.catalog_id] else None
            if start is None:
                raise InventoryError(400, f'Profile {name} does not fit after {", ".join(n for n, _ in layout) or "nothing"}.')
            layout.append((name, start))
        gpu.mig_layout = [n for n, _ in layout]
    else:
        gpu.mig_layout = []
    before, gpu.sharing = gpu.sharing, mode
    audit_chain.append(db, node.org_id, actor, 'gpu.sharing', 'gpu', gpu.id, previous=before, mode=mode, mig=gpu.mig_layout)
    return gpu


def node_state(node, now=None):
    now = now or time.time()
    if node.lifecycle in ('requested', 'retired', 'maintenance', 'burn-in'):
        return node.lifecycle
    if node.kind != 'simulated' and now - (node.last_seen or 0) > OFFLINE_AFTER:
        return 'offline'
    if node.reclaimed:
        return 'reclaimed'
    return node.lifecycle


def schedulable(node, gpu, now=None):
    return node_state(node, now) == 'ready' and gpu.health != 'failed'


def gpu_claims(db):
    """Sybil check: physical GPUs (NVIDIA UUID) claimed by more than one node, in any organisation.

    Returns {gpu_id: claim} for every GPU row whose UUID is also reported elsewhere. The earliest-enrolled claim keeps
    working; every later claim is `blocked` from scheduling and from grant capacity until an operator retires the
    duplicate node. First-come rather than block-all, so nobody can take an honest machine offline by copying its UUID.
    Retired nodes no longer claim their GPUs; simulated GPUs carry no UUID."""
    rows = db.execute(select(Gpu.id, Gpu.uuid, Node.id, Node.org_id, Node.created_at).join(Node, Gpu.node_id == Node.id)
                      .where(Gpu.uuid.is_not(None), Gpu.uuid != '', Node.lifecycle != 'retired')).all()
    by_uuid = {}
    for gpu_id, uuid, node_id, org_id, created_at in rows:
        by_uuid.setdefault(uuid, []).append((created_at or 0.0, gpu_id, node_id, org_id))
    claims = {}
    for uuid, group in by_uuid.items():
        if len(group) < 2:
            continue
        group.sort()
        first = group[0]
        for created_at, gpu_id, node_id, org_id in group:
            claims[gpu_id] = {'uuid': uuid, 'node_id': node_id, 'org_id': org_id, 'blocked': gpu_id != first[1],
                              'first_in_org': first[3] == org_id,
                              'same_org_nodes': sorted(n for _, g, n, o in group if o == org_id and g != gpu_id),
                              'other_org_claims': sum(1 for *_, o in group if o != org_id)}
    return claims


def blocked_gpus(db):
    return {gpu_id for gpu_id, claim in gpu_claims(db).items() if claim['blocked']}


def sybil_reason(claim):
    if not claim or not claim['blocked']:
        return None
    where = 'another node in this organisation' if claim['first_in_org'] else 'a node in another organisation'
    return (f'Blocked: GPU {claim["uuid"]} was registered earlier by {where}. One physical GPU can only be offered once; '
            'retire the duplicate node, or ask an administrator to retire the other one if this is the real machine.')


# ---------------------------------------------------------------- telemetry ingestion

def ingest(db, node, samples, now=None):
    """Store 1 Hz samples in the hub; write 10-second aggregates; update each GPU's latest metrics."""
    now = now or time.time()
    gpus = {g.index: g for g in db.scalars(select(Gpu).where(Gpu.node_id == node.id))}
    running = {}
    for w in running_on(db, node.id):
        for p in w.placement:
            running[p.get('gpu_id')] = w.id
    for sample in samples or []:
        gpu = gpus.get(int(sample.get('index', 0)))
        if not gpu:
            continue
        at = float(sample.get('at') or now) - (node.clock_offset_s or 0)
        metrics = {k: v for k, v in sample.items() if k not in ('index', 'at')}
        HUB.add(gpu.id, at, metrics)
        gpu.last_metrics = {**metrics, 'at': at}
    for gpu in gpus.values():
        window_end = now - (now % 10)
        rows = HUB.drain(gpu.id, window_end)
        if rows:
            buckets = {}
            for at, m in rows:
                buckets.setdefault(at - (at % 10), []).append((at, m))
            for start, items in buckets.items():
                db.add(TelemetrySample(gpu_id=gpu.id, node_id=node.id, workload_id=running.get(gpu.id), at=start,
                                       metrics=aggregate(items)))


def history(db, gpu_id, since):
    return [{'at': s.at, **s.metrics} for s in db.scalars(select(TelemetrySample).where(TelemetrySample.gpu_id == gpu_id, TelemetrySample.at >= since)
                                                         .order_by(TelemetrySample.at))]


def workload_samples(db, workload_id, since=0.0, until=None):
    stmt = select(TelemetrySample).where(TelemetrySample.workload_id == workload_id, TelemetrySample.at >= since)
    if until is not None:
        stmt = stmt.where(TelemetrySample.at < until)
    return list(db.scalars(stmt.order_by(TelemetrySample.at)))


# ---------------------------------------------------------------- views

STALE_S = 30  # a reading older than this is not shown as the GPU's current state


def gpu_view(gpu, live=True, claims=None, now=None):
    latest = HUB.latest(gpu.id) if live else None
    metrics = latest[1] if latest else (gpu.last_metrics or {})
    at = latest[0] if latest else (gpu.last_metrics or {}).get('at')
    if live and metrics and (at is None or (now or time.time()) - at > STALE_S):
        metrics = {}  # e.g. an agent that stopped reporting: an old busy reading must not look current
    return {'id': gpu.id, 'index': gpu.index, 'model': gpu.model, 'catalog_id': gpu.catalog_id, 'uuid': gpu.uuid,
            'vram_mib': gpu.vram_mib, 'compute_capability': gpu.compute_capability, 'sharing': gpu.sharing,
            'mig_layout': gpu.mig_layout, 'health': gpu.health, 'perf_factor': gpu.perf_factor,
            'perf_source': 'measured' if gpu.passport.get('measured') else 'estimated',
            'reputation': round(gpu.rep_alpha / (gpu.rep_alpha + gpu.rep_beta), 3), 'passport': gpu.passport,
            'metrics': metrics, 'metrics_at': at,
            'sybil': sybil_reason((claims or {}).get(gpu.id))}


def node_view(db, node, now=None, with_gpus=True, claims=None):
    if with_gpus and claims is None:
        claims = gpu_claims(db)
    gpus = list(db.scalars(select(Gpu).where(Gpu.node_id == node.id).order_by(Gpu.index))) if with_gpus else []
    return {'id': node.id, 'name': node.name, 'kind': node.kind, 'provenance': node.provenance, 'lifecycle': node.lifecycle,
            'state': node_state(node, now), 'pool': node.pool, 'site': node.site, 'os': node.os, 'driver_version': node.driver_version,
            'cuda_version': node.cuda_version, 'cpu_cores': node.cpu_cores, 'ram_gb': node.ram_gb, 'labels': node.labels,
            'owner_member_id': node.owner_member_id, 'owner_limits': node.owner_limits, 'last_seen': node.last_seen,
            'rtt_ms': node.rtt_ms, 'clock_offset_s': node.clock_offset_s, 'agent_version': node.agent_version,
            'reclaimed': node.reclaimed, 'gpus': [gpu_view(g, claims=claims) for g in gpus]}


def fleet(db, org_id, now=None):
    now = now or time.time()
    nodes = list(db.scalars(select(Node).where(Node.org_id == org_id).order_by(Node.pool, Node.id)))
    claims = gpu_claims(db)
    return [node_view(db, n, now, claims=claims) for n in nodes]
