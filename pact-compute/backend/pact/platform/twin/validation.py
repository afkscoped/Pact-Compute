"""Checks that the digital twin does what it claims, independent of the engine's own bookkeeping.

check_timeline   replays a recorded run event by event and checks conservation (each job in exactly one state,
                 no GPU above one unit, nothing placed on a GPU out of service) and that the replay ends where the
                 engine's ledger says it does.
trace_fidelity   compares the jobs a replay hands the engine with the whole openb file.
s1_compare       runs the twin on the slice of B's real-KAI replays (reports/s1) and computes the same measures.

Used by tests/test_twin_validation.py (small cases) and scripts/twin_validation.py (the report).
"""
import bisect
import dataclasses
import json
import math
import random
import statistics
from pathlib import Path

from .. import catalog
from . import engine, traces

EPS = 1e-9


def pct(values, q):
    """Nearest rank: the twin's and the S1 replay's rule."""
    values = sorted(values)
    return values[min(len(values) - 1, int(q * (len(values) - 1) + 0.5))] if values else None


def check_timeline(report):
    tl = report['timeline']
    gpu_count = sum(n['gpus'] for n in tl['nodes'])
    jobs = tl['jobs']
    state = ['unseen'] * len(jobs)
    where = [None] * len(jobs)
    ledger = [{'arrival': j[5], 'first_start': None, 'finished': None, 'starts': 0, 'stops': {}} for j in jobs]
    load = [0.0] * gpu_count
    down = [False] * gpu_count
    problems, peak, last_t = [], 0.0, -math.inf

    def units(i):
        return catalog.profile_units(None, jobs[i][3])

    def settle(t):  # after every instant: no running work on a GPU that is out of service
        for g in range(gpu_count):
            if down[g] and load[g] > EPS:
                problems.append(f't={t}: GPU {g} is out of service but holds {load[g]:.2f} units')

    for ev in tl['events']:
        t, code = ev[0], ev[1]
        if t < last_t:
            problems.append(f'time goes back at {t}')
        if t != last_t and last_t > -math.inf:
            settle(last_t)
        last_t = t
        if code == 'A':
            i = ev[2]
            if state[i] != 'unseen':
                problems.append(f't={t}: {jobs[i][0]} arrived twice')
            if abs(t - jobs[i][5]) > 1e-3:
                problems.append(f't={t}: {jobs[i][0]} arrived away from its arrival time {jobs[i][5]}')
            state[i] = 'waiting'
        elif code == 'S':
            i, gids = ev[2], ev[3]
            if state[i] != 'waiting':
                problems.append(f't={t}: {jobs[i][0]} started while {state[i]}')
            if len(gids) != jobs[i][4] or len(set(gids)) != len(gids):
                problems.append(f't={t}: {jobs[i][0]} placed on {gids}, wants {jobs[i][4]} distinct GPUs')
            for g in gids:
                if down[g]:
                    problems.append(f't={t}: {jobs[i][0]} placed on GPU {g}, which is out of service')
                load[g] += units(i)
                peak = max(peak, load[g])
                if load[g] > 1 + EPS:
                    problems.append(f't={t}: GPU {g} over-allocated ({load[g]:.2f} units)')
            state[i], where[i] = 'running', gids
            ledger[i]['starts'] += 1
            if ledger[i]['first_start'] is None:
                ledger[i]['first_start'] = t
        elif code in ('F', 'P'):
            i = ev[2]
            if state[i] != 'running':
                problems.append(f't={t}: {jobs[i][0]} {"finished" if code == "F" else "stopped"} while {state[i]}')
                continue
            for g in where[i]:
                load[g] -= units(i)
            where[i] = None
            if code == 'F':
                state[i], ledger[i]['finished'] = 'done', t
            else:
                state[i] = 'waiting'
                ledger[i]['stops'][ev[3]] = ledger[i]['stops'].get(ev[3], 0) + 1
        elif code == 'D':
            down[ev[2]] = True
        elif code == 'U':
            down[ev[2]] = False
        else:
            problems.append(f'unknown event {ev}')
    if last_t > -math.inf:
        settle(last_t)
    final = {'jobs_completed': state.count('done'), 'jobs_running_at_end': state.count('running'),
             'jobs_waiting_at_end': sum(1 for s, led in zip(state, ledger) if s == 'waiting' and led['first_start'] is None),
             'jobs_requeued_at_end': sum(1 for s, led in zip(state, ledger) if s == 'waiting' and led['first_start'] is not None)}
    return {'ok': not problems, 'problems': problems, 'steps': len(tl['events']), 'max_gpu_units': round(peak, 6), 'final': final,
            'never_arrived_in_window': state.count('unseen'),
            'jobs': {j[0]: {**led, 'kind': j[2], 'state': s} for j, led, s in zip(jobs, ledger, state)}}


