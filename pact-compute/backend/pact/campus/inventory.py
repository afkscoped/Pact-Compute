"""Campus GPU inventory: observed facility data plus a seeded Monte Carlo estimate for what no page states.

Every number carries a provenance level (observed, derived, estimated). The estimator combines
  * observed central HPC counts (national-mission and institute pages),
  * student numbers (NIRF where available, otherwise ranges),
  * priors for lab seats, discrete-GPU shares and opt-in rates,
  * the relative laptop-GPU mix from the Steam Hardware Survey,
and reports the median and a 90% interval for every pool and GPU model.
"""
import json
import math
import random
from functools import lru_cache
from pathlib import Path
from statistics import median

DATA = Path(__file__).with_name('data')
REFERENCE_GPU = 'rtx-3060'

# Job classes used by the campus simulator. Efficiencies are modelling assumptions (fraction of peak a
# well-tuned job reaches); they are documented here and varied in sensitivity runs.
JOB_CLASSES = {
    'notebook': {'label': 'Notebook or small model', 'min_vram_gb': 4, 'compute': 'fp32', 'eff': 0.35, 'bw_weight': 0.3},
    'cnn_train': {'label': 'CNN training (mixed precision)', 'min_vram_gb': 6, 'compute': 'tensor', 'eff': 0.30, 'bw_weight': 0.3},
    'llm_finetune': {'label': 'LoRA fine-tune of a 7B model', 'min_vram_gb': 12, 'compute': 'tensor', 'eff': 0.25, 'bw_weight': 0.6},
    'llm_inference': {'label': 'LLM inference / evaluation', 'min_vram_gb': 8, 'compute': 'tensor', 'eff': 0.20, 'bw_weight': 0.9},
}

POOLS = ('hpc', 'research', 'lab', 'laptop')
POOL_LABELS = {'hpc': 'Central HPC (market share)', 'research': 'Research workstations (shared share)',
               'lab': 'Teaching-lab desktops', 'laptop': 'Student laptops (opted in)'}


@lru_cache(maxsize=1)
def catalog():
    raw = json.loads((DATA / 'gpu_catalog.json').read_text(encoding='utf-8'))
    return {gpu['id']: gpu for gpu in raw['gpus']}, raw


@lru_cache(maxsize=1)
def institutions_raw():
    return json.loads((DATA / 'institutions.json').read_text(encoding='utf-8'))


def institutions():
    return [{'id': item['id'], 'name': item['name']} for item in institutions_raw()['institutions']]


def institution(institution_id):
    for item in institutions_raw()['institutions']:
        if item['id'] == institution_id:
            return item
    raise KeyError(institution_id)


def supported(gpu):
    _, raw = catalog()
    return gpu['cc'] >= raw['min_supported_cc']


def throughput(gpu, job_class):
    """Roofline-style effective throughput (arbitrary units) of one GPU for one job class."""
    spec = JOB_CLASSES[job_class]
    if gpu['vram_gb'] < spec['min_vram_gb'] or not supported(gpu):
        return 0.0
    peak = gpu['tensor_fp16_tflops'] if spec['compute'] == 'tensor' and gpu['tensor_fp16_tflops'] else gpu['fp32_tflops']
    compute = peak * spec['eff']
    memory = gpu['bandwidth_gbs'] / 10.0
    w = spec['bw_weight']
    # Weighted harmonic mean: bandwidth-heavy classes are limited mostly by memory bandwidth.
    return 1.0 / ((1 - w) / compute + w / memory)


@lru_cache(maxsize=1)
def speed_table():
    gpus, _ = catalog()
    table = {}
    for job_class in JOB_CLASSES:
        reference = throughput(gpus[REFERENCE_GPU], job_class)
        for gpu_id, gpu in gpus.items():
            table[gpu_id, job_class] = round(throughput(gpu, job_class) / reference, 3) if reference else 0.0
    return table


def relative_speed(gpu_id, job_class):
    return speed_table()[gpu_id, job_class]


def _beta(rng, prior):
    mean, k = prior['mean'], prior['k']
    return rng.betavariate(mean * k, (1 - mean) * k)


def _value(rng, field):
    if 'value' in field:
        return field['value']
    return rng.uniform(field['low'], field['high'])


def _split(rng, total, mix):
    """Multinomial split of a count over a weighted GPU mix."""
    weights = [entry.get('weight', entry.get('share_pct')) for entry in mix]
    norm = sum(weights)
    counts = {entry['gpu']: 0 for entry in mix}
    whole = int(total)
    if rng.random() < total - whole:
        whole += 1
    for _ in range(whole):
        pick = rng.random() * norm
        for entry, weight in zip(mix, weights):
            pick -= weight
            if pick <= 0:
                counts[entry['gpu']] += 1
                break
    return counts


