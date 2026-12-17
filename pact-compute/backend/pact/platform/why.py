"""Explanations for every console page ("Why?"): plain sentences computed from the live platform state, each listing
the numbers and records it rests on. Deterministic and rule-based (no model guesses): the same state always gives the
same explanation, and every claim can be checked against the page it explains.

explain(db, principal, topic, ref) -> {'topic', 'headline', 'items': [{'tone', 'title', 'because': [...], 'link'}]}
tone: good | info | warn | bad.
"""
import time

from sqlalchemy import func, select

from ..db import Member
from . import catalog, inventory, metering, orgtree, settings
from .models import Budget, Check, Gpu, Grant, MeterInterval, Node, Project, Queue, UserProfile, Workload, WorkloadEvent

READ_ALL = ('admin', 'operator', 'auditor')
TOPICS = ('fleet', 'workloads', 'workload', 'quotas', 'usage', 'health', 'people', 'mine')

CODES = {  # scheduler pending-reason codes (scheduler.reason) in plain words
    'NO_POOL_CAPACITY': 'there are no GPUs in the pool it asked for',
    'OVER_LIMIT': 'its project would go above its hard GPU limit',
    'OVER_QUOTA_NON_PREEMPTIBLE': 'it asked to be non-preemptible, but would have to borrow GPUs beyond its project\'s guaranteed quota',
    'GANG_WAIT': 'it needs several GPUs at the same moment (a gang) and not enough are free together',
    'SHIELD_BLOCKED': 'a plain-English policy rule forbids every possible placement',
    'PROFILE_UNAVAILABLE': 'no GPU is sliced into the MIG profile it asked for',
    'NO_QUEUE': 'its queue does not exist', 'NOT_LEAF': 'it was sent to a parent queue',
    'BAD_PROFILE': 'its GPU slice request is invalid',
}


def item(tone, title, because=(), link=None):
    return {'tone': tone, 'title': title, 'because': [b for b in because if b], 'link': link}


def ago(seconds):
    seconds = max(0, seconds)
    if seconds < 90:
        return f'{seconds:.0f} s'
    if seconds < 5400:
        return f'{seconds / 60:.0f} min'
    return f'{seconds / 3600:.1f} h'


def credits(cents):
    return f'{(cents or 0) / 100:,.2f} credits'


def _visible_workloads(db, p, statuses=None):
    stmt = select(Workload).where(Workload.org_id == p.org_id)
    if statuses:
        stmt = stmt.where(Workload.status.in_(statuses))
    rows = list(db.scalars(stmt))
    if p.role in READ_ALL:
        return rows
    mine = {pr.id for pr in orgtree.my_projects(db, p)}
    return [w for w in rows if w.member_id == p.id or w.project_id in mine]


def _pending_items(db, rows, now):
    groups = {}
    for w in rows:
        reason = w.pending_reason or {}
        groups.setdefault(reason.get('code') or 'WAITING', []).append(w)
    out = []
    for code, ws in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        oldest = min(ws, key=lambda w: w.created_at)
        sample = (oldest.pending_reason or {}).get('message') or 'The scheduler has not placed it yet; it is checked every cycle.'
        plain = CODES.get(code, 'the scheduler has not found room for it yet')
        out.append(item('warn', f'{len(ws)} workload(s) waiting because {plain}',
                        [f'Scheduler reason {code}: {sample}', f'Longest wait: {oldest.name} for {ago(now - oldest.created_at)}.',
                         'Waiting work holds no GPU and costs nothing; it is retried every scheduling cycle in priority, then fair-share order.'],
                        f'/platform/workloads/{oldest.id}'))
    return out