def waits(report, kind=None):
    """First-start waits of the jobs that started, from the recorded timeline."""
    return [j['first_start'] - j['arrival'] for j in check_timeline(report)['jobs'].values()
            if j['first_start'] is not None and (kind is None or j['kind'] == kind)]


def summarise(values):
    return {'p50': _r(pct(values, .5)), 'p95': _r(pct(values, .95)), 'p99': _r(pct(values, .99)),
            'mean': _r(statistics.fmean(values)) if values else None, 'n': len(values)}


def _r(v, n=1):
    return round(v, n) if v is not None else None


def mean_ci(values, z=None):
    """Mean and a 95 % t interval over independent seeds."""
    n = len(values)
    m = statistics.fmean(values)
    if n < 2:
        return {'mean': m, 'low': None, 'high': None, 'n': n}
    t = z or {2: 12.71, 3: 4.30, 4: 3.18, 5: 2.78, 6: 2.57, 7: 2.45, 8: 2.36, 9: 2.31, 10: 2.26, 11: 2.23, 12: 2.20}.get(n, 2.0)
    half = t * statistics.stdev(values) / math.sqrt(n)
    return {'mean': m, 'low': m - half, 'high': m + half, 'n': n, 'sd': statistics.stdev(values)}


def bootstrap_ci(values, stat=statistics.fmean, rounds=4000, seed=0):
    rng = random.Random(seed)
    draws = sorted(stat([rng.choice(values) for _ in values]) for _ in range(rounds))
    return {'value': stat(values), 'low': draws[int(0.025 * rounds)], 'high': draws[int(0.975 * rounds) - 1], 'n': len(values)}


# ---------------------------------------------------------------- trace fidelity

def _units(j):
    return float(j.profile.split('-')[1]) if j.profile.startswith('fraction') else 1.0


def _mix(jobs):
    n = len(jobs)
    counts, kinds = {}, {}
    for j in jobs:
        counts[j.count] = counts.get(j.count, 0) + 1
        kinds[j.kind] = kinds.get(j.kind, 0) + 1
    durations = sorted(j.duration for j in jobs)
    return {'n': n, 'gpu_count': {k: v / n for k, v in sorted(counts.items())}, 'fractional_share': sum(1 for j in jobs if j.profile != 'whole') / n,
            'mean_fraction_of_fractional': statistics.fmean([_units(j) for j in jobs if j.profile != 'whole'] or [0]),
            'qos': {k: v / n for k, v in sorted(kinds.items())},
            'duration_s': {f'p{int(q * 100)}': pct(durations, q) for q in (.1, .25, .5, .75, .9, .99)}, '_durations': durations}


def _ks(a, b):
    """Two-sample Kolmogorov-Smirnov statistic and its asymptotic 5 % critical value."""
    d = 0.0
    for x in sorted(set(a) | set(b)):
        d = max(d, abs(bisect.bisect_right(a, x) / len(a) - bisect.bisect_right(b, x) / len(b)))
    crit = 1.358 * math.sqrt((len(a) + len(b)) / (len(a) * len(b)))
    return d, crit


