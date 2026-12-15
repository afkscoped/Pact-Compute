"""Monitoring service: Nagios-style checks for every node and GPU, stored in the database.

Active checks are evaluated by the controller from the latest telemetry (heartbeat age, temperature, XID, ECC,
throttling, power, idle allocation). Passive checks are classic plugin results an agent pushes (exit code plus
'TEXT | perfdata'), so existing Nagios plugins such as check_disk can run on a node unchanged. Results go through
sentinel.process (SOFT/HARD states, flapping, suppression) and notifications become Alert rows. Host dependency:
when a node's heartbeat check is not OK, problems on its GPU services are marked 'unreachable' instead of
notifying, as Nagios does for services behind a down host. Event handlers drain a GPU on fatal XID or
uncorrectable ECC errors.
"""
import json
import re
import threading
import time
import urllib.request

from sqlalchemy import select

from . import audit_chain, feed, sentinel, settings
from .models import Alert, Check, Downtime, Gpu, Node, Workload

HEARTBEAT = 'agent_heartbeat'
GPU_FAULT = re.compile(r'gpu(\d+)_(xid|ecc)$')  # agent passive checks whose CRITICAL means a broken board


def get_check(db, org_id, host, service, max_attempts=3, interval=60, retry=15):
    row = db.scalar(select(Check).where(Check.host == host, Check.service == service))
    if row is None:
        row = Check(org_id=org_id, host=host, service=service, max_attempts=max_attempts, check_interval=interval, retry_interval=retry,
                    history=[])
        db.add(row)
        db.flush()
    return row


def in_downtime(db, host, now):
    return db.scalar(select(Downtime.id).where(Downtime.host == host, Downtime.starts_at <= now, Downtime.ends_at > now)) is not None


def host_unreachable(db, host):
    hb = db.scalar(select(Check).where(Check.host == host, Check.service == HEARTBEAT))
    return bool(hb and hb.state not in ('OK', 'PENDING'))


def record(db, org_id, host, service, state, output, perfdata='', now=None, max_attempts=3, handler=None):
    now = now or time.time()
    row = get_check(db, org_id, host, service, max_attempts=max_attempts)
    cs = sentinel.CheckState(row.state, row.state_type, row.attempt, row.max_attempts, list(row.history or []), row.flapping,
                             row.percent_change, row.acknowledged)
    unreachable = service != HEARTBEAT and host_unreachable(db, host)
    downtime = in_downtime(db, host, now)
    previous = row.state
    outcome = sentinel.process(cs, state, unreachable=unreachable, in_downtime=downtime)
    row.state, row.state_type, row.attempt, row.history = cs.state, cs.state_type, cs.attempt, cs.history
    row.flapping, row.percent_change, row.acknowledged = cs.flapping, cs.percent_change, cs.acknowledged
    if not cs.acknowledged:
        row.ack_by = row.ack_comment = None
    row.output, row.perfdata, row.last_check = output[:400], (perfdata or '')[:400], now
    row.next_check = now + (row.retry_interval if row.state_type == 'SOFT' else row.check_interval)
    if previous != cs.state:
        row.last_state_change = now
    if outcome.hard_change:
        row.last_hard_change = now
    hook = settings.get(db, org_id, 'monitoring').get('webhook_url')
    for kind, why in outcome.notifications:
        alert = Alert(org_id=org_id, check_id=row.id, host=host, service=service, kind=kind, state=cs.state, message=output[:400], at=now,
                      suppressed=why)
        db.add(alert)
        feed.alert(db, alert)
        if hook and why is None:
            _webhook(hook, {'kind': kind, 'host': host, 'service': service, 'state': cs.state, 'message': output, 'at': now})
    if outcome.event_handler and handler and cs.state_type == 'HARD' and cs.state == 'CRITICAL':
        handler(db, row)
    return row, outcome


def notify(db, org_id, payload):
    """Send an alert to the organisation's webhook (settings monitoring.webhook_url), if one is set."""
    hook = settings.get(db, org_id, 'monitoring').get('webhook_url')
    if hook:
        _webhook(hook, payload)


