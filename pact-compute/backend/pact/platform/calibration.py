"""Calibration of the simulated GPUs against real measurements.

Rule: no simulated metric without a source. Every number the simulator and the digital twin produce comes from a
fit to measured telemetry, or carries a tag saying what it is instead:

  measured     read from a real GPU's NVML sensors (the anonymised fixture, reports/calibration/real-telemetry.csv)
  real-trace   a public trace (openb, NESO); not used for GPU physics here
  calibrated   a model whose parameters were fitted to measured data (power line, thermal model, clock line)
  modelled     a stated assumption with no measurement behind it yet (shown as such in the console)
  simulated    an output of the simulator, which inherits the tags of the parameters above

Data actually available (December 2026): 10-second NVML aggregates from two real GPUs that were enrolled in the
faculty demo: an RTX 4050 Laptop (idle and light desktop load only) and a GTX 1650 (idle and one gemm-burn run),
plus three earlier gemm-burn runs on the GTX 1650 summarised in reports/real-gpu/gtx-1650-2026-12-13.json, and the
two passports (benchmarked FP32 and memory bandwidth). No ResNet or BERT telemetry was kept, so the training and
inference profiles are tagged accordingly (one measured summary value, the rest borrowed or modelled).

Fit (calibration) and test (validation) data are kept apart: validate() fits on one GPU and predicts the other, and
checks the gemm-burn profile fitted on the 17 December run against the three 13 December runs.

`python scripts/fit_calibration.py` refits from the fixture and rewrites calibration.json (deterministic).
"""
import csv
import hashlib
import json
import math
import statistics
from functools import lru_cache
from pathlib import Path

from . import catalog

FITTER_VERSION = 1
HERE = Path(__file__).resolve().parent
CALIBRATION_JSON = HERE / 'calibration.json'
REPO = HERE.parents[3]
FIXTURE = REPO / 'reports' / 'calibration' / 'real-telemetry.csv'
GTX_REPORT = REPO / 'reports' / 'real-gpu' / 'gtx-1650-2026-12-13.json'
SEGMENT_GAP_S = 15.0   # consecutive 10 s aggregates further apart than this start a new segment
AGG_S = 10.0           # the fixture holds 10-second means of 1 Hz NVML readings

# Passports measured on the real GPUs (HANDOFF.md progress log, 17 December 2026): benchmarked FP32 and bandwidth.
PASSPORTS = {
    'rtx-4050-laptop': {'fp32_tflops': 7.06, 'mem_bandwidth_gbs': 167.8, 'source': 'passport, owner RTX 4050 Laptop, 17 Dec 2026'},
    'gtx-1650': {'fp32_tflops': 1.55, 'mem_bandwidth_gbs': 173.1, 'source': 'passport, teammate GTX 1650, 17 Dec 2026'},
}
# Boost clocks from NVIDIA spec sheets, used only to scale the fitted clock-vs-utilisation line to unowned GPUs.
BOOST_CLOCK_MHZ = {'a100-40-pcie': 1410, 'a100-80-pcie': 1410, 'h100-sxm': 1980, 'v100-16': 1530, 'v100-32': 1530,
                   'tesla-t4': 1590, 'rtx-4090': 2520, 'rtx-3090': 1695, 'rtx-a6000': 1800, 'rtx-a4000': 1560}
# Arithmetic intensity (FLOP per byte of DRAM traffic) used by the roofline scaling. Modelled estimates:
# GEMM n=4096 FP16 is n/3 FLOP/B by construction; the others are order-of-magnitude values for the default sizes.
INTENSITY = {'gemm-burn': 1365.0, 'resnet50-train': 90.0, 'distributed-train': 90.0, 'bert-finetune': 60.0, 'lora-finetune': 40.0,
             'embeddings': 25.0, 'llm-inference': 8.0, 'workspace': 20.0, 'trace-job': 60.0}

# Template -> where its utilisation profile comes from. 'measured' profiles are fitted from the fixture; a
# 'summary' is one measured number (mean utilisation) with the shape borrowed from the gemm-burn trace; the rest keep
# the template's stated assumption and say so.
PROFILE_SOURCE = {
    'gemm-burn': ('measured', 'gemm-burn', None),
    'resnet50-train': ('summary', 'gemm-burn', (0.99, 'RTX 4050 Laptop ResNet-50 run, 99 % utilisation (HANDOFF.md, 17 Dec 2026)')),
    'distributed-train': ('summary', 'gemm-burn', (0.99, 'same ResNet-50 measurement; gloo traffic not measured')),
}


# ---------------------------------------------------------------- fixture

