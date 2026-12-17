"""Carbon estimation chain and carbon-aware deferral for the v2 platform.

Estimation chain, shown step by step in the console (Carbon page) and in every job's carbon receipt:

  energy (J)      measured: the metered board energy of each 10 s interval (NVML power on real GPUs);
                  calibrated: the same metering of the calibrated simulator's power on simulated GPUs
  x PUE           modelled: facility overhead (cooling, power conversion); the value and its source are stated
  x intensity     real trace: NESO Great Britain carbon intensity (live forecast, cached or the recorded October 2025
                  sample, as pact.carbon.gb_feed labels it); or an India grid average factor marked as to be checked
                  against the CEA CO2 Baseline Database until it is verified
  = gCO2          per interval, summed per job

Deferral (the scheduling side): a flexible batch or training job that states a finish-by deadline may wait for a
cleaner half hour, as long as it can still finish by its deadline. Interactive and inference work never waits. The
rule follows Wiesner et al., "Let's Wait Awhile" (Middleware 2021): shift delay-tolerant work in time within its
slack, using the grid operator's forecast (no hindsight). Each decision records the intensity now, the chosen slot,
the slack used and the expected CO2 saved.
"""
import time
from functools import lru_cache

from . import calibration, catalog
from .workloads import TEMPLATES

SLOT_S = 1800.0                  # NESO publishes half-hourly intensity
MIN_SAVING = 0.05                # defer only for at least 5 % less CO2 than starting now
FLEXIBLE_KINDS = ('batch', 'train', 'distributed')
NEVER_WAIT = ('interactive', 'inference')

PUE = {
    'value': 1.58, 'provenance': 'modelled',
    'source': 'Uptime Institute Global Data Center Survey 2023: industry average annual PUE 1.58',
    'alternatives': [
        {'value': 1.0, 'label': 'No facility overhead (a desktop or laptop GPU in an office)'},
        {'value': 1.1, 'label': 'Hyperscale data centre (Google fleet average, about 1.10 in its 2023 environmental report)'},
    ],
}
FACTORS = {
    'gb': {'label': 'Great Britain grid, NESO (half-hourly)', 'provenance': 'real-trace',
           'source': 'National Energy System Operator carbon intensity API (api.carbonintensity.org.uk); recorded sample '
                     'PACT-Compute-data-preflight/neso_gb_2025-10-01_to_2025-10-29.json'},
    'india': {'label': 'India grid average (constant)', 'g_per_kwh': 716.0, 'provenance': 'modelled',
              'source': 'India grid weighted average emission factor, about 0.716 kgCO2/kWh. To be checked against the CEA '
                        'CO2 Baseline Database (Central Electricity Authority) before it is quoted as verified.',
              'verified': False},
}
REFERENCES = [
    'Wiesner, Behnke, Scheinert, Gontarska, Thamsen. Let\'s Wait Awhile: How Temporal Workload Shifting Can Reduce Carbon '
    'Emissions in the Cloud. Middleware 2021.',
    'Radovanovic et al. Carbon-Aware Computing for Datacenters. IEEE Transactions on Power Systems, 2022.',
    'Henderson et al. Towards the Systematic Reporting of the Energy and Carbon Footprints of Machine Learning. JMLR 2020.',
    'Lacoste, Luccioni, Schmidt, Dandres. Quantifying the Carbon Emissions of Machine Learning. 2019 (arXiv:1910.09700).',
]


# ---------------------------------------------------------------- intensity

def gb_series(now=None):
    """Half-hourly GB intensity from now for the next 24 h, with its source (live, cached or recorded)."""
    from .. import carbon
    feed = carbon.gb_feed(now)
    return feed['intervals'], feed['source'], feed['note']


@lru_cache(maxsize=1)
def _recorded_day():
    from .. import carbon
    return tuple(i['intensity'] for i in carbon._recorded(0.0))  # 48 half hours from 00:00 UTC


