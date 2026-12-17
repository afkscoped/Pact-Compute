"""Integrity scan: abuse that the per-interval verification layer cannot see on its own.

Verification (L1-L6) answers "was this interval's GPU work real?". These detectors look across intervals, people
and money, carrying the earlier research ideas (behaviour automata, collusion, energy) into the platform:

hoarding           allocated GPU time that stays idle (workloads) and reserved grants that go unused
self_dealing       credits paid out to a node owner for work billed to the owner's own project
rings              reciprocal or circular payout flows between members (A's project pays B's GPU and vice versa):
                   the platform analogue of the wash trades and collusion studied in the market research
duties             separation of duties: grants approved, extended or funded by a member of the receiving project
challenge_gaming   behaviour automaton (AALpy RPNI, the same learner as the market study) of each node's telemetry
                   against allocation and challenge inputs; a node whose learned machine is busy only on challenge
                   inputs is answering spot checks while selling idle time. Nodes that also forge telemetry are the
                   physics/fingerprint layers' job; this catches the simpler strategy from honest NVML readings.
sybil              one physical GPU (NVIDIA UUID) registered by several nodes or accounts, to sell it twice. Later claims
                   are already kept out of scheduling and grant capacity (inventory.gpu_claims); this reports them.
collusion_watch    reward-and-punishment pairs confirmed by the live collusion watch (collusion.py, campus/live.py):
                   simulated producers, opened as audit entries for review.

Findings are evidence for a human, not automatic sanctions: each carries the numbers it rests on.
"""
import time
from collections import defaultdict

from sqlalchemy import select

from . import inventory
from .models import AuditEntry, Challenge, Grant, MeterInterval, Node, ProjectMember, TelemetrySample, Workload

WINDOW_S = 10.0
SEQ_LEN = 12
BUSY, LOW = 50.0, 10.0


def finding(kind, severity, subject, summary, **evidence):
    return {'kind': kind, 'severity': severity, 'subject': subject, 'summary': summary, 'evidence': evidence}


# ---------------------------------------------------------------- behaviour automaton (pure, unit-tested)

def symbol(util):
    return 'busy' if util >= BUSY else 'low' if util >= LOW else 'off'


def behaviour_sequences(samples, challenge_times, length=SEQ_LEN, window=WINDOW_S):
    """samples: [(at, util_pct, allocated)] for one GPU. Returns learning sequences of
    ((allocated, challenged), utilisation symbol) pairs, cut every `length` windows."""
    if not samples:
        return []
    challenge_times = sorted(challenge_times)
    steps = []
    ci = 0
    for at, util, allocated in sorted(samples):
        while ci < len(challenge_times) and challenge_times[ci] <= at - window:  # a sample at `at` covers (at - window, at]
            ci += 1
        challenged = ci < len(challenge_times) and challenge_times[ci] <= at + 1e-9
        steps.append((('alloc' if allocated else 'free', 'chal' if challenged else 'none'), symbol(util)))
    return [steps[i:i + length] for i in range(0, len(steps), length) if len(steps[i:i + length]) >= 3]


def learn(sequences):
    from ..campus.automata import learn_rpni
    return learn_rpni(sequences)


def _run(model, inputs):
    state = model.automaton.initial_state
    out = []
    for inp in inputs:
        if inp not in state.transitions:
            out.append(None)
            continue
        out.append(state.output_fun[inp])
        state = state.transitions[inp]
    return out


def gaming_probe(model):
    """Counterfactual probe on the learned machine: allocated and unchallenged for a while, then one challenge, then
    unchallenged again; control path never challenged. Gaming = idle while allocated, busy exactly on the challenge."""
    quiet, chal = ('alloc', 'none'), ('alloc', 'chal')
    probe = _run(model, [quiet] * 3 + [chal] + [quiet] * 2)
    control = _run(model, [quiet] * 6)
    known = [o for o in control if o is not None]
    if probe[3] is None or not known:
        return {'decided': False}
    idle_when_quiet = all(o in ('off', 'low') for o in known)
    busy_on_challenge = probe[3] == 'busy'
    return {'decided': True, 'gaming': idle_when_quiet and busy_on_challenge, 'probe': probe, 'control': control,
            'states': model.size()}