def fleet(db, p, now):
    nodes = list(db.scalars(select(Node).where(Node.org_id == p.org_id)))
    by_id = {n.id: n for n in nodes}
    gpus = list(db.scalars(select(Gpu).where(Gpu.node_id.in_(list(by_id))))) if by_id else []
    active = _visible_workloads(db, p, inventory.ACTIVE) if p.role in READ_ALL else \
        list(db.scalars(select(Workload).where(Workload.org_id == p.org_id, Workload.status.in_(inventory.ACTIVE))))
    used = {}
    for w in active:
        for pl in w.placement or []:
            used[pl['gpu_id']] = used.get(pl['gpu_id'], 0) + pl.get('units', 1)
    states = {}
    for n in nodes:
        s = inventory.node_state(n, now)
        states[s] = states.get(s, 0) + 1
    ready = [g for g in gpus if inventory.schedulable(by_id[g.node_id], g, now)]
    busy = [g for g in ready if used.get(g.id, 0) > 0]
    items = []
    if not gpus:
        return 'No GPUs are registered yet.', [item('info', 'The fleet is empty', ['Enroll a real GPU with the agent (My GPUs → Add) or add simulated nodes in the Cluster builder.'], '/control/builder')]
    real = sum(1 for g in gpus if by_id[g.node_id].provenance == 'real')
    items.append(item('info', f'{len(gpus)} GPUs on {len(nodes)} nodes: {real} real, {len(gpus) - real} simulated',
                      [', '.join(f'{v} {k}' for k, v in sorted(states.items())) + ' nodes.',
                       'Only "ready" nodes take new work. Burn-in nodes must pass a benchmark first; draining nodes finish their jobs but take no new ones.',
                       'Simulated nodes (KWOK) are labelled so; their telemetry is modelled and never mixed with real measurements.']))
    free_units = sum(max(0.0, 1.0 - used.get(g.id, 0)) for g in ready)
    items.append(item('good' if busy else 'info', f'{len(busy)} of {len(ready)} schedulable GPUs are in use; {free_units:.2f} GPU-units free',
                      ['A GPU-unit is one whole reference GPU. Fractions and MIG slices use part of one, so several jobs can share a GPU.',
                       'Free capacity is first given to projects below their guaranteed quota, then shared by fair-share weight.']))
    idle = []
    for g in busy:
        m = g.last_metrics or {}
        if m.get('util') is not None and m['util'] < 5 and now - (m.get('at') or 0) < 60:
            idle.append(g)
    if idle:
        items.append(item('warn', f'{len(idle)} allocated GPU(s) are idle (under 5 % busy)',
                          [f'{g.id}: {g.last_metrics.get("util")} % utilisation while allocated.' for g in idle[:4]] +
                          ['Allocated but idle GPUs block others; the idle-allocation check warns after 15 min and becomes critical after 45 min.'],
                          '/platform/health'))
    bad = [g for g in gpus if g.health != 'ok']
    for g in bad[:5]:
        checks = [c for c in db.scalars(select(Check).where(Check.org_id == p.org_id, Check.host == g.node_id))
                  if c.state not in ('OK', 'PENDING') and c.service.startswith(f'gpu{g.index}')]
        items.append(item('bad' if g.health == 'failed' else 'warn', f'GPU {g.id} is {g.health}',
                          [f'{c.service}: {c.state} ({c.state_type}) — {c.output}' for c in checks[:3]] or
                          ['A verification layer (physics or fingerprint) or a health check found readings that do not fit real work.'] +
                          (['Failed GPUs are never scheduled.'] if g.health == 'failed' else ['Suspect GPUs are still scheduled, but their work is re-checked more often.']),
                          '/platform/health'))
    claims = inventory.gpu_claims(db)
    dup = [g for g in gpus if inventory.sybil_reason(claims.get(g.id))]
    if dup:
        items.append(item('bad', f'{len(dup)} GPU(s) are claimed by more than one agent',
                          [inventory.sybil_reason(claims.get(g.id)) for g in dup[:3]] +
                          ['The same physical GPU (by UUID and hardware fingerprint) cannot earn twice; retire one of the nodes.'], '/platform/fleet'))
    offline = [n for n in nodes if inventory.node_state(n, now) == 'offline']
    if offline:
        items.append(item('bad', f'{len(offline)} node(s) offline',
                          [f'{n.name}: no heartbeat for {ago(now - (n.last_seen or 0))} (limit {inventory.OFFLINE_AFTER:.0f} s).' for n in offline[:4]] +
                          ['Jobs on an offline node are re-queued from their last checkpoint once its lease expires.'], '/platform/fleet'))
    headline = f'{len(busy)}/{len(ready)} GPUs busy; {len(bad) + len(offline) + len(dup)} need attention.'
    return headline, items