def trace_fidelity(nodes=20, hours=1.0, seeds=(1, 2, 3, 4, 5), load=0.85):
    """Pooled job mix of sample_openb(nodes, hours, seed) against every GPU pod in the openb file."""
    every = traces.openb_jobs()
    original = {j.id: j.arrival for j in every}
    period = max(original.values()) - min(original.values()) + 1.0
    sampled, factors, per_seed = [], [], []
    for seed in seeds:
        tnodes, jobs, meta = traces.sample_openb(nodes, hours, seed, load=load)
        sampled += jobs
        real = [original[j.id] for j in jobs]  # creation times in the trace; a block that wraps continues one period later
        for k in range(1, len(real)):
            while real[k] < real[k - 1]:
                real[k] += period
        if len(jobs) > 1 and jobs[-1].arrival > jobs[0].arrival:
            factors.append((real[-1] - real[0]) / (jobs[-1].arrival - jobs[0].arrival))
        per_seed.append({'seed': seed, 'jobs': len(jobs), 'first_pod': meta['first_pod'], 'gpus': meta['sampled_gpus'],
                         'real_span_days': round((real[-1] - real[0]) / 86400, 2) if real else None})
    a, b = _mix(sampled), _mix(every)
    d, crit = _ks(a.pop('_durations'), b.pop('_durations'))
    count_keys = sorted(set(a['gpu_count']) | set(b['gpu_count']))
    qos_keys = sorted(set(a['qos']) | set(b['qos']))
    return {
        'setup': {'nodes': nodes, 'hours': hours, 'seeds': list(seeds), 'load': load, 'pods_in_file_with_gpus': len(every)},
        'sampled': a, 'file': b, 'per_seed': per_seed,
        'gpu_count': {'max_abs_diff': round(max(abs(a['gpu_count'].get(k, 0) - b['gpu_count'].get(k, 0)) for k in count_keys), 4)},
        'fractional_share': {'abs_diff': round(abs(a['fractional_share'] - b['fractional_share']), 4)},
        'qos': {'max_abs_diff': round(max(abs(a['qos'].get(k, 0) - b['qos'].get(k, 0)) for k in qos_keys), 4)},
        'duration': {'ks_statistic': round(d, 4), 'ks_critical_5pct': round(crit, 4), 'same_distribution_at_5pct': d <= crit,
                     'median_ratio': round(a['duration_s']['p50'] / b['duration_s']['p50'], 3)},
        'arrival_compression': {'factor': round(statistics.fmean(factors), 1) if factors else None,
                                'factors': [round(f, 1) for f in factors],
                                'note': 'sample_openb keeps each pod but squeezes the creation times of a contiguous block into the window; '
                                        'factor = real span of the block / simulated span'},
    }


# ---------------------------------------------------------------- against real KAI (reports/s1)

def s1_config(s1):
    st = s1['settings']
    return engine.TwinConfig(trace='openb', nodes=st['nodes'], hours=st['hours'], seed=st['seed'], synthetic_load=st['load'],
                             tenants=st['projects'], quota_fraction=0.8, carbon='recorded')