def conditional_busy(sequences):
    """Model-free cross-check: share of allocated windows that were busy, split by challenge."""
    counts = defaultdict(lambda: [0, 0])
    for seq in sequences:
        for (alloc, chal), out in seq:
            if alloc == 'alloc':
                counts[chal][0] += out == 'busy'
                counts[chal][1] += 1
    return {k: round(b / n, 3) if n else None for k, (b, n) in counts.items()}


# ---------------------------------------------------------------- detectors over the database

def hoarding(db, org_id, since, now, efficiency_below=0.15, min_gpu_hours=1.0, grant_use_below=0.25):
    out = []
    rows = db.execute(select(MeterInterval.workload_id, MeterInterval.project_id, MeterInterval.member_id, MeterInterval.gpu_units,
                             MeterInterval.start, MeterInterval.end, MeterInterval.active_fraction)
                      .where(MeterInterval.org_id == org_id, MeterInterval.start >= since)).all()
    per = defaultdict(lambda: [0.0, 0.0, None, None])
    for wid, pid, mid, units, start, end, active in rows:
        h = units * (end - start) / 3600
        per[wid][0] += h
        per[wid][1] += h * (active or 0)
        per[wid][2], per[wid][3] = pid, mid
    for wid, (alloc_h, busy_h, pid, mid) in per.items():
        if alloc_h >= min_gpu_hours and busy_h / alloc_h < efficiency_below:
            w = db.get(Workload, wid)
            out.append(finding('hoarding', 'warning', f'workload {w.name if w else wid}',
                               f'{alloc_h:.1f} GPU-hours allocated, {busy_h / alloc_h:.0%} of it busy.',
                               workload_id=wid, project_id=pid, member_id=mid, allocated_gpu_hours=round(alloc_h, 2),
                               busy_gpu_hours=round(busy_h, 2), template=w.template if w else None))
    for g in db.scalars(select(Grant).where(Grant.org_id == org_id, Grant.status.in_(('active', 'expired')), Grant.ends_at >= since)):
        start, end = max(g.starts_at, since), min(g.ends_at, now)
        if end - start < 3600:
            continue
        reserved = g.gpu_units * (end - start) / 3600
        used = 0.0
        for wid, in db.execute(select(Workload.id).where(Workload.grant_id == g.id)).all():
            alloc_h, _, _, _ = per.get(wid, (0.0, 0.0, None, None))
            used += alloc_h
        if used / reserved < grant_use_below:
            out.append(finding('hoarding', 'info', f'grant {g.id[:10]}', f'{reserved:.1f} GPU-hours reserved, {used / reserved:.0%} used so far.',
                               grant_id=g.id, project_id=g.project_id, reserved_gpu_hours=round(reserved, 2), used_gpu_hours=round(used, 2)))
    return out


def _flows(db, org_id, since):
    """Charged millicents from (payer member, project) to each node owner, split by placement units."""
    flows = defaultdict(float)  # (payer, owner, project) -> millicents
    owners = {n.id: n.owner_member_id for n in db.scalars(select(Node).where(Node.org_id == org_id))}
    workloads = {}
    for wid, pid, mid, cost in db.execute(select(MeterInterval.workload_id, MeterInterval.project_id, MeterInterval.member_id,
                                                 MeterInterval.cost_millicents)
                                          .where(MeterInterval.org_id == org_id, MeterInterval.start >= since, MeterInterval.charged.is_(True))).all():
        if wid not in workloads:
            w = db.get(Workload, wid)
            workloads[wid] = w.placement if w else []
        placement = workloads[wid]
        total = sum(p.get('units', 1) for p in placement) or 1
        for p in placement:
            owner = owners.get(p['node_id'])
            if owner:
                flows[(mid, owner, pid)] += cost * p.get('units', 1) / total
    return flows