def draw(item, rng, priors, laptop_mix):
    students = item['students']
    ug, pg, phd = (_value(rng, students[key]) for key in ('ug', 'pg', 'phd'))
    intake = _value(rng, students['ug_intake'])
    pools = {}
    hpc_share = _beta(rng, priors['hpc_market_share'])
    hpc = {}
    for system in item['hpc']:
        hpc[system['gpu']] = hpc.get(system['gpu'], 0) + system['count'] * hpc_share
    pools['hpc'] = {gpu: round(count) for gpu, count in hpc.items()}
    research_total = (phd * _beta(rng, priors['compute_phd_share']) * rng.uniform(*priors['gpus_per_compute_phd'].values())
                      * _beta(rng, priors['research_opt_in']))
    pools['research'] = _split(rng, research_total, priors['research_mix'])
    lab_total = intake * rng.uniform(*priors['lab_seats_per_ug_intake'].values()) * _beta(rng, priors['lab_dgpu_share'])
    pools['lab'] = _split(rng, lab_total, priors['lab_mix'])
    laptops = (ug + pg) * _beta(rng, priors['laptop_ownership']) * _beta(rng, priors['nvidia_dgpu_share']) * _beta(rng, priors['laptop_opt_in'])
    pools['laptop'] = _split(rng, laptops, laptop_mix)
    return pools


def estimate(institution_id='iit-bombay', draws=400, seed=2026):
    raw = institutions_raw()
    item = institution(institution_id)
    rng = random.Random(f'{institution_id}:{seed}')
    samples = [draw(item, rng, raw['priors'], raw['laptop_gpu_mix']['weights']) for _ in range(draws)]
    gpus, _ = catalog()
    pools = []
    for pool in POOLS:
        models = sorted({gpu for sample in samples for gpu in sample[pool]})
        rows = []
        for gpu_id in models:
            values = sorted(sample[pool].get(gpu_id, 0) for sample in samples)
            spec = gpus[gpu_id]
            rows.append({'gpu': gpu_id, 'name': spec['name'], 'vram_gb': spec['vram_gb'], 'power_w': spec['power_w'],
                         'supported': supported(spec),
                         'p5': values[int(.05 * (draws - 1))], 'p50': median(values), 'p95': values[int(.95 * (draws - 1))]})
        totals = sorted(sum(sample[pool].values()) for sample in samples)
        pools.append({'pool': pool, 'label': POOL_LABELS[pool], 'models': rows,
                      'total': {'p5': totals[int(.05 * (draws - 1))], 'p50': median(totals), 'p95': totals[int(.95 * (draws - 1))]}})
    observed = [{**system, 'name': gpus[system['gpu']]['name']} for system in item['hpc']]
    return {'institution': {'id': item['id'], 'name': item['name']}, 'draws': draws, 'seed': seed,
            'students': item['students'], 'observed_hpc': observed, 'pools': pools,
            'method': ('Monte Carlo over priors; HPC counts are observed or derived, then scaled by a sampled share '
                       'offered to the campus market. Laptop models follow the Steam survey mix.')}


def median_fleet(institution_id='iit-bombay', seed=2026):
    """A concrete fleet (median counts) used as the simulator's default inventory."""
    result = estimate(institution_id, seed=seed)
    fleet = []
    for pool in result['pools']:
        for row in pool['models']:
            count = int(round(row['p50']))
            if count > 0 and row['supported']:
                fleet.append({'pool': pool['pool'], 'gpu': row['gpu'], 'count': count})
    return fleet


def availability(pool, hour, weekday):
    """Probability that one GPU of this pool is online and offered at a given local hour."""
    weekend = weekday >= 5
    if pool == 'hpc':
        return 1.0
    if pool == 'research':
        return 0.55 if (hour >= 20 or hour < 8 or weekend) else 0.25
    if pool == 'lab':
        return 0.95 if (weekend or hour >= 18 or hour < 8) else 0.0
    if hour >= 19 or hour < 1:
        return 0.6 if not weekend else 0.5
    if 1 <= hour < 8:
        return 0.2
    return 0.25 if weekend else 0.1


def carbon_intensity(hour, day=0):
    """Hourly grid intensity (g CO2/kWh) for an Indian regional grid.

    Anchored on the national average emission factor of about 710 g/kWh (Central Electricity Authority
    CO2 baseline database, FY 2022-23) with a modest solar dip around midday. The shape is an
    assumption, labelled as such in the UI; real hourly data can replace it.
    """
    solar = max(0.0, math.cos((hour - 13) / 12 * math.pi * 2)) if 8 <= hour <= 18 else 0.0
    weekly = 1.0 - (0.02 if day % 7 >= 5 else 0.0)
    return round(710 * weekly * (1.06 - 0.14 * solar), 1)
