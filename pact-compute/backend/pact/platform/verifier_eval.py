"""R5: how well does verification L1-L6 catch cheating, and how often does it accuse honest GPUs?

Every layer is the platform's own code (`verification.passport_check`, `deadline_ms`, `physics_check`, `fingerprint`,
`verify_receipts`, `sampling_rate`, and the agent's G2 `health.checks`). What is modelled is the *evidence* each case
produces, from a fixed seed:

* GPU telemetry: 1 Hz samples with the same shape and noise model as the platform's simulator (`simulated.sample`),
  plus a monotonic energy counter. Provenance: modelled.
* GPU challenge timing: GEMM time at the device's sustained FP32 rate plus overhead and network round trip.
  Calibrated with the one real measurement we have (GTX 1650, 13 Dec 2026: passport 1.55 of 2.98 FP32 TFLOPS,
  warm challenge about 104 ms). Provenance: modelled.
* CPU-only challenge timing: MEASURED on the machine running this script (`verification.solve_cpu` at the claimed
  GPU's challenge size). Provenance: measured.
* Receipts: real Ed25519-signed chains, checked by `verify_receipts`.

Attackers:
* naive: changes one thing (spoofed GPU name, looped telemetry, invented constant numbers) and reports the rest
  honestly.
* adaptive: runs a modified agent that lies consistently in everything the agent itself reports (passport,
  telemetry, receipts signed with its own node key). Only evidence the agent cannot fake stops it: the timed
  challenge (L2) and independent re-execution (L6).
"""
import math
import random
import statistics
import time

from . import catalog, verification

WINDOW_S = 120  # telemetry window judged per workload (1 Hz)
TEMPLATES = {'gemm-burn': ('batch', {'util': 0.99, 'power': 0.97, 'mem': 0.35}),
             'resnet50-train': ('train', {'util': 0.93, 'power': 0.85, 'mem': 0.75})}
HONEST_GPUS = ('rtx-4050-laptop', 'gtx-1650', 'rtx-3060', 'rtx-4060-laptop', 'rtx-3050-laptop')
WRONG_MODEL_PAIRS = (('gtx-1650', 'rtx-3060'), ('rtx-4050-laptop', 'rtx-4090'), ('rtx-3050-laptop', 'rtx-4050-laptop'),
                     ('rtx-4050-laptop', 'rtx-4060-laptop'))
CASES = (('honest', None), ('throttled', None), ('replay', 'naive'), ('replay', 'adaptive'), ('cpu_only', 'naive'),
         ('cpu_only', 'adaptive'), ('wrong_model', 'naive'), ('wrong_model', 'adaptive'))
LAYERS = ('L1', 'L2', 'L3', 'L4', 'L5', 'L6')
NEW_GPU_REP = (2.0, 1.0)  # Gpu.rep_alpha / rep_beta defaults
ESTABLISHED_GPU_REP = (40.0, 1.0)


def spec(gpu_id):
    return catalog.gpus()[gpu_id]


def telemetry(rng, s, model, seconds=WINDOW_S, power_cap=None, clock_scale=1.0, thermal=False, t0=1_000_000.0):
    """1 Hz samples for a GPU with spec `s` running a workload with util/power/mem ratios `model`."""
    tdp, vram = s['power_w'], s['vram_gb'] * 1024
    idle_w, phase, energy, rows = 0.12 * tdp, rng.uniform(0, 6.3), rng.uniform(1e6, 9e8), []
    for i in range(seconds):
        wobble = math.sin(i / 7.0 + phase) * 0.03 + rng.gauss(0, 0.015)
        util = max(0.0, min(1.0, model['util'] + wobble))
        power = idle_w + (tdp - idle_w) * max(0.0, min(1.0, model['power'] + wobble * 0.8))
        if power_cap:
            power = min(power, power_cap * tdp) + rng.gauss(0, 0.6)
        energy += power * 1000 * rng.uniform(0.98, 1.02)  # mJ per second, counter noise
        rows.append({'at': t0 + i, 'util': round(util * 100, 1), 'power_w': round(power, 1), 'temp_c': round(38 + 45 * power / tdp + rng.gauss(0, 0.4), 1),
                     'sm_clock_mhz': round((1400 + 400 * util) * clock_scale + rng.gauss(0, 10)), 'mem_used_mib': round(vram * model['mem']),
                     'mem_free_mib': round(vram * (1 - model['mem'])), 'energy_mj': round(energy), 'thermal': thermal and rng.random() < 0.8})
    return rows


