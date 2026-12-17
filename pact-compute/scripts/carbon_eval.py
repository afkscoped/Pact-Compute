"""Carbon-agnostic vs carbon-aware scheduling in the digital twin, on the openb trace with recorded NESO GB intensity.

Each seed samples a different slice of the openb trace and starts simulated time at a different half hour of the
recorded October 2025 NESO month. Both policies run on exactly the same jobs and grid (paired). The carbon-aware
policy is carbon_aware.plan (the same rule as the live v2 scheduler): a batch or training job picks the cleanest
start that still finishes by its deadline (arrival + slack + runtime); inference and interactive work never waits.

Reported with 95 % bootstrap confidence intervals over seeds: CO2 attributable to jobs (power above idle x
intensity) and its relative saving, p95 start delay of deferrable jobs, and deadline misses.

Usage (from pact-compute/):  python scripts/carbon_eval.py [--seeds 20] [--nodes 8] [--hours 36] [--load 0.5] [--slack 6]
A light configuration by default (8 openb nodes, 36 h, offered load 0.5): larger ones are quadratic in the backlog
and too heavy for a laptop. Output: ../reports/carbon/carbon-eval.json and carbon-eval.md.
"""
import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

from pact.platform import calibration, carbon_aware  # noqa: E402
from pact.platform.twin import engine, traces  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / 'reports' / 'carbon'


def boot(values, reps=10000, seed=0):
    rng = random.Random(seed)
    n = len(values)
    means = sorted(statistics.fmean(rng.choice(values) for _ in range(n)) for _ in range(reps))
    return {'mean': round(statistics.fmean(values), 4), 'ci95': [round(means[int(0.025 * reps)], 4), round(means[int(0.975 * reps) - 1], 4)], 'n': n}


def run(args):
    month = len(traces.carbon_series())
    rows = []
    for seed in range(args.seeds):
        offset = random.Random(1000 + seed).randrange(month)
        out = {}
        for aware in (False, True):
            cfg = engine.TwinConfig(trace='openb', nodes=args.nodes, hours=args.hours, seed=seed, synthetic_load=args.load, verification=False,
                                    carbon_aware=aware, carbon_policy='window', carbon_defer_hours=args.slack, carbon_offset_slots=offset)
            r = engine.run(cfg)
            d = r['deferrable']
            out['aware' if aware else 'agnostic'] = {
                'job_carbon_kg': r['summary']['job_carbon_kg'], 'fleet_carbon_kg': r['summary']['carbon_kg'], 'energy_kwh': r['summary']['energy_kwh'],
                'p95_delay_h': (d['p95_delay_s'] or 0) / 3600, 'deadline_jobs': d['deadline_jobs'], 'deadline_misses': d['deadline_misses'],
                'deferred_jobs': r['summary']['carbon_deferred_jobs'], 'jobs_completed': r['summary']['jobs_completed'], 'runtime_s': r['runtime_s']}
        a, c = out['agnostic'], out['aware']
        rows.append({'seed': seed, 'carbon_offset_slots': offset, **out,
                     'job_co2_saved_kg': round(a['job_carbon_kg'] - c['job_carbon_kg'], 4),
                     'job_co2_saved_pct': round(100 * (a['job_carbon_kg'] - c['job_carbon_kg']) / a['job_carbon_kg'], 3) if a['job_carbon_kg'] else 0.0,
                     'fleet_co2_saved_pct': round(100 * (a['fleet_carbon_kg'] - c['fleet_carbon_kg']) / a['fleet_carbon_kg'], 3) if a['fleet_carbon_kg'] else 0.0})
        print(f'seed {seed}: saved {rows[-1]["job_co2_saved_pct"]:.2f} % of job CO2, p95 delay {c["p95_delay_h"]:.2f} h, misses {a["deadline_misses"]} -> {c["deadline_misses"]}', flush=True)
    miss = lambda k: [r[k]['deadline_misses'] / r[k]['deadline_jobs'] * 100 if r[k]['deadline_jobs'] else 0.0 for r in rows]  # noqa: E731
    summary = {
        'job_co2_saved_pct': boot([r['job_co2_saved_pct'] for r in rows]),
        'job_co2_saved_kg': boot([r['job_co2_saved_kg'] for r in rows]),
        'fleet_co2_saved_pct': boot([r['fleet_co2_saved_pct'] for r in rows]),
        'p95_delay_h': {'agnostic': boot([r['agnostic']['p95_delay_h'] for r in rows]), 'aware': boot([r['aware']['p95_delay_h'] for r in rows])},
        'deadline_miss_pct': {'agnostic': boot(miss('agnostic')), 'aware': boot(miss('aware'))},
        'deadline_misses_total': {'agnostic': sum(r['agnostic']['deadline_misses'] for r in rows), 'aware': sum(r['aware']['deadline_misses'] for r in rows),
                                  'judged_jobs': sum(r['aware']['deadline_jobs'] for r in rows)},
    }
    return {'config': {'trace': 'openb (Alibaba GPU cluster, real trace)', 'grid': 'NESO GB recorded October 2025 (real trace), half-hourly',
                       'nodes': args.nodes, 'hours': args.hours, 'offered_load': args.load, 'slack_hours': args.slack, 'seeds': args.seeds,
                       'min_saving': carbon_aware.MIN_SAVING, 'policy': 'carbon_aware.plan (window), decided at arrival from the 24 h forecast',
                       'power_model': calibration.tag(), 'bootstrap': '10000 resamples of seeds, percentile 95 % CI'},
            'summary': summary, 'seeds': rows, 'references': carbon_aware.REFERENCES,
            'provenance': 'simulated (twin) on real traces; power calibrated; PUE not applied (relative comparison)',
            'date': time.strftime('%Y-%m-%d')}


