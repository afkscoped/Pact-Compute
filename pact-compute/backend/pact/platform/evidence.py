"""Results registry: every headline number the console, the deck and the paper quote, read from the committed result
files that produced it, never typed in by hand.

Each entry names its source file and SHA-256, the command that regenerates it, the provenance of the data (measured,
real trace, calibrated, modelled, simulated) and, where several seeds exist, a 95 % bootstrap interval. A missing or
changed source file shows up as a missing entry or a different hash instead of a stale number.
"""
import hashlib
import json
import random
import re
import statistics
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]  # repository root (pact-compute/backend/pact/platform -> repo)
SOURCES = {
    's1': ROOT / 'reports' / 's1',
    'verifier': ROOT / 'reports' / 'verifier-eval' / 'verifier-eval-2026-12-15.json',
    'openb_gpu': ROOT / 'reports' / 'real-gpu' / 'gtx1650-openb-paced' / 'summary.json',
    'real_gpu': ROOT / 'reports' / 'real-gpu' / 'gtx-1650-2026-12-13.json',
    'twin': ROOT / 'paper' / 'data' / 'twin_results.json',
    'campus': ROOT / 'reports' / 'campus' / 'PACT_CAMPUS_RESULTS.md',
    'calibration': ROOT / 'reports' / 'calibration' / 'validation.json',
    'carbon': ROOT / 'reports' / 'carbon' / 'carbon-eval.json',
}
OBJECTIVES = {
    'fair': 'Fair scheduling', 'rules': 'Rules checked', 'billing': 'Billing verified', 'misuse': 'Misuse detected',
    'carbon': 'Energy and carbon', 'scale': 'Scale on the real KAI scheduler', 'real': 'Real GPU runs',
    'calibration': 'Simulated GPUs calibrated to real ones',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bootstrap(values, rounds=2000, seed=0):
    """Mean and 95 % percentile bootstrap interval; fixed seed, so the interval is reproducible."""
    if len(values) < 2:
        return None
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(rounds))
    return [round(means[int(0.025 * rounds)], 4), round(means[int(0.975 * rounds) - 1], 4)]


def entry(id, objective, claim, value, unit, provenance, path, command, ci95=None, n=None, note=None):
    return {'id': id, 'objective': objective, 'objective_title': OBJECTIVES[objective], 'claim': claim,
            'value': value, 'unit': unit, 'ci95': ci95, 'n': n, 'provenance': provenance,
            'source': path.relative_to(ROOT).as_posix(), 'sha256': sha(path), 'command': command, 'note': note}


def s1_entries():
    out = []
    for path in sorted(SOURCES['s1'].glob('*-s1*.json')):
        d = json.loads(path.read_text(encoding='utf-8'))
        s, w, cfg = d['summary'], d['wait_seconds']['all'], d['settings']
        tag = f'{cfg["nodes"]} nodes ({cfg["gpus"]} GPUs), {path.stem.split("-s1")[-1].strip("-") or "one run"}'
        cmd = f'python -m pact.platform.k8s replay (see reports/s1/README.md), seed {cfg["seed"]}'
        prov = 'simulated'  # KWOK nodes; the scheduler and the trace are real
        note = 'Real KAI Scheduler v0.19.2 and real Alibaba openb demand on simulated (KWOK) GPUs. Teammate B (S1).'
        out += [entry(f's1-{path.stem}-allocation', 'scale', f'GPU allocation under real KAI, {tag}', s['gpu_allocation'], 'share', prov, path, cmd, n=s['jobs_submitted'], note=note),
                entry(f's1-{path.stem}-jain', 'fair', f'Jain fairness across projects under real KAI, {tag}', s['jain_fairness'], 'index (1 = equal)', prov, path, cmd, note=note),
                entry(f's1-{path.stem}-wait-p95', 'scale', f'Waiting time p95 under real KAI, {tag}', w['p95'], 'seconds (trace time)', prov, path, cmd, n=w['n'], note=note)]
    return out