def _webhook(url, payload):
    """Best-effort notification to an operator-configured webhook. The JSON carries the summary as `text` (Slack, ntfy)
    and as `content` (Discord, which refuses a message without it), plus the structured fields. Sent from a background
    thread: callers hold the database write lock, which must not wait on a slow or unreachable webhook."""
    summary = f'[{payload["kind"]}] {payload["host"]}/{payload["service"]} is {payload["state"]}: {payload["message"]}'
    body = json.dumps({'text': summary, 'content': summary[:2000], **payload}).encode()
    threading.Thread(target=_post, args=(url, body), name='pact-webhook', daemon=True).start()


def _post(url, body):
    try:
        urllib.request.urlopen(urllib.request.Request(url, body, {'Content-Type': 'application/json', 'User-Agent': 'pact-compute'}), timeout=5)
    except Exception:
        pass


def drain_gpu_handler(gpu_id, reason):
    def handler(db, check):
        gpu = db.get(Gpu, gpu_id)
        if gpu and gpu.health != 'failed':
            gpu.health = 'failed'
            audit_chain.append(db, check.org_id, 'sentinel', 'gpu.drain', 'gpu', gpu_id, reason=reason, output=check.output)
            from .allocation import stop
            for w in db.scalars(select(Workload).where(Workload.status.in_(('admitted', 'running')))):
                if any(p['gpu_id'] == gpu_id for p in w.placement):
                    stop(db, w, 'pending', f'GPU {gpu_id} was drained by monitoring ({reason}); moving to healthy capacity.')
    return handler


def evaluate_node(db, node, now=None):
    """Active checks for one node from its latest telemetry."""
    now = now or time.time()
    cfg = settings.get(db, node.org_id, 'monitoring')
    if node.kind == 'simulated' or node.lifecycle in ('requested', 'retired'):
        return
    age = now - node.last_seen if node.last_seen else None
    state, text, perf = sentinel.evaluate_heartbeat(age)
    record(db, node.org_id, node.id, HEARTBEAT, state, text, perf, now, max_attempts=2)
    if state != 'OK':
        return
    owner_max = (node.owner_limits or {}).get('max_temp_c')
    for gpu in db.scalars(select(Gpu).where(Gpu.node_id == node.id)):
        m = gpu.last_metrics or {}
        prefix = f'gpu{gpu.index}/'
        record(db, node.org_id, node.id, prefix + 'temperature', *sentinel.evaluate_temp(m, cfg['temp_warn'], cfg['temp_crit'], owner_max), now=now)
        xid = int(m.get('xid') or 0)
        record(db, node.org_id, node.id, prefix + 'xid', *sentinel.evaluate_xid(m), now=now, max_attempts=1,
               handler=drain_gpu_handler(gpu.id, f'XID {xid}') if xid in sentinel.DRAIN_XIDS else None)
        record(db, node.org_id, node.id, prefix + 'ecc', *sentinel.evaluate_ecc(m), now=now, max_attempts=1,
               handler=drain_gpu_handler(gpu.id, 'uncorrectable ECC'))
        record(db, node.org_id, node.id, prefix + 'throttle', *sentinel.evaluate_throttle(m), now=now)
        record(db, node.org_id, node.id, prefix + 'power', *sentinel.evaluate_power(m), now=now)
        _idle_check(db, node, gpu, cfg, now)


def _idle_check(db, node, gpu, cfg, now):
    from . import inventory
    running = None
    for w in db.scalars(select(Workload).where(Workload.status == 'running')):
        if any(p['gpu_id'] == gpu.id for p in w.placement):
            running = w
            break
    if not running or not running.started_at:
        record(db, node.org_id, node.id, f'gpu{gpu.index}/idle_allocation', 'OK', 'No allocated workload on this GPU.', '', now)
        return
    window = cfg['idle_crit_minutes'] * 60
    utils = [m.get('util') for t, m in inventory.HUB.series(gpu.id, now - window) if m.get('util') is not None]
    idle_since = running.started_at
    for t, m in inventory.HUB.series(gpu.id, running.started_at):
        if (m.get('util') or 0) >= 5:
            idle_since = t
    minutes = (now - idle_since) / 60
    state, text, perf = sentinel.evaluate_idle_allocation(utils[-120:], minutes, cfg['idle_warn_minutes'], cfg['idle_crit_minutes'])
    if running.kind == 'inference' and state != 'OK':
        state, text = 'OK', text + ' (inference services may idle between requests)'
    record(db, node.org_id, node.id, f'gpu{gpu.index}/idle_allocation', state, f'{running.name}: {text}', perf, now)


