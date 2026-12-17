"""Verified compute: evidence that allocated GPU time did real work on a real GPU.

Layers (see the redesign plan, section 6.1):
  L1 hardware passport   measured benchmark compared with the catalogue specification
  L2 timed challenge     "proof of GPU possession": a Merkle-committed integer GEMM that must be committed within a
                         deadline a CPU cannot meet, then spot-checked row by row (Freivalds-style, cheap for the server)
  L3 physics check       power, clocks, utilisation, energy counter and memory must agree with each other
  L4 fingerprint         telemetry time series classified and compared with the declared workload kind
  L5 progress receipts   hash-chained, agent-signed (Ed25519) progress records
  L6 spot re-execution   a sampled batch re-run elsewhere; sampling rate falls as reputation grows (Proof of Sampling)
Each 10-second metering interval gets a status: verified, unverified (no evidence), suspect or failed. Only
verified intervals are charged; the rest are held as disputes for an operator.

Challenge matrices hold integers in [-2, 2], so every product and sum is exact in FP32 (|C| <= 4n < 2^24): the GPU
result and the server's integer recomputation must match bit for bit, with no floating-point tolerance.
"""
import hashlib
import json
import math
import secrets
import statistics

import numpy as np

from . import catalog

MASK = 0xFFFFFFFF
K1, K2, K3 = 0x9E3779B1, 0x85EBCA77, 0xC2B2AE3D
ROWS_CHECKED = 8


def embedding_evidence(result, params):
    """Validate a signed result against the requested shape and input domain."""
    import re
    import json
    import hashlib
    if not isinstance(result, dict) or not isinstance(result.get('manifest'), dict):
        return False
    m = result['manifest']
    rows = params.get('images')
    if (type(rows) is not int or rows <= 0 or type(result.get('rows')) is not int
            or result['rows'] != rows or type(result.get('seed')) is not int or result['seed'] != params.get('seed')
            or m.get('version') != 1 or m.get('template') != 'embeddings' or m.get('precision') != 'fp16'
            or m.get('preprocessing') != 'synthetic-f32-chw-224-v1'
            or m.get('row_start') != params.get('row_start', 0) or m.get('batch') != params.get('batch_size')
            or not all(isinstance(h, str) and re.fullmatch('[a-f0-9]{64}', h)
                       for h in (m.get('model'), m.get('inputs'), result.get('output_sha256')))):
        return False
    values = result.get('summary')
    if (not isinstance(values, list) or len(values) != min(rows,64) + min(rows-1,8)
            or compare_results(result, result)['status'] == 'incomplete'):
        return False
    encoded = json.dumps([round(float(x), 6) for x in values], separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest() == result.get('digest')


def compare_results(a, b, rel_tol=1e-3, abs_tol=1e-12):
    """Compare signed summaries; a matching claimed digest never overrides different numbers."""
    try:
        av, bv = a['summary'], b['summary']
        for field in ('rows', 'seed', 'size', 'dtype', 'manifest'):
            if field in a or field in b:
                if a.get(field) is None or a.get(field) != b.get(field):
                    return {'status': 'incomplete', 'reason': f'Incompatible replay {field}.'}
        if 'rows' in a and (type(a['rows']) is not int or a['rows'] <= 0):
            return {'status': 'incomplete', 'reason': 'Invalid row count.'}
        if not av or len(av) != len(bv) or len(av) > 1024:
            return {'status': 'incomplete'}
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in [*av, *bv]):
            return {'status': 'incomplete'}
        diffs = [abs(x - y) for x, y in zip(av, bv)]
        relative = max(d / max(abs(x), abs(y), abs_tol) for d, x, y in zip(diffs, av, bv))
        equal = all(math.isclose(x, y, rel_tol=rel_tol, abs_tol=abs_tol) for x, y in zip(av, bv))
        if equal and ('output_sha256' in a or 'output_sha256' in b):
            if not a.get('output_sha256') or a['output_sha256'] != b.get('output_sha256'):
                return {'status': 'incomplete', 'reason': 'Summaries agree but full artifact digests differ or are missing. Review numerical output.'}
        identical = av == bv and bool(a.get('digest')) and a.get('digest') == b.get('digest')
        return {'status': 'identical' if identical else 'equivalent' if equal else 'mismatch',
                'rel_diff': relative, 'abs_diff': max(diffs), 'rel_tol': rel_tol, 'abs_tol': abs_tol}
    except (TypeError, KeyError, ValueError, OverflowError):
        return {'status': 'incomplete'}