def verifier_entries():
    path = SOURCES['verifier']
    d = json.loads(path.read_text(encoding='utf-8'))
    cmd = f'python -m pact.platform.verifier_eval --seed {d["seed"]} --trials {d["trials_per_case"]}'
    out = []
    for r in d['results']:
        rate = r['layers']['any']
        if r['honest']:
            out.append(entry(f'verifier-{r["case"]}-false-alarm', 'billing', f'False alarms on honest GPUs ({r["case"]})', rate['rate'], 'share flagged',
                             'modelled', path, cmd, ci95=rate['ci95'], n=r['trials'],
                             note='Telemetry modelled; lower is better.' + (' Open limit: hot GPUs trip L1.' if rate['rate'] > 0.1 else '')))
        else:
            out.append(entry(f'verifier-{r["case"]}-{r["attacker"]}-caught', 'billing', f'Attack caught: {r["case"].replace("_", " ")} ({r["attacker"]} attacker)', rate['rate'], 'share caught',
                             'modelled', path, cmd, ci95=rate['ci95'], n=r['trials'], note='Telemetry modelled; higher is better.'))
    return out


def openb_gpu_entries():
    path = SOURCES['openb_gpu']
    data = json.loads(path.read_text(encoding='utf-8'))
    cmd = 'PYTHONPATH=backend python scripts/openb_gpu_check.py .local/new-proxy-run'
    return [entry(f'real-openb-{key}', 'real', f'GTX 1650 paced GEMM proxy: {key} MAPE',
                  data[key + '_mape'], '%', 'measured', path, cmd, n=len(data['runs']), note=data['method'])
            for key in ('duration', 'power')]


def real_gpu_entries():
    path = SOURCES['real_gpu']
    d = json.loads(path.read_text(encoding='utf-8'))
    runs = [r for r in d['runs'] if r.get('provenance') == 'real' and r.get('status') == 'succeeded' and r.get('template') == 'gemm-burn']
    if not runs:
        return []
    cmd = 'python scripts/real_gpu_run.py (batch 2, Teammate A); see reports/real-gpu/'
    tflops = [r['throughput'] for r in runs]
    watts = [r['mean_board_power_w'] for r in runs]
    return [entry('real-gtx1650-tflops', 'real', f'Achieved FP16 GEMM throughput on a real {d["gpu"]}', round(statistics.fmean(tflops), 3), 'TFLOPS',
                  'measured', path, cmd, ci95=[round(min(tflops), 3), round(max(tflops), 3)], n=len(runs), note='Interval shown is the min to max over runs, not a bootstrap.'),
            entry('real-gtx1650-power', 'real', f'Mean board power during GEMM on a real {d["gpu"]}', round(statistics.fmean(watts), 1), 'W',
                  'measured', path, cmd, ci95=[round(min(watts), 1), round(max(watts), 1)], n=len(runs), note='Interval shown is the min to max over runs.')]