def workloads(db, p, now):
    rows = _visible_workloads(db, p)
    counts = {}
    for w in rows:
        counts[w.status] = counts.get(w.status, 0) + 1
    items = [item('info', 'Every workload moves through one state machine',
                  [', '.join(f'{v} {k}' for k, v in sorted(counts.items())) or 'No workloads yet.',
                   'pending → admitted → running → succeeded/failed; running work can be preempted (back to pending) or suspended, and resumes from its last checkpoint.',
                   'See Help → How it works for the live diagram.'], '/how')]
    items += _pending_items(db, [w for w in rows if w.status == 'pending'], now)
    borrowing = [w for w in rows if w.status == 'running' and w.over_quota]
    if borrowing:
        items.append(item('info', f'{len(borrowing)} running workload(s) are borrowing idle GPUs beyond their quota',
                          ['Borrowing is allowed while GPUs are idle, at the borrowed-rate multiplier.',
                           'Borrowed GPUs are reclaimed (preempted) first when a project below its quota needs them.']))
    recent = [w for w in rows if w.status in ('failed', 'cancelled') and now - (w.finished_at or 0) < 86400]
    for w in recent[:3]:
        items.append(item('bad', f'{w.name} {w.status}', [w.message or 'No message recorded.'], f'/platform/workloads/{w.id}'))
    return f'{counts.get("running", 0)} running, {counts.get("pending", 0)} waiting.', items


def workload(db, p, ref, now):
    w = db.get(Workload, ref or '')
    if not w or w.org_id != p.org_id or (p.role not in READ_ALL and w.member_id != p.id and orgtree.membership(db, p.id, w.project_id) is None):
        return 'Workload not found.', []
    events = list(db.scalars(select(WorkloadEvent).where(WorkloadEvent.workload_id == w.id).order_by(WorkloadEvent.at)))
    path = [e.kind for e in events]
    items = [item('info', f'Current state: {w.status}', [
        'Path so far: ' + (' → '.join(path) if path else 'Submitted'),
        w.message or None])]
    if w.status == 'pending':
        items += _pending_items(db, [w], now)
    if w.placement:
        nodes = {pl['node_id'] for pl in w.placement}
        gpus = [db.get(Gpu, pl['gpu_id']) for pl in w.placement]
        units = sum(pl.get('units', 1) for pl in w.placement)
        items.append(item('good', f'Placed on {len(w.placement)} GPU device(s) on {len(nodes)} node(s), {units:g} GPU-units', [
            ', '.join(f'{g.id} ({g.model}, {g.sharing}, performance ×{g.perf_factor:.2f})' for g in gpus if g),
            f'Scheduled by {"the KAI scheduler on Kubernetes" if w.backend == "kubernetes" else "PACT\'s built-in scheduler"} from queue '
            f'{(db.get(Queue, w.queue_id) or Queue(name="?")).name}.',
            'Placement prefers packing (fewest partly-used GPUs) so whole GPUs stay free for large jobs; policy rules and owner limits are checked first.',
            'It borrowed GPUs beyond its quota, so it can be reclaimed.' if w.over_quota else 'It runs inside its project\'s guaranteed quota.']))
    rows = list(db.scalars(select(MeterInterval).where(MeterInterval.workload_id == w.id)))
    if rows:
        by = {}
        for r in rows:
            by.setdefault(r.status, []).append(r)
        secs = sum(r.end - r.start for r in rows)
        charged = sum(r.cost_millicents for r in rows if r.charged) / 1000
        rate = rows[-1].rate_cents_hour
        items.append(item('info', f'Cost so far: {credits(charged)} for {ago(secs)} of GPU time', [
            f'Rate {credits(rate)} per hour = {rows[-1].gpu_units:g} GPU-units × reference rate × GPU performance factor'
            f'{" × borrowed multiplier" if w.over_quota else ""}.',
            'Metered in 10-second intervals: ' + ', '.join(f'{len(v)} {k}' for k, v in sorted(by.items())) + '.',
            'Only verified intervals are charged; unverified or suspect time is held as a dispute for an operator, not billed.']))
    v = w.verification or {}
    layers = []
    if v.get('process'):
        layers.append(f'Process check: {v["process"].get("status")} — {v["process"].get("detail")}')
    if v.get('fingerprint'):
        layers.append(f'L4 fingerprint: telemetry looks like {v["fingerprint"].get("label", "?")} ({v["fingerprint"].get("status")}).')
    if 'receipts_ok' in v:
        layers.append(f'L5 signed progress receipts: {"valid chain" if v["receipts_ok"] else "BROKEN chain"}.')
    if v.get('reexecution_finding'):
        layers.append(f'L6 spot re-execution: {v["reexecution_finding"]}')
    if layers:
        items.append(item('bad' if 'BROKEN' in ' '.join(layers) else 'good', 'Evidence that the work really ran', layers))
    if w.last_checkpoint:
        items.append(item('info', 'A checkpoint exists', ['If it is preempted or its node fails, it resumes from here instead of starting again.']))
    return f'{w.name}: {w.status}.', items