# ---------------------------------------------------------------- L2: timed GEMM challenge

def _mix(x, seed):
    """32-bit integer hash used to generate challenge matrices. Identical in numpy (server) and torch (agent)."""
    x = (x * K1 + seed) & MASK
    x ^= x >> 15
    x = (x * K2) & MASK
    x ^= x >> 13
    x = (x * K3) & MASK
    x ^= x >> 16
    return x


def seed_int(seed_hex):
    return int(seed_hex[:8], 16)


def matrix_rows(seed_hex, n, which, rows):
    """Rows of challenge matrix A (which=0) or B (which=1) as int64, values in [-2, 2]."""
    s = (seed_int(seed_hex) + which * 0x632BE5AB) & MASK
    r = np.asarray(rows, dtype=np.int64)[:, None]
    c = np.arange(n, dtype=np.int64)[None, :]
    return (_mix(r * n + c, s) % 5) - 2


def matrix(seed_hex, n, which):
    return matrix_rows(seed_hex, n, which, range(n))


def row_hash(values):
    """Hash of one result row as little-endian float32 (exact integers)."""
    return hashlib.sha256(np.asarray(values, dtype='<f4').tobytes()).digest()


def merkle_levels(leaves):
    levels = [list(leaves)]
    while len(levels[-1]) > 1:
        cur = levels[-1]
        if len(cur) % 2:
            cur = cur + [cur[-1]]
        levels.append([hashlib.sha256(cur[i] + cur[i + 1]).digest() for i in range(0, len(cur), 2)])
    return levels


def merkle_proof(levels, index):
    proof = []
    for level in levels[:-1]:
        level = level + [level[-1]] if len(level) % 2 else level
        sibling = index ^ 1
        proof.append(level[sibling].hex())
        index //= 2
    return proof


def merkle_verify(leaf, index, proof, root_hex):
    node = leaf
    for sibling_hex in proof:
        sibling = bytes.fromhex(sibling_hex)
        node = hashlib.sha256(node + sibling).digest() if index % 2 == 0 else hashlib.sha256(sibling + node).digest()
        index //= 2
    return node.hex() == root_hex


def solve_cpu(seed_hex, n):
    """Reference solver (CPU, numpy). Used in tests and by an agent with no GPU, which should then miss the deadline."""
    a = matrix(seed_hex, n, 0).astype(np.float32)
    b = matrix(seed_hex, n, 1).astype(np.float32)
    c = a @ b
    levels = merkle_levels([row_hash(row) for row in c])
    return c, levels


def challenge_size(catalog_id, vram_mib):
    """Matrix size so the GEMM takes roughly 30-60 ms on the claimed GPU class, bounded by its memory."""
    spec = catalog.gpus().get(catalog_id) or {'fp32_tflops': 10.0}
    flops = spec['fp32_tflops'] * 1e12 * 0.5  # sustained fraction of peak
    n = int((0.04 * flops / 2) ** (1 / 3))
    n = max(1024, min(8192, n - n % 256))
    while vram_mib and 3 * n * n * 4 > vram_mib * 1024 * 1024 * 0.5 and n > 1024:
        n -= 512
    return n


def deadline_ms(catalog_id, n, rtt_ms=0.0):
    """Generous for a real GPU of the claimed class (x4 the modelled GEMM time plus generation, hashing and
    transfer overhead), far below what a CPU needs for the same work."""
    spec = catalog.gpus().get(catalog_id) or {'fp32_tflops': 10.0}
    gemm = 2 * n ** 3 / (spec['fp32_tflops'] * 1e12 * 0.5) * 1000
    overhead = 150 + n * n * 3e-5  # generation on the GPU, row hashing of n rows, copying back
    return round(4 * gemm + overhead + 2 * (rtt_ms or 0), 1)


def cpu_time_estimate_ms(n, cpu_gflops=150.0):
    return 2 * n ** 3 / (cpu_gflops * 1e9) * 1000


def new_challenge(catalog_id, vram_mib, rtt_ms=0.0):
    n = challenge_size(catalog_id, vram_mib)
    return {'seed': secrets.token_hex(16), 'size': n, 'deadline_ms': deadline_ms(catalog_id, n, rtt_ms)}


def pick_rows(n, k=ROWS_CHECKED):
    return sorted(secrets.SystemRandom().sample(range(n), min(k, n)))


