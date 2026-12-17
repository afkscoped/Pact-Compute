"""Digital-twin experiments for the paper (simulated, openb trace). Writes paper/data/twin_results.json.

Run from pact-compute/ with PYTHONPATH=backend and PACT_LIVE_CARBON=0:  python ../paper/run_twin.py
"""
import json
import pathlib
import time
from multiprocessing import Pool

from pact.platform.twin.engine import TwinConfig, run

BASE = dict(trace='openb', nodes=8, hours=24.0, carbon='recorded')
SEEDS = [1, 2, 3, 4, 5]
CONFIGS = {
    'binpack_reclaim': {},
    'spread_reclaim': {'strategy': 'spread'},
    'binpack_no_reclaim': {'reclaim': False},
    'dishonest_verified': {'dishonest_fraction': 0.25},
    'dishonest_unverified': {'dishonest_fraction': 0.25, 'verification': False},
    'carbon_aware': {'carbon_aware': True},
    'failures_ckpt10': {'mtbf_hours': 300.0, 'checkpoint_minutes': 10.0},
    'failures_ckpt60': {'mtbf_hours': 300.0, 'checkpoint_minutes': 60.0},
}
OUT = pathlib.Path(__file__).resolve().parent / 'data' / 'twin_results.json'


def one(job):
    name, seed = job
    t = time.time()
    r = run(TwinConfig(**BASE, **CONFIGS[name], seed=seed))
    r.pop('series', None)
    return name, seed, r, round(time.time() - t, 1)


if __name__ == '__main__':
    OUT.parent.mkdir(parents=True, exist_ok=True)
    jobs = [(n, s) for n in CONFIGS for s in SEEDS]
    results = {n: {} for n in CONFIGS}
    with Pool(12) as pool:
        for name, seed, r, secs in pool.imap_unordered(one, jobs):
            results[name][seed] = r
            print(f'{name} seed {seed}: {secs} s', flush=True)
    OUT.write_text(json.dumps({'base': BASE, 'seeds': SEEDS, 'configs': CONFIGS, 'results': results}, indent=1),
                   encoding='utf-8')
    print('written', OUT)