def recorded_at(t):
    """Recorded NESO intensity for the half hour of day of `t` (UTC). Used for past intervals when no live or cached
    forecast covers them; labelled 'recorded'."""
    return _recorded_day()[int(t % 86400 // SLOT_S)]


def intensity_at(t, factor='gb', series=None):
    if factor == 'india':
        return FACTORS['india']['g_per_kwh'], 'modelled'
    for i in series or ():
        if i['start'] <= t < i['end']:
            return i['intensity'], 'forecast'
    return recorded_at(t), 'recorded'


def mean_intensity(series, start, seconds):
    """Time-weighted mean intensity over [start, start + seconds) from a half-hourly series; None if not covered."""
    end, total, covered = start + seconds, 0.0, 0.0
    for i in series:
        a, b = max(start, i['start']), min(end, i['end'])
        if b > a:
            total += (b - a) * i['intensity']
            covered += b - a
    return total / covered if covered >= 0.999 * seconds and covered > 0 else None


# ---------------------------------------------------------------- deferral decision (pure)

def plan(series, now, runtime_s, deadline_at, kind, energy_kwh=None, pue=PUE['value'], min_saving=MIN_SAVING, margin_s=SLOT_S):
    """Choose a start time for a job. series: [{'start','end','intensity'}] (the forecast). Returns a decision dict:
    defer (bool), chosen_start, intensity_now / chosen (mean over the run), slack_total_s / slack_used_s and the
    expected CO2 saving. Only flexible kinds with a deadline that leaves slack are ever deferred. The latest start keeps
    `margin_s` (one half hour by default) before the deadline, for queueing once the slot arrives."""
    runtime_s = max(60.0, float(runtime_s))
    base = {'at': now, 'kind': kind, 'runtime_s': runtime_s, 'deadline_at': deadline_at, 'defer': False, 'chosen_start': now,
            'slack_total_s': max(0.0, (deadline_at or now) - runtime_s - now), 'slack_used_s': 0.0, 'pue': pue}
    horizon = min(series[-1]['end'] if series else now, now + 24 * 3600)
    window = min(runtime_s, max(0.0, horizon - now))
    now_mean = mean_intensity(series, now, window) if window > 0 else None
    base['intensity_now'] = round(now_mean, 1) if now_mean is not None else None
    if kind in NEVER_WAIT:
        return {**base, 'reason': 'Interactive and inference work never waits for a cleaner grid.', 'chosen_intensity': base['intensity_now']}
    if kind not in FLEXIBLE_KINDS or not deadline_at:
        return {**base, 'reason': 'No finish-by deadline: the job starts as soon as capacity allows.', 'chosen_intensity': base['intensity_now']}
    latest = deadline_at - runtime_s - margin_s
    if latest <= now or now_mean is None:
        return {**base, 'reason': 'No slack: starting later would miss the deadline.', 'chosen_intensity': base['intensity_now']}
    candidates = [now] + [i['start'] for i in series if now < i['start'] <= latest and i['start'] + window <= horizon]
    scored = [(mean_intensity(series, c, window), c) for c in candidates]
    scored = [(v, c) for v, c in scored if v is not None]
    best_v, best_c = min(scored, key=lambda vc: (round(vc[0], 6), vc[1]))
    saving = (now_mean - best_v) / now_mean if now_mean else 0.0
    out = {**base, 'chosen_intensity': round(best_v, 1), 'saving_fraction': round(max(0.0, saving), 4)}
    if energy_kwh is not None:
        out['energy_kwh_est'] = round(energy_kwh, 4)
        out['co2_now_g'] = round(energy_kwh * pue * now_mean, 1)
        out['co2_chosen_g'] = round(energy_kwh * pue * best_v, 1)
        out['co2_saved_g'] = round(max(0.0, out['co2_now_g'] - out['co2_chosen_g']), 1)
    if best_c <= now or saving < min_saving:
        return {**out, 'chosen_start': now, 'chosen_intensity': base['intensity_now'], 'co2_chosen_g': out.get('co2_now_g'),
                'co2_saved_g': 0.0 if energy_kwh is not None else None,
                'reason': f'Starting now is within {min_saving:.0%} of the cleanest slot before the deadline.'}
    return {**out, 'defer': True, 'chosen_start': best_c, 'slack_used_s': best_c - now,
            'reason': f'Waiting {(best_c - now) / 3600:.1f} h for a {saving:.0%} cleaner grid; it still finishes before its deadline.'}


# ---------------------------------------------------------------- estimates for a workload

def planned_runtime_s(workload):
    from .simulated import planned_seconds
    return planned_seconds(workload)


def estimated_power_w(template, catalog_ids):
    """Calibrated board power of the template on the pool's GPUs (mean over them)."""
    util = calibration.profile(template)['mean']
    ids = list(catalog_ids) or [catalog.REFERENCE_GPU]
    return sum(calibration.power_w(calibration.gpu_params(c), util) for c in ids) / len(ids)


def deadline_of(workload):
    return (workload.spec.get('carbon') or {}).get('deadline_at')


def decide(workload, catalog_ids, now=None, series=None):
    """The deferral decision for one pending workload (None if it is not flexible)."""
    now = now or time.time()
    deadline = deadline_of(workload)
    if not deadline:
        return None
    runtime = planned_runtime_s(workload)
    count = max(1, int(workload.spec.get('count', 1)))
    energy_kwh = estimated_power_w(workload.template, catalog_ids) * count * runtime / 3.6e6
    if series is None:
        series, source, _ = gb_series(now)
    else:
        source = 'given'
    out = plan(series, now, runtime, deadline, workload.kind, energy_kwh)
    out['intensity_source'] = source
    out['power_source'] = calibration.tag()
    return out


# ---------------------------------------------------------------- receipts (per interval, per job)

def receipt(intervals, workload, factor='gb', pue=None, series=None):
    """Carbon receipt for one workload from its metered intervals: energy x PUE x intensity, per interval, plus the
    counterfactual "if it had run immediately" (same energy profile shifted to the submission time)."""
    pue = PUE['value'] if pue is None else pue
    rows, total_kwh, total_g, sources = [], 0.0, 0.0, set()
    for iv in sorted(intervals, key=lambda i: i.start):
        kwh = (iv.energy_j or 0.0) / 3.6e6
        g_kwh, src = intensity_at(iv.start, factor, series)
        sources.add(src)
        g = kwh * pue * g_kwh
        total_kwh += kwh
        total_g += g
        rows.append({'start': iv.start, 'end': iv.end, 'energy_j': iv.energy_j, 'intensity': round(g_kwh, 1), 'g_co2': round(g, 3),
                     'status': iv.status})
    started = rows[0]['start'] if rows else None
    submitted = workload.created_at
    shift = (started - submitted) if started and submitted else 0.0
    counter = 0.0
    for r in rows:
        g_kwh, _ = intensity_at(r['start'] - shift, factor, series)
        counter += (r['energy_j'] or 0.0) / 3.6e6 * pue * g_kwh
    decision = (workload.spec.get('carbon') or {}).get('decision')
    energy_kind = {'real': 'measured', 'simulated': 'calibrated'}.get(workload.provenance, 'measured and calibrated')
    return {'workload_id': workload.id, 'name': workload.name, 'template': workload.template, 'kind': workload.kind, 'status': workload.status,
            'provenance': workload.provenance, 'energy_provenance': energy_kind, 'factor': factor, 'factor_info': FACTORS[factor],
            'pue': pue, 'pue_source': PUE['source'], 'intensity_sources': sorted(sources),
            'energy_kwh': round(total_kwh, 5), 'g_co2': round(total_g, 2), 'intervals': rows[-200:], 'interval_count': len(rows),
            'submitted_at': submitted, 'started_at': started, 'waited_s': round(shift, 1),
            'if_run_immediately_g': round(counter, 2), 'saved_g': round(counter - total_g, 2), 'decision': decision,
            'chain': [
                {'step': 'Energy', 'value': round(total_kwh, 5), 'unit': 'kWh', 'provenance': energy_kind,
                 'how': 'Sum of the metered board energy of each 10 s interval (mean NVML power x 10 s x GPUs).'},
                {'step': 'x PUE', 'value': pue, 'unit': '', 'provenance': PUE['provenance'], 'how': PUE['source']},
                {'step': 'x grid intensity', 'value': round(total_g / (total_kwh * pue), 1) if total_kwh else None, 'unit': 'gCO2/kWh (energy-weighted)',
                 'provenance': FACTORS[factor]['provenance'], 'how': FACTORS[factor]['source']},
                {'step': '= emissions', 'value': round(total_g, 2), 'unit': 'gCO2', 'provenance': 'derived', 'how': 'Per interval, then summed.'},
            ]}


def template_kind(template):
    return (TEMPLATES.get(template) or {}).get('kind')


# ---------------------------------------------------------------- fleet view (Carbon page)

DEFAULT_JOB = {'template': 'resnet50-train', 'count': 1, 'runtime_hours': 1.5, 'finish_within_hours': 12.0,
               'note': 'Preloaded example: a ResNet-50 training run that must finish within 12 hours.'}


def timeline(now, series, factor='gb'):
    """Half-hourly intensity from 24 h ago to 24 h ahead: forecast where one covers the slot, else recorded."""
    first = now - now % SLOT_S - 48 * SLOT_S
    out = []
    for k in range(96):
        start = first + k * SLOT_S
        value, src = intensity_at(start + 1, factor, series)
        out.append({'start': start, 'end': start + SLOT_S, 'intensity': round(value, 1), 'source': src})
    return out


def fleet(db, workloads, factor='gb', pue=None, now=None):
    from sqlalchemy import select
    from .models import MeterInterval
    now = now or time.time()
    series, source, note = gb_series(now)
    pue = PUE['value'] if pue is None else pue
    ids = [w.id for w in workloads]
    by_w = {}
    if ids:
        for iv in db.scalars(select(MeterInterval).where(MeterInterval.workload_id.in_(ids))):
            by_w.setdefault(iv.workload_id, []).append(iv)
    jobs, total = [], {'energy_kwh': 0.0, 'g_co2': 0.0, 'if_run_immediately_g': 0.0, 'saved_g': 0.0, 'deferred_jobs': 0, 'jobs': 0}
    for w in workloads:
        r = receipt(by_w.get(w.id, []), w, factor, pue, series)
        decision = r['decision']
        start = w.started_at or (decision or {}).get('chosen_start')
        runtime = (decision or {}).get('runtime_s') or 0
        end = w.finished_at or (now if w.started_at else (start + runtime if start else None))
        jobs.append({k: r[k] for k in ('workload_id', 'name', 'template', 'kind', 'status', 'provenance', 'energy_provenance', 'energy_kwh',
                                       'g_co2', 'if_run_immediately_g', 'saved_g', 'submitted_at', 'started_at', 'waited_s', 'interval_count',
                                       'intensity_sources')}
                    | {'start': start, 'end': end, 'decision': decision, 'deferred': bool((decision or {}).get('defer'))})
        if r['interval_count'] or decision:
            total['jobs'] += 1
            total['energy_kwh'] += r['energy_kwh']
            total['g_co2'] += r['g_co2']
            total['if_run_immediately_g'] += r['if_run_immediately_g']
            total['saved_g'] += r['saved_g']
            total['deferred_jobs'] += bool((decision or {}).get('defer'))
    total = {k: round(v, 3) if isinstance(v, float) else v for k, v in total.items()}
    return {'factor': factor, 'factors': FACTORS, 'pue': pue, 'pue_info': PUE, 'intensity_source': source, 'intensity_note': note,
            'timeline': timeline(now, series, factor), 'now': now, 'jobs': jobs, 'totals': total, 'references': REFERENCES,
            'default_job': {**DEFAULT_JOB, 'plan': what_if(DEFAULT_JOB['template'], DEFAULT_JOB['count'], DEFAULT_JOB['runtime_hours'],
                                                           DEFAULT_JOB['finish_within_hours'], factor, pue, now, series)},
            'min_saving': MIN_SAVING, 'flexible_kinds': FLEXIBLE_KINDS, 'never_wait': NEVER_WAIT, 'evaluation': evaluation()}


def evaluation():
    """Summary of scripts/carbon_eval.py (reports/carbon/carbon-eval.json) when the repository's reports are present."""
    import json
    path = calibration.REPO / 'reports' / 'carbon' / 'carbon-eval.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return {'summary': data['summary'], 'config': data['config']}


def what_if(template, count, runtime_hours, finish_within_hours, factor='gb', pue=None, now=None, series=None, catalog_ids=None):
    """The deferral decision a job would get if submitted now (writes nothing)."""
    now = now or time.time()
    if series is None:
        series, _, _ = gb_series(now)
    if factor == 'india':
        series = [{'start': now - now % SLOT_S + k * SLOT_S, 'end': now - now % SLOT_S + (k + 1) * SLOT_S,
                   'intensity': FACTORS['india']['g_per_kwh']} for k in range(48)]
    kind = template_kind(template) or 'batch'
    runtime = float(runtime_hours) * 3600
    energy_kwh = estimated_power_w(template, catalog_ids or [catalog.REFERENCE_GPU]) * max(1, int(count)) * runtime / 3.6e6
    out = plan(series, now, runtime, now + float(finish_within_hours) * 3600 if finish_within_hours else None, kind, energy_kwh,
               PUE['value'] if pue is None else pue)
    return {**out, 'template': template, 'count': count, 'power_w_est': round(estimated_power_w(template, catalog_ids or [catalog.REFERENCE_GPU]), 1),
            'power_source': calibration.tag(), 'factor': factor}