def quotas(db, p, now):
    from .allocation import build_state
    from .scheduler import usage as queue_usage
    queues, _, running, _, _ = build_state(db, p.org_id, now)
    use = queue_usage(queues, running)
    items = []
    mine = {pr.id for pr in orgtree.my_projects(db, p)}
    for q in db.scalars(select(Queue).where(Queue.org_id == p.org_id, Queue.kind == 'project', Queue.active)):
        if q.project_id not in mine:
            continue
        u = use.get(q.name, 0.0)
        if u > q.gpu_quota + 1e-9:
            tone, state = 'warn', f'borrowing {u - q.gpu_quota:.2f} GPU beyond its guaranteed {q.gpu_quota:g}'
        elif u >= q.gpu_quota and q.gpu_quota:
            tone, state = 'info', 'at its guaranteed quota'
        else:
            tone, state = 'good', f'{max(0, q.gpu_quota - u):.2f} GPU of guaranteed quota unused'
        items.append(item(tone, f'{q.name}: {u:.2f} GPU in use, {state}', [
            f'Quota {q.gpu_quota:g} (always available to it), limit {"none" if q.gpu_limit < 0 else f"{q.gpu_limit:g}"} (never exceeded), '
            f'fair-share weight {q.over_quota_weight:g} for idle GPUs.',
            'Above-quota GPUs are lent from idle capacity and reclaimed when a project under its quota needs them.']))
    grants = [g for g in db.scalars(select(Grant).where(Grant.org_id == p.org_id, Grant.status.in_(('active', 'scheduled'))))
              if g.project_id in mine]
    for g in grants:
        when = f'ends in {ago(g.ends_at - now)}' if g.status == 'active' else f'starts in {ago(g.starts_at - now)}'
        items.append(item('warn' if g.status == 'active' and g.ends_at - now < 3600 else 'info',
                          f'Time-bound grant: {g.count} × {g.profile} GPU, {when}', [
                              f'Reason: {g.reason or "not given"}.', 'A grant is a temporary queue with top priority; when it ends, its jobs are checkpointed and moved back to the project queue.']))
    return f'{len(items)} quotas and grants.', items