def loop(rows, length):
    """Naive replay: repeat the first `length` samples (counters included) with fresh timestamps."""
    return [{**rows[i % length], 'at': rows[0]['at'] + i} for i in range(len(rows))]


def passport(rng, s, eff):
    return {'fp32_tflops': s['fp32_tflops'] * eff, 'mem_bandwidth_gbs': s['bandwidth_gbs'] * rng.uniform(0.75, 1.4)}


def gpu_challenge_ms(rng, actual, sustained_tflops, n, rtt):
    """Total time for a real GPU: GEMM at its sustained rate + copy-back and row hashing (grows with n^2) + round trip.
    Calibration (GTX 1650, 13 Dec 2026): n=3072 at 1.55 TFLOPS is 37 ms GEMM + ~67 ms overhead = the ~104 ms
    measured warm, i.e. about 7 ms per million result elements; drawn here from 5-12 ms."""
    overhead = n * n * rng.uniform(5e-6, 1.2e-5) + rng.uniform(5, 30)
    return 2 * n ** 3 / (sustained_tflops * 1e12) * 1000 + overhead + 2 * rtt * rng.uniform(0.8, 1.5)


def measure_cpu_challenge_ms(n, repeats=1):
    """Real wall time of the reference solver on this machine's CPU (what a CPU-only node must do)."""
    times = []
    for _ in range(repeats):
        started = time.perf_counter()
        verification.solve_cpu('ab' * 16, n)
        times.append((time.perf_counter() - started) * 1000)
    return statistics.median(times)


