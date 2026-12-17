"""Offline paired comparison. Uses the original S1 demand generator."""
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from replay_openb_k8s import make_plan
from pact.platform.twin import engine, traces, validation

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/s2'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def inputs():
    manifest = {r['file']: r['sha256'] for r in json.loads((traces.ROOT / 'download-manifest.json').read_text())
                if r.get('sha256')}
    result = {}
    for name in ('openb_node_list_gpu_node.csv', 'openb_pod_list_default.csv'):
        result[name] = hashlib.sha256((traces.ROOT / name).read_bytes()).hexdigest()
        if result[name] != manifest[name]:
            raise ValueError('OpenB hash mismatch ' + name)
    return result


def index(rows):
    result = {}
    for row in rows:
        key = row['name'].split('-', 1)[1]
        if key in result:
            raise ValueError('duplicate job ' + key)
        result[key] = row
    return result


def measure(rows, horizon):
    states = Counter(r['outcome'] for r in rows.values())
    if states.keys() - {'waiting', 'running_at_end', 'completed', 'failed', 'cancelled'}:
        raise ValueError('unknown outcome')
    waits = sorted(round(r['started'] - r['arrival'], 2) for r in rows.values() if r['started'] is not None)
    censored = sorted(round(horizon - r['arrival'], 2) for r in rows.values()
                      if r['started'] is None and r['outcome'] == 'waiting')
    return dict(outcomes=dict(states), submitted=len(rows), started=len(waits), censored=len(censored),
                pending_age_s=censored, never_started=len(rows)-len(waits),
                **{f'p{q}': waits[math.ceil(q*len(waits)/100)-1] if waits else None for q in (50, 95, 99)})


def compare(plan, archive, twin):
    if any(plan[k] != archive[k] for k in ('nodes', 'settings')):
        raise ValueError('topology or settings mismatch')
    jobs, observed = index(plan['jobs']), index(archive['jobs'])
    if jobs.keys() != observed.keys() or jobs.keys() != twin['jobs'].keys():
        raise ValueError('job set mismatch')
    for key, job in jobs.items():
        if any(job[f] != observed[key][f] for f in ('name','arrival','duration','profile','count','kind','project')):
            raise ValueError('changed demand ' + key)
    predicted = {k: {**jobs[k], **v} for k, v in twin['jobs'].items()}
    horizon = plan['settings']['hours'] * 3600
    s = archive['summary']
    kai, sim = measure(observed, horizon), measure(predicted, horizon)
    if (s['window_trace_s'] != horizon or not s['totals_agree'] or archive['run']['problems']
            or s['jobs_submitted'] != len(jobs) or s['jobs_planned'] != len(jobs)
            or s['jobs_completed'] != kai['outcomes'].get('completed', 0)):
        raise ValueError('incomplete archive')
    common = [k for k in jobs if observed[k]['started'] is not None and predicted[k]['started'] is not None]
    def ranks(data):
        return {k: i for i, k in enumerate(sorted(common, key=lambda k: (data[k]['started'], k)))}
    left, right = ranks(observed), ranks(predicted)
    gaps = {k: round(predicted[k]['started'] - observed[k]['started'], 2) for k in common}
    return dict(kai=dict(kai, allocation=s['gpu_allocation'], evictions=s['evictions'], fairness=s['jain_fairness'],
                         residual_jobs=s['jobs_left_on_the_cluster_after_their_end'], projects=archive['projects']),
                twin=dict(sim, allocation=twin['summary']['allocation_rate'], evictions=twin['summary']['preemptions'],
                          fairness=twin['summary']['jain_fairness'], projects=twin['tenants']),
                paired_starts=len(common), start_delta_s=gaps,
                mean_absolute_rank_gap=sum(abs(left[k]-right[k]) for k in common)/len(common) if common else None,
                disagreements={k: [observed[k]['outcome'], predicted[k]['outcome']] for k in jobs
                               if observed[k]['outcome'] != predicted[k]['outcome']})


def main():
    result = {'inputs': inputs(), 'runs': {}}
    lines = ['# Archived KAI on KWOK and simulated embedded twin', '',
             'From pact-compute run python scripts/compare_s2.py with PYTHONHASHSEED=0. No physical computation.',
             '', '| Run | Submitted | Completed | Started | Pending without start | Allocation | p50 / p95 / p99 (s) | Evictions or preemptions |',
             '|---|---:|---:|---:|---:|---:|---|---:|']
    for suffix in ('a', 'b'):
        path = ROOT / f'reports/s1/2026-12-17-20n-s1-{suffix}.json'
        a = json.loads(path.read_text())
        c = a['settings']
        plan = make_plan(c['nodes'], c['hours'], c['seed'], c['load'], c['projects'], c['speed'])
        config = engine.TwinConfig(nodes=c['nodes'], hours=c['hours'], seed=c['seed'], tenants=c['projects'],
                                   synthetic_load=c['load'])
        twin = engine.run(config, record=True)
        check = validation.check_timeline(twin)
        if not check['ok']:
            raise ValueError('timeline invariant failed')
        twin['jobs'] = {k: dict(started=v['first_start'], outcome={'done': 'completed', 'running': 'running_at_end'}.get(v['state'], 'waiting'))
                        for k, v in check['jobs'].items()}
        r = compare(plan, a, twin)
        result['runs'][suffix] = dict(r, source=path.name, archive_digest=digest(a), plan_digest=digest(plan),
                                      config=twin['config'], settings=c)
        for label in ('kai', 'twin'):
            m = r[label]
            lines.append(f"| {suffix} {label} | {m['submitted']} | {m['outcomes'].get('completed',0)} | {m['started']} | "
                         f"{m['censored']} | {m['allocation']} | {m['p50']} / {m['p95']} / {m['p99']} | {m['evictions']} |")
    lines.extend(['', 'One demand seed repeated twice. No independent seed interval. Times are trace seconds from arrival to first start, nearest rank from rounded rows. Pending ages are lower bounds. Failed jobs remain in outcomes.',
                  '', 'KAI includes controller and cleanup delay at 4x replay. The twin advances in trace time with 30 s scheduling cycles and immediate eviction. Event counts use different definitions. Neither allocation nor completion measures useful physical work.',
                  '', 'JSON includes queue service, outcome disagreements and twin minus KAI start times for common starts. Ties use lexical trace ID. The archives lack per-attempt bindings and deadlines. Placement agreement, cleanup latency and deadline comparisons remain unavailable.'])
    OUT.mkdir(exist_ok=True)
    (OUT / 'comparison.json').write_text(json.dumps(result, sort_keys=True, indent=2)+'\n')
    (OUT / '2026-12-17.md').write_text('\n'.join(lines)+'\n')
    print('\n'.join(lines[5:10]))


if __name__ == '__main__':
    main()