def load_fixture(path=FIXTURE):
    rows = []
    with Path(path).open(encoding='utf-8') as handle:
        for r in csv.DictReader(handle):
            rows.append({'gpu': r['gpu'], 'catalog_id': r['catalog_id'], 't': float(r['t_s']), 'label': r['label'],
                         'util': float(r['util']) / 100, 'power_w': float(r['power_w']), 'limit_w': float(r['power_limit_w'] or 0) or None,
                         'temp_c': float(r['temp_c']), 'clock': float(r['sm_clock_mhz'] or 0), 'mem_mib': float(r['mem_used_mib'] or 0),
                         'mem_total_mib': float(r['mem_total_mib'] or 0)})
    return rows


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _by(rows, key):
    out = {}
    for r in rows:
        out.setdefault(r[key], []).append(r)
    return out


def _limit(rows):
    limits = [r['limit_w'] for r in rows if r['limit_w']]
    return statistics.median(limits) if limits else None


def _segments(rows):
    segs, cur = [], []
    for r in sorted(rows, key=lambda r: r['t']):
        if cur and (r['t'] - cur[-1]['t'] > SEGMENT_GAP_S or r['t'] <= cur[-1]['t']):
            segs.append(cur)
            cur = []
        cur.append(r)
    if cur:
        segs.append(cur)
    return segs


# ---------------------------------------------------------------- fits

def linfit(xs, ys, weights=None):
    """Weighted least squares y = a + b x. Returns {'a', 'b', 'resid_sd', 'r2', 'n'}."""
    w = weights or [1.0] * len(xs)
    sw = sum(w)
    mx, my = sum(wi * x for wi, x in zip(w, xs)) / sw, sum(wi * y for wi, y in zip(w, ys)) / sw
    sxx = sum(wi * (x - mx) ** 2 for wi, x in zip(w, xs))
    b = sum(wi * (x - mx) * (y - my) for wi, x, y in zip(w, xs, ys)) / sxx if sxx > 1e-12 else 0.0
    a = my - b * mx
    res = [y - (a + b * x) for x, y in zip(xs, ys)]
    ss_res = sum(wi * e * e for wi, e in zip(w, res))
    ss_tot = sum(wi * (y - my) ** 2 for wi, y in zip(w, ys))
    return {'a': round(a, 5), 'b': round(b, 5), 'resid_sd': round(math.sqrt(ss_res / sw), 5),
            'r2': round(1 - ss_res / ss_tot, 4) if ss_tot > 1e-12 else None, 'n': len(xs)}


def fit_power_line(rows):
    """Board power as a share of the enforced power limit, linear in utilisation (0..1)."""
    limit = _limit(rows)
    return {**linfit([r['util'] for r in rows], [r['power_w'] / limit for r in rows]), 'power_limit_w': limit,
            'units': 'power / power limit = a + b * utilisation'}


def fit_clock_line(rows):
    peak = max(r['clock'] for r in rows) or 1.0
    return {**linfit([r['util'] for r in rows], [r['clock'] / peak for r in rows]), 'peak_clock_mhz': round(peak, 1),
            'units': 'SM clock / highest observed clock = a + b * utilisation'}


def fit_thermal(rows):
    """First-order thermal model dT/dt = (R*P - (T - T_amb)) / tau, fitted by least squares on consecutive 10 s means:
    (T[k+1]-T[k])/dt = alpha*P[k] + beta*T[k] + gamma, so tau = -1/beta, R = -alpha/beta, T_amb = -gamma/beta."""
    import numpy as np
    X, y = [], []
    for seg in _segments(rows):
        for a, b in zip(seg, seg[1:]):
            dt = b['t'] - a['t']
            if 5 <= dt <= SEGMENT_GAP_S:
                X.append([a['power_w'], a['temp_c'], 1.0])
                y.append((b['temp_c'] - a['temp_c']) / dt)
    if len(y) < 10:
        return None
    coef, *_ = np.linalg.lstsq(np.asarray(X), np.asarray(y), rcond=None)
    alpha, beta, gamma = (float(c) for c in coef)
    if beta >= -1e-5 or alpha <= 0:
        return {'status': 'unidentifiable', 'n': len(y), 'detail': 'temperature does not rise with board power in this trace '
                '(power range too small; on a laptop the shared cooler is driven by the CPU)'}
    tau, r, t_amb = -1 / beta, -alpha / beta, -gamma / beta
    limit = _limit(rows)
    pred = simulate_temperature(rows, {'tau_s': tau, 'r_c_per_w': r, 't_amb_c': t_amb})
    rmse = math.sqrt(statistics.fmean((p - r_['temp_c']) ** 2 for p, r_ in zip(pred, sorted(rows, key=lambda q: q['t']))))
    return {'status': 'ok', 'tau_s': round(tau, 1), 'r_c_per_w': round(r, 4), 't_amb_c': round(t_amb, 2),
            'rise_at_limit_c': round(r * limit, 2) if limit else None, 'rmse_c': round(rmse, 2), 'n': len(y),
            'units': 'dT/dt = (R*P - (T - T_amb)) / tau'}


