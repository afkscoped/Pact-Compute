"""Analysis figures for the IEEE paper, drawn only from committed evidence files and the platform's own formulas.

Run from the repository root:  python paper/make_figures.py
"""
import json
import math
import pathlib
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / 'paper' / 'figures'
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / 'pact-compute' / 'backend'))
from pact.platform import catalog, verification  # noqa: E402

plt.rcParams.update({'font.size': 8, 'axes.titlesize': 8.5, 'axes.labelsize': 8, 'legend.fontsize': 6.8,
                     'xtick.labelsize': 7, 'ytick.labelsize': 7, 'figure.dpi': 150, 'savefig.dpi': 300})
W = 3.5  # IEEE column width, inches

r5 = json.loads((ROOT / 'reports/verifier-eval/verifier-eval-2026-12-15.json').read_text(encoding='utf-8'))
gpu = json.loads((ROOT / 'reports/real-gpu/gtx-1650-2026-12-13.json').read_text(encoding='utf-8'))


def save(fig, name):
    fig.tight_layout(pad=0.4)
    fig.savefig(OUT / f'{name}.pdf')
    fig.savefig(OUT / f'{name}.png')
    plt.close(fig)


# Fig. 1: per-layer flag rate for every verifier-evaluation case (R5, seed 42, 200 workloads per row)
labels = {'honest': 'Honest', 'throttled': 'Throttled (honest)', 'replay': 'Replay', 'cpu_only': 'CPU-only',
          'wrong_model': 'Wrong model'}
rows, names = [], []
for res in r5['results']:
    case = res['case']
    name = labels.get(case, case) + (f" ({res['attacker']})" if res.get('attacker') else '')
    names.append(name)
    rows.append([res['layers'][k]['rate'] * 100 for k in ('L1', 'L2', 'L3', 'L4', 'L5', 'L6', 'any')])
m = np.array(rows)
fig, ax = plt.subplots(figsize=(W, 2.75))
im = ax.imshow(m, cmap='Blues', vmin=0, vmax=100, aspect='auto')
ax.set_xticks(range(7), ['L1', 'L2', 'L3', 'L4', 'L5', 'L6', 'Any'])
ax.set_yticks(range(len(names)), names)
for i in range(m.shape[0]):
    for j in range(m.shape[1]):
        ax.text(j, i, f'{m[i, j]:.0f}', ha='center', va='center', fontsize=6.5, color='white' if m[i, j] > 55 else 'black')
ax.set_title('Verifier Evaluation: Flag Rate per Layer (%)')
cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
cb.ax.tick_params(labelsize=6)
save(fig, 'fig1_layer_detection')

# Fig. 2: L2 timed challenge, deadline vs measured CPU solve time vs honest GPU time, per GPU class
classes = [('gtx-1650', 'GTX 1650'), ('rtx-3050-laptop', 'RTX 3050 L'), ('rtx-4050-laptop', 'RTX 4050 L'),
           ('rtx-4060-laptop', 'RTX 4060 L')]
rtt = 30.0
cpu_ms = {int(k): v for k, v in r5['cpu_challenge_ms'].items()}
deadlines, cpus, gemm, ns = [], [], [], []
for cid, _ in classes:
    spec = catalog.gpus()[cid]
    n = verification.challenge_size(cid, spec['vram_gb'] * 1024)
    ns.append(n)
    deadlines.append(verification.deadline_ms(cid, n, rtt))
    cpus.append(cpu_ms[n])
    gemm.append(2 * n ** 3 / (spec['fp32_tflops'] * 1e12 * 0.5) * 1000)
x = np.arange(len(classes))
fig, ax = plt.subplots(figsize=(W, 2.3))
ax.bar(x - 0.27, gemm, 0.27, label='Modelled GPU GEMM time', color='#9ecae1')
ax.bar(x, deadlines, 0.27, label='Deadline (RTT 30 ms)', color='#3182bd')
ax.bar(x + 0.27, cpus, 0.27, label='Measured CPU solve time', color='#e6550d')
ax.scatter([-0.27], [103.6], marker='*', s=55, color='black', zorder=5, label='Real GTX 1650 (warm, total)')
for i, (d, c) in enumerate(zip(deadlines, cpus)):
    ax.text(i + 0.27, c + 40, f'{c / d:.2f}x', ha='center', fontsize=6.3)
ax.set_xticks(x, [f'{lbl}\nn={n}' for (_, lbl), n in zip(classes, ns)])
ax.set_ylabel('Time (ms)')
ax.set_title('L2 Challenge: Deadline Margin against a CPU')
ax.legend(loc='upper left', frameon=False)
ax.set_ylim(0, max(cpus) * 1.25)
ax.grid(axis='y', alpha=0.3)
save(fig, 'fig2_l2_timing')

# Fig. 3: L6 spot re-execution, probability that a node faking every job has been caught after j jobs
j = np.arange(0, 61)
fig, ax = plt.subplots(figsize=(W, 2.1))
l6 = r5['l6_sampling']
for p, lbl in [(l6['new_gpu_rate'], 'New node (ceiling)'), (l6['established_gpu_rate'], 'Established node'),
               (verification.sampling_rate(1000, 0), 'Long clean record (floor)')]:
    n95 = math.ceil(math.log(0.05) / math.log(1 - p))
    ax.plot(j, (1 - (1 - p) ** j) * 100, label=f'{lbl}: p = {p:.3f}, 95 % by job {n95}')
ax.axhline(95, color='grey', linestyle='--', linewidth=0.8)
ax.text(60, 92, '95 %', ha='right', va='top', fontsize=6.5, color='grey')
ax.set_xlabel('Faked jobs completed')
ax.set_ylabel('P(caught) (%)')
ax.set_title('L6 Re-execution: Detection of a Persistent Cheater')
ax.legend(loc='lower right', frameon=False)
ax.grid(alpha=0.3)
ax.set_xlim(0, 60)
ax.set_ylim(0, 102)
save(fig, 'fig3_l6_sampling')