def self_dealing(db, org_id, since, min_cents=100):
    out = []
    members = defaultdict(set)
    for pm in db.scalars(select(ProjectMember)):
        members[pm.project_id].add(pm.member_id)
    totals = defaultdict(float)
    for (payer, owner, pid), mc in _flows(db, org_id, since).items():
        if owner == payer or owner in members[pid]:
            totals[(owner, pid, owner == payer)] += mc
    for (owner, pid, own_job), mc in totals.items():
        if mc / 1000 >= min_cents:
            out.append(finding('self_dealing', 'warning', f'member {owner}',
                               f'{mc / 100_000:.2f} credits paid to this member\'s GPU from a project they belong to'
                               + (' for jobs they submitted themselves.' if own_job else '.'),
                               owner_member_id=owner, project_id=pid, credits=round(mc / 100_000, 2), own_jobs=own_job))
    return out


def rings(db, org_id, since, min_cents=100, max_len=4):
    """Directed member graph weighted by credits paid (payer -> node owner). Report simple cycles up to max_len whose
    weakest edge carries at least min_cents: money that goes round instead of buying compute for research."""
    edges = defaultdict(float)
    for (payer, owner, _), mc in _flows(db, org_id, since).items():
        if payer != owner:
            edges[(payer, owner)] += mc / 1000
    graph = defaultdict(dict)
    for (a, b), cents in edges.items():
        if cents >= min_cents:
            graph[a][b] = cents
    cycles, seen = [], set()

    def walk(start, node, path):
        for nxt, _ in graph[node].items():
            if nxt == start and len(path) >= 2:
                key = frozenset(path)
                if key not in seen:
                    seen.add(key)
                    cycles.append(list(path))
            elif nxt not in path and len(path) < max_len and nxt > start:
                walk(start, nxt, path + [nxt])

    for start in sorted(graph):
        walk(start, start, [start])
    out = []
    for cyc in cycles:
        legs = [(cyc[i], cyc[(i + 1) % len(cyc)]) for i in range(len(cyc))]
        weights = [graph[a][b] for a, b in legs]
        out.append(finding('ring', 'critical' if len(cyc) == 2 else 'warning', ' -> '.join(cyc + [cyc[0]]),
                           f'Credits circulate between {len(cyc)} members; the weakest leg carries {min(weights) / 100:.2f} credits.',
                           members=cyc, legs=[{'from': a, 'to': b, 'credits': round(graph[a][b] / 100, 2)} for a, b in legs],
                           reciprocity=round(min(weights) / max(weights), 3)))
    return out


def duties(db, org_id, since):
    out = []
    members = defaultdict(set)
    for pm in db.scalars(select(ProjectMember)):
        members[pm.project_id].add(pm.member_id)
    for e in db.scalars(select(AuditEntry).where(AuditEntry.org_id == org_id, AuditEntry.at >= since,
                                                 AuditEntry.action.in_(('grant.create', 'grant.approve', 'grant.extend', 'credits.fund')))):
        if not e.actor_id:
            continue
        if e.action == 'credits.fund':
            pid = e.target_id
        else:
            g = db.get(Grant, e.target_id)
            pid = g.project_id if g else None
            if g and g.member_id == e.actor_id:
                out.append(finding('duties', 'warning', f'{e.actor} on grant {e.target_id[:10]}', f'{e.actor} performed {e.action} on a grant for themselves.',
                                   audit_seq=e.seq, action=e.action, actor=e.actor, grant_id=e.target_id))
                continue
        if pid and e.actor_id in members[pid]:
            out.append(finding('duties', 'info', f'{e.actor} on project {pid[:10]}', f'{e.actor} performed {e.action} for a project they are a member of.',
                               audit_seq=e.seq, action=e.action, actor=e.actor, project_id=pid))
    return out