def check_reveal(seed_hex, n, root_hex, rows, reveals):
    """reveals: [{'row': i, 'values': [...n ints], 'proof': [...hex]}]. Recompute each requested row exactly."""
    by_row = {r['row']: r for r in reveals}
    if set(by_row) != set(rows):
        return False, 'The agent did not return exactly the requested rows.'
    a = matrix_rows(seed_hex, n, 0, rows)
    b = matrix(seed_hex, n, 1)
    expected = a @ b  # int64, exact
    for pos, i in enumerate(rows):
        values = np.asarray(by_row[i]['values'], dtype=np.float64)
        if values.shape != (n,) or not np.array_equal(values, expected[pos].astype(np.float64)):
            return False, f'Row {i} is not the product of the challenge matrices.'
        if not merkle_verify(row_hash(values), i, by_row[i]['proof'], root_hex):
            return False, f'Row {i} does not match the committed Merkle root.'
    return True, f'{len(rows)} random rows of a {n}x{n} product match the commitment.'


THERMAL_FLAGS = ('hw_slowdown', 'hw_thermal_slowdown', 'sw_thermal_slowdown', 'hw_power_brake')


def thermal_excuse(metrics):
    """A late challenge answer from a GPU that was slowing itself down to stay cool says nothing about honesty.
    Such a challenge is inconclusive: no reputation change either way, and the GPU is challenged again later."""
    flags = [f for f in ((metrics or {}).get('throttle') or []) if f in THERMAL_FLAGS]
    if flags:
        return f'The GPU was slowing itself down to stay cool ({", ".join(flags)}), so this late answer is inconclusive, not a failure.'
    return None


# ---------------------------------------------------------------- L1: passport

def passport_check(catalog_id, measured):
    """measured: {'fp32_tflops': x, 'mem_bandwidth_gbs': y, 'name': ...}. Compare with the specification.
    Laptop GPUs vary with the OEM power limit, so the tolerance is wide; a much lower class is still flagged."""
    spec = catalog.gpus().get(catalog_id)
    if not spec:
        return {'status': 'unknown', 'detail': 'GPU model is not in the catalogue.'}
    ratios = {}
    if measured.get('fp32_tflops'):
        ratios['fp32'] = measured['fp32_tflops'] / spec['fp32_tflops']
    if measured.get('mem_bandwidth_gbs'):
        ratios['bandwidth'] = measured['mem_bandwidth_gbs'] / spec['bandwidth_gbs']
    if not ratios:
        return {'status': 'unknown', 'detail': 'No benchmark results.'}
    worst = min(ratios.values())
    status = 'ok' if worst >= 0.35 else 'mismatch'
    detail = ', '.join(f'{k} {v:.0%} of spec' for k, v in ratios.items())
    if status == 'mismatch':
        detail += f'. Far below a {spec["name"]}: the device may not be what it claims.'
    ref = catalog.gpus()[catalog.REFERENCE_GPU]
    factor = measured['fp32_tflops'] / (ref['fp32_tflops'] * 0.55) if measured.get('fp32_tflops') else None
    if measured.get('thermal_throttling') is True and status == 'mismatch':
        status = 'retest'
        factor = None
        detail = 'Thermal slowdown during measurement. Cool the GPU and repeat the passport.'
    return {'status': status, 'detail': detail, 'ratios': {k: round(v, 3) for k, v in ratios.items()},
            'perf_factor': round(factor, 3) if factor else None}


# ---------------------------------------------------------------- L3: physics consistency