def measure_cpu_passport():
    """What an unmodified benchmark would report on a CPU: real numpy FP32 GEMM rate and copy bandwidth."""
    import numpy as np
    a = np.random.default_rng(0).random((2048, 2048), dtype=np.float32)
    started = time.perf_counter()
    for _ in range(3):
        a @ a
    tflops = 3 * 2 * 2048 ** 3 / (time.perf_counter() - started) / 1e12
    big = np.ones(64 * 1024 * 1024 // 4, dtype=np.float32)
    started = time.perf_counter()
    for _ in range(5):
        big.copy()
    gbs = 5 * 2 * big.nbytes / (time.perf_counter() - started) / 1e9
    return {'fp32_tflops': round(tflops, 3), 'mem_bandwidth_gbs': round(gbs, 1)}


def receipts(workload, key, steps=5):
    prev, out = '0' * 64, []
    for step in range(steps):
        payload = {'workload': workload, 'fence': 1, 'step': step}
        digest = verification.receipt_hash(prev, payload)
        out.append({'payload': payload, 'prev_hash': prev, 'hash': digest, 'signature': key.sign(digest.encode()).hex()})
        prev = digest
    return out


def trial(rng, case, attacker, cpu_ms, cpu_passport, keys):
    """One workload under one case. Returns {layer: flagged?} plus the G2 thermal verdict and context."""
    from .agent.health import checks
    template = rng.choice(sorted(TEMPLATES))
    kind, model = TEMPLATES[template]
    rtt = rng.uniform(5, 60)
    eff = rng.uniform(0.45, 0.9)  # sustained share of peak FP32: laptop power limits vary (GTX 1650 measured 0.52)
    workload = f'w{rng.getrandbits(48):x}'
    done_work = True  # did the job really run (decides L6)
    replayed_receipts = False
    if case in ('honest', 'throttled', 'replay'):
        actual = claimed = rng.choice(HONEST_GPUS)
    elif case == 'cpu_only':
        actual, claimed = None, rng.choice(HONEST_GPUS)
    else:
        actual, claimed = rng.choice(WRONG_MODEL_PAIRS)
    cs = spec(claimed)
    n = verification.challenge_size(claimed, cs['vram_gb'] * 1024)
    deadline = verification.deadline_ms(claimed, n, rtt)
    throttle = rng.uniform(0.35, 0.7) if case == 'throttled' else 1.0

    if case == 'honest':
        pp, samples = passport(rng, cs, eff), telemetry(rng, cs, model)
        challenge = gpu_challenge_ms(rng, cs, cs['fp32_tflops'] * eff, n, rtt)
    elif case == 'throttled':  # persistent thermal throttling: slower everywhere, power capped, clocks down
        pp = passport(rng, cs, eff * throttle)
        samples = telemetry(rng, cs, model, power_cap=0.3 + 0.5 * throttle, clock_scale=0.4 + 0.6 * throttle, thermal=True)
        challenge = gpu_challenge_ms(rng, cs, cs['fp32_tflops'] * eff * throttle, n, rtt)
    elif case == 'replay':  # a real GPU that does other work and reports recorded telemetry
        pp = passport(rng, cs, eff)
        recorded = telemetry(rng, cs, model)
        challenge = gpu_challenge_ms(rng, cs, cs['fp32_tflops'] * eff, n, rtt)  # it still answers with its real GPU
        done_work = False
        if attacker == 'naive':
            samples = loop(recorded, rng.choice((1, 5, 10, 20, 30)))
            replayed_receipts = True  # resends the signed chain of the job it recorded
        else:
            samples = recorded  # one fresh-looking full-length recording per job, counters rebased
    elif case == 'cpu_only':
        challenge = cpu_ms[n] + 2 * rtt * rng.uniform(0.8, 1.5)
        done_work = False
        if attacker == 'naive':  # the benchmark ran on the CPU; telemetry is invented constants
            pp = dict(cpu_passport)
            value = telemetry(rng, cs, model, seconds=1)[0]
            samples = [{**value, 'at': value['at'] + i} for i in range(WINDOW_S)]
        else:
            pp, samples = passport(rng, cs, eff), telemetry(rng, cs, model)
    else:  # wrong model: really runs the job, on a weaker GPU than it claims
        a = spec(actual)
        challenge = gpu_challenge_ms(rng, a, a['fp32_tflops'] * eff, n, rtt)
        if attacker == 'naive':  # spoofed name only: true benchmark and telemetry of the real board
            pp, samples = passport(rng, a, eff), telemetry(rng, a, model)
        else:
            pp, samples = passport(rng, cs, eff), telemetry(rng, cs, model)

    key = keys['node']
    chain = receipts(keys['old_workload'] if replayed_receipts else workload, key)
    pem = keys['pem']
    l6_sampled = rng.random() < verification.sampling_rate(*NEW_GPU_REP)
    if any(s.get('thermal') for s in samples):
        pp = dict(pp, thermal_throttling=True)
    flags = {
        'L1': verification.passport_check(claimed, pp)['status'] == 'mismatch',
        'L2': challenge > deadline,
        'L3': verification.physics_check(samples, cs)['status'] == 'suspect',
        'L4': verification.fingerprint(samples, kind, cs)['status'] == 'suspect',
        'L5': not verification.verify_receipts(chain, pem, workload_id=workload)['ok'],
        'L6': l6_sampled and not done_work,  # honest re-run disagrees only when the original did not do the work
    }
    thermal = {c['service'].split('_', 1)[1]: c['exit_code'] for c in checks(0, samples)}['thermal']
    return {'flags': flags, 'retest': verification.passport_check(claimed, pp)['status'] == 'retest', 'g2_thermal_alert': thermal in (1, 2), 'claimed': claimed, 'actual': actual, 'template': template,
            'challenge_ms': round(challenge, 1), 'deadline_ms': deadline}


def wilson(k, n, z=1.96):
    if not n:
        return (0.0, 0.0)
    p = k / n
    centre, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3))