def simulate_temperature(rows, thermal, t_amb=None, start=None):
    """Integrate the thermal model over a measured power series (the series' own power is the input); restarts each
    segment from its first measured temperature unless `start` is given."""
    t_amb = thermal['t_amb_c'] if t_amb is None else t_amb
    out = []
    for seg in _segments(rows):
        temp = seg[0]['temp_c'] if start is None else start
        prev = None
        for r in seg:
            if prev is not None:
                dt = r['t'] - prev['t']
                temp = thermal_step(temp, prev['power_w'], dt, thermal['tau_s'], thermal['r_c_per_w'], t_amb)
            out.append(temp)
            prev = r
    return out


def thermal_step(temp, power_w, dt, tau, r, t_amb):
    """Exact solution of the first-order model for a constant power over dt seconds."""
    target = t_amb + r * power_w
    return target + (temp - target) * math.exp(-dt / max(tau, 1e-6))


def autocorr(series, lag=1):
    if len(series) <= lag + 2:
        return None
    m = statistics.fmean(series)
    var = sum((x - m) ** 2 for x in series)
    if var < 1e-12:
        return None
    return sum((series[i] - m) * (series[i + lag] - m) for i in range(len(series) - lag)) / var


def one_second_params(sd10, rho10, n=int(AGG_S)):
    """The fixture holds means of n 1 Hz readings. Under an AR(1) model with 1 s autocorrelation rho1 the lag-1
    autocorrelation of n-sample means is close to rho1**n, and Var(mean) = sigma1^2/n^2 * sum_ij rho1^|i-j|. Invert
    both to get the 1 s parameters the simulator needs. Labelled 'derived (AR(1) assumption)'."""
    rho1 = max(0.0, min(0.995, (rho10 if rho10 and rho10 > 0 else 0.0) ** (1 / n)))
    factor = sum(rho1 ** abs(i - j) for i in range(n) for j in range(n)) / n ** 2
    return round(rho1, 4), round(sd10 / math.sqrt(factor), 5)


def steady(rows, trim=1):
    """Drop the first and last aggregate of each contiguous run: they straddle the start or end of the job."""
    out = []
    for seg in _segments(rows):
        out.extend(seg[trim:len(seg) - trim] if len(seg) > 2 * trim + 2 else seg)
    return out


def util_profile(rows):
    """Distribution and short-range memory of utilisation for one workload type, from 10 s means (steady state)."""
    rows = steady(rows)
    utils = [r['util'] for r in rows]
    rhos = [autocorr([r['util'] for r in seg]) for seg in _segments(rows) if len(seg) > 5]
    rhos = [x for x in rhos if x is not None]
    sd10 = statistics.pstdev(utils)
    rho10 = statistics.fmean(rhos) if rhos else None
    rho1, sd1 = one_second_params(sd10, rho10)
    q = statistics.quantiles(utils, n=20) if len(utils) >= 20 else [min(utils)] * 19
    zero = sum(1 for u in utils if u <= 1e-6) / len(utils)
    return {'mean': round(statistics.fmean(utils), 4), 'sd_10s': round(sd10, 5), 'p_zero_10s': round(zero, 4),
            'p_zero_1s': round(zero ** (1 / AGG_S), 4) if zero > 0 else 0.0, 'p05': round(q[0], 4), 'p50': round(statistics.median(utils), 4),
            'p95': round(q[-1], 4), 'autocorr_10s': round(rho10, 4) if rho10 is not None else None, 'autocorr_1s': rho1, 'sd_1s': sd1, 'n': len(utils)}


# ---------------------------------------------------------------- fit everything