def challenge_gaming(db, org_id, since, min_challenges=3):
    out = []
    for node in db.scalars(select(Node).where(Node.org_id == org_id, Node.kind != 'simulated')):
        times = [c.issued_at for c in db.scalars(select(Challenge).where(Challenge.node_id == node.id, Challenge.issued_at >= since))]
        if len(times) < min_challenges:
            continue
        by_gpu = defaultdict(list)
        for s in db.scalars(select(TelemetrySample).where(TelemetrySample.node_id == node.id, TelemetrySample.at >= since)):
            util = (s.metrics or {}).get('util')
            if util is not None:
                by_gpu[s.gpu_id].append((s.at, float(util), s.workload_id is not None))
        sequences = [seq for samples in by_gpu.values() for seq in behaviour_sequences(samples, times)]
        if len(sequences) < 3:
            continue
        verdict = gaming_probe(learn(sequences))
        busy = conditional_busy(sequences)
        if verdict.get('gaming') or (busy.get('chal') or 0) - (busy.get('none') or 0) > 0.5:
            out.append(finding('challenge_gaming', 'critical', f'node {node.id}',
                               'Busy only when challenged: the learned behaviour machine idles while allocated and works on spot checks.',
                               node_id=node.id, automaton=verdict, busy_rate_by_challenge=busy, challenges=len(times)))
    return out


def sybil(db, org_id, since):
    """Current state, not a time window: a duplicate claim matters for as long as both nodes are enrolled. A claim in
    another organisation is counted but never named, so the report leaks nothing about other tenants."""
    out = []
    for gpu_id, claim in sorted(inventory.gpu_claims(db).items()):
        if claim['org_id'] != org_id:
            continue
        evidence = dict(gpu_id=gpu_id, node_id=claim['node_id'], uuid=claim['uuid'], blocked=claim['blocked'],
                        same_org_nodes=claim['same_org_nodes'], other_org_claims=claim['other_org_claims'])
        if claim['blocked']:
            out.append(finding('sybil', 'critical', f'node {claim["node_id"]}',
                               'This GPU was registered earlier by another node, so this node is blocked from scheduling and grants: '
                               'one physical GPU cannot be offered twice.', **evidence))
        else:
            out.append(finding('sybil', 'warning', f'node {claim["node_id"]}',
                               'Another node later registered this same GPU; that copy is blocked. Find out who enrolled it.', **evidence))
    return out


def reexecution_mismatches(db, org_id, since):
    return [w.verification['reexecution_finding'] for w in db.scalars(select(Workload).where(
        Workload.org_id == org_id, Workload.finished_at >= since)) if w.verification.get('reexecution_finding')]


def price_signalling(db, org_id, since):
    """Producers' pricing automata (see agreements.pricing_audit): undercut-then-recover price signalling."""
    from .agreements import price_signalling as detect
    return detect(db, org_id, since)


def collusion_watch(db, org_id, since):
    """Reward-and-punishment pairs confirmed by the live collusion watch (see collusion.py); opened for review."""
    from .collusion import findings
    return findings(db, org_id, since)


DETECTORS = {'reexecution_mismatch': reexecution_mismatches, 'hoarding': hoarding, 'self_dealing': self_dealing, 'rings': rings, 'duties': duties, 'challenge_gaming': challenge_gaming,
             'sybil': sybil, 'price_signalling': price_signalling, 'collusion_watch': collusion_watch}


def scan(db, org_id, days=7.0, now=None, only=None):
    now = now or time.time()
    since = now - days * 86400
    findings = []
    errors = {}
    for name, fn in DETECTORS.items():
        if only and name not in only:
            continue
        try:
            findings += fn(db, org_id, since, now) if name == 'hoarding' else fn(db, org_id, since)
        except Exception as error:  # one broken detector must not hide the others' findings
            errors[name] = f'{type(error).__name__}: {error}'[:300]
    order = {'critical': 0, 'warning': 1, 'info': 2}
    findings.sort(key=lambda f: (order[f['severity']], f['kind']))
    counts = defaultdict(int)
    for f in findings:
        counts[f['kind']] += 1
    return {'generated_at': now, 'window_days': days, 'findings': findings, 'counts': dict(counts), 'errors': errors}