def physics_check(samples, spec=None, declared_util=True):
    """samples: list of metric dicts (1 Hz or 10 s aggregates) for one GPU while a workload ran.
    Returns {'status': ok|suspect|unknown, 'findings': [...]}."""
    usable = [s for s in samples if s.get('power_w') is not None and s.get('util') is not None]
    if len(usable) < 3:
        return {'status': 'unknown', 'findings': ['Not enough telemetry to judge.']}
    tdp = (spec or {}).get('power_w') or max(s['power_w'] for s in usable) or 1
    # Idle reference: the board's idle draw from its spec (about 12% of TDP when not listed), lowered by any samples
    # that really were idle. Never the minimum of a busy window: a GPU busy for the whole window would then look
    # idle at its own steady power and ordinary sensor noise would be flagged.
    quiet = [s['power_w'] for s in usable if s['util'] < 5]
    candidates = ([(spec or {}).get('idle_w') or 0.12 * tdp] if (spec or {}).get('power_w') else []) + ([min(quiet)] if quiet else [])
    idle = min(candidates) if candidates else None
    findings = []
    if idle is not None and tdp - idle > 15:
        busy_no_power = [s for s in usable if s['util'] >= 60 and s['power_w'] < idle + 0.08 * (tdp - idle)]
        if len(busy_no_power) > len(usable) * 0.5:
            findings.append('Reported utilisation is high but board power stays at idle level.')
    power_no_work = [s for s in usable if s['util'] < 5 and s['power_w'] > 0.6 * tdp]
    if len(power_no_work) > len(usable) * 0.3:
        findings.append('Board power is high while reported utilisation is near zero (a known signature of hidden work such as mining).')
    clocks = [s for s in usable if s.get('sm_clock_mhz') is not None]
    if clocks and sum(1 for s in clocks if s['util'] >= 60 and s['sm_clock_mhz'] < 300) > len(clocks) * 0.5:
        findings.append('SM clock is near idle while utilisation is reported high.')
    keys = ('util', 'power_w', 'temp_c', 'mem_used_mib')
    rows = [tuple(round(float(s.get(k) or 0), 2) for k in keys) for s in usable]
    if len(rows) >= 8 and len(set(rows)) == 1:
        findings.append('Telemetry is perfectly constant, which real sensors never are (possible replay or fabrication).')
    elif len(rows) >= 16 and _periodic_copy(rows):
        findings.append('Telemetry repeats an earlier segment exactly (possible replay).')
    energies = [(s.get('at'), s.get('energy_mj')) for s in usable if s.get('energy_mj') is not None and s.get('at') is not None]
    if len(energies) >= 3:
        if any(b[1] < a[1] for a, b in zip(energies, energies[1:])):
            findings.append('The energy counter went backwards.')
        else:
            dt = energies[-1][0] - energies[0][0]
            if dt > 5:
                counter_w = (energies[-1][1] - energies[0][1]) / 1000 / dt
                mean_w = statistics.fmean(s['power_w'] for s in usable)
                if mean_w > 5 and abs(counter_w - mean_w) / mean_w > 0.35:
                    findings.append(f'Energy counter implies {counter_w:.0f} W but power readings average {mean_w:.0f} W.')
    return {'status': 'suspect' if findings else 'ok', 'findings': findings or ['Power, clocks, utilisation and energy are consistent.']}


def physics_multi(groups, process_result=None):
    """Physics for a workload on several GPUs. groups: {gpu_id: (samples, spec)}. Each GPU is judged on its own
    series (counters, idle levels and noise are per board), then combined: suspect if any GPU is suspect."""
    processes = (process_result or {}).get('gpus', {})
    results = {gid: ({'status': 'unknown', 'findings': ['Shared GPU: device telemetry includes other processes.']}
                     if processes.get(gid, {}).get('shared_gpu') else physics_check(samples, spec))
               for gid, (samples, spec) in groups.items() if samples}
    if not results:
        return None
    if len(results) == 1:
        return next(iter(results.values()))
    suspect = {gid: r for gid, r in results.items() if r['status'] == 'suspect'}
    status = 'suspect' if suspect else 'ok' if any(r['status'] == 'ok' for r in results.values()) else 'unknown'
    findings = [f'{gid}: {f}' for gid, r in suspect.items() for f in r['findings']] or \
        [f'{len(results)} GPUs checked separately: ' + ('power, clocks, utilisation and energy are consistent.' if status == 'ok' else 'not enough telemetry to judge.')]
    return {'status': status, 'findings': findings, 'gpus': {gid: r['status'] for gid, r in results.items()}}