def markdown(res):
    s, c = res['summary'], res['config']
    ci = lambda b, unit='': f"{b['mean']:.2f}{unit} (95 % CI {b['ci95'][0]:.2f} to {b['ci95'][1]:.2f}{unit})"  # noqa: E731
    lines = [f"# Carbon-aware vs carbon-agnostic scheduling ({res['date']})", '',
             f"Digital twin, {c['trace']}, {c['nodes']} nodes, {c['hours']} h, offered load {c['offered_load']}, grid {c['grid']}. "
             f"{c['seeds']} seeds, paired (same jobs and grid for both policies). Deferrable = batch and training; slack {c['slack_hours']} h "
             f"(deadline = arrival + slack + runtime). Power model {c['power_model']}. Light configuration chosen for a laptop; see the script docstring.", '',
             '| Measure | Result |', '|---|---|',
             f"| CO2 attributable to jobs saved | {ci(s['job_co2_saved_pct'], ' %')} |",
             f"| Same, absolute | {ci(s['job_co2_saved_kg'], ' kg')} per run |",
             f"| Whole-fleet CO2 saved (incl. idle draw) | {ci(s['fleet_co2_saved_pct'], ' %')} |",
             f"| p95 start delay of deferrable jobs, agnostic | {ci(s['p95_delay_h']['agnostic'], ' h')} |",
             f"| p95 start delay of deferrable jobs, carbon-aware | {ci(s['p95_delay_h']['aware'], ' h')} |",
             f"| Deadline misses, agnostic | {ci(s['deadline_miss_pct']['agnostic'], ' %')} ({s['deadline_misses_total']['agnostic']} of {s['deadline_misses_total']['judged_jobs']}) |",
             f"| Deadline misses, carbon-aware | {ci(s['deadline_miss_pct']['aware'], ' %')} ({s['deadline_misses_total']['aware']} of {s['deadline_misses_total']['judged_jobs']}) |",
             '', 'Per seed:', '', '| Seed | Grid offset (half hours) | Job CO2 agnostic kg | aware kg | Saved % | p95 delay aware h | Misses agnostic | Misses aware |', '|---|---|---|---|---|---|---|---|']
    for r in res['seeds']:
        lines.append(f"| {r['seed']} | {r['carbon_offset_slots']} | {r['agnostic']['job_carbon_kg']:.3f} | {r['aware']['job_carbon_kg']:.3f} | {r['job_co2_saved_pct']:.2f} | "
                     f"{r['aware']['p95_delay_h']:.2f} | {r['agnostic']['deadline_misses']} | {r['aware']['deadline_misses']} |")
    lines += ['', 'Notes: CO2 here is energy x grid intensity without PUE (a constant factor that cancels in the comparison). Job-attributable CO2 is the '
              'power above idle; the whole-fleet figure includes idle GPUs, which draw the same under both policies, so it moves less. '
              'Deferral is decided once at arrival from the forecast (no hindsight). The twin is a simulation: provenance simulated on real traces.', '',
              'Finding: the saving is real but small, and it is paid for in delay and deadline misses. Jobs deferred to the same cleanest half hour '
              'start together and queue behind each other (herding), so some finish after their deadline even though each plan kept half an hour of '
              'margin. The plan does not yet know how much capacity the chosen slot will have; a capacity-aware plan (spreading deferred work over '
              'the cleanest slots, as in Radovanovic et al. 2022) is the next step.', '',
              'References:', ''] + [f'- {r}' for r in res['references']]
    return '\n'.join(lines) + '\n'


def rewrite_markdown():
    res = json.loads((OUT / 'carbon-eval.json').read_text(encoding='utf-8'))
    (OUT / 'carbon-eval.md').write_text(markdown(res), encoding='utf-8')


def main():
    if '--markdown-only' in sys.argv:
        return rewrite_markdown()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--seeds', type=int, default=20)
    parser.add_argument('--nodes', type=int, default=8)
    parser.add_argument('--hours', type=float, default=36)
    parser.add_argument('--load', type=float, default=0.5)
    parser.add_argument('--slack', type=float, default=6)
    args = parser.parse_args()
    res = run(args)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'carbon-eval.json').write_text(json.dumps(res, indent=1) + '\n', encoding='utf-8')
    (OUT / 'carbon-eval.md').write_text(markdown(res), encoding='utf-8')
    print(json.dumps(res['summary'], indent=1))


if __name__ == '__main__':
    main()