def fit(rows=None, fixture=FIXTURE):
    rows = rows if rows is not None else load_fixture(fixture)
    by_gpu = _by(rows, 'gpu')
    gpus = {}
    for gpu, grows in sorted(by_gpu.items()):
        cid = grows[0]['catalog_id']
        idle = [r for r in grows if r['label'] == 'idle']
        gpus[cid] = {'alias': gpu, 'samples': len(grows), 'labels': {k: len(v) for k, v in sorted(_by(grows, 'label').items())},
                     'power_line': fit_power_line(grows), 'clock_line': fit_clock_line(grows), 'thermal': fit_thermal(grows),
                     'idle_mem_mib': round(statistics.median(r['mem_mib'] for r in idle), 1) if idle else None,
                     'vram_mib': round(statistics.median(r['mem_total_mib'] for r in grows), 1)}
    pooled = _pooled(rows, gpus)
    workloads = _workloads(rows, gpus)
    out = {
        'fitter_version': FITTER_VERSION,
        'sources': [
            {'what': 'NVML telemetry, 10 s means of 1 Hz readings, two real GPUs (anonymised)', 'path': 'reports/calibration/real-telemetry.csv',
             'sha256': _sha256(fixture) if Path(fixture).exists() else None, 'rows': len(rows), 'provenance': 'measured'},
            {'what': 'GTX 1650 gemm-burn runs of 13 Dec 2026 (validation only, not fitted)', 'path': 'reports/real-gpu/gtx-1650-2026-12-13.json',
             'provenance': 'measured'},
            {'what': 'Passports (benchmarked FP32 and bandwidth)', 'values': PASSPORTS, 'provenance': 'measured'},
            {'what': 'Spec sheets', 'path': 'backend/pact/campus/data/gpu_catalog.json', 'provenance': 'spec'},
        ],
        'gpus': gpus, 'pooled': pooled, 'workloads': workloads, 'roofline': roofline(),
    }
    out['fit_id'] = 'cal-' + hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()[:10]
    return out


def _pooled(rows, gpus):
    """What unowned GPUs (A100, H100, V100, ...) use: each owned GPU weighted equally."""
    by_gpu = _by(rows, 'gpu')
    xs, ys, ws, cx, cy = [], [], [], [], []
    for grows in by_gpu.values():
        limit, peak = _limit(grows), max(r['clock'] for r in grows) or 1
        for r in grows:
            xs.append(r['util'])
            ys.append(r['power_w'] / limit)
            ws.append(1 / len(grows))
            cy.append(r['clock'] / peak)
    power = {**linfit(xs, ys, ws), 'units': 'power / power limit = a + b * utilisation', 'provenance': 'calibrated'}
    clock = {**linfit(xs, cy, ws), 'units': 'SM clock / boost clock = a + b * utilisation', 'provenance': 'calibrated'}
    thermals = [g['thermal'] for g in gpus.values() if g['thermal'] and g['thermal'].get('status') == 'ok']
    thermal = {'tau_s': round(statistics.fmean(t['tau_s'] for t in thermals), 1),
               'rise_at_limit_c': round(statistics.fmean(t['rise_at_limit_c'] for t in thermals), 2),
               't_amb_c': round(statistics.fmean(t['t_amb_c'] for t in thermals), 2), 'from': len(thermals),
               'units': 'R = rise_at_limit / power limit', 'provenance': 'calibrated'} if thermals else None
    return {'power_line': power, 'clock_line': clock, 'thermal': thermal}


def _workloads(rows, gpus):
    from .workloads import TEMPLATES
    labelled = _by([r for r in rows if r['label'] not in ('unlabelled',)], 'label')
    measured = {}
    for label, lrows in labelled.items():
        prof = util_profile(lrows)
        cids = sorted({r['catalog_id'] for r in lrows})
        idle_mem = {cid: gpus[cid]['idle_mem_mib'] or 0 for cid in cids}
        footprint = statistics.median(max(0.0, r['mem_mib'] - idle_mem[r['catalog_id']]) for r in lrows) if label != 'idle' else 0.0
        measured[label] = {**prof, 'footprint_mib': round(footprint, 1), 'gpus': cids, 'provenance': 'measured'}
    out = {'idle': measured.get('idle')}
    for name, tpl in TEMPLATES.items():
        if tpl.get('private_files'):  # runs only on machines a person named, never in the twin
            continue
        source, shape_from, summary = PROFILE_SOURCE.get(name, ('modelled', None, None))
        if source == 'measured' and name in measured:
            out[name] = {**measured[name], 'fields': {'util': 'measured', 'shape': 'measured', 'footprint': 'measured'}}
            continue
        shape = measured.get(shape_from or 'gemm-burn') or {}
        mean = summary[0] if summary else tpl['model']['util']
        sd1 = shape.get('sd_1s', 0.02) if tpl['model']['class'] in ('training', 'burn') else max(0.08, 0.35 * mean)
        rho1 = shape.get('autocorr_1s', 0.9) if tpl['model']['class'] in ('training', 'burn') else 0.8
        out[name] = {'mean': mean, 'sd_1s': sd1, 'autocorr_1s': rho1, 'footprint_mib': float(tpl['min_vram_mib'] or 0),
                     'provenance': 'summary' if source == 'summary' else 'modelled',
                     'fields': {'util': ('measured (one summary value): ' + summary[1]) if summary else 'modelled (template assumption, no trace yet)',
                                'shape': 'borrowed from the measured gemm-burn trace' if tpl['model']['class'] in ('training', 'burn') else
                                         'modelled (bursty service load, no trace yet)',
                                'footprint': 'modelled (template minimum VRAM)'}}
    return out


