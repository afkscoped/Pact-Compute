"""T21. Admission on simulated capacity using the same planner as the platform."""
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from functools import lru_cache

from .scheduler import GpuState, QueueState, Request, Running, schedule
from .twin.traces import ROOT

PODS = ROOT / 'openb_pod_list_default.csv'


def demand():
    expected = next(r['sha256'] for r in json.loads((ROOT / 'download-manifest.json').read_text())
                    if r['file'] == PODS.name)
    if hashlib.sha256(PODS.read_bytes()).hexdigest() != expected:
        raise ValueError('OpenB pod hash mismatch')
    with PODS.open(newline='') as stream:
        rows = sorted(csv.DictReader(stream), key=lambda r: int(r['creation_time']))
    return [r for r in rows if r['num_gpu'] == '1' and not r['gpu_spec'] and 0 < int(r['gpu_milli']) <= 1000]


def fleet():
    return [GpuState(f'n{i}:0', f'n{i}', 'lab', 'a100-80-pcie', 'fraction', 81920) for i in range(3)]


def profile(milli):
    return 'whole' if milli == 1000 else f'fraction-{milli / 1000}'


def snapshot(rows, quantum, strategy):
    placed = requested = reserved = 0
    for start in range(0, len(rows), 8):
        batch = [int(r['gpu_milli']) for r in rows[start:start+8]]
        sizes = [math.ceil(x / quantum)*quantum for x in batch]
        jobs = [Request(str(i), 'q', profile(m), created_at=i) for i,m in enumerate(sizes)]
        result = schedule([QueueState('q', None, quota=-1)], fleet(), [], jobs, now=100, strategy=strategy)
        placed += len(result.placements)
        for key in result.placements:
            requested += batch[int(key)]
            reserved += sizes[int(key)]
    return dict(quantum=quantum, strategy=strategy, placed=placed, requested=requested,
                reserved=reserved, excess=reserved-requested)


def chronological(rows, strategy, reserve=4096):
    """Replay a disjoint slice until its last arrival. Host RAM is not GPU VRAM."""
    queues = [QueueState(q, None, quota=1) for q in ('a','b')]
    pending, active, memory, waits = {}, {}, {}, defaultdict(list)
    blocked, excluded, finished = set(), 0, 0
    arrivals = defaultdict(list)
    for i,r in enumerate(rows):
        start, end = int(r['creation_time']), int(r['deletion_time'])
        if end <= start:
            excluded += 1
            continue
        q = 'ab'[i % 2]
        m = int(r['gpu_milli'])
        memory[r['name']] = 4096 + math.ceil(m * 64)
        arrivals[start].append((Request(r['name'], q, profile(m), created_at=start, preemptible=False), end-start))
    cutoff = max(arrivals)
    while arrivals or active:
        now = min([*arrivals, *(v[1] for v in active.values())])
        if now > cutoff:
            break
        for k in [k for k,(_,end) in active.items() if end <= now]:
            active.pop(k)
            finished += 1
        for req,duration in arrivals.pop(now, []):
            pending[req.id] = (req,duration)
        if not pending:
            continue
        usage = Counter()
        for k,(job,_) in active.items():
            usage[job.placement[0][0]] += memory[k]

        def veto(req, chosen):
            gpu = chosen[0][0]
            if usage[gpu.id] + memory[req.id] + reserve > gpu.vram_mib:
                return dict(gpu_id=gpu.id, rule='memory', message='Simulated memory reserve')
            return None

        # Admit one request at a time so memory and occupied fractions change together.
        for k,(req,duration) in list(pending.items()):
            decision = schedule(queues, fleet(), [j for j,_ in active.values()], [req], now=now,
                                strategy=strategy, veto=veto, allow_reclaim=False)
            if k not in decision.placements:
                if req.units >= 0.75:
                    blocked.add(k)
                continue
            placement = decision.placements[k]
            usage[placement[0][0]] += memory[k]
            active[k] = (Running(k, req.queue, req.profile, placement, preemptible=False, started_at=now), now+duration)
            waits[req.queue].append(now-req.created_at)
            del pending[k]
    return dict(strategy=strategy, submitted=len(rows)-excluded, excluded=excluded, finished=finished,
                running=len(active), waiting=len(pending), large_ever_blocked=len(blocked),
                queues={q: dict(starts=len(waits[q]), p95_s=sorted(waits[q])[math.ceil(len(waits[q])*.95)-1]
                                if waits[q] else None) for q in ('a','b')})


@lru_cache(maxsize=1)
def study():
    rows = demand()
    if len(rows) < 880:
        raise ValueError('Incomplete sample')
    return dict(provenance='simulated', sha256=hashlib.sha256(PODS.read_bytes()).hexdigest(),
                snapshots=[snapshot(rows[:800], q, s) for s in ('binpack','spread') for q in (1000,500,250,1)],
                chronological=[chronological(rows[800:880], s) for s in ('binpack','spread')])


if __name__ == '__main__':
    print(json.dumps(study(), indent=2))
