"""Preloaded borrow-then-reclaim scenario for the scheduler page (simulated; no database, no GPUs).

Four GPUs on two nodes, one department with two projects that each have 2 GPUs guaranteed. Three cycles of the real
`scheduler.schedule` (the same function the embedded backend runs every few seconds):
  1. vision asks for 3 GPUs while nlp asks for half a GPU: vision gets its 2 guaranteed GPUs and borrows the idle third;
  2. nlp asks for a whole GPU within its quota: none is free, so the borrowed GPU is reclaimed from vision;
  3. vision submits higher-priority work while at its quota: its own newest lower-priority job is preempted, the
     reclaimed job keeps waiting (vision is over quota and may not reclaim), and nlp's half-GPU job is packed.
Every number on the page comes from running these cycles; the golden test (test_platform_kai_explain.py) pins them.
"""
from . import fairshare
from .scheduler import GpuState, QueueState, Request, Running, schedule

MIN_RUNTIME_S = 300  # matches settings 'cluster.min_runtime_s' default: new work is protected for 5 minutes


def queues():
    return [QueueState('dept-ai', None, quota=-1, limit=-1, weight=1, leaf=False),
            QueueState('proj-vision', 'dept-ai', quota=2, limit=-1, weight=2),
            QueueState('proj-nlp', 'dept-ai', quota=2, limit=-1, weight=1)]


def gpus():
    return [GpuState(f'n{i // 2}:{i % 2}', f'n{i // 2}', 'demo', 'a100-80-pcie', 'fraction', 81920) for i in range(4)]


CYCLES = [
    {'at': 0, 'title': 'Borrow: vision fills idle GPUs',
     'story': 'vision submits three 1-GPU training jobs and nlp a half-GPU notebook. Nothing runs yet.',
     'submit': [Request('v1', 'proj-vision', 'whole', 1, created_at=0), Request('v2', 'proj-vision', 'whole', 1, created_at=1),
                Request('v3', 'proj-vision', 'whole', 1, created_at=2), Request('nf1', 'proj-nlp', 'fraction-0.5', 1, created_at=3)]},
    {'at': 900, 'title': 'Reclaim: nlp wants its guarantee back',
     'story': 'Fifteen minutes later nlp submits a 1-GPU job it must not lose (non-preemptible). It is within nlp\'s quota, but every GPU is taken.',
     'submit': [Request('n2', 'proj-nlp', 'whole', 1, preemptible=False, created_at=890)]},
    {'at': 1500, 'title': 'Preempt and pack: priority inside a queue',
     'story': 'vision submits an urgent job (priority 80) while already at its 2-GPU quota; nlp adds another half-GPU notebook. '
              'The job reclaimed in cycle 2 (v3) is back in the queue.',
     'submit': [Request('nf2', 'proj-nlp', 'fraction-0.5', 1, created_at=1400),
                Request('v4', 'proj-vision', 'whole', 1, preemptible=False, priority=80, created_at=1450)]},
]


def _gpu_view(gpu_list, running):
    out = []
    for g in gpu_list:
        jobs = [{'workload': r.id, 'queue': r.queue, 'profile': r.profile, 'over_quota': r.over_quota}
                for r in running for gid, _ in r.placement if gid == g.id]
        out.append({'gpu': g.id, 'node': g.node_id, 'jobs': jobs})
    return out


def run():
    qs, gs = queues(), gpus()
    running, pending, cycles = [], [], []
    for spec in CYCLES:
        now = spec['at']
        pending = pending + list(spec['submit'])
        before = fairshare.tree(qs, gs, running, pending)
        decision = schedule(qs, gs, running, pending, now=now)
        by_id = {r.id: r for r in pending}
        victims = [r for r in running if r.id in decision.preemptions]
        running = [r for r in running if r.id not in decision.preemptions]
        used = {q.name: 0.0 for q in qs}
        for r in running:
            used[r.queue] += r.units
        quota = {q.name: q.quota for q in qs}
        for offset, wid in enumerate(w for w in decision.order if w in decision.placements):
            req = by_id[wid]
            units = req.units
            over = quota[req.queue] >= 0 and used[req.queue] + units > quota[req.queue] + 1e-9
            used[req.queue] += units
            started = now + offset + 1  # binding takes a moment; later placements start a second later
            running.append(Running(wid, req.queue, req.profile, decision.placements[wid], req.preemptible, req.priority, started,
                                   started + MIN_RUNTIME_S, over_quota=over))
        requeued = [Request(v.id, v.queue, v.profile, len(v.placement), preemptible=v.preemptible, priority=v.priority, created_at=v.started_at)
                    for v in victims]  # stopped work goes back to the queue, as allocation.requeue does
        pending = [r for r in pending if r.id in decision.pending] + requeued
        after = fairshare.tree(qs, gs, running, pending)
        cycles.append({'at': now, 'title': spec['title'], 'story': spec['story'], 'submitted': [r.id for r in spec['submit']],
                       'order': decision.order, 'actions': decision.actions, 'before': before, 'after': after,
                       'gpus': _gpu_view(gs, running), 'waiting': [r.id for r in pending]})
    return {'provenance': 'simulated', 'title': 'Borrow, then reclaim (4 simulated GPUs)',
            'setup': {'gpus': [{'gpu': g.id, 'node': g.node_id} for g in gs],
                      'queues': [{'name': q.name, 'parent': q.parent, 'quota': q.quota, 'limit': q.limit, 'weight': q.weight} for q in qs],
                      'min_runtime_s': MIN_RUNTIME_S, 'strategy': 'binpack'},
            'cycles': cycles}