def twin_entries():
    path = SOURCES['twin']
    d = json.loads(path.read_text(encoding='utf-8'))
    R, seeds = d['results'], [str(s) for s in d['seeds']]
    cmd = 'python paper/run_twin.py (digital twin, Alibaba openb, 8 nodes, 24 h)'
    note = 'Digital twin on simulated GPUs driven by the real Alibaba openb trace and recorded NESO grid data.'

    def per_seed(config, fn):
        return [fn(R[config][s]) for s in seeds if s in R.get(config, {})]

    out = []
    fake_on = per_seed('dishonest_verified', lambda r: r['integrity']['fake_share_of_billing'])
    fake_off = per_seed('dishonest_unverified', lambda r: r['integrity']['fake_share_of_billing'])
    if fake_on and fake_off:
        out += [entry('twin-fake-billing-unverified', 'billing', 'Share of billing paid for fake work, 2 of 8 nodes cheating, no verification',
                      round(statistics.fmean(fake_off), 4), 'share', 'simulated', path, cmd, ci95=bootstrap(fake_off), n=len(fake_off), note=note),
                entry('twin-fake-billing-verified', 'billing', 'Share of billing paid for fake work, same cheaters, with verification',
                      round(statistics.fmean(fake_on), 4), 'share', 'simulated', path, cmd, ci95=bootstrap(fake_on), n=len(fake_on), note=note)]
    on = per_seed('binpack_reclaim', lambda r: r['wait_seconds']['inference']['p95'])
    off = per_seed('binpack_no_reclaim', lambda r: r['wait_seconds']['inference']['p95'])
    if on and off and len(on) == len(off):
        change = [a / b - 1 for a, b in zip(on, off) if b]
        out.append(entry('twin-reclaim-inference-p95', 'fair', 'Change in inference p95 wait when quota reclaim is on (mean of per-seed changes)',
                         round(statistics.fmean(change), 4), 'relative change', 'simulated', path, cmd, ci95=bootstrap(change), n=len(change),
                         note=note + ' Seeds differ a lot, so the interval is wide.'))
        out.append(entry('twin-reclaim-inference-p95-pooled', 'fair', 'Change in inference p95 wait when quota reclaim is on (ratio of the seed means)',
                         round(statistics.fmean(on) / statistics.fmean(off) - 1, 4), 'relative change', 'simulated', path, cmd, n=len(on),
                         note=note + ' This pooled figure (-71 %) is the one the paper abstract quotes; the per-seed mean is about -57 %. '
                                     'Quote both, or the per-seed mean with its interval.'))
    jain = per_seed('binpack_reclaim', lambda r: r['summary']['jain_fairness'])
    if jain:
        out.append(entry('twin-jain', 'fair', 'Jain fairness across tenants (twin, reclaim on)', round(statistics.fmean(jain), 4), 'index (1 = equal)',
                         'simulated', path, cmd, ci95=bootstrap(jain), n=len(jain), note=note))
    base = per_seed('binpack_reclaim', lambda r: r['summary']['carbon_kg'])
    aware = per_seed('carbon_aware', lambda r: r['summary']['carbon_kg'])
    if base and aware and len(base) == len(aware):
        change = [a / b - 1 for a, b in zip(aware, base) if b]
        out.append(entry('twin-carbon-aware', 'carbon', 'Change in CO2 when flexible work waits for cleaner hours',
                         round(statistics.fmean(change), 4), 'relative change', 'simulated', path, cmd, ci95=bootstrap(change), n=len(change),
                         note=note + ' Energy is modelled for simulated GPUs; grid intensity is recorded data.'))
    return out


ROW = re.compile(r'^\|\s*(markup_threshold|impulse_response|automaton_motif_active)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|')


def campus_entries():
    path = SOURCES['campus']
    text = path.read_text(encoding='utf-8')
    section = text.split('## RQ3', 1)[1].split('\n## ', 1)[0] if '## RQ3' in text else ''
    out = []
    cmd = 'python -m pact.campus.run_study --offline --only market'
    for line in section.splitlines():
        m = ROW.match(line)
        if m:
            name, precision, recall, f1, false_alarm = m.group(1), *map(float, m.groups()[1:])
            out.append(entry(f'rq3-{name}-f1', 'misuse', f'Collusion detection F1: {name.replace("_", " ")}', f1, 'F1', 'simulated', path, cmd,
                             note=f'Precision {precision}, recall {recall}, false-alarm rate {false_alarm}. 16 pricing agents (simulated market).'))
    return out


