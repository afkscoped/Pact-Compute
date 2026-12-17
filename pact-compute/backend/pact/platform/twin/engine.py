"""Digital twin: discrete-event simulation of the platform on a sampled real (or synthetic) cluster workload.

The twin drives the *same* pure scheduler the live platform uses (KAI semantics: hierarchical quotas, over-quota
borrowing by weight, reclaim, gangs, fractions), so a policy studied here is the policy that runs. It adds what a
real cluster does to schedules: GPU failures (XID-style, exponential inter-failure times, repair time) with
checkpoint-based work loss, dishonest nodes that bill for work they do not do, and the verification layer's
sampling (challenges at a rate set by Beta reputation) that catches them. Energy uses the calibrated power line
(calibration.json: board power / limit = a + b * utilisation, fitted to real GPUs) with each kind's calibrated mean
utilisation; carbon uses half-hourly GB grid intensity from NESO.

Results are simulations. They are labelled with the trace, sample fraction, mapping assumptions and seed, and are
deterministic for a given configuration.
"""
import heapq
import math
import random
import statistics
import time as clock
from dataclasses import asdict, dataclass, field

from .. import calibration, catalog, verification
from ..scheduler import GpuState, QueueState, Request, Running, schedule
from . import traces

UTIL = {k: calibration.kind_util(k) for k in ('inference', 'interactive', 'batch', 'train', 'distributed')}  # calibrated means
PRIORITY = {'inference': (90, False), 'interactive': (80, False), 'train': (50, True), 'distributed': (50, True), 'batch': (20, True)}
CARBON_DEFERRABLE = ('batch', 'train')  # work that can start later without anyone waiting at a screen
AUDIT_EVERY = 600.0


@dataclass
class TwinConfig:
    trace: str = 'openb'              # openb | synthetic
    nodes: int = 48
    hours: float = 48.0
    strategy: str = 'binpack'         # binpack | spread
    reclaim: bool = True
    tenants: int = 4
    quota_fraction: float = 0.8       # sum of tenant quotas as a share of capacity
    cycle_s: float = 30.0
    checkpoint_minutes: float = 10.0
    mtbf_hours: float = 0.0           # per GPU; 0 disables failures
    repair_hours: float = 4.0
    dishonest_fraction: float = 0.0   # share of nodes that bill for work they do not do
    verification: bool = True
    min_runtime_s: float = 120.0
    seed: int = 7
    max_jobs: int = 20000
    synthetic_load: float = 0.85     # offered load for synthetic arrivals and for openb arrival compression
    cents_per_ref_hour: float = 100.0
    carbon: str = 'recorded'          # recorded (stored NESO sample) | live (NESO 24 h forecast, see pact.carbon.gb_feed)
    carbon_aware: bool = False        # hold batch/train jobs while the grid is dirtier than the median of the next 24 h
    carbon_defer_hours: float = 6.0   # ...but never longer than this after arrival
    carbon_policy: str = 'median'     # median (hold while dirtier than the 24 h median) | window (carbon_aware.plan: cleanest
                                      # start that still meets the job's deadline = arrival + carbon_defer_hours + runtime)
    carbon_offset_slots: int = 0      # where in the recorded NESO series simulated time 0 falls (half hours)


@dataclass
class Job:
    id: str
    arrival: float
    work: float          # seconds of work remaining (at the last checkpoint)
    profile: str
    count: int
    kind: str
    tenant: str
    started: float | None = None
    first_start: float | None = None
    placement: list = field(default_factory=list)
    version: int = 0
    preemptions: int = 0
    finished: float | None = None
    billed_s: float = 0.0
    fake_billed_s: float = 0.0
    duration: float = 0.0
    carbon_start: float | None = None
    borrowed: bool = False  # admitted beyond its tenant's quota (as Workload.over_quota on the live platform)
    index: int = -1         # position in the recorded timeline's job list


