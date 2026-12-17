"""Does the digital twin work as intended? Writes reports/twin-validation/twin_validation.json (the README is written by hand
from it). Every number is simulated; the KAI comparison uses B's real-KAI replays in reports/s1.

    PYTHONPATH=backend python scripts/twin_validation.py [--seeds 10] [--skip-100n]

Runs one simulation at a time (a laptop-sized study: about 15 minutes)."""
import argparse
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

from pact.platform.twin import engine, traces, validation

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports' / 'twin-validation'
PAPER = dict(trace='openb', nodes=8, hours=24.0, carbon='recorded')  # paper/run_twin.py


def say(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def run(cfg, **kw):
    r = engine.run(engine.TwinConfig(**cfg), **kw)
    r.pop('series', None)
    return r


def conservation():
    cases = {
        'synthetic, overloaded, failures, cheating nodes': dict(trace='synthetic', nodes=6, hours=24, seed=3, synthetic_load=1.3, tenants=4,
                                                               mtbf_hours=60, dishonest_fraction=0.34),
        'synthetic, carbon-aware, spread': dict(trace='synthetic', nodes=4, hours=24, seed=4, synthetic_load=1.1, carbon_aware=True, strategy='spread'),
        'openb 20 nodes 1 h (S1 slice)': dict(trace='openb', nodes=20, hours=1, seed=1, tenants=8),
        'openb 8 nodes 24 h (paper setup)': dict(**PAPER, seed=1),
    }
    out = {}
    for name, cfg in cases.items():
        r = run(cfg, record=True)
        c = validation.check_timeline(r)
        s = r['summary']
        parts = ['jobs_rejected', 'jobs_after_window', 'jobs_completed', 'jobs_running_at_end', 'jobs_waiting_at_end', 'jobs_requeued_at_end']
        out[name] = {'config': cfg, 'events_checked': c['steps'], 'problems': c['problems'][:20], 'timeline_ok': c['ok'],
                     'max_units_on_one_gpu': c['max_gpu_units'], 'ledger': {k: s[k] for k in ['jobs_in_trace'] + parts},
                     'ledger_adds_up': s['jobs_in_trace'] == sum(s[k] for k in parts),
                     'replay_matches_engine': c['final'] == {k: s[k] for k in c['final']}, 'preemptions': s['preemptions'],
                     'gpu_failures': s['gpu_failures']}
        say('conservation', name, out[name]['timeline_ok'], out[name]['ledger_adds_up'], out[name]['replay_matches_engine'])
    return out


def determinism(seeds):
    out = {}
    for name, cfg in {'synthetic 8 nodes 24 h': dict(trace='synthetic', nodes=8, hours=24), 'openb 20 nodes 1 h': dict(trace='openb', nodes=20, hours=1, tenants=8)}.items():
        a, b = run({**cfg, 'seed': 1}), run({**cfg, 'seed': 1})
        a.pop('runtime_s'), b.pop('runtime_s')
        rows = []
        for seed in seeds:
            s = run({**cfg, 'seed': seed})
            rows.append({'seed': seed, 'allocation_rate': s['summary']['allocation_rate'], 'jobs_completed': s['summary']['jobs_completed'],
                         'jobs_arrived': s['summary']['jobs_arrived'], 'preemptions': s['summary']['preemptions'],
                         'inference_wait_p95': (s['wait_seconds'].get('inference') or {}).get('p95'), 'capacity_gpus': s['capacity_gpus']})
        stats = {}
        for k in ('allocation_rate', 'jobs_completed', 'inference_wait_p95'):
            v = [r[k] for r in rows if r[k] is not None]
            ci = validation.mean_ci(v)
            stats[k] = {**{kk: round(x, 4) if isinstance(x, float) else x for kk, x in ci.items()},
                        'cv': round(statistics.stdev(v) / statistics.fmean(v), 4) if len(v) > 1 and statistics.fmean(v) else None}
        out[name] = {'config': cfg, 'same_seed_identical': a == b, 'per_seed': rows, 'across_seeds': stats}
        say('determinism', name, a == b)
    return out


def known_answers(seeds):
    out = {}
    lone = engine.run(engine.TwinConfig(hours=1, tenants=1), workload=([traces.TraceNode('n0', 'v100-32', 4, 'test')],
                                                                         [traces.TraceJob('j0', 100.0, 900.0, 'whole', 1, 'batch', 0)], {}), record=True)
    j = validation.check_timeline(lone)['jobs']['j0']
    out['empty cluster: a lone job'] = {'arrival_s': j['arrival'], 'first_start_s': j['first_start'], 'finished_s': j['finished'],
                                        'wait_s': j['first_start'] - j['arrival'], 'pass': j['first_start'] == 100 and j['finished'] == 1000}
    low = []
    for seed in seeds:
        r = run(dict(trace='synthetic', nodes=4, hours=24, seed=seed, synthetic_load=0.1, tenants=2), record=True)
        low += validation.waits(r)
    out['near-zero load (synthetic, 10 % offered)'] = {'jobs_started': len(low), 'max_wait_s': max(low), 'p50_wait_s': validation.pct(low, .5),
                                                       'bound_s': engine.TwinConfig().cycle_s, 'pass': max(low) <= engine.TwinConfig().cycle_s}
    rows = []
    for seed in seeds:  # same jobs, twice the GPUs
        nodes, jobs, _ = traces.synthetic(4, 24, seed=seed, load=1.1)
        twice = nodes + [traces.TraceNode(n.id + '-b', n.catalog_id, n.gpus, n.source_model) for n in nodes]
        a = validation.waits(engine.run(engine.TwinConfig(hours=24, tenants=4, seed=seed), workload=(nodes, jobs, {}), record=True))
        b = validation.waits(engine.run(engine.TwinConfig(hours=24, tenants=4, seed=seed), workload=(twice, jobs, {}), record=True))
        rows.append({'seed': seed, 'jobs': len(jobs), 'mean_wait_s': round(statistics.fmean(a), 1), 'mean_wait_s_doubled': round(statistics.fmean(b), 1),
                     'p95_wait_s': round(validation.pct(a, .95), 1), 'p95_wait_s_doubled': round(validation.pct(b, .95), 1)})
    out['doubling capacity at a fixed workload (synthetic, 110 % of the smaller cluster)'] = {
        'per_seed': rows, 'pass': all(r['mean_wait_s_doubled'] < r['mean_wait_s'] and r['p95_wait_s_doubled'] <= r['p95_wait_s'] for r in rows)}
    say('known answers done')
    out['quota reclaim and inference p95 wait (paper setup)'] = reclaim(seeds)
    return out


def reclaim(seeds):
    rows = []
    for seed in seeds:
        on, off = run({**PAPER, 'seed': seed}, record=True), run({**PAPER, 'seed': seed, 'reclaim': False}, record=True)
        row = {'seed': seed, 'capacity_gpus': on['capacity_gpus']}
        for name, r in (('reclaim', on), ('no_reclaim', off)):
            started = validation.waits(r, 'inference')
            led = validation.check_timeline(r)['jobs']
            horizon = r['config']['hours'] * 3600
            censored = [(x['first_start'] if x['first_start'] is not None else horizon) - x['arrival']
                        for x in led.values() if x['kind'] == 'inference' and x['arrival'] <= horizon]
            row[name] = {'p95_started_s': r['wait_seconds'].get('inference', {}).get('p95'), 'p50_started_s': r['wait_seconds'].get('inference', {}).get('p50'),
                         'inference_started': len(started), 'inference_arrived': len(censored),
                         'p95_with_unstarted_at_horizon_s': round(validation.pct(censored, .95), 1),
                         'allocation_rate': r['summary']['allocation_rate'], 'jobs_completed': r['summary']['jobs_completed'],
                         'preemptions': r['summary']['preemptions'], 'lost_gpu_hours': r['summary']['lost_gpu_hours']}
        row['p95_change'] = round(row['reclaim']['p95_started_s'] / row['no_reclaim']['p95_started_s'] - 1, 4)
        row['p95_change_censored'] = round(row['reclaim']['p95_with_unstarted_at_horizon_s'] / row['no_reclaim']['p95_with_unstarted_at_horizon_s'] - 1, 4)
        rows.append(row)
        say('reclaim seed', seed, row['p95_change'], row['p95_change_censored'])

    def ratio_of_means(rs, key):
        return statistics.fmean(r['reclaim'][key] for r in rs) / statistics.fmean(r['no_reclaim'][key] for r in rs) - 1

    out = {'setup': {**PAPER, 'seeds': list(seeds)}, 'per_seed': rows}
    for key, label in (('p95_started_s', 'p95 over inference jobs that started (the paper\'s measure)'),
                       ('p95_with_unstarted_at_horizon_s', 'p95 counting jobs that never started at the window end (a lower bound for them)')):
        change = 'p95_change' if key == 'p95_started_s' else 'p95_change_censored'
        out[label] = {
            'paired_change_per_seed': validation.mean_ci([r[change] for r in rows]),
            'ratio_of_means': round(ratio_of_means(rows, key), 4),
            'ratio_of_means_bootstrap_95': validation.bootstrap_ci(rows, lambda rs: ratio_of_means(rs, key)),
            'seeds_where_reclaim_lowered_it': sum(1 for r in rows if r[change] < 0),
        }
    out['paper_claim'] = {'p95_change': -0.71, 'source': 'paper/pact_compute_ieee.tex (100.4 vs 350.2 min, seeds 1-5, before the borrowed-flag fix)'}
    paper = ROOT / 'paper' / 'data' / 'twin_results.json'
    if paper.exists():
        d = json.loads(paper.read_text(encoding='utf-8'))['results']
        out['paper_data_seeds_1_5_pre_fix'] = {s: {'reclaim_p95_s': d['binpack_reclaim'][s]['wait_seconds']['inference']['p95'],
                                                   'no_reclaim_p95_s': d['binpack_no_reclaim'][s]['wait_seconds']['inference']['p95']}
                                               for s in sorted(d['binpack_reclaim'])}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=int, default=10)
    ap.add_argument('--skip-100n', action='store_true')
    a = ap.parse_args(argv)
    seeds = list(range(1, a.seeds + 1))
    started = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    doc = {'label': 'SIMULATED (digital twin). The KAI numbers are from B\'s real-KAI-on-KWOK replays (reports/s1).',
           'commit': subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True, cwd=ROOT).stdout.strip(),
           'command': 'python scripts/twin_validation.py ' + ' '.join(argv if argv is not None else sys.argv[1:]),
           'started': time.strftime('%Y-%m-%d %H:%M'), 'seeds': seeds}
    doc['conservation'] = conservation()
    doc['determinism'] = determinism(seeds)
    doc['trace_fidelity'] = {'20 nodes, 1 h (S1 slice size)': validation.trace_fidelity(20, 1.0, seeds),
                             '8 nodes, 24 h (paper setup)': validation.trace_fidelity(8, 24.0, seeds)}
    say('trace fidelity done')
    doc['known_answers'] = known_answers(seeds)
    s1 = []
    for f in sorted((ROOT / 'reports' / 's1').glob('*.json')):
        if a.skip_100n and '100n' in f.name:
            continue
        say('S1', f.name)
        s1.append(validation.s1_compare(f))
        s1.append(validation.s1_compare(f, cycle_s=5.0))  # sensitivity: KAI cycles about every second
    doc['against_real_kai'] = s1
    doc['runtime_s'] = round(time.time() - started)
    (OUT / 'twin_validation.json').write_text(json.dumps(doc, indent=1, default=str), encoding='utf-8')
    say('written', OUT / 'twin_validation.json')


if __name__ == '__main__':
    main()