def passive(db, node, results, now=None):
    """results: [{'service': 'disk', 'exit_code': 0, 'output': 'DISK OK - 40% free | free=40%;20;10'}]."""
    now = now or time.time()
    for r in results[:50]:
        service = str(r.get('service') or 'passive')[:60]
        state, output, perfdata = sentinel.parse_plugin_output(r.get('output', ''), r.get('exit_code', 3))
        handler, attempts = None, int(r.get('max_attempts', 3))
        fault = GPU_FAULT.match(service)
        if fault:  # the agent's XID / ECC checks (G2): fatal faults drain at once, like the active checks above
            handler, attempts = drain_gpu_handler(f'{node.id}:{fault[1]}', f'{fault[2].upper()} reported by the agent'), 1
        record(db, node.org_id, node.id, f'passive/{service}', state, output, perfdata, now, max_attempts=attempts, handler=handler)


def tick(db, org_id, now=None):
    now = now or time.time()
    for node in db.scalars(select(Node).where(Node.org_id == org_id)):
        evaluate_node(db, node, now)


def acknowledge(db, actor, check_id, comment):
    row = db.get(Check, check_id)
    if not row or row.org_id != actor.org_id or row.state in ('OK', 'PENDING'):
        return None
    row.acknowledged, row.ack_by, row.ack_comment = True, actor.username, comment[:300]
    ack = Alert(org_id=actor.org_id, check_id=row.id, host=row.host, service=row.service, kind='ACKNOWLEDGEMENT', state=row.state,
                message=f'{actor.username}: {comment}'[:400])
    db.add(ack)
    feed.alert(db, ack)
    audit_chain.append(db, actor.org_id, actor, 'check.acknowledge', 'check', row.id, comment=comment)
    return row


def schedule_downtime(db, actor, host, starts_at, ends_at, comment):
    row = Downtime(org_id=actor.org_id, host=host, starts_at=starts_at, ends_at=ends_at, author=actor.username, comment=comment[:300])
    db.add(row)
    audit_chain.append(db, actor.org_id, actor, 'downtime.schedule', 'node', host, starts_at=starts_at, ends_at=ends_at, comment=comment)
    return row


def check_view(c):
    return {'id': c.id, 'host': c.host, 'service': c.service, 'state': c.state, 'state_type': c.state_type, 'attempt': c.attempt,
            'max_attempts': c.max_attempts, 'output': c.output, 'perfdata': c.perfdata, 'last_check': c.last_check,
            'last_state_change': c.last_state_change, 'flapping': c.flapping, 'percent_change': c.percent_change,
            'acknowledged': c.acknowledged, 'ack_by': c.ack_by, 'ack_comment': c.ack_comment}


def overview(db, org_id):
    checks = list(db.scalars(select(Check).where(Check.org_id == org_id).order_by(Check.host, Check.service)))
    counts = {}
    for c in checks:
        counts[c.state] = counts.get(c.state, 0) + 1
    problems = [check_view(c) for c in checks if c.state not in ('OK', 'PENDING')]
    alerts = [{'id': a.id, 'at': a.at, 'host': a.host, 'service': a.service, 'kind': a.kind, 'state': a.state, 'message': a.message,
               'suppressed': a.suppressed}
              for a in db.scalars(select(Alert).where(Alert.org_id == org_id).order_by(Alert.at.desc()).limit(100))]
    return {'counts': counts, 'problems': problems, 'checks': [check_view(c) for c in checks], 'alerts': alerts}