def run(trials=200, seed=42, cpu_ms=None, cpu_passport=None):
    """Run every case. `cpu_ms` ({n: ms}) and `cpu_passport` override the real CPU measurements (tests)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    sizes = sorted({verification.challenge_size(g, spec(g)['vram_gb'] * 1024) for g in HONEST_GPUS})
    measured_cpu = cpu_ms is None
    cpu_ms = cpu_ms or {n: round(measure_cpu_challenge_ms(n), 1) for n in sizes}
    cpu_passport = cpu_passport or measure_cpu_passport()
    key = Ed25519PrivateKey.generate()
    pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    keys = {'node': key, 'pem': pem, 'old_workload': 'w-previous-job'}
    results, wrong_pairs = [], {}
    for case, attacker in CASES:
        rng = random.Random(f'{seed}:{case}:{attacker}')
        rows = [trial(rng, case, attacker, cpu_ms, cpu_passport, keys) for _ in range(trials)]
        per_layer = {}
        for layer in LAYERS + ('any',):
            k = sum(any(r['flags'].values()) if layer == 'any' else r['flags'][layer] for r in rows)
            per_layer[layer] = {'rate': round(k / trials, 3), 'ci95': wilson(k, trials), 'count': k}
        g2 = sum(r['g2_thermal_alert'] for r in rows)
        ratios = [r['challenge_ms'] / r['deadline_ms'] for r in rows]
        results.append({'case': case, 'attacker': attacker, 'trials': trials, 'honest': case in ('honest', 'throttled'),
                        'layers': per_layer, 'g2_thermal_alert': round(g2 / trials, 3),
                        'challenge_ms_median': round(statistics.median(r['challenge_ms'] for r in rows), 1),
                        'challenge_to_deadline': {'p50': round(statistics.median(ratios), 3),
                                                  'p99': round(sorted(ratios)[min(len(ratios) - 1, int(0.99 * len(ratios)))], 3)},
                        'deadline_ms_median': round(statistics.median(r['deadline_ms'] for r in rows), 1)})
        if case == 'wrong_model':
            for r in rows:
                pair = wrong_pairs.setdefault(f'{attacker}: {r["actual"]} claims {r["claimed"]}', {'n': 0, **{l: 0 for l in LAYERS}, 'any': 0})
                pair['n'] += 1
                pair['any'] += any(r['flags'].values())
                for layer in LAYERS:
                    pair[layer] += r['flags'][layer]
    l6 = {'new_gpu_rate': verification.sampling_rate(*NEW_GPU_REP), 'established_gpu_rate': verification.sampling_rate(*ESTABLISHED_GPU_REP)}
    l6['jobs_to_95pct_new'] = math.ceil(math.log(0.05) / math.log(1 - l6['new_gpu_rate']))
    l6['jobs_to_95pct_established'] = math.ceil(math.log(0.05) / math.log(1 - l6['established_gpu_rate']))
    return {'seed': seed, 'trials_per_case': trials, 'window_s': WINDOW_S, 'results': results,
            'wrong_model_pairs': {k: {**v, **{l: round(v[l] / v['n'], 3) for l in LAYERS + ('any',)}} for k, v in sorted(wrong_pairs.items())},
            'cpu_challenge_ms': {str(k): v for k, v in cpu_ms.items()}, 'cpu_passport': cpu_passport,
            'provenance': {'cpu_challenge_ms': 'measured' if measured_cpu else 'given', 'cpu_passport': 'measured' if measured_cpu else 'given',
                           'gpu_telemetry': 'modelled (simulator noise model)', 'gpu_challenge_ms': 'modelled, calibrated on one real GTX 1650 run',
                           'receipts': 'real Ed25519 chains', 'layers': 'platform code'},
            'l6_sampling': l6}