def _periodic_copy(rows):
    n = len(rows)
    for period in range(4, n // 2 + 1):
        if all(rows[i] == rows[i - period] for i in range(period, n)):
            return True
    return False


# ---------------------------------------------------------------- L4: workload fingerprint

OLD_CENTROIDS = {  # hand-set before calibration; features: mean util, util variability, power ratio, memory ratio
    'training': (0.90, 0.08, 0.80, 0.70),
    'inference': (0.45, 0.45, 0.45, 0.50),
    'burn': (0.99, 0.01, 0.97, 0.40),
    'idle': (0.02, 0.50, 0.12, 0.10),
    'mining-like': (0.05, 0.20, 0.75, 0.30),
}


def _calibrated_centroids():
    """Centroids refitted from real labelled windows (calibration.json, see calibration.refit_centroids): burn and idle
    are measured, training is calibrated, inference and mining-like are still the modelled values above."""
    from . import calibration
    cents = ((calibration.load() or {}).get('fingerprint') or {}).get('centroids')
    return {k: tuple(v) for k, v in cents.items()} if cents else dict(OLD_CENTROIDS)


CENTROIDS = _calibrated_centroids()
EXPECTED = {'train': ('training', 'burn'), 'distributed': ('training',), 'batch': ('training', 'inference', 'burn'),
            'inference': ('inference', 'training', 'idle'), 'interactive': ('inference', 'idle', 'training')}


def features(samples, spec=None):
    usable = [s for s in samples if s.get('util') is not None]
    if len(usable) < 3:
        return None
    utils = [s['util'] / 100 for s in usable]
    mean_u = statistics.fmean(utils)
    cv = statistics.pstdev(utils) / mean_u if mean_u > 0.01 else 0.5
    tdp = (spec or {}).get('power_w') or max((s.get('power_w') or 0) for s in usable) or 1
    power = statistics.fmean([(s.get('power_w') or 0) / tdp for s in usable])
    vram = (spec or {}).get('vram_gb', 0) * 1024 or max((s.get('mem_used_mib') or 0) + (s.get('mem_free_mib') or 0) for s in usable) or 1
    mem = statistics.fmean([(s.get('mem_used_mib') or 0) / vram for s in usable])
    return (round(mean_u, 3), round(min(cv, 1.0), 3), round(min(power, 1.2), 3), round(min(mem, 1.0), 3))


def classify(feat, centroids=CENTROIDS):
    if not feat:
        return None, None
    best = min(centroids.items(), key=lambda kv: math.dist(feat, kv[1]))
    return best[0], round(math.dist(feat, best[1]), 3)


def fingerprint(samples, declared_kind, spec=None):
    feat = features(samples, spec)
    label, distance = classify(feat)
    if label is None:
        return {'status': 'unknown', 'label': None}
    ok = label in EXPECTED.get(declared_kind, (label,))
    return {'status': 'ok' if ok else 'suspect', 'label': label, 'distance': distance, 'features': feat,
            'detail': f'Telemetry looks like {label}; declared {declared_kind}.'}


def fit_centroids(labelled):
    """labelled: [(label, feature tuple)]. Returns new centroids (mean per label) to replace CENTROIDS."""
    out = {}
    for label in {l for l, _ in labelled}:
        rows = [f for l, f in labelled if l == label]
        out[label] = tuple(round(statistics.fmean(c), 3) for c in zip(*rows))
    return out


# ---------------------------------------------------------------- L5: progress receipts

def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def receipt_hash(prev_hash, payload):
    return hashlib.sha256(prev_hash.encode() + canonical(payload)).hexdigest()


def verify_receipts(receipts, public_key_pem=None, start='0' * 64, last_step=-1, workload_id=None):
    """receipts: ordered dicts {seq, payload, prev_hash, hash, signature}. Checks chain, signatures, monotonic
    steps and finite losses. `start`/`last_step` continue an already stored chain. With `workload_id`, every receipt
    must name that workload: a validly signed chain from another job is not evidence for this one (replay)."""
    prev = start
    fence = receipts[0]['payload'].get('fence') if receipts else None
    key = None
    if public_key_pem:
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        key = load_pem_public_key(public_key_pem.encode())
    for i, r in enumerate(receipts):
        if r['prev_hash'] != prev:
            return {'ok': False, 'at': i, 'detail': 'Receipt chain is broken (a receipt was removed or reordered).'}
        if receipt_hash(prev, r['payload']) != r['hash']:
            return {'ok': False, 'at': i, 'detail': 'A receipt was modified after it was signed.'}
        if key is not None:
            try:
                key.verify(bytes.fromhex(r.get('signature') or ''), r['hash'].encode())
            except Exception:
                return {'ok': False, 'at': i, 'detail': 'A receipt signature does not match the node key.'}
        if workload_id is not None and r['payload'].get('workload') != workload_id:
            return {'ok': False, 'at': i, 'detail': 'A receipt was signed for another workload (replayed evidence).'}
        if r['payload'].get('fence') != fence:  # a new attempt resumes from its checkpoint: steps restart there
            incoming = r['payload'].get('fence')
            if type(incoming) is not int or type(fence) is not int or incoming <= fence:
                return {'ok': False, 'at': i, 'detail': 'Attempt fence went backwards or is missing.'}
            fence, last_step = incoming, -1
        step = r['payload'].get('step', last_step)
        if step is None:
            step = last_step
        if type(step) not in (int, float) or not math.isfinite(step) or step < last_step:
            return {'ok': False, 'at': i, 'detail': 'Training step went backwards.'}
        loss = r['payload'].get('loss')
        if loss is not None and (type(loss) not in (int, float) or not math.isfinite(loss)):
            return {'ok': False, 'at': i, 'detail': 'Loss is not a finite number.'}
        last_step, prev = step, r['hash']
    detail = 'Signatures checked against node key.' if key is not None else 'Hash chain only. Node key unavailable.'
    return {'ok': True, 'count': len(receipts), 'head': prev, 'detail': detail}


# ---------------------------------------------------------------- reputation and sampling

def reputation(alpha, beta):
    return alpha / (alpha + beta)


def update_reputation(alpha, beta, passed, weight=1.0):
    return (alpha + weight, beta) if passed else (alpha, beta + 3 * weight)


def sampling_rate(alpha, beta, base=0.05, ceiling=0.5):
    """Probability of a spot re-execution or challenge for this node in a given interval. New or doubtful nodes
    are checked often; nodes with a long clean record rarely (Proof-of-Sampling style)."""
    rep = reputation(alpha, beta)
    evidence = alpha + beta
    return round(min(ceiling, max(base, (1 - rep) * 1.5 + 1.0 / math.sqrt(evidence))), 4)


def process_check(groups, workload_id, fence=None, since=None, until=None):
    """Per-GPU process presence; board energy/utilisation are never process measurements.

    Three observations are the minimum for a verdict. Gaps above the nominal 1 Hz
    sampling cadence and incomplete ownership coverage remain visible as UNKNOWN.
    Any measured foreign usage is advisory sharing, not evidence of dishonesty.
    """
    results = {}
    for gpu_id, samples in groups.items():
        rows = [row for s in samples for row in s.get('process_samples', [s])]
        rows = [r for r in rows if (since is None or r.get('at', 0) >= since)
                and (until is None or r.get('at', 0) < until)]
        usable = [r for r in rows if r.get('processes_supported') is True and r.get('ownership_supported') is True]
        present = shared = 0
        for row in usable:
            processes = row.get('processes') or []
            present += any(p.get('ours') is True and p.get('workload') == workload_id
                           and (fence is None or p.get('fence') == fence) for p in processes)
            shared += any(not (p.get('ours') is True and p.get('workload') == workload_id
                               and (fence is None or p.get('fence') == fence))
                          and ((p.get('mem_mib') or 0) > 0 or (p.get('sm_util') or 0) > 0) for p in processes)
        times = sorted({r['at'] for r in usable if isinstance(r.get('at'), (int, float))})
        gap = max((b - a for a, b in zip(times, times[1:])), default=0)
        coverage = len(usable) / len(rows) if rows else 0
        fraction = present / len(usable) if usable else 0
        status = 'unknown'
        if len(usable) >= 3 and coverage > 0.5 and gap <= 2:
            if present == 0:
                status = 'absent'
            elif fraction > 0.5:
                status = 'shared' if shared else 'ok'
        results[gpu_id] = {'status': status, 'samples': len(rows), 'supported_samples': len(usable),
                           'present_samples': present, 'coverage': coverage, 'presence_fraction': fraction,
                           'largest_gap_s': gap, 'shared_gpu': bool(shared)}
    states = [r['status'] for r in results.values()]
    status = 'absent' if 'absent' in states else 'unknown' if not states or 'unknown' in states else 'shared' if 'shared' in states else 'ok'
    detail = {'ok': 'This execution process appears on every allocated GPU in most supported samples.',
              'absent': 'The running execution process is absent from supported GPU process samples.',
              'shared': 'Other processes used this GPU; device power and utilisation include their work.',
              'unknown': 'Insufficient process coverage, sampling gaps, or unsupported process/ownership data.'}[status]
    return {'status': status, 'detail': detail, 'shared_gpu': any(r['shared_gpu'] for r in results.values()), 'gpus': results}


def interval_status(challenge_failed=False, physics=None, fingerprint_result=None, receipts_ok=None, has_telemetry=True,
                    process_result=None):
    if challenge_failed or receipts_ok is False:
        return 'failed'
    if (process_result or {}).get('status') == 'absent':
        return 'suspect'
    if (physics or {}).get('status') == 'suspect' or (fingerprint_result or {}).get('status') == 'suspect':
        return 'suspect'
    if not has_telemetry:
        return 'unverified'
    return 'verified'
