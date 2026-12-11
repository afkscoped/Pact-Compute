"""Workload traces for the digital twin.

openb  Alibaba GPU-sharing cluster trace (open-sourced with "Beware of Fragmentation", USENIX ATC 2023): 1,213 GPU
       nodes, 8,152 pods with fractional GPU requests (gpu_milli), QoS classes and creation/deletion times. Bundled
       in PACT-Compute-data-preflight (hash-checked by the manifest). The anonymised models G2/G3 are mapped to a
       V100-32GB-class stand-in; that mapping is an assumption, stated in every result.
synthetic  Poisson arrivals with a diurnal cycle, lognormal (heavy-tailed) durations, mostly single-GPU jobs with a
       share of fractional requests, the qualitative shape reported for production DL clusters (Philly, Helios).
       Parameters are illustrative, not fitted.
"""
import csv
import math
import random
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5] / 'PACT-Compute-data-preflight'
MODEL_MAP = {'P100': 'v100-16', 'V100M16': 'v100-16', 'V100M32': 'v100-32', 'T4': 'tesla-t4', 'A10': 'rtx-a6000', 'G2': 'v100-32', 'G3': 'v100-32'}
QOS_KIND = {'LS': 'inference', 'BE': 'batch', 'Burstable': 'train', 'Guaranteed': 'train'}


@dataclass
class TraceJob:
    id: str
    arrival: float
    duration: float
    profile: str
    count: int
    kind: str
    tenant: int


@dataclass
class TraceNode:
    id: str
    catalog_id: str
    gpus: int
    source_model: str


def _root(path=None):
    return Path(path) if path else ROOT


def openb_nodes(path=None):
    with open(_root(path) / 'openb_node_list_gpu_node.csv', newline='') as handle:
        return [TraceNode(r['sn'], MODEL_MAP.get(r['model'], 'v100-32'), int(r['gpu']), r['model']) for r in csv.DictReader(handle) if int(r['gpu']) > 0]


def openb_jobs(path=None, file='openb_pod_list_default.csv'):
    rows = []
    with open(_root(path) / file, newline='') as handle:
        for r in csv.DictReader(handle):
            gpus, milli = int(r['num_gpu']), int(r['gpu_milli'])
            if gpus == 0:
                continue
            created, deleted = float(r['creation_time']), float(r['deletion_time'])
            if gpus == 1 and milli < 1000:
                share = max(0.05, round(milli / 1000 / 0.05) * 0.05)
                profile = 'whole' if share >= 1 else f'fraction-{share:.2f}'
            else:
                profile = 'whole'
            rows.append(TraceJob(r['name'], created, max(30.0, deleted - created), profile, gpus, QOS_KIND.get(r['qos'], 'batch'),
                                 sum(map(ord, r['name'])) % 997))
    return rows


