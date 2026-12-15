"""R5 verifier evaluation: detection and false-alarm rates of verification L1-L6 per case.

    $env:PYTHONPATH='backend'; .\\.venv\\Scripts\\python.exe scripts\\verifier_eval.py [--trials 200] [--seed 42]

Writes reports/verifier-eval/verifier-eval-<date>.json and .md (repository root). No database or network is
used. The CPU-only challenge times and CPU passport are measured on the machine running it; everything else that is
modelled is labelled in the output (see pact.platform.verifier_eval).
"""
import argparse
import json
import os
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
os.environ.setdefault('PYTHON_DOTENV_DISABLED', '1')

from pact.platform import verifier_eval  # noqa: E402

NAMES = {'honest': 'Honest GPU', 'throttled': 'Honest, thermally throttled', 'replay': 'Replayed telemetry',
         'cpu_only': 'CPU-only "GPU"', 'wrong_model': 'Wrong GPU model'}


def markdown(report):
    layers = verifier_eval.LAYERS
    out = [f'# Verifier evaluation (R5), {report["date"]}', '',
           f'Seed {report["seed"]}, {report["trials_per_case"]} workloads per row, {report["window_s"]} s telemetry window. '
           f'Machine for the measured CPU numbers: {report["machine"]}.', '',
           'Rates are the share of workloads a layer flags: **detection** for attacks, **false alarms** for honest rows. '
           '95 % Wilson intervals are in the JSON. L6 uses the re-execution rate of a new GPU '
           f'({report["l6_sampling"]["new_gpu_rate"]:.0%} per job).', '',
           '| Case | Attacker | ' + ' | '.join(layers) + ' | Any layer | G2 thermal alert | challenge / deadline (p50) |',
           '|---|---|' + '---|' * (len(layers) + 3)]
    for r in report['results']:
        cells = [f'{r["layers"][l]["rate"]:.0%}' for l in layers + ('any',)]
        out.append(f'| {NAMES[r["case"]]} | {r["attacker"] or "none"} | ' + ' | '.join(cells) +
                   f' | {r["g2_thermal_alert"]:.0%} | {r["challenge_to_deadline"]["p50"]:.2f} |')
    out += ['', '## Wrong GPU model, per pair', '', '| Attacker: real board claims | ' + ' | '.join(layers) + ' | Any |',
            '|---|' + '---|' * (len(layers) + 1)]
    for name, p in report['wrong_model_pairs'].items():
        out.append(f'| {name} | ' + ' | '.join(f'{p[l]:.0%}' for l in layers + ('any',)) + ' |')
    cpu = report['cpu_challenge_ms']
    out += ['', '## Measured on this machine', '',
            '* CPU-only challenge (reference solver, real wall time): ' + ', '.join(f'n={n}: {ms:.0f} ms' for n, ms in cpu.items()) + '.',
            f'* CPU "passport": {report["cpu_passport"]["fp32_tflops"]} FP32 TFLOPS, {report["cpu_passport"]["mem_bandwidth_gbs"]} GB/s.',
            f'* L6: a new GPU is re-executed on {report["l6_sampling"]["new_gpu_rate"]:.0%} of jobs, an established one on '
            f'{report["l6_sampling"]["established_gpu_rate"]:.0%}; a GPU faking every job is caught with 95 % probability within '
            f'{report["l6_sampling"]["jobs_to_95pct_new"]} jobs (new) or {report["l6_sampling"]["jobs_to_95pct_established"]} jobs (established).',
            '', '## Provenance', ''] + [f'* {k}: {v}' for k, v in report['provenance'].items()]
    return '\n'.join(out) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--trials', type=int, default=200)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--out', default=str(Path(__file__).resolve().parents[2] / 'reports' / 'verifier-eval'))
    a = parser.parse_args()
    started = time.time()
    report = verifier_eval.run(trials=a.trials, seed=a.seed)
    report.update(date=time.strftime('%Y-%m-%d'), machine=f'{platform.system()} {platform.release()}, {platform.processor() or platform.machine()}, '
                                                         f'{os.cpu_count()} logical CPUs', runtime_s=round(time.time() - started, 1))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f'verifier-eval-{report["date"]}'
    stem.with_suffix('.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    stem.with_suffix('.md').write_text(markdown(report), encoding='utf-8')
    print(markdown(report))
    print(f'Wrote {stem}.json and .md in {report["runtime_s"]} s')


if __name__ == '__main__':
    main()