def calibration_entries():
    """Validation of the simulated-GPU calibration: fit on one real GPU, predict the other; and the 13 Dec runs held out."""
    path = SOURCES['calibration']
    d = json.loads(path.read_text(encoding='utf-8'))
    v, cmd = d['validation'], 'cd pact-compute && python scripts/fit_calibration.py'
    note = f'Fit {d["fit_id"]}; MAPE on 2-3 W idle readings is large by construction (MAE in the note). See reports/calibration/validation.md.'
    out = []
    for p in v['leave_one_gpu_out']:
        pair = f'{p["fit_on"]}-to-{p["test_on"]}'
        out.append(entry(f'calibration-{pair}-power-mape', 'calibration', f'Power predicted on {p["test_on"]} from a fit on {p["fit_on"]}: MAPE',
                         p['power']['mape_pct'], '%', 'calibrated', path, cmd, n=p['n_test'],
                         note=f'MAE {p["power"]["mae_w"]} W; the old hand-set model {p["power"]["old_model_mape_pct"]} %. ' + note))
        if p['utilisation'].get('idle'):
            out.append(entry(f'calibration-{pair}-idle-util-ks', 'calibration', f'Idle utilisation distribution on {p["test_on"]} from a fit on {p["fit_on"]}: KS distance',
                             p['utilisation']['idle']['ks'], 'KS (0 = identical)', 'calibrated', path, cmd, n=p['utilisation']['idle']['n'], note=note))
        t = p['temperature']
        if t.get('mape_pct') is not None:
            out.append(entry(f'calibration-{pair}-temp-mape', 'calibration', f'Temperature predicted on {p["test_on"]} from a fit on {p["fit_on"]}: MAPE',
                             t['mape_pct'], '%', 'calibrated', path, cmd, n=p['n_test'],
                             note=f'With the test site\'s ambient: {t["site_ambient"]["mape_pct"]} %; old model {t["old_model_mape_pct"]} %. ' + note))
    h = v.get('temporal_holdout')
    if h:
        out.append(entry('calibration-holdout-burn-power-mape', 'calibration', 'GTX 1650 gemm-burn power, 13 Dec runs held out: MAPE', h['power_mape_pct'], '%',
                         'calibrated', path, cmd, n=h['runs'], note=f'Predicted {h["predicted_mean_power_w"]} W; the old hand-set model {h["old_model_power_w"]} W ({h["old_model_power_mape_pct"]} %).'))
    return out


def carbon_entries():
    """Carbon-aware vs carbon-agnostic in the digital twin on openb and recorded NESO data (scripts/carbon_eval.py)."""
    path = SOURCES['carbon']
    d = json.loads(path.read_text(encoding='utf-8'))
    s, c = d['summary'], d['config']
    cmd = f'cd pact-compute && python scripts/carbon_eval.py --seeds {c["seeds"]} --nodes {c["nodes"]} --hours {c["hours"]} --load {c["offered_load"]} --slack {c["slack_hours"]}'
    note = f'Digital twin, openb + NESO GB recorded, {c["nodes"]} nodes, {c["hours"]} h, {c["seeds"]} paired seeds; power {c["power_model"]}.'
    mk = lambda id, claim, b, unit: entry(id, 'carbon', claim, b['mean'], unit, 'simulated', path, cmd, ci95=b['ci95'], n=b['n'], note=note)  # noqa: E731
    return [mk('carbon-aware-job-co2-saved', 'CO2 attributable to jobs saved by carbon-aware deferral', s['job_co2_saved_pct'], '%'),
            mk('carbon-p95-delay-agnostic', 'p95 start delay of batch/training jobs, carbon-agnostic', s['p95_delay_h']['agnostic'], 'h'),
            mk('carbon-p95-delay-aware', 'p95 start delay of batch/training jobs, carbon-aware', s['p95_delay_h']['aware'], 'h'),
            mk('carbon-deadline-miss-agnostic', 'Deadline misses, carbon-agnostic', s['deadline_miss_pct']['agnostic'], '% of jobs'),
            mk('carbon-deadline-miss-aware', 'Deadline misses, carbon-aware (herding into the cleanest slot)', s['deadline_miss_pct']['aware'], '% of jobs')]


@lru_cache(maxsize=1)
def _build(stamp):
    entries, missing = [], []
    for name, fn in (('s1', s1_entries), ('verifier', verifier_entries), ('real_gpu', real_gpu_entries),
                     ('openb_gpu', openb_gpu_entries), ('twin', twin_entries), ('campus', campus_entries),
                     ('calibration', calibration_entries), ('carbon', carbon_entries)):
        try:
            entries += fn()
        except (OSError, KeyError, ValueError, IndexError) as error:
            missing.append({'source': name, 'reason': f'{type(error).__name__}: {error}'})
    return {'entries': entries, 'missing': missing, 'objectives': OBJECTIVES}


def registry():
    """The registry, rebuilt when any source file changes."""
    stamp = tuple((str(p), p.stat().st_mtime) for p in SOURCES.values() if p.exists())
    return _build(stamp)


if __name__ == '__main__':  # python -m pact.platform.evidence > reports/results-registry.json
    print(json.dumps(registry(), indent=2))