# Fig. 4: real GTX 1650 gemm-burn throughput per progress sample (about 10 s) (three repetitions, seed 42)
fig, ax = plt.subplots(figsize=(W, 2.0))
for run in gpu['runs']:
    if run['template'] != 'gemm-burn':
        continue
    s = run['throughput_samples']
    ax.plot(np.arange(len(s)), s, linewidth=0.9,
            label=f"Run {run['repetition']}: mean {run['throughput']:.3f} TFLOPS, {run['mean_board_power_w']:.1f} W")
ax.set_xlabel('Progress sample (about 10 s apart)')
ax.set_ylabel('Throughput (TFLOPS)')
ax.set_title('Measured GEMM Throughput, Real GTX 1650')
ax.set_ylim(0.20, 0.35)
ax.legend(loc='lower left', frameon=False)
ax.grid(alpha=0.3)
save(fig, 'fig4_gtx1650_throughput')

print('figures written to', OUT)

# Digital twin (simulated, openb trace, 8 nodes, 24 h, seeds 1-5): paper/data/twin_results.json from paper/run_twin.py
twin = json.loads((ROOT / 'paper/data/twin_results.json').read_text(encoding='utf-8'))
R = twin['results']


def mean(name, f):
    return float(np.mean([f(r) for r in R[name].values()]))


print('\nTwin table (means over seeds):')
for name in ['binpack_reclaim', 'spread_reclaim', 'binpack_no_reclaim', 'carbon_aware', 'failures_ckpt10', 'failures_ckpt60']:
    s = lambda k: mean(name, lambda r: r['summary'][k])  # noqa: E731
    w = lambda kind, q: mean(name, lambda r: r['wait_seconds'][kind][q]) / 60  # noqa: E731
    print(f"{name}: alloc {s('allocation_rate'):.3f} busy {s('busy_rate'):.3f} frag {s('mean_fragmentation'):.3f} "
          f"inf p50 {w('inference', 'p50'):.1f} p95 {w('inference', 'p95'):.1f} batch p95 {w('batch', 'p95'):.1f} "
          f"train p95 {w('train', 'p95'):.1f} done {s('jobs_completed'):.0f} arrived {s('jobs_arrived'):.0f} "
          f"lost {s('lost_gpu_hours'):.1f} preempt {s('preemptions'):.0f} jain {s('jain_fairness'):.3f} "
          f"gkwh {s('mean_carbon_g_kwh'):.1f} kg {s('carbon_kg'):.2f} failures {s('gpu_failures'):.1f} deferred {s('carbon_deferred_jobs'):.0f}")
first = next(iter(R['binpack_reclaim'].values()))
print('capacity', first['capacity_gpus'], 'quota per tenant', first['tenant_quota_gpus'])

# Fig. 5: p95 first-start wait per workload class and scheduling policy
policies = [('binpack_reclaim', 'Bin pack + reclaim'), ('spread_reclaim', 'Spread + reclaim'),
            ('binpack_no_reclaim', 'Bin pack, no reclaim'), ('carbon_aware', 'Carbon aware')]
kinds = [('inference', 'Inference'), ('batch', 'Batch'), ('train', 'Training')]
fig, ax = plt.subplots(figsize=(W, 2.2))
x = np.arange(len(kinds))
bw = 0.2
for i, (name, lbl) in enumerate(policies):
    vals = [mean(name, lambda r, k=k: r['wait_seconds'][k]['p95']) / 3600 for k, _ in kinds]
    ax.bar(x + (i - 1.5) * bw, vals, bw, label=lbl)
ax.set_xticks(x, [lbl for _, lbl in kinds])
ax.set_ylabel('p95 wait to first start (h)')
ax.set_title('Digital Twin (openb): p95 Wait by Workload Class')
ax.legend(loc='upper left', frameon=False, ncol=2)
ax.grid(axis='y', alpha=0.3)
ax.set_ylim(0, 7.5)
save(fig, 'fig5_twin_waits')

# Fig. 6: share of billing that paid for fake work, with and without verification, per seed
seeds = twin['seeds']
on = [R['dishonest_verified'][str(s)]['integrity']['fake_share_of_billing'] * 100 for s in seeds]
off = [R['dishonest_unverified'][str(s)]['integrity']['fake_share_of_billing'] * 100 for s in seeds]
catch = [R['dishonest_verified'][str(s)]['integrity']['mean_hours_to_catch'] * 60 for s in seeds]
fig, ax = plt.subplots(figsize=(W, 2.1))
x = np.arange(len(seeds))
ax.bar(x - 0.18, off, 0.36, label='Verification off', color='#e6550d')
ax.bar(x + 0.18, on, 0.36, label='Verification on (sampled challenges)', color='#3182bd')
for i, (v, c) in enumerate(zip(on, catch)):
    ax.text(i + 0.18, v + 1.0, f'{v:.2f}%\n{c:.0f} min', ha='center', fontsize=5.8)
ax.set_xticks(x, [f'Seed {s}' for s in seeds])
ax.set_ylabel('Fake share of billing (%)')
ax.set_title('Twin: Billing for Work Not Done (2 of 8 Nodes Cheat)')
ax.legend(loc='upper left', frameon=False)
ax.grid(axis='y', alpha=0.3)
ax.set_ylim(0, 50)
save(fig, 'fig6_twin_integrity')
print('fake share off', [round(v, 2) for v in off], 'on', [round(v, 3) for v in on], 'catch min', catch,
      'challenges', [R['dishonest_verified'][str(s)]['integrity']['challenges'] for s in seeds])