def roofline():
    """Scale owned-GPU measurements to unowned GPUs. Efficiency = passport / spec on the owned GPUs; an unowned GPU
    attains min(e_compute * peak FP32, intensity * e_bandwidth * peak bandwidth) for a workload of that intensity."""
    specs = catalog.gpus()
    eff = {cid: {'fp32': round(p['fp32_tflops'] / specs[cid]['fp32_tflops'], 3),
                 'bandwidth': round(p['mem_bandwidth_gbs'] / specs[cid]['bandwidth_gbs'], 3)} for cid, p in PASSPORTS.items()}
    e_c = statistics.fmean(e['fp32'] for e in eff.values())
    e_b = min(1.0, statistics.fmean(e['bandwidth'] for e in eff.values()))
    ref = specs[catalog.REFERENCE_GPU]
    ref_peak = e_c * ref['fp32_tflops']
    targets = {}
    for cid in ('a100-40-pcie', 'a100-80-pcie', 'h100-sxm', 'v100-16', 'v100-32', 'tesla-t4', 'rtx-4050-laptop', 'gtx-1650'):
        s = specs[cid]
        per = {}
        for tpl, ai in sorted(INTENSITY.items()):
            per[tpl] = round(min(e_c * s['fp32_tflops'], ai * e_b * s['bandwidth_gbs'] / 1000), 3)
        targets[cid] = {'name': s['name'], 'spec_fp32_tflops': s['fp32_tflops'], 'spec_bandwidth_gbs': s['bandwidth_gbs'],
                        'attainable_fp32_tflops': round(e_c * s['fp32_tflops'], 3), 'attainable_bandwidth_gbs': round(e_b * s['bandwidth_gbs'], 1),
                        'ridge_flop_per_byte': round(e_c * s['fp32_tflops'] * 1000 / (e_b * s['bandwidth_gbs']), 1),
                        'attainable_tflops_by_template': per,
                        'perf_factor': round(e_c * s['fp32_tflops'] / ref_peak, 3),
                        'boost_clock_mhz': BOOST_CLOCK_MHZ.get(cid)}
    return {'efficiency': {'per_gpu': eff, 'compute': round(e_c, 3), 'bandwidth': round(e_b, 3),
                           'note': 'GTX 1650 bandwidth measured at 135 % of the catalogue value: the catalogue lists the GDDR5 board '
                                   '(128 GB/s) and this card has GDDR6; bandwidth efficiency is capped at 100 %.'},
            'intensity_flop_per_byte': INTENSITY, 'intensity_provenance': 'modelled (GEMM exact; others order-of-magnitude estimates)',
            'gpus': targets, 'provenance': 'calibrated (passport efficiency x spec sheet)'}


# ---------------------------------------------------------------- runtime use (simulator, twin)