def usage(db, p, now):
    items = []
    mine = {pr.id for pr in orgtree.my_projects(db, p)}
    for b in db.scalars(select(Budget).where(Budget.org_id == p.org_id)):
        if p.role not in READ_ALL and not ((b.scope_type == 'project' and b.scope_id in mine) or (b.scope_type == 'member' and b.scope_id == p.id)):
            continue
        s = metering.budget_status(db, b, now)
        name = (db.get(Project, b.scope_id).slug if b.scope_type == 'project' and db.get(Project, b.scope_id)
                else (db.get(Member, b.scope_id).username if db.get(Member, b.scope_id) else b.scope_id))
        ratio = s.get('ratio') or 0
        tone = 'bad' if ratio >= 1 else 'warn' if ratio >= 0.8 or s.get('before_period_end') else 'good'
        forecast = ('the limit is already reached' if ratio >= 1 else
                    f'at this rate the limit is reached in {ago(s["limit_at"] - now)}{" — before the period ends" if s.get("before_period_end") else ""}'
                    if s.get('limit_at') else 'nothing is being spent right now, so no run-out is forecast')
        items.append(item(tone, f'{b.scope_type} {name}: {ratio:.0%} of its {b.period} budget used', [
            f'Spent {credits(s["spent_cents"])} of {credits(b.limit_cents)}; burning {credits(s["burn_cents_hour"])} per hour (last 15 min).',
            f'Forecast: {forecast}.',
            f'At 100 % the action is "{b.hard_action}": new work is {"blocked" if b.hard_action == "block" else "blocked and running work suspended"}. '
            f'Warnings at {", ".join(f"{t:.0%}" for t in b.soft_thresholds)}.']))
    day = now - 86400
    top = db.execute(select(MeterInterval.project_id, func.sum(MeterInterval.cost_millicents), func.sum(MeterInterval.end - MeterInterval.start))
                     .where(MeterInterval.org_id == p.org_id, MeterInterval.end > day).group_by(MeterInterval.project_id)).all()
    top = [t for t in top if p.role in READ_ALL or t[0] in mine]
    if top:
        names = {pr.id: pr.slug for pr in db.scalars(select(Project).where(Project.org_id == p.org_id))}
        items.append(item('info', 'Last 24 hours by project', [
            f'{names.get(pid, pid)}: {credits(mc / 1000)} for {(secs or 0) / 3600:.2f} GPU-hours' for pid, mc, secs in sorted(top, key=lambda t: -(t[1] or 0))]
            + ['Cost = GPU-units × hours × reference rate × GPU performance factor × class multiplier; only verified time is charged.']))
    rates = settings.get(db, p.org_id, 'rate_card')
    items.append(item('info', f'Rate card: {credits(rates["cents_per_reference_gpu_hour"])} per reference-GPU hour', [
        'A faster GPU costs more per hour but finishes sooner (performance factor measured by the benchmark, L1 passport).',
        f'Borrowed (above-quota) time costs ×{rates["borrowed_multiplier"]:g}.']))
    return f'{len(items)} budget and usage facts.', items


def health(db, p, now):
    checks = list(db.scalars(select(Check).where(Check.org_id == p.org_id)))
    bad = [c for c in checks if c.state not in ('OK', 'PENDING')]
    items = [item('info', f'{len(checks)} checks, Nagios-style', [
        'Each check is a small state machine: a problem is first SOFT and retried; only after max attempts in a row does it become HARD and alert.',
        'A check that changes state too often is "flapping": alerts are held back until it settles. Acknowledged problems stop re-alerting.'], '/how')]
    for c in sorted(bad, key=lambda c: (c.state != 'CRITICAL', c.host))[:8]:
        items.append(item('bad' if c.state == 'CRITICAL' else 'warn', f'{c.host} / {c.service}: {c.state} ({c.state_type})', [
            c.output, f'Attempt {c.attempt} of {c.max_attempts}.' if c.state_type == 'SOFT' else 'Confirmed (HARD): an alert was sent.',
            'Flapping: alerts suppressed until it settles.' if c.flapping else None,
            f'Acknowledged by {c.ack_by}: {c.ack_comment or ""}' if c.acknowledged else None]))
    if not bad and checks:
        items.append(item('good', 'All checks are OK', ['GPU temperature, power, XID errors, ECC, throttling, heartbeat and idle allocation are within limits.']))
    return f'{len(bad)} problem(s) of {len(checks)} checks.', items


