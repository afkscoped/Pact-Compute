"""Real-trace demand for the campus market (robustness check).

The default campus market draws student jobs from modelled distributions. This module replaces two of those
modelled pieces with real measurements from the Alibaba GPU cluster trace (OpenB, `openb_pod_list_gpuspec33.csv`,
SHA-256 checked against the download manifest):

- *when* jobs arrive: the real number of GPU pods created in each hour of the trace's collection window (the
  last ~35 days; earlier months only hold a trickle of long-running pods created before collection began),
  normalised to an average of 1, replaces the modelled hour-of-day curve. Each seed starts at a different point
  in the real trace, so different seeds see different real weeks.
- *how long* jobs run: real GPU pod lifetimes (scheduled to deleted), rounded up to whole hours and capped at 24,
  replace the modelled log-normal job length.

The total amount of GPU work is kept equal to the modelled market ("load-matched"): the real trace has many short
jobs, so the arrival rate is scaled up until the expected GPU-hours per hour match. That way the check tests the
*shape* of real demand (burstiness and job lengths), not simply more or less demand.

Kept modelled, because no real campus data exists: the semester calendar (deadline and exam weeks), students'
willingness to pay, patience and deadlines.
"""
import math
import random
from contextlib import contextmanager
from functools import lru_cache

MODE = {'value': 'synthetic'}
MAX_HOURS = 24


@contextmanager
def mode(value):
    """Run the market with 'synthetic' (default) or 'trace' demand inside this block."""
    if value not in ('synthetic', 'trace'):
        raise ValueError('Demand mode must be synthetic or trace.')
    previous = MODE['value']
    MODE['value'] = value
    try:
        yield
    finally:
        MODE['value'] = previous


def current():
    return MODE['value']


@lru_cache(maxsize=1)
def synthetic_mean_hours():
    """Expected job length of the modelled market: max(1, round(lognormal(0.7, 0.6))), estimated once with a fixed seed."""
    rng = random.Random('campus-demand-synthetic-mean')
    draws = [max(1, int(round(rng.lognormvariate(0.7, 0.6)))) for _ in range(200_000)]
    return sum(draws) / len(draws)


def synthetic_mean_diurnal():
    """Average of the modelled hour-of-day curve, so real arrivals are scaled to the same daily volume."""
    from .market import calendar_multiplier, demand_multiplier
    return sum(demand_multiplier(h) / calendar_multiplier(h) for h in range(24)) / 24


@lru_cache(maxsize=1)
def profile():
    """Hourly arrival shape and job lengths measured from the verified Alibaba GPU pod trace."""
    from .. import datasets

    rows = datasets.csv_rows(datasets.verified_file(datasets.source_index(), datasets.PODS))
    pods = []
    for row in rows:
        gpu = datasets.number(row, 'num_gpu')
        created = datasets.number(row, 'creation_time')
        if gpu and created is not None and created >= 0:
            pods.append((created, datasets.number(row, 'scheduled_time'), datasets.number(row, 'deletion_time')))
    # The snapshot also lists a few long-running pods created months before collection started; the dense
    # collection window is where daily arrivals reach a quarter of the typical (median) day of the last 30 days.
    last_day = max(p[0] for p in pods) // 86400
    daily = [0] * (last_day + 1)
    for created, _, _ in pods:
        daily[created // 86400] += 1
    typical = sorted(daily[-30:])[15]
    start_day = next(d for d, n in enumerate(daily) if n >= 0.25 * typical)
    window = [p for p in pods if p[0] >= start_day * 86400]
    arrivals = [p[0] for p in window]
    hours = [min(MAX_HOURS, max(1, math.ceil((deleted - started) / 3600)))
             for _, started, deleted in window if started is not None and deleted is not None and deleted > started]
    first = min(arrivals) // 3600
    counts = [0] * (max(arrivals) // 3600 - first + 1)
    for value in arrivals:
        counts[value // 3600 - first] += 1
    average = sum(counts) / len(counts)
    multipliers = [c / average for c in counts]
    mean_hours = sum(hours) / len(hours)
    variance = sum((c - average) ** 2 for c in counts) / len(counts)
    return {
        'source': datasets.PODS, 'gpu_pods_in_trace': len(pods), 'gpu_pods': len(arrivals), 'window_days': len(counts) / 24,
        'skipped_before_window': len(pods) - len(window), 'trace_hours': len(counts), 'jobs_with_length': len(hours),
        'arrivals_per_hour': round(average, 3), 'burstiness': round(variance / average, 2),
        'hours_without_arrivals': round(sum(1 for c in counts if c == 0) / len(counts), 3),
        'mean_job_hours': round(mean_hours, 3), 'synthetic_mean_job_hours': round(synthetic_mean_hours(), 3),
        'synthetic_mean_hour_of_day_multiplier': round(synthetic_mean_diurnal(), 4),
        'load_scale': round(synthetic_mean_hours() * synthetic_mean_diurnal() / mean_hours, 4),
        'job_hours_share': {str(h): round(hours.count(h) / len(hours), 4) for h in (1, 2, 3, 4, 6, 12, 24)},
        '_multipliers': multipliers, '_hours': hours,
    }


def public_profile():
    return {k: v for k, v in profile().items() if not k.startswith('_')}


def trace_multiplier(tick, seed):
    """Real arrival intensity for this hour; each seed starts at its own offset in the trace."""
    series = profile()['_multipliers']
    offset = random.Random(f'campus-demand-offset:{seed}').randrange(len(series))
    return series[(offset + tick) % len(series)]


def trace_hours(rng):
    return rng.choice(profile()['_hours'])