@lru_cache(maxsize=1)
def load():
    try:
        return json.loads(CALIBRATION_JSON.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def fit_id():
    cal = load()
    return cal['fit_id'] if cal else None


def tag():
    fid = fit_id()
    return f'calibrated:{fid}' if fid else 'simulated'


def gpu_params(catalog_id, spec=None):
    """Power, clock and thermal parameters for a GPU model: its own fit when the GPU was measured, the pooled fit
    scaled by its spec sheet otherwise."""
    cal = load() or {}
    spec = spec or catalog.gpus().get(catalog_id) or {}
    limit = float(spec.get('power_w') or 300)
    own = (cal.get('gpus') or {}).get(catalog_id)
    pooled = cal.get('pooled') or {}
    power = (own or {}).get('power_line') or pooled.get('power_line') or {'a': 0.12, 'b': 0.85, 'resid_sd': 0.02}
    clock = (own or {}).get('clock_line') or pooled.get('clock_line') or {'a': 0.3, 'b': 0.7, 'resid_sd': 0.02}
    peak = (own or {}).get('clock_line', {}).get('peak_clock_mhz') or BOOST_CLOCK_MHZ.get(catalog_id) or 1800
    th = (own or {}).get('thermal')
    if not th or th.get('status') != 'ok':
        th = pooled.get('thermal') or {'tau_s': 60.0, 'rise_at_limit_c': 45.0, 't_amb_c': 38.0}
        th = {'tau_s': th['tau_s'], 'r_c_per_w': th['rise_at_limit_c'] / limit, 't_amb_c': th['t_amb_c']}
    if own and own.get('power_line', {}).get('power_limit_w'):
        limit = own['power_line']['power_limit_w']
    return {'limit_w': limit, 'power': power, 'clock': clock, 'peak_clock_mhz': peak,
            'thermal': {'tau_s': th['tau_s'], 'r_c_per_w': th['r_c_per_w'], 't_amb_c': th['t_amb_c']}, 'own_fit': bool(own)}


def profile(template):
    cal = load() or {}
    wl = cal.get('workloads') or {}
    if template is None:
        return wl.get('idle') or {'mean': 0.0, 'sd_1s': 0.0, 'autocorr_1s': 0.0, 'footprint_mib': 0.0}
    return wl.get(template) or wl.get('trace-job') or {'mean': 0.8, 'sd_1s': 0.03, 'autocorr_1s': 0.9, 'footprint_mib': 0.0}


def power_w(params, util):
    p = params['power']
    return params['limit_w'] * max(0.02, min(1.0, p['a'] + p['b'] * util))


def kind_util(kind):
    """Mean utilisation per workload kind for the twin: the calibrated profile of that kind's main template."""
    main = {'train': 'resnet50-train', 'distributed': 'distributed-train', 'batch': 'embeddings', 'inference': 'llm-inference',
            'interactive': 'workspace'}
    return profile(main.get(kind, 'trace-job'))['mean']


# ---------------------------------------------------------------- validation (fit on one GPU, predict the other)

def ks_distance(a, b):
    """Two-sample Kolmogorov-Smirnov statistic (largest gap between the empirical CDFs)."""
    if not a or not b:
        return None
    a, b = sorted(a), sorted(b)
    i = j = 0
    gap = 0.0
    while i < len(a) and j < len(b):
        x = min(a[i], b[j])
        while i < len(a) and a[i] <= x:
            i += 1
        while j < len(b) and b[j] <= x:
            j += 1
        gap = max(gap, abs(i / len(a) - j / len(b)))
    return round(gap, 4)


def mape(pred, real):
    pairs = [(p, r) for p, r in zip(pred, real) if abs(r) > 1e-9]
    return round(100 * statistics.fmean(abs(p - r) / abs(r) for p, r in pairs), 2) if pairs else None


def mae(pred, real):
    return round(statistics.fmean(abs(p - r) for p, r in zip(pred, real)), 3) if real else None


def simulate_util(prof, n, seed=11, agg=int(AGG_S)):
    """n 10-second means of a 1 Hz AR(1) utilisation process with the profile's mean, 1 s sd and autocorrelation."""
    import random
    rng = random.Random(seed)
    state, out = {}, []
    for _ in range(n):
        out.append(sum(next_util(prof, state, rng) for _ in range(agg)) / agg)
    return out


def next_util(prof, state, rng, scale=1.0):
    """One 1 Hz utilisation reading (0..1): zero-inflated AR(1). A reading is exactly 0 with probability p_zero_1s
    (idle GPUs mostly report 0); otherwise it follows an AR(1) around the non-zero mean. `state` carries the AR value."""
    z = prof.get('p_zero_1s') or 0.0
    mu = min(1.0, prof['mean'] * scale / (1 - z)) if z < 1 else 0.0
    sd, rho = prof.get('sd_1s') or 0.0, prof.get('autocorr_1s') or 0.0
    u = state.get('u', mu)
    u = mu + rho * (u - mu) + rng.gauss(0, sd * math.sqrt(max(0.0, 1 - rho * rho)))
    state['u'] = u
    return 0.0 if z and rng.random() < z else max(0.0, min(1.0, u))


def _old_power(spec_w, util):
    """The hand-set model this calibration replaces: idle 12 % of the spec TDP, linear to TDP at full utilisation."""
    return spec_w * (0.12 + 0.88 * util)


def validate(rows=None, fixture=FIXTURE, report=GTX_REPORT):
    rows = rows if rows is not None else load_fixture(fixture)
    by_gpu = {g[0]['catalog_id']: g for g in _by(rows, 'gpu').values()}
    specs = catalog.gpus()
    pairs = []
    for fit_on, test_on in [(a, b) for a in sorted(by_gpu) for b in sorted(by_gpu) if a != b]:
        train, test = by_gpu[fit_on], by_gpu[test_on]
        line = fit_power_line(train)
        limit_b = _limit(test)
        real_p = [r['power_w'] for r in test]
        pred_p = [limit_b * (line['a'] + line['b'] * r['util']) for r in test]
        old_p = [_old_power(specs[test_on]['power_w'], r['util']) for r in test]
        power = {'mape_pct': mape(pred_p, real_p), 'mae_w': mae(pred_p, real_p), 'ks': ks_distance(pred_p, real_p),
                 'old_model_mape_pct': mape(old_p, real_p), 'old_model_mae_w': mae(old_p, real_p),
                 'by_label': {}}
        for label, lrows in sorted(_by(test, 'label').items()):
            rp = [r['power_w'] for r in lrows]
            pp = [limit_b * (line['a'] + line['b'] * r['util']) for r in lrows]
            power['by_label'][label] = {'n': len(lrows), 'mape_pct': mape(pp, rp), 'mae_w': mae(pp, rp),
                                        'old_model_mape_pct': mape([_old_power(specs[test_on]['power_w'], r['util']) for r in lrows], rp)}
        thermal = fit_thermal(train)
        srt = sorted(test, key=lambda r: r['t'])
        real_t = [r['temp_c'] for r in srt]
        old_t = [38 + 45 * r['power_w'] / specs[test_on]['power_w'] for r in srt]
        temp = {'old_model_mape_pct': mape(old_t, real_t), 'old_model_mae_c': mae(old_t, real_t)}
        if thermal and thermal.get('status') == 'ok':
            r_b = thermal['rise_at_limit_c'] / limit_b  # same rise at the power limit, scaled to the other board
            th = {'tau_s': thermal['tau_s'], 'r_c_per_w': r_b, 't_amb_c': thermal['t_amb_c']}
            pred_t = simulate_temperature(test, th)
            idle_b = [r for r in test if r['label'] == 'idle']
            site_amb = statistics.median(r['temp_c'] for r in idle_b) - r_b * statistics.median(r['power_w'] for r in idle_b)
            pred_site = simulate_temperature(test, th, t_amb=site_amb)
            temp.update({'mape_pct': mape(pred_t, real_t), 'mae_c': mae(pred_t, real_t), 'ks': ks_distance(pred_t, real_t),
                         'site_ambient': {'t_amb_c': round(site_amb, 2), 'mape_pct': mape(pred_site, real_t), 'mae_c': mae(pred_site, real_t),
                                          'note': "ambient taken from the test GPU's own idle readings (one number per site)"}})
        else:
            temp['status'] = f'not possible: the thermal model of {fit_on} is unidentifiable from its trace'
        util = {}
        train_by, test_by = _by(train, 'label'), _by(test, 'label')
        for label in sorted(set(train_by) & set(test_by) - {'unlabelled'}):
            prof = util_profile(train_by[label])
            real_u = [r['util'] for r in steady(test_by[label])]
            sim_u = simulate_util(prof, len(real_u))
            util[label] = {'n': len(real_u), 'real_mean_pct': round(100 * statistics.fmean(real_u), 3), 'sim_mean_pct': round(100 * statistics.fmean(sim_u), 3),
                           'mae_pp': round(100 * abs(statistics.fmean(real_u) - statistics.fmean(sim_u)), 3),
                           'mape_pct': mape([statistics.fmean(sim_u)], [statistics.fmean(real_u)]), 'ks': ks_distance(sim_u, real_u)}
        pairs.append({'fit_on': fit_on, 'test_on': test_on, 'n_test': len(test), 'power': power, 'temperature': temp, 'utilisation': util})
    holdout = _burn_holdout(by_gpu, report)
    return {'leave_one_gpu_out': pairs, 'temporal_holdout': holdout,
            'note': 'MAPE on near-zero quantities (idle power of 2-3 W, idle utilisation) is large by construction; MAE is shown beside it.'}


def _burn_holdout(by_gpu, report):
    """Fit the gemm-burn profile and power line on the 17 Dec GTX 1650 run; predict the 13 Dec runs (not fitted)."""
    if 'gtx-1650' not in by_gpu or not Path(report).exists():
        return None
    gtx = by_gpu['gtx-1650']
    line = fit_power_line(gtx)
    prof = util_profile([r for r in gtx if r['label'] == 'gemm-burn'])
    runs = [r for r in json.loads(Path(report).read_text(encoding='utf-8'))['runs'] if r.get('template') == 'gemm-burn' and r.get('mean_board_power_w')]
    pred = line['power_limit_w'] * (line['a'] + line['b'] * prof['mean'])
    real = [r['mean_board_power_w'] for r in runs]
    real_u = [r['fingerprint']['features'][0] for r in runs if r.get('fingerprint')]
    old = _old_power(catalog.gpus()['gtx-1650']['power_w'], 0.99)
    return {'runs': len(runs), 'real_mean_power_w': [round(x, 2) for x in real], 'predicted_mean_power_w': round(pred, 2),
            'power_mape_pct': mape([pred] * len(real), real), 'old_model_power_w': round(old, 1), 'old_model_power_mape_pct': mape([old] * len(real), real),
            'real_mean_util_pct': [round(100 * u, 1) for u in real_u], 'predicted_mean_util_pct': round(100 * prof['mean'], 2),
            'util_mape_pct': mape([prof['mean']] * len(real_u), real_u)}


# ---------------------------------------------------------------- L4 centroids from real labelled windows

WINDOW = 6  # 6 consecutive 10 s means = one minute of telemetry per fingerprint window
CLASS_OF = {'gemm-burn': 'burn', 'idle': 'idle'}
DECLARED_FOR = {'burn': 'batch', 'idle': 'interactive'}  # what an honest job showing this telemetry would be declared as


def labelled_windows(rows):
    from . import verification
    specs = catalog.gpus()
    out = []
    for grows in _by(rows, 'gpu').values():
        for label, lrows in _by(grows, 'label').items():
            if label not in CLASS_OF:
                continue
            for seg in _segments(steady(lrows)):
                for i in range(0, len(seg) - WINDOW + 1, WINDOW):
                    window = [{'util': r['util'] * 100, 'power_w': r['power_w'], 'mem_used_mib': r['mem_mib'],
                               'mem_free_mib': r['mem_total_mib'] - r['mem_mib']} for r in seg[i:i + WINDOW]]
                    feat = verification.features(window, specs.get(seg[0]['catalog_id']))
                    if feat:
                        out.append({'class': CLASS_OF[label], 'gpu': seg[0]['catalog_id'], 'features': feat})
    return out


def refit_centroids(rows=None, fixture=FIXTURE, report=GTX_REPORT):
    """Refit the L4 centroids where real labelled windows exist (burn, idle). Training gets a calibrated centroid
    (measured utilisation summary, pooled power line); inference and mining-like keep their modelled values. Reports
    false flags on the real windows and on the 13 Dec held-out runs, before (old centroids) and after."""
    from . import verification
    rows = rows if rows is not None else load_fixture(fixture)
    windows = labelled_windows(rows)
    fitted = verification.fit_centroids([(w['class'], w['features']) for w in windows])
    old = dict(verification.OLD_CENTROIDS)
    pooled = _pooled(rows, {g[0]['catalog_id']: {'thermal': fit_thermal(g)} for g in _by(rows, 'gpu').values()})['power_line']
    train_util = PROFILE_SOURCE['resnet50-train'][2][0]
    burn = fitted.get('burn', old['burn'])
    new = {**old, **fitted,
           'training': (train_util, burn[1], round(pooled['a'] + pooled['b'] * train_util, 3), old['training'][3])}
    provenance = {k: ('measured (real labelled windows)' if k in fitted else
                      'calibrated (measured utilisation summary + pooled power line; memory modelled)' if k == 'training' else 'modelled')
                  for k in new}
    held_out = []
    if Path(report).exists():
        for r in json.loads(Path(report).read_text(encoding='utf-8'))['runs']:
            if r.get('fingerprint', {}).get('features'):
                held_out.append({'class': 'burn', 'gpu': 'gtx-1650', 'features': tuple(r['fingerprint']['features'])})

    def flags(cents, items):
        bad = [w for w in items if verification.classify(w['features'], cents)[0] not in verification.EXPECTED[DECLARED_FOR[w['class']]]]
        return {'windows': len(items), 'false_flags': len(bad), 'rate': round(len(bad) / len(items), 4) if items else None}
    return {'centroids': {k: list(v) for k, v in new.items()}, 'old_centroids': {k: list(v) for k, v in old.items()}, 'provenance': provenance,
            'window_s': WINDOW * AGG_S, 'windows': {c: sum(1 for w in windows if w['class'] == c) for c in sorted({w['class'] for w in windows})},
            'false_flags': {'fit_windows': {'before': flags(old, windows), 'after': flags(new, windows)},
                            'held_out_runs': {'before': flags(old, held_out), 'after': flags(new, held_out)}},
            'resnet_case': 'The RTX 4050 ResNet-50 run with 2 of 21 intervals flagged (17 Dec) kept no telemetry (scratch database), so it '
                           'cannot be re-scored here. Re-run ResNet-50 on a real GPU and refit to close it.'}


def build(fixture=FIXTURE):
    """Everything calibration.json holds: the fit, its validation and the refitted L4 centroids."""
    rows = load_fixture(fixture)
    out = fit(rows, fixture)
    out['validation'] = validate(rows)
    out['fingerprint'] = refit_centroids(rows)
    return out


def write(path=CALIBRATION_JSON, fixture=FIXTURE):
    out = build(fixture)
    Path(path).write_text(json.dumps(out, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    load.cache_clear()
    return out