def sample_openb(nodes_wanted, hours, seed=7, path=None, load=0.85):
    """Replay of the openb trace on a stratified node sample.

    The trace is a 149-day snapshot of ~8k pods on 1,213 nodes, far too sparse in time to thin per window. As in the
    trace's own paper, pods are replayed in creation order: a contiguous block (random start, seeded) keeps its real
    GPU counts, fractional requests, QoS classes and durations, and only the arrival times are compressed linearly
    so the offered load is `load` of the sampled capacity over the window."""
    rng = random.Random(seed)
    nodes = openb_nodes(path)
    by_model = {}
    for n in nodes:
        by_model.setdefault(n.source_model, []).append(n)
    chosen = []
    for model, group in sorted(by_model.items()):
        k = max(1, round(nodes_wanted * len(group) / len(nodes)))
        chosen += rng.sample(group, min(k, len(group)))
    rng.shuffle(chosen)
    chosen = chosen[:max(nodes_wanted, 1)]
    capacity = sum(n.gpus for n in chosen)
    biggest = max(n.gpus for n in chosen)
    pods = sorted((j for j in openb_jobs(path) if j.count <= biggest), key=lambda j: j.arrival)
    window = hours * 3600

    def demand(j):  # GPU-seconds offered inside the window
        units = (float(j.profile.split('-')[1]) if j.profile.startswith('fraction') else 1.0) * j.count
        return units * min(j.duration, window)

    target = load * capacity * window
    first = rng.randrange(len(pods))
    period = pods[-1].arrival - pods[0].arrival + 1.0  # a block that runs past the last pod wraps to the first
    block, offered, i = [], 0.0, first
    while offered < target and len(block) < len(pods):
        j = pods[i % len(pods)]
        block.append((j, j.arrival + (i // len(pods)) * period))
        offered += demand(j) / 2  # arrivals are spread over the window, so a job is in the window about half as long
        i += 1
    origin = block[0][1] if block else 0.0
    span = max(1.0, (block[-1][1] - origin) if block else 1.0)
    jobs = [TraceJob(j.id, (at - origin) / span * window * 0.95, j.duration, j.profile, j.count, j.kind, j.tenant) for j, at in block]
    block = [j for j, _ in block]
    return chosen, jobs, {'trace': 'Alibaba openb (ATC 2023 GPU-sharing trace), replayed in creation order',
                          'pods_replayed': len(jobs), 'first_pod': block[0].id if block else None,
                          'arrivals': f'compressed linearly to offer {load:.0%} of sampled capacity over {hours:g} h',
                          'kept_from_trace': ['gpu count', 'fractional gpu request', 'qos class', 'duration'],
                          'model_mapping': MODEL_MAP, 'sampled_nodes': len(chosen), 'sampled_gpus': capacity}


def synthetic(nodes_wanted, hours, seed=7, catalog_id='a100-80-pcie', gpus_per_node=8, load=0.85):
    """Synthetic DL-cluster workload sized to offer roughly `load` of capacity."""
    nodes = [TraceNode(f'syn-{i:03d}', catalog_id, gpus_per_node, 'synthetic') for i in range(nodes_wanted)]
    jobs = synthetic_jobs(nodes_wanted * gpus_per_node, hours, seed, load, max_count=gpus_per_node)
    return nodes, jobs, {'trace': 'synthetic (Poisson, diurnal, lognormal durations)', 'offered_load': load, 'window_hours': hours}


def synthetic_jobs(capacity, hours, seed=7, load=0.85, max_count=8):
    rng = random.Random(seed)
    sizes = [(s, p) for s, p in [(1, 0.72), (2, 0.08), (4, 0.08), (8, 0.06), (0.5, 0.04), (0.25, 0.02)] if s <= max_count]
    norm = sum(p for _, p in sizes)
    sizes = [(s, p / norm) for s, p in sizes]
    mean_units = sum(s * p for s, p in sizes)
    mu, sigma = math.log(1800), 1.6  # median 30 min, heavy tail
    mean_duration = math.exp(mu + sigma ** 2 / 2)
    rate = load * capacity / (mean_units * mean_duration)  # jobs per second (Little's law)
    jobs, t, i = [], 0.0, 0
    while t < hours * 3600:
        diurnal = 1 + 0.5 * math.sin(2 * math.pi * (t / 86400 - 0.25))
        t += rng.expovariate(rate * diurnal)
        r, acc = rng.random(), 0.0
        for size, p in sizes:
            acc += p
            if r <= acc:
                break
        if size < 1:
            profile, count = f'fraction-{size:.2f}', 1
        else:
            profile, count = 'whole', int(size)
        kind = rng.choices(['batch', 'train', 'inference', 'interactive'], [0.35, 0.4, 0.15, 0.1])[0]
        duration = min(7 * 86400, max(60.0, rng.lognormvariate(mu, sigma)))
        jobs.append(TraceJob(f'syn-job-{i}', t, duration, profile, count, kind, rng.randrange(997)))
        i += 1
    return jobs


def carbon_series(path=None):
    """Half-hourly GB carbon intensity (gCO2/kWh, NESO), used cyclically by simulated time."""
    import json
    try:
        data = json.loads((_root(path) / 'neso_gb_2025-10-01_to_2025-10-29.json').read_text())['data']
    except (OSError, ValueError, KeyError):
        return [200.0]
    return [float(r['intensity'].get('actual') or r['intensity']['forecast']) for r in data if r.get('intensity')]