def run(config: TwinConfig, fleet=None, workload=None, record=False):
    """`fleet` (a list of traces.TraceNode, e.g. the organisation's real inventory) replaces the trace's nodes; jobs are
    then synthetic at the configured load, sized to that fleet. `workload` = (nodes, jobs, meta) replaces both (tests,
    validation against other schedulers). `record` adds a `timeline`: every arrival, start, finish, preemption and GPU
    outage, enough to replay the run step by step (the 3D view does) and to check it independently (validation.py)."""
    started = clock.perf_counter()
    rng = random.Random(config.seed)
    if workload:
        tnodes, tjobs, meta = workload
        tjobs = list(tjobs)
    elif fleet:
        tnodes = fleet
        tjobs = traces.synthetic_jobs(sum(n.gpus for n in fleet), config.hours, config.seed, config.synthetic_load,
                                      max_count=max(n.gpus for n in fleet))
        meta = {'trace': 'synthetic jobs on the current fleet', 'offered_load': config.synthetic_load, 'window_hours': config.hours,
                'fleet_nodes': len(fleet)}
    elif config.trace == 'synthetic':
        tnodes, tjobs, meta = traces.synthetic(config.nodes, config.hours, config.seed, load=config.synthetic_load)
    else:
        tnodes, tjobs, meta = traces.sample_openb(config.nodes, config.hours, config.seed, load=config.synthetic_load)
    in_trace = len(tjobs)
    tjobs = sorted(tjobs, key=lambda j: j.arrival)[:config.max_jobs]
    rejected = in_trace - len(tjobs)  # cut by max_jobs
    specs = catalog.gpus()
    gpus, power, perf = [], {}, {}
    for n in tnodes:
        for i in range(n.gpus):
            gid = f'{n.id}:{i}'
            gpus.append(GpuState(gid, n.id, 'trace', n.catalog_id, 'fraction', int(specs[n.catalog_id]['vram_gb'] * 1024), True))
            power[gid] = calibration.gpu_params(n.catalog_id, specs[n.catalog_id])
            perf[gid] = catalog.estimated_perf_factor(n.catalog_id)
    capacity = float(len(gpus))
    tenants = [f't{i}' for i in range(config.tenants)]
    quota = round(capacity * config.quota_fraction / config.tenants, 2)
    queues = [QueueState('root', None, -1, -1, 1, 0, leaf=False)] + [QueueState(t, 'root', quota, -1, 1, 0) for t in tenants]
    by_gpu = {g.id: g for g in gpus}
    dishonest_nodes = set(rng.sample(sorted({g.node_id for g in gpus}), int(len({g.node_id for g in gpus}) * config.dishonest_fraction)))
    rep = {g.id: [2.0, 1.0] for g in gpus}
    quarantined = set()

    jobs = {}
    events = []
    seq = 0

    def push(t, kind, payload=None):
        nonlocal seq
        seq += 1
        heapq.heappush(events, (t, seq, kind, payload))

    log = [] if record else None
    gindex = {g.id: i for i, g in enumerate(gpus)}

    def emit(*entry):
        if log is not None:
            log.append([round(entry[0], 3), *entry[1:]])

    for tj in tjobs:
        if tj.count > 8:  # larger than any node: refused at submission, counted in jobs_rejected
            rejected += 1
            continue
        job = Job(tj.id, tj.arrival, tj.duration, tj.profile, tj.count, tj.kind, tenants[tj.tenant % config.tenants], duration=tj.duration, index=len(jobs))
        jobs[job.id] = job
        push(tj.arrival, 'arrive', job.id)
    if config.mtbf_hours > 0:
        for g in gpus:
            push(rng.expovariate(1 / (config.mtbf_hours * 3600)), 'fail', g.id)
    horizon = config.hours * 3600
    for t in range(0, int(horizon) + 1, int(AUDIT_EVERY)):
        push(float(t), 'audit')
    if config.carbon == 'live':
        from ...carbon import gb_feed
        feed = gb_feed()  # falls back to cached or recorded data itself, and says so in 'source'
        carbon, carbon_source = [i['intensity'] for i in feed['intervals']] or traces.carbon_series(), feed['source']
    else:
        carbon, carbon_source = traces.carbon_series(), 'recorded'

    pending, running = set(), {}
    dirty, tick_at, recheck_at, last_quarantined = True, None, None, 0
    stats = {'preemptions': 0, 'failures': 0, 'lost_gpu_s': 0.0, 'energy_j': 0.0, 'carbon_g': 0.0, 'alloc_units_s': 0.0, 'busy_units_s': 0.0,
             'challenges': 0, 'detections': 0, 'quarantined_at': {}, 'cycles': 0, 'fragmentation': [], 'carbon_deferred': set(),
             'job_carbon_g': 0.0}
    carbon_wake = None

    def ci(t):
        return carbon[(int(t // 1800) + config.carbon_offset_slots) % len(carbon)]

    def hold(job, at):
        """Carbon-aware policy: keep a deferrable job pending while this half hour is dirtier than the median of the
        next 24 h (a forecast NESO publishes, so no hindsight), for at most carbon_defer_hours after arrival."""
        if not config.carbon_aware or job.kind not in CARBON_DEFERRABLE or at - job.arrival >= config.carbon_defer_hours * 3600:
            return False
        if config.carbon_policy == 'window':
            if job.carbon_start is None:  # decided once, from the forecast at arrival (no hindsight)
                from ..carbon_aware import plan
                first = at - at % 1800
                series = [{'start': first + k * 1800, 'end': first + (k + 1) * 1800, 'intensity': ci(first + k * 1800)} for k in range(48)]
                job.carbon_start = plan(series, at, job.work, job.arrival + config.carbon_defer_hours * 3600 + job.work, job.kind)['chosen_start']
            if at >= job.carbon_start:
                return False
            stats['carbon_deferred'].add(job.id)
            return True
        slot = int(at // 1800)
        ahead = [ci((slot + i) * 1800) for i in range(48)]
        if ci(at) <= statistics.median(ahead):
            return False
        stats['carbon_deferred'].add(job.id)
        return True
    series = []
    now, last_cycle, next_sample = 0.0, -1e9, 0.0
    down = {}

    def ckpt_progress(job, at):
        done = at - job.started
        step = config.checkpoint_minutes * 60
        return math.floor(done / step) * step if step > 0 else done

    def stop_job(job, at, reason):
        """reason: reclaim (another tenant's quota), priority (same tenant), failure or quarantine."""
        nonlocal stats
        emit(at, 'P', job.index, reason)
        saved = ckpt_progress(job, at)
        stats['lost_gpu_s'] += (at - job.started - saved) * job.count * catalog.profile_units(None, job.profile)
        job.work = max(0.0, job.work - saved)
        job.started, job.placement = None, []
        job.version += 1
        running.pop(job.id, None)
        pending.add(job.id)
        if reason in ('reclaim', 'priority'):
            job.preemptions += 1
            stats['preemptions'] += 1

    def state_running():
        out = []
        for jid in running:
            j = jobs[jid]
            prio, pre = PRIORITY[j.kind]
            out.append(Running(j.id, j.tenant, j.profile, [(g, None) for g in j.placement], pre, prio, j.started,
                               j.started + config.min_runtime_s, over_quota=j.borrowed))
        return out

    def advance(to):
        """Integrate allocation, power and carbon from `now` to `to`."""
        dt = to - now
        if dt <= 0:
            return
        alloc, draw = 0.0, 0.0
        load = {}
        for jid in running:
            j = jobs[jid]
            u = catalog.profile_units(None, j.profile)
            for g in j.placement:
                load[g] = load.get(g, 0.0) + u * UTIL[j.kind]
                alloc += u
        idle_draw = 0.0
        for g in gpus:
            draw += calibration.power_w(power[g.id], min(1.0, load.get(g.id, 0.0)))
            idle_draw += calibration.power_w(power[g.id], 0.0)
        stats['alloc_units_s'] += alloc * dt
        stats['busy_units_s'] += sum(min(1.0, v) for v in load.values()) * dt
        stats['energy_j'] += draw * dt
        stats['carbon_g'] += draw * dt / 3.6e6 * ci(now)
        stats['job_carbon_g'] += (draw - idle_draw) * dt / 3.6e6 * ci(now)  # attributable to jobs: power above idle

    def sample(at):
        alloc = sum(catalog.profile_units(None, jobs[j].profile) * jobs[j].count for j in running)
        series.append({'t_h': round(at / 3600, 3), 'allocated': round(alloc / capacity, 4), 'running': len(running), 'pending': len(pending),
                       'carbon_g_kwh': ci(at), 'quarantined_gpus': len(quarantined)})

    while events:
        t, _, kind, payload = heapq.heappop(events)
        if t > horizon:
            break
        while next_sample <= t:
            advance(next_sample)
            now = max(now, next_sample)
            sample(next_sample)
            next_sample += 3600
        advance(t)
        now = t
        if kind != 'tick' and kind != 'audit':
            dirty = True
        if kind == 'tick':
            tick_at = None
        elif kind == 'recheck':
            recheck_at = None
        if kind == 'arrive':
            pending.add(payload)
            emit(t, 'A', jobs[payload].index)
        elif kind == 'finish':
            jid, version = payload
            j = jobs.get(jid)
            if j and j.version == version and jid in running:
                j.finished = t
                emit(t, 'F', j.index)
                running.pop(jid)
                _bill(j, t, dishonest_nodes, by_gpu)
                j.placement = []
        elif kind == 'fail':
            g = by_gpu[payload]
            if g.schedulable:
                stats['failures'] += 1
                g.schedulable = False
                down[g.id] = t
                emit(t, 'D', gindex[g.id], 'failure')
                for jid in [x for x in running if payload in jobs[x].placement]:
                    _bill(jobs[jid], t, dishonest_nodes, by_gpu)
                    stop_job(jobs[jid], t, 'failure')
                push(t + config.repair_hours * 3600, 'repair', g.id)
            push(t + rng.expovariate(1 / (config.mtbf_hours * 3600)), 'fail', payload)
        elif kind == 'repair':
            if payload not in quarantined:
                by_gpu[payload].schedulable = True
                emit(t, 'U', gindex[payload])
        elif kind == 'audit':
            _audit(config, rng, t, running, jobs, rep, dishonest_nodes, by_gpu, quarantined, stats, stop_job,
                   lambda gid: emit(t, 'D', gindex[gid], 'quarantine'))
        if kind == 'audit' and stats['quarantined_at'] and len(stats['quarantined_at']) != last_quarantined:
            dirty, last_quarantined = True, len(stats['quarantined_at'])
        if pending and dirty and t >= last_cycle + config.cycle_s:
            held = _cycle(config, t, queues, gpus, pending, running, jobs, state_running, push, stop_job, stats,
                          lambda job, at: _bill(job, at, dishonest_nodes, by_gpu), hold, emit, gindex)
            last_cycle, dirty = t, False
            if held:  # wake when the half hour changes or the first held job reaches its deferral cap or chosen start
                wake = min([(int(t // 1800) + 1) * 1800.0] + [jobs[j].arrival + config.carbon_defer_hours * 3600 for j in held]
                           + [jobs[j].carbon_start for j in held if jobs[j].carbon_start])
                if carbon_wake is None or wake < carbon_wake or carbon_wake <= t:
                    carbon_wake = max(wake, t + config.cycle_s)
                    push(carbon_wake, 'carbon')
            if pending and recheck_at is None:  # re-check once minimum-runtime protections expire (reclaim may become possible)
                recheck_at = t + config.min_runtime_s
                push(recheck_at, 'recheck')
        elif pending and dirty and tick_at is None:
            tick_at = last_cycle + config.cycle_s
            push(tick_at, 'tick')
    while next_sample <= horizon:  # hourly samples always cover the whole window, 0..hours inclusive
        advance(next_sample)
        now = max(now, next_sample)
        sample(next_sample)
        next_sample += 3600
    advance(horizon)
    now = horizon
    for jid in list(running):
        _bill(jobs[jid], horizon, dishonest_nodes, by_gpu)
    ledger = {'jobs_in_trace': in_trace, 'jobs_rejected': rejected, 'jobs_after_window': sum(1 for j in jobs.values() if j.arrival > horizon),
              'jobs_running_at_end': len(running), 'jobs_requeued_at_end': sum(1 for j in pending if jobs[j].first_start is not None)}
    report = _report(config, meta, capacity, quota, tenants, jobs, stats, series, rep, dishonest_nodes, by_gpu, horizon, started)
    report['summary'].update(ledger)
    if record:
        report['timeline'] = {
            'version': 1, 'horizon_s': horizon, 'cycle_s': config.cycle_s, 'capacity_gpus': capacity,
            'nodes': [{'id': n.id, 'catalog_id': n.catalog_id, 'gpus': n.gpus, 'source_model': n.source_model} for n in tnodes],
            'tenants': [{'name': t, 'quota': quota} for t in tenants],
            'jobs': [[j.id, tenants.index(j.tenant), j.kind, j.profile, j.count, round(j.arrival, 3)] for j in jobs.values()],
            'events': log,
            'codes': {'A': 'arrived [t, A, job]', 'S': 'started [t, S, job, [gpu...], borrowed]', 'F': 'finished [t, F, job]',
                      'P': 'stopped and queued again [t, P, job, reclaim|priority|failure|quarantine]',
                      'D': 'GPU out of service [t, D, gpu, failure|quarantine]', 'U': 'GPU back in service [t, U, gpu]'},
        }
    report['carbon_source'] = carbon_source  # live, cached or recorded: a live run is not reproducible later
    report['power_model'] = calibration.tag()  # calibrated:<fit id> when calibration.json is present
    return report


def _bill(job, t, dishonest, by_gpu):
    if job.started is None:
        return
    seconds = (t - job.started) * job.count * catalog.profile_units(None, job.profile)
    if any(by_gpu[g].node_id in dishonest for g in job.placement):
        job.fake_billed_s += seconds
    else:
        job.billed_s += seconds


def _cycle(config, t, queues, gpus, pending, running, jobs, state_running, push, stop_job, stats, bill, hold=None, emit=None, gindex=None):
    """One scheduling cycle. Returns the ids `hold` kept back this cycle (carbon-aware policy)."""
    stats['cycles'] += 1
    reqs, held = [], []
    for jid in pending:
        j = jobs[jid]
        if hold and hold(j, t):
            held.append(jid)
            continue
        prio, pre = PRIORITY[j.kind]
        reqs.append(Request(j.id, j.tenant, j.profile, j.count, None, pre, prio, j.arrival))
    used = {g.id: 0.0 for g in gpus}
    for jid in running:
        j = jobs[jid]
        for g in j.placement:
            used[g] += catalog.profile_units(None, j.profile)
    decision = schedule(queues, gpus, state_running(), reqs, t, config.strategy, allow_reclaim=config.reclaim)
    for victim, why in decision.preemptions.items():
        v = jobs[victim]
        bill(v, t)
        # in the twin an eviction completes at once, so the freed GPU binds this cycle
        stop_job(v, t, 'reclaim' if why.get('code') == 'RECLAIMED' else 'priority')
    quota = {q.name: q.quota for q in queues if q.leaf}
    in_use = {}
    for jid in running:
        r = jobs[jid]
        in_use[r.tenant] = in_use.get(r.tenant, 0.0) + catalog.profile_units(None, r.profile) * len(r.placement)
    for jid, placement in decision.placements.items():  # in the order the scheduler placed them
        gids = [g for g, _ in placement]
        j = jobs[jid]
        units = catalog.profile_units(None, j.profile) * len(gids)
        q = quota.get(j.tenant, -1)
        j.borrowed = q >= 0 and in_use.get(j.tenant, 0.0) + units > q + 1e-9  # the live platform's rule (allocation.py)
        in_use[j.tenant] = in_use.get(j.tenant, 0.0) + units
        if emit:
            emit(t, 'S', j.index, [gindex[g] for g in gids], int(j.borrowed))
        j.placement, j.started = gids, t
        if j.first_start is None:
            j.first_start = t
        pending.discard(jid)
        running[jid] = True
        push(t + j.work, 'finish', (jid, j.version))
    free = [1 - used[g.id] for g in gpus if g.schedulable]
    partial = sum(f for f in free if 0 < f < 1)
    stats['fragmentation'].append(partial / max(1e-9, sum(f for f in free if f > 0)))
    return held


def _audit(config, rng, t, running, jobs, rep, dishonest, by_gpu, quarantined, stats, stop_job, on_quarantine=None):
    """Every 10 minutes: each allocated GPU is challenged with probability sampling_rate(reputation)."""
    if not config.verification:
        return
    busy = {g for jid in running for g in jobs[jid].placement}
    for gid in busy:
        alpha, beta = rep[gid]
        if rng.random() >= verification.sampling_rate(alpha, beta):
            continue
        stats['challenges'] += 1
        cheat = by_gpu[gid].node_id in dishonest
        passed = not (cheat and rng.random() < 0.95)
        rep[gid] = list(verification.update_reputation(alpha, beta, passed))
        if not passed:
            stats['detections'] += 1
            node = by_gpu[gid].node_id
            if node not in stats['quarantined_at']:
                stats['quarantined_at'][node] = t
            for g in by_gpu.values():
                if g.node_id == node and g.id not in quarantined:
                    g.schedulable = False
                    quarantined.add(g.id)
                    if on_quarantine:
                        on_quarantine(g.id)
            for jid in [x for x in list(running) if any(by_gpu[g].node_id == node for g in jobs[x].placement)]:
                _bill(jobs[jid], t, dishonest, by_gpu)
                stop_job(jobs[jid], t, 'quarantine')


def _deferrable_stats(config, arrived, horizon):
    """Delay and deadline misses of batch/train jobs. Deadline = arrival + carbon_defer_hours + runtime, for both the
    carbon-aware and the carbon-agnostic run (a job that could not have finished by the horizon is left out)."""
    delays, misses, judged = [], 0, 0
    for j in arrived:
        if j.kind not in CARBON_DEFERRABLE:
            continue
        if j.first_start is not None:
            delays.append(j.first_start - j.arrival)
        deadline = j.arrival + config.carbon_defer_hours * 3600 + j.duration
        if deadline > horizon:
            continue
        judged += 1
        misses += (j.finished or float('inf')) > deadline + 1e-6
    return {'jobs': len(delays), 'p95_delay_s': _pct(delays, 0.95), 'mean_delay_s': round(statistics.fmean(delays), 1) if delays else None,
            'deadline_jobs': judged, 'deadline_misses': misses}


def _pct(values, q):
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * (len(values) - 1) + 0.5))], 1)


def _report(config, meta, capacity, quota, tenants, jobs, stats, series, rep, dishonest, by_gpu, horizon, started):
    done = [j for j in jobs.values() if j.finished is not None]
    arrived = [j for j in jobs.values() if j.arrival <= horizon]
    waits = {}
    for j in arrived:
        if j.first_start is not None:
            waits.setdefault(j.kind, []).append(j.first_start - j.arrival)
    usage = {t: 0.0 for t in tenants}
    for j in arrived:
        usage[j.tenant] += j.billed_s + j.fake_billed_s
    shares = [usage[t] / (quota * horizon) for t in tenants] if quota else [0]
    jain = (sum(shares) ** 2) / (len(shares) * sum(s * s for s in shares)) if any(shares) else 1.0
    billed = sum(j.billed_s for j in arrived)
    fake = sum(j.fake_billed_s for j in arrived)
    energy_kwh = stats['energy_j'] / 3.6e6
    out = {
        'config': asdict(config), 'trace': meta, 'capacity_gpus': capacity, 'tenant_quota_gpus': quota,
        'provenance': 'simulated', 'runtime_s': round(clock.perf_counter() - started, 2),
        'summary': {
            'jobs_arrived': len(arrived), 'jobs_completed': len(done), 'jobs_waiting_at_end': sum(1 for j in arrived if j.first_start is None),
            'allocation_rate': round(stats['alloc_units_s'] / (capacity * horizon), 4),
            'busy_rate': round(stats['busy_units_s'] / (capacity * horizon), 4),
            'mean_fragmentation': round(statistics.fmean(stats['fragmentation']), 4) if stats['fragmentation'] else 0.0,
            'preemptions': stats['preemptions'], 'gpu_failures': stats['failures'], 'lost_gpu_hours': round(stats['lost_gpu_s'] / 3600, 2),
            'energy_kwh': round(energy_kwh, 1), 'carbon_kg': round(stats['carbon_g'] / 1000, 1),
            'mean_power_kw': round(stats['energy_j'] / horizon / 1000, 2), 'jain_fairness': round(jain, 4), 'scheduling_cycles': stats['cycles'],
            'mean_carbon_g_kwh': round(stats['carbon_g'] / energy_kwh, 1) if energy_kwh else None,
            'carbon_deferred_jobs': len(stats['carbon_deferred']),
            'job_carbon_kg': round(stats['job_carbon_g'] / 1000, 3),
            'longest_deferral_h': round(max((jobs[j].first_start - jobs[j].arrival for j in stats['carbon_deferred']
                                             if jobs[j].first_start is not None), default=0.0) / 3600, 3),
        },
        'wait_seconds': {k: {'p50': _pct(v, 0.5), 'p95': _pct(v, 0.95), 'n': len(v)} for k, v in sorted(waits.items())},
        'tenants': [{'tenant': t, 'gpu_hours': round(usage[t] / 3600, 2), 'share_of_quota': round(s, 3)} for t, s in zip(tenants, shares)],
        'series': series,
        'carbon_deferred_kinds': sorted({jobs[j].kind for j in stats['carbon_deferred']}),
        'deferrable': _deferrable_stats(config, arrived, horizon),
    }
    if config.dishonest_fraction > 0:
        out['integrity'] = {
            'dishonest_nodes': len(dishonest), 'verification': config.verification, 'challenges': stats['challenges'], 'detections': stats['detections'],
            'nodes_caught': len(stats['quarantined_at']),
            'mean_hours_to_catch': round(statistics.fmean(stats['quarantined_at'].values()) / 3600, 2) if stats['quarantined_at'] else None,
            'honest_gpu_hours_billed': round(billed / 3600, 2), 'fake_gpu_hours_billed': round(fake / 3600, 2),
            'fake_share_of_billing': round(fake / (billed + fake), 4) if billed + fake else 0.0,
        }
    return out