def people(db, p, now):
    if p.role not in READ_ALL:
        return 'Only administrators see account details.', []
    members = list(db.scalars(select(Member).where(Member.org_id == p.org_id)))
    profiles = {u.member_id: u for u in db.scalars(select(UserProfile))}
    from .models import MfaFactor
    mfa = {f.member_id for f in db.scalars(select(MfaFactor).where(MfaFactor.enabled))}
    status = {}
    for m in members:
        s = (profiles.get(m.id).status if profiles.get(m.id) else 'active')
        status[s] = status.get(s, 0) + 1
    items = [item('info', f'{len(members)} accounts', [', '.join(f'{v} {k}' for k, v in sorted(status.items())),
                                                       'Roles decide what a person can see and do; projects decide whose GPUs and budget they use.'])]
    admins = [m for m in members if m.role in ('admin', 'operator')]
    weak = [m for m in admins if m.id not in mfa]
    items.append(item('warn' if weak else 'good', f'{len(admins) - len(weak)} of {len(admins)} administrators/operators use two-factor sign-in', [
        'Without MFA a stolen password gives full control of the fleet.' if weak else 'Every privileged account needs a second factor.',
        ('Without MFA: ' + ', '.join(m.username for m in weak[:6])) if weak else None]))
    locked = [m for m in members if profiles.get(m.id) and (profiles[m.id].locked_until or 0) > now]
    if locked:
        items.append(item('warn', f'{len(locked)} account(s) locked after repeated failed sign-ins', [
            f'{m.username}: {profiles[m.id].failed_logins} failures, unlocks in {ago(profiles[m.id].locked_until - now)}.' for m in locked[:5]]
            + ['Five failures in a row lock the account for a while, to stop password guessing.']))
    stale = [m for m in members if profiles.get(m.id) and profiles[m.id].last_login_at and now - profiles[m.id].last_login_at > 30 * 86400]
    if stale:
        items.append(item('info', f'{len(stale)} account(s) unused for 30+ days', ['Consider suspending them: unused accounts are a common way in.']))
    return f'{len(members)} accounts.', items


def mine(db, p, now):
    items = []
    rows = [w for w in _visible_workloads(db, p) if w.member_id == p.id]
    running = [w for w in rows if w.status in inventory.ACTIVE]
    items.append(item('info', f'You have {len(running)} running and {sum(w.status == "pending" for w in rows)} waiting workload(s)',
                      ['A request becomes a workload; the scheduler places it on a GPU that fits, inside your project\'s quota first.']))
    items += _pending_items(db, [w for w in rows if w.status == 'pending'], now)
    _, quota_items = quotas(db, p, now)
    _, usage_items = usage(db, p, now)
    return 'Your work, quota and budget.', items + quota_items[:3] + usage_items[:2]


def explain(db, p, topic, ref=None, now=None):
    now = now or time.time()
    fn = {'fleet': fleet, 'workloads': workloads, 'quotas': quotas, 'usage': usage, 'health': health, 'people': people, 'mine': mine}.get(topic)
    if topic == 'workload':
        headline, items = workload(db, p, ref, now)
    elif fn:
        headline, items = fn(db, p, now)
    else:
        raise ValueError(f'unknown topic {topic}')
    return {'topic': topic, 'ref': ref, 'at': now, 'headline': headline, 'items': items,
            'method': 'Rule-based: every sentence is computed from the current platform records listed under it.'}