def s1_compare(path, **overrides):
    """Twin vs real KAI on the same nodes, pods, arrival times, projects and quotas. `overrides` change the twin's settings
    for a sensitivity row (e.g. cycle_s), never to fit."""
    s1 = json.loads(Path(path).read_text(encoding='utf-8'))
    cfg = dataclasses.replace(s1_config(s1), **overrides)
    r = engine.run(cfg, record=True)
    check = check_timeline(r)
    tw = r['summary']
    same_slice = (r['trace']['first_pod'] == s1['trace']['first_pod'] and r['trace']['pods_replayed'] == s1['trace']['pods_replayed']
                  and r['capacity_gpus'] == s1['settings']['gpus'] and abs(r['tenant_quota_gpus'] - s1['settings']['quota_per_project']) < 0.01)
    twin_jobs = check['jobs']
    by_kind = {}
    for j in twin_jobs.values():
        if j['first_start'] is not None:
            by_kind.setdefault(j['kind'], []).append(j['first_start'] - j['arrival'])
    flat = [w for v in by_kind.values() for w in v]
    twin_outcome = {jid: ('completed' if j['state'] == 'done' else 'running_at_end' if j['state'] == 'running' else 'waiting')
                    for jid, j in twin_jobs.items()}
    agree, wait_pairs = 0, []
    kai_outcome = {}
    for row in s1['jobs']:
        pod = row['name'].split('-', 1)[1]
        out = 'waiting' if row['outcome'] == 'failed' else row['outcome']  # failed = evicted before placement: PACT's fault, it was waiting
        kai_outcome[pod] = out
        agree += twin_outcome.get(pod) == out
        tj = twin_jobs.get(pod)
        if row['started'] is not None and tj and tj['first_start'] is not None:
            wait_pairs.append((row['started'] - row['arrival'], tj['first_start'] - tj['arrival']))
    k = s1['summary']
    twin = {'gpu_allocation': tw['allocation_rate'], 'wait_s': {'all': summarise(flat), **{kk: summarise(v) for kk, v in sorted(by_kind.items())}},
            'jobs_completed': tw['jobs_completed'], 'jobs_running_at_end': tw['jobs_running_at_end'],
            'jobs_waiting_at_end': tw['jobs_waiting_at_end'] + tw['jobs_requeued_at_end'], 'jobs_never_started': tw['jobs_waiting_at_end'],
            'evictions': tw['preemptions'], 'jain_fairness': tw['jain_fairness'], 'mean_fragmentation': tw['mean_fragmentation']}
    kai = {'gpu_allocation': k['gpu_allocation'], 'wait_s': s1['wait_seconds'], 'jobs_completed': k['jobs_completed'],
           'jobs_running_at_end': k['jobs_running_at_end_then_cancelled'], 'jobs_waiting_at_end': k['jobs_waiting_at_end'] + k['jobs_failed'],
           'jobs_never_started': k['jobs_waiting_never_started'] + k['jobs_failed_because_evicted_before_start'],
           'evictions': k['evictions'], 'jain_fairness': k['jain_fairness'], 'mean_fragmentation': k['mean_fragmentation']}
    err = {}
    for key in ('gpu_allocation', 'jobs_completed', 'jobs_running_at_end', 'jobs_waiting_at_end', 'jobs_never_started', 'evictions', 'jain_fairness',
                'mean_fragmentation'):
        err[key] = _err(twin[key], kai[key])
    for kind in sorted(set(twin['wait_s']) & set(kai['wait_s'])):
        for q in ('p50', 'p95'):
            err[f'wait_{q}_{kind}'] = _err(twin['wait_s'][kind][q], kai['wait_s'][kind][q])
    diffs = [abs(a - b) for a, b in wait_pairs]
    return {'s1_file': Path(path).name, 'settings': s1['settings'], 'twin_overrides': overrides, 'same_slice': same_slice, 'timeline_ok': check['ok'],
            'twin_runtime_s': r['runtime_s'], 'twin': twin, 'kai': kai, 'error_twin_minus_kai': err,
            'per_job': {'jobs': len(s1['jobs']), 'same_outcome': agree, 'same_outcome_share': round(agree / len(s1['jobs']), 4),
                        'outcome_matrix': _matrix(kai_outcome, twin_outcome),
                        'both_started': len(wait_pairs), 'median_abs_wait_diff_s': _r(statistics.median(diffs)) if diffs else None,
                        'wait_rank_correlation': _r(_spearman(wait_pairs), 3) if len(wait_pairs) > 2 else None}}


def _err(twin, kai):
    if twin is None or kai is None:
        return None
    out = {'twin': twin, 'kai': kai, 'abs': round(twin - kai, 4)}
    if kai:
        out['rel'] = round((twin - kai) / abs(kai), 4)
    return out


def _matrix(kai, twin):
    out = {}
    for pod, k in kai.items():
        key = f'kai {k} / twin {twin.get(pod, "missing")}'
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))


def _spearman(pairs):
    def ranks(xs):
        order = sorted(range(len(xs)), key=lambda i: xs[i])
        r = [0.0] * len(xs)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    a, b = ranks([p[0] for p in pairs]), ranks([p[1] for p in pairs])
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return num / den if den else 0.0
