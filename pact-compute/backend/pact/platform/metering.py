"""Credits for GPU time: rates, holds, 10-second metering, verified-work billing, budgets and projections.

Money flow (numbers only, no real money), all through the existing double-entry ledger (pact.credits.post):
  * an administrator funds a project wallet ('adjust');
  * admitting a workload holds its maximum cost on the project wallet ('hold');
  * every 10 s of running time is one meter interval; verified intervals are charged to the project ('charge') and
    paid to the node owner ('payout'); unverified, suspect and failed intervals are not charged and accumulate in an
    open dispute for an operator;
  * when the workload ends the remaining hold is released ('release').
Costs are computed in millicents (1/1000 cent) per interval and posted to the ledger in whole cents as they
accumulate. A final remainder under one cent is not posted.
"""
import math
import time

from sqlalchemy import func, select

from .. import credits as ledger
from ..db import LedgerEntry, Member, Wallet
from . import feed, settings, verification
from .models import Alert, BoardWindow, Budget, Dispute, Gpu, MeterInterval, Node, Project, Receipt, Workload, WorkloadEvent

INTERVAL = 10.0


class BudgetError(Exception):
    def __init__(self, status, message, code='budget'):
        super().__init__(message)
        self.status, self.message, self.code = status, message, code


L6_DISPUTE = 'L6:'  # reason prefix of disputes opened by spot re-execution; they cover credits already charged


def project_wallet(db, org_id, project_id, lock=False):
    key = f'{org_id}:project:{project_id}'
    stmt = select(Wallet).where(Wallet.owner_key == key)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        row = Wallet(org_id=org_id, member_id=None, owner_key=key, balance=0, held=0)
        db.add(row)
        db.flush()
    return row


def producer_wallet(db, node):
    return ledger.wallet(db, node.org_id, node.owner_member_id, lock=True)


def fund_project(db, actor, project_id, cents, note=None):
    project = db.get(Project, project_id)
    if not project or project.org_id != actor.org_id:
        raise BudgetError(404, 'Project not found.')
    account = project_wallet(db, actor.org_id, project_id, lock=True)
    entry = ledger.post(db, account, 'adjust', cents, f'fund:{project_id}:{time.time():.6f}', ref_type='project', ref_id=project_id,
                        note=note or 'Project credit allocation', actor_id=actor.id)
    from . import audit_chain
    audit_chain.append(db, actor.org_id, actor, 'credits.fund', 'project', project_id, cents=cents)
    return entry


def rate_cents_hour(rates, kind, units, perf_factor, over_quota):
    mult = rates['class_multiplier'].get(kind, 1.0) * (rates['borrowed_multiplier'] if over_quota else 1.0)
    return rates['cents_per_reference_gpu_hour'] * units * perf_factor * mult


def workload_rate(db, workload, rates=None):
    if workload.kind == 'verification':
        return 0
    units = sum(p.get('units', 1) for p in workload.placement) if workload.placement else _requested_units(workload)
    agreed = _agreed_rate(db, workload)
    if agreed is not None:  # work on an agreement's grant is charged the price the agreement pinned
        return agreed * units
    rates = rates or settings.get(db, workload.org_id, 'rate_card')
    factors = [db.get(Gpu, p['gpu_id']).perf_factor for p in workload.placement if db.get(Gpu, p['gpu_id'])]
    perf = sum(factors) / len(factors) if factors else workload.spec.get('perf_estimate', 1.0)
    return rate_cents_hour(rates, workload.kind, units, perf, workload.over_quota)


def _agreed_rate(db, workload):
    if not workload.grant_id:
        return None
    from .agreements import agreed_rate
    return agreed_rate(db, workload.grant_id)


def _requested_units(workload):
    from .catalog import profile_units
    return profile_units(None, workload.spec.get('profile', 'whole')) * workload.spec.get('count', 1)


def hold_amount(db, workload):
    if workload.kind == 'verification':
        return 0
    rates = settings.get(db, workload.org_id, 'rate_card')
    hours = (workload.spec.get('max_seconds') or rates['default_hold_hours'] * 3600) / 3600
    perf = workload.spec.get('perf_estimate', 1.0)
    agreed = _agreed_rate(db, workload)
    rate = agreed * _requested_units(workload) if agreed is not None else rate_cents_hour(rates, workload.kind, _requested_units(workload), perf, False)
    return int(math.ceil(rate * hours))


def place_hold(db, workload):
    """Hold the maximum cost on the project wallet. Raises BudgetError(402) when the project cannot pay."""
    if workload.kind == 'verification':
        return
    amount = hold_amount(db, workload)
    account = project_wallet(db, workload.org_id, workload.project_id, lock=True)
    check_budgets(db, workload, amount)
    if account.balance - account.held < amount:
        raise BudgetError(402, f'Project credits are short: this workload can cost up to {amount / 100:.2f} credits and '
                               f'{(account.balance - account.held) / 100:.2f} are available. Ask a project lead or administrator to add credits.')
    ledger.post(db, account, 'hold', 0, f'phold:{workload.id}', held_delta=amount, ref_type='workload', ref_id=workload.id,
                note=f'Maximum cost held for {workload.name}', actor_id=workload.member_id)
    rates = settings.get(db, workload.org_id, 'rate_card')
    agreed = _agreed_rate(db, workload)
    workload.spec = {**workload.spec, 'quote_v1': {
        'tariff': 'verified-time-v1', 'units': _requested_units(workload),
        'source': 'agreement' if agreed is not None else 'rate card',
        'agreed_cents_hour': agreed, 'producer_share': rates['producer_share'],
        'quoted_rate': workload_rate(db, workload, rates), 'ceiling_cents': amount,
        'available_before': account.balance - account.held + amount}}
    workload.hold_cents = amount
    return amount


def window_trace(windows, receipts):
    """Explain cumulative time pricing. Server arrival is distinct from execution time.

    Windows must be ordered and disjoint. Never turn receipt counts into billable work.
    """
    rows, cumulative, cursor = [], 0, 0
    for window in windows:
        arrivals = []
        while cursor < len(receipts) and receipts[cursor].at < window.end:
            receipt = receipts[cursor]
            cursor += 1
            if receipt.at >= window.start:
                arrivals.append(receipt)
        steps = [(r.payload.get('fence'), r.payload.get('step')) for r in arrivals
                 if type(r.payload.get('step')) in (int, float) and math.isfinite(r.payload['step'])]
        change = None
        if (len(steps) >= 2 and type(steps[0][0]) is int
                and all(f == steps[0][0] for f, _ in steps)
                and all(a[1] <= b[1] for a, b in zip(steps, steps[1:]))):
            change = steps[-1][1] - steps[0][1]
        cost = window.cost_millicents if window.charged else 0
        before = cumulative // 1000
        cumulative += cost
        rows.append(dict(start=window.start, end=window.end, status=window.status,
                         sequences=[r.seq for r in arrivals], step_change=change,
                         billable_mc=cost, new_cents=cumulative // 1000 - before, carry_mc=cumulative % 1000))
    return rows


def statement(db, workload):
    entries = list(db.scalars(select(LedgerEntry).where(
        LedgerEntry.org_id == workload.org_id, LedgerEntry.ref_type == 'workload',
        LedgerEntry.ref_id == workload.id).order_by(LedgerEntry.created_at, LedgerEntry.id)))
    journal = []
    for e in entries:
        party = ('platform' if e.key.startswith('pfee:') else
                 'reversal' if ':refund:' in e.key and e.kind == 'payout' else
                 'producer' if e.kind == 'payout' else 'project')
        # The existing ledger uses the previous cumulative cent count to group a debit and its splits.
        parts = e.key.split(':')
        group = None
        if len(parts) >= 3 and parts[0] in ('pcharge', 'ppayout', 'pfee') and parts[2].isdecimal():
            group = int(parts[2])
        journal.append(dict(entry_id=e.id, posting_group=group, at=e.created_at, party=party, kind=e.kind,
                            cents=e.amount, held=e.held_delta))
    reviews = [dict(status=d.status, cents=d.cents) for d in db.scalars(select(Dispute).where(
        Dispute.org_id == workload.org_id, Dispute.workload_id == workload.id))]
    windows = list(db.scalars(select(MeterInterval).where(MeterInterval.workload_id == workload.id)
                              .order_by(MeterInterval.start)))
    receipts = list(db.scalars(select(Receipt).where(Receipt.workload_id == workload.id)
                                .order_by(Receipt.at, Receipt.seq))) if windows else []
    trace = window_trace(windows, receipts)
    charged = sum(r.cost_millicents for r in windows if r.charged)
    return dict(quote=workload.spec.get('quote_v1'), journal=journal, reviews=reviews,
                window_trace=trace[-2000:], outside_windows=len(receipts)-sum(len(r['sequences']) for r in trace),
                posted_cents=workload.charged_cents, held_cents=sum(e.held_delta for e in entries),
                net_cents=sum(e.amount for e in entries), billable_mc=charged,
                remainder_mc=charged % 1000, window_count=len(windows),
                override_mc=sum(r.cost_millicents for r in windows if r.charged and r.status != 'verified'))


def release_hold(db, workload):
    hold = db.scalar(select(LedgerEntry).where(LedgerEntry.key == f'phold:{workload.id}'))
    if not hold or db.scalar(select(LedgerEntry.id).where(LedgerEntry.key == f'prelease:{workload.id}')):
        return
    account = db.scalar(select(Wallet).where(Wallet.id == hold.wallet_id).with_for_update())
    ledger.post(db, account, 'release', 0, f'prelease:{workload.id}', held_delta=-hold.held_delta, ref_type='workload',
                ref_id=workload.id, note=f'Hold released ({workload.status})')


def spent_cents(db, org_id, scope_type, scope_id, since):
    column = MeterInterval.project_id if scope_type == 'project' else MeterInterval.member_id
    total = db.scalar(select(func.coalesce(func.sum(MeterInterval.cost_millicents), 0)).where(
        MeterInterval.org_id == org_id, column == scope_id, MeterInterval.start >= since, MeterInterval.charged.is_(True)))
    return int(total) / 1000


def period_start(period, now=None):
    import datetime as dt
    now = now or time.time()
    d = dt.datetime.fromtimestamp(now)
    if period == 'week':
        start = (d - dt.timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == 'month':
        start = d.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        return 0.0
    return start.timestamp()


def period_end(period, now=None):
    """When the current budget period ends (None for a 'total' budget, which never resets)."""
    import datetime as dt
    now = now or time.time()
    start = dt.datetime.fromtimestamp(period_start(period, now))
    if period == 'week':
        return (start + dt.timedelta(days=7)).timestamp()
    if period == 'month':
        return (start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)).timestamp()
    return None


DEFAULT_THRESHOLDS = [0.5, 0.8, 1.0]


def forecast(spent, limit, rate, now, ends_at):
    """When a budget reaches its limit at the current burn rate (cents and cents per hour). Pure."""
    if not limit:
        return {'ratio': None, 'limit_at': None, 'before_period_end': None}
    if spent >= limit:
        limit_at = now
    else:
        limit_at = now + (limit - spent) / rate * 3600 if rate > 0 else None
    before = None if limit_at is None else (True if ends_at is None else limit_at < ends_at)
    return {'ratio': spent / limit, 'limit_at': limit_at, 'before_period_end': before}


def budget_status(db, b, now=None):
    """Spend, burn rate and forecast for one budget in its current period."""
    now = now or time.time()
    spent = spent_cents(db, b.org_id, b.scope_type, b.scope_id, period_start(b.period, now))
    rate = burn_rate(db, b.org_id, b.scope_type, b.scope_id, now=now)
    ends = period_end(b.period, now)
    return {'spent_cents': round(spent, 2), 'burn_cents_hour': round(rate, 2), 'period_ends_at': ends,
            **forecast(spent, b.limit_cents, rate, now, ends)}


def budgets_for(db, workload):
    return [b for b in db.scalars(select(Budget).where(Budget.org_id == workload.org_id))
            if (b.scope_type == 'project' and b.scope_id == workload.project_id) or (b.scope_type == 'member' and b.scope_id == workload.member_id)]


def burn_rate(db, org_id, scope_type, scope_id, window=900.0, now=None):
    now = now or time.time()
    column = MeterInterval.project_id if scope_type == 'project' else MeterInterval.member_id
    total = db.scalar(select(func.coalesce(func.sum(MeterInterval.cost_millicents), 0)).where(
        MeterInterval.org_id == org_id, column == scope_id, MeterInterval.end > now - window))
    return int(total) / 1000 * 3600 / window  # cents per hour


def check_budgets(db, workload, extra_cents=0, now=None):
    if workload.kind == 'verification':
        return
    now = now or time.time()
    from .catalog import profile_units
    for b in budgets_for(db, workload):
        spent = spent_cents(db, workload.org_id, b.scope_type, b.scope_id, period_start(b.period, now))
        if spent + extra_cents > b.limit_cents + b.overdraft_cents and b.hard_action in ('block', 'suspend'):
            raise BudgetError(402, f'The {b.scope_type} {b.period} budget of {b.limit_cents / 100:.2f} credits would be exceeded '
                                   f'({spent / 100:.2f} spent, this workload may cost {extra_cents / 100:.2f}).', 'budget_exceeded')
        if b.burn_limit_cents_hour and burn_rate(db, workload.org_id, b.scope_type, b.scope_id, now=now) > b.burn_limit_cents_hour:
            raise BudgetError(429, f'The {b.scope_type} is spending faster than its limit of {b.burn_limit_cents_hour / 100:.2f} credits per hour. Try again later.', 'burn_rate')
        if b.max_concurrent_units is not None:
            from .inventory import ACTIVE
            column = Workload.project_id if b.scope_type == 'project' else Workload.member_id
            active = db.scalars(select(Workload).where(column == b.scope_id, Workload.status.in_(ACTIVE)))
            units = sum(sum(p.get('units', 1) for p in w.placement) for w in active)
            if units + profile_units(None, workload.spec.get('profile', 'whole')) * workload.spec.get('count', 1) > b.max_concurrent_units + 1e-9:
                raise BudgetError(429, f'The {b.scope_type} may use at most {b.max_concurrent_units:g} GPUs at once.', 'concurrency')


# ---------------------------------------------------------------- metering

def meter(db, workload, now=None, samples_for=None, challenge_failed_at=None):
    """Create meter intervals from workload.metered_until up to `now` and post verified charges.
    samples_for(gpu_id, start, end) returns telemetry samples; challenge_failed_at(start, end) -> bool."""
    now = now or time.time()
    start = workload.metered_until or workload.started_at
    if not start or not workload.placement:
        return []
    rates = settings.get(db, workload.org_id, 'rate_card')
    vset = settings.get(db, workload.org_id, 'verification')
    units = sum(p.get('units', 1) for p in workload.placement)
    gpus = [db.get(Gpu, p['gpu_id']) for p in workload.placement]
    gpus = [g for g in gpus if g]
    perf = sum(g.perf_factor for g in gpus) / len(gpus) if gpus else 1.0
    agreed = _agreed_rate(db, workload)
    from .work_ledger import canary_contract
    if workload.kind == 'verification' or canary_contract(db, workload.id):  # priced per accepted unit instead: one tariff per job
        rate = 0
    elif agreed is not None:  # work on an agreement's grant is charged the price the agreement pinned
        rate = agreed * units
    else:
        rate = rate_cents_hour(rates, workload.kind, units, perf, workload.over_quota)
    out = []
    from .catalog import gpus as specs
    while now - start >= INTERVAL:
        end = start + INTERVAL
        groups = {g.id: (samples_for(g.id, start, end) if samples_for else [], specs().get(g.catalog_id)) for g in gpus}
        samples = [s for series, _ in groups.values() for s in series]
        processes = verification.process_check({gid: rows for gid, (rows, _) in groups.items()}, workload.id, workload.fence, start, end)
        physics = verification.physics_multi(groups, processes)  # sharing is scoped to each GPU
        workload.verification = {**workload.verification, 'process': processes}
        failed = bool(challenge_failed_at and challenge_failed_at(start, end))
        status = verification.interval_status(failed, physics, None, None, bool(samples), process_result=processes)
        if not processes['shared_gpu'] and workload.verification.get('fingerprint', {}).get('status') == 'suspect' and status == 'verified':
            status = 'suspect'
        if workload.verification.get('receipts_ok') is False:
            status = 'failed'
        mc = int(round(rate * INTERVAL / 3600 * 1000))
        utils = [s.get('util') for s in samples if s.get('util') is not None]
        energy = 0.0
        powers = [s.get('power_w') for s in samples if s.get('power_w') is not None]
        if powers:
            energy = sum(powers) / len(powers) * INTERVAL * max(1, len(gpus))  # mean board power per GPU x time x GPUs
        charge = workload.kind != 'verification' and (status == 'verified' or vset.get('charge_unverified') and status == 'unverified')
        row = MeterInterval(workload_id=workload.id, org_id=workload.org_id, project_id=workload.project_id, member_id=workload.member_id,
                            start=start, end=end, gpu_units=units, rate_cents_hour=rate, cost_millicents=mc, status=status,
                            charged=bool(charge), energy_j=round(energy, 1), active_fraction=round(min(1.0, (sum(utils) / len(utils) / 100) if utils else 0), 3))
        db.add(row)
        out.append(row)
        if units < len(gpus) or processes['shared_gpu']:  # other work may be on the same board: keep the reading per board
            for gid, (series, _) in groups.items():
                watts = [s['power_w'] for s in series if s.get('power_w') is not None]
                if watts:
                    db.add(BoardWindow(workload_id=workload.id, gpu_id=gid, start=start, end=end, org_id=workload.org_id,
                                       project_id=workload.project_id, member_id=workload.member_id, energy_j=round(sum(watts) / len(watts) * INTERVAL, 1)))
        start = end
    workload.metered_until = start
    if out:
        feed.metered(db, workload, len(out))
        db.flush()
        settle_incremental(db, workload)
    return out


def settle_incremental(db, workload):
    """Post whole cents of verified cost not yet charged; move unverified cost into the workload's open dispute."""
    if workload.kind == 'verification':
        return
    verified = db.scalar(select(func.coalesce(func.sum(MeterInterval.cost_millicents), 0)).where(
        MeterInterval.workload_id == workload.id, MeterInterval.charged.is_(True)))
    disputed = db.scalar(select(func.coalesce(func.sum(MeterInterval.cost_millicents), 0)).where(
        MeterInterval.workload_id == workload.id, MeterInterval.charged.is_(False), MeterInterval.status != 'refunded'))
    due = int(verified) // 1000 - workload.charged_cents
    if due > 0:
        project = project_wallet(db, workload.org_id, workload.project_id, lock=True)
        seq = workload.charged_cents
        ledger.post(db, project, 'charge', -due, f'pcharge:{workload.id}:{seq}', ref_type='workload', ref_id=workload.id,
                    note=f'GPU time for {workload.name}')
        _payout(db, workload, due, seq)
        workload.charged_cents += due
    workload.disputed_cents = int(disputed) // 1000
    if workload.disputed_cents:
        dispute = db.scalar(select(Dispute).where(Dispute.workload_id == workload.id, Dispute.status == 'open',
                                                  Dispute.reason.notlike(L6_DISPUTE + '%')))
        node_id = workload.placement[0].get('node_id') if workload.placement else None
        if not dispute:
            db.add(Dispute(org_id=workload.org_id, workload_id=workload.id, node_id=node_id, cents=workload.disputed_cents,
                           reason='GPU time without verified evidence (missing, suspect or failed checks).'))
        else:
            dispute.cents = workload.disputed_cents


def _payout(db, workload, cents, seq):
    rates = settings.get(db, workload.org_id, 'rate_card')
    by_node = {}
    for p in workload.placement:
        by_node[p['node_id']] = by_node.get(p['node_id'], 0) + p.get('units', 1)
    total = sum(by_node.values()) or 1
    paid = 0
    for i, (node_id, units) in enumerate(sorted(by_node.items())):
        node = db.get(Node, node_id)
        share = cents - paid if i == len(by_node) - 1 else int(cents * units / total)
        paid += share
        amount = int(share * rates['producer_share'])
        if node and amount > 0:
            ledger.post(db, producer_wallet(db, node), 'payout', amount, f'ppayout:{workload.id}:{seq}:{node_id}', ref_type='workload',
                        ref_id=workload.id, note=f'GPU time earned on {node.name}')
        if share - amount > 0:
            ledger.post(db, ledger.wallet(db, workload.org_id, None, lock=True), 'payout', share - amount,
                        f'pfee:{workload.id}:{seq}:{node_id}', ref_type='workload', ref_id=workload.id, note='Platform share')


def _refund_l6(db, workload, dispute):
    """Undo a workload's charge after its L6 dispute is waived: credits back to the project, producer and platform
    payouts reversed (so `reconcile` still balances), and the charged intervals marked 'refunded' so budgets and
    usage reports agree with the ledger. Returns the refunded cents."""
    cents = workload.charged_cents
    if cents <= 0:
        return 0
    ledger.post(db, project_wallet(db, workload.org_id, workload.project_id, lock=True), 'charge', cents,
                f'pcharge:{workload.id}:refund:{dispute.id}', ref_type='workload', ref_id=workload.id,
                note=f'Refund: L6 re-execution disagreed with {workload.name}')
    paid = db.execute(select(LedgerEntry.wallet_id, func.sum(LedgerEntry.amount)).where(
        LedgerEntry.org_id == workload.org_id, LedgerEntry.ref_id == workload.id, LedgerEntry.kind == 'payout',
        LedgerEntry.key.like('pp%') | LedgerEntry.key.like('pfee:%')).group_by(LedgerEntry.wallet_id).order_by(LedgerEntry.wallet_id)).all()
    for wallet_id, amount in paid:  # every charged cent was paid out in full, so reversing each wallet's net payout is exact
        if amount:
            ledger.post(db, db.get(Wallet, wallet_id), 'payout', -int(amount), f'ppayout:{workload.id}:refund:{dispute.id}:{wallet_id}',
                        ref_type='workload', ref_id=workload.id, note=f'Reversed: L6 re-execution disagreed with {workload.name}')
    for row in db.scalars(select(MeterInterval).where(MeterInterval.workload_id == workload.id, MeterInterval.charged.is_(True))):
        row.charged, row.status = False, 'refunded'
    workload.charged_cents -= cents
    return cents


def resolve_dispute(db, actor, dispute_id, decision):
    """decision: 'charge' (evidence reviewed, the work was real) or 'waive' (not charged).

    An L6 dispute (reason starts with L6_DISPUTE) covers credits already charged: 'charge' keeps them, 'waive' refunds them."""
    dispute = db.get(Dispute, dispute_id)
    if not dispute or dispute.org_id != actor.org_id or dispute.status != 'open':
        raise BudgetError(404, 'Open dispute not found.')
    workload = db.get(Workload, dispute.workload_id)
    from . import audit_chain
    if dispute.reason.startswith(L6_DISPUTE):
        dispute.status = 'charged' if decision == 'charge' else 'waived'
        if decision != 'charge':
            dispute.cents = _refund_l6(db, workload, dispute) or dispute.cents
        dispute.resolved_by, dispute.resolved_at = actor.username, time.time()
        audit_chain.append(db, actor.org_id, actor, f'dispute.{dispute.status}', 'workload', workload.id, cents=dispute.cents)
        return dispute
    rows = list(db.scalars(select(MeterInterval).where(MeterInterval.workload_id == workload.id, MeterInterval.charged.is_(False),
                                                       MeterInterval.status != 'refunded')))
    if decision == 'charge':
        for row in rows:
            row.charged = True
        db.flush()
        settle_incremental(db, workload)
        dispute.status = 'charged'
    else:
        dispute.status = 'waived'
    dispute.resolved_by, dispute.resolved_at = actor.username, time.time()
    audit_chain.append(db, actor.org_id, actor, f'dispute.{dispute.status}', 'workload', workload.id, cents=dispute.cents)
    return dispute


def enforce_budgets(db, org_id, now=None):
    """Soft thresholds raise budget alerts once per period (always including 100 %), also sent to the monitoring webhook;
    hard limits suspend running workloads in that scope."""
    now = now or time.time()
    from .inventory import ACTIVE
    from .monitoring import notify
    actions = []
    for b in db.scalars(select(Budget).where(Budget.org_id == org_id)):
        since = period_start(b.period, now)
        spent = spent_cents(db, org_id, b.scope_type, b.scope_id, since)
        ratio = spent / b.limit_cents if b.limit_cents else 0
        label = f'{int(since)}'
        crossed = [t for t in sorted(set(b.soft_thresholds or []) | {1.0}) if ratio >= t and f'{label}:{t}' not in (b.notified or [])]
        if crossed:
            b.notified = list(b.notified or []) + [f'{label}:{t}' for t in crossed]
            outlook = forecast(spent, b.limit_cents, burn_rate(db, org_id, b.scope_type, b.scope_id, now=now), now, period_end(b.period, now))
            when = '' if ratio >= 1 or outlook['limit_at'] is None else \
                f'; at the current rate the limit is reached {time.strftime("%Y-%m-%d %H:%M", time.localtime(outlook["limit_at"]))}'
        if crossed:
            scope = db.get(Project, b.scope_id) if b.scope_type == 'project' else db.get(Member, b.scope_id)
            name = (scope.slug if b.scope_type == 'project' else scope.username) if scope else b.scope_id
            who = f'{b.scope_type} {name}'
        for threshold in crossed:
            state = 'WARNING' if threshold < 1 else 'CRITICAL'
            message = (f'{who} budget passed {threshold:.0%}: now at {ratio:.0%} ({spent / 100:.2f} of {b.limit_cents / 100:.2f} '
                       f'credits this {b.period}){when}')
            budget_alert = Alert(org_id=org_id, check_id=b.id, host=b.scope_type, service=f'budget/{b.scope_id}', kind='BUDGET', state=state,
                                 message=message, at=now)
            db.add(budget_alert)
            feed.alert(db, budget_alert)
            notify(db, org_id, {'kind': 'BUDGET', 'host': b.scope_type, 'service': f'budget/{name}', 'state': state,
                                'message': message, 'at': now})
        if spent >= b.limit_cents + b.overdraft_cents and b.hard_action == 'suspend':
            column = Workload.project_id if b.scope_type == 'project' else Workload.member_id
            for w in db.scalars(select(Workload).where(Workload.org_id == org_id, column == b.scope_id, Workload.status.in_(('running', 'admitted', 'starting')))):
                if w.kind == 'verification':
                    continue
                w.status = 'suspending'
                w.message = f'Suspended: the {b.scope_type} {b.period} budget is used up. It resumes from its checkpoint when credits are added.'
                db.add(WorkloadEvent(workload_id=w.id, kind='BudgetSuspend', message=w.message))
                feed.workload(db, w, 'BudgetSuspend')
                actions.append(w.id)
    return actions


def projection(db, org_id, project_id, now=None):
    now = now or time.time()
    account = project_wallet(db, org_id, project_id)
    rate = burn_rate(db, org_id, 'project', project_id, now=now)
    available = account.balance - account.held
    hours = (account.balance / rate) if rate > 0 else None
    return {'balance_cents': account.balance, 'held_cents': account.held, 'available_cents': available,
            'burn_cents_per_hour': round(rate, 2), 'hours_left': round(hours, 2) if hours is not None else None,
            'exhausted_at': now + hours * 3600 if hours is not None else None}


def overcount_j(windows):
    """Joules counted more than once when windows of several jobs overlap on one board."""
    boards, extra = {}, 0.0
    for w in windows:
        boards.setdefault(w.gpu_id, []).append(w)
    for rows in boards.values():
        covered = None
        for w in sorted(rows, key=lambda r: (r.start, r.end)):
            fresh = w.end - max(w.start, covered) if covered is not None else w.end - w.start
            extra += w.energy_j * (1 - max(0.0, fresh) / (w.end - w.start))
            covered = max(covered or w.end, w.end)
    return extra


def board_energy(db, org_id, since=0.0):
    """Physical energy total. Shared boards are counted once and stay unattributed unless a job had the card to itself."""
    metered = float(db.scalar(select(func.coalesce(func.sum(MeterInterval.energy_j), 0)).where(MeterInterval.org_id == org_id, MeterInterval.start >= since)))
    windows = list(db.scalars(select(BoardWindow).where(BoardWindow.org_id == org_id, BoardWindow.start >= since)))
    sharable, extra = sum(w.energy_j for w in windows), overcount_j(windows)
    return {'board_j': round(metered - extra, 1), 'attributed_j': round(metered - sharable, 1), 'unattributed_j': round(sharable - extra, 1),
            'removed_overlap_j': round(extra, 1), 'method': 'Mean board power x time. On a shared card the reading belongs to the board, not to one job.'}


def usage_report(db, org_id, since, group='project'):
    """Allocated, used, verified GPU-hours, energy and credits per project or member since `since`."""
    column = {'project': MeterInterval.project_id, 'member': MeterInterval.member_id}[group]
    rows = db.execute(select(column, func.sum(MeterInterval.gpu_units * (MeterInterval.end - MeterInterval.start)),
                             func.sum(MeterInterval.gpu_units * (MeterInterval.end - MeterInterval.start) * MeterInterval.active_fraction),
                             func.sum(MeterInterval.energy_j), func.sum(MeterInterval.cost_millicents)).where(
        MeterInterval.org_id == org_id, MeterInterval.start >= since).group_by(column))
    verified = dict(db.execute(select(column, func.sum(MeterInterval.gpu_units * (MeterInterval.end - MeterInterval.start))).where(
        MeterInterval.org_id == org_id, MeterInterval.start >= since, MeterInterval.status == 'verified').group_by(column)).all())
    charged = dict(db.execute(select(column, func.sum(MeterInterval.cost_millicents)).where(
        MeterInterval.org_id == org_id, MeterInterval.start >= since, MeterInterval.charged.is_(True)).group_by(column)).all())
    energy_cfg = settings.get(db, org_id, 'energy')
    windows = {}
    for w in db.scalars(select(BoardWindow).where(BoardWindow.org_id == org_id, BoardWindow.start >= since)):
        windows.setdefault(getattr(w, f'{group}_id'), []).append(w)
    factor = energy_cfg['pue'] * energy_cfg['grid_g_per_kwh'] / 1000  # kg CO2 per GPU kWh
    out = []
    for key, allocated, used, energy, cost in rows:
        shared = windows.get(key, [])
        extra = overcount_j(shared)
        kwh = ((energy or 0) - extra) / 3.6e6
        out.append({group: key, 'shared_board_kwh': round((sum(w.energy_j for w in shared) - extra) / 3.6e6, 5), 'allocated_gpu_hours': round((allocated or 0) / 3600, 4), 'used_gpu_hours': round((used or 0) / 3600, 4),
                    'idle_gpu_hours': round(((allocated or 0) - (used or 0)) / 3600, 4),
                    'verified_gpu_hours': round((verified.get(key) or 0) / 3600, 4), 'energy_kwh': round(kwh, 5),
                    'carbon_kg': round(kwh * factor, 5), 'carbon_basis': f'{energy_cfg["grid_g_per_kwh"]:g} g/kWh x PUE {energy_cfg["pue"]:g} '
                                                                       f'({energy_cfg["grid_source"]})',
                    'metered_credits': round((cost or 0) / 100000, 4), 'charged_credits': round((charged.get(key) or 0) / 100000, 4)})
    return out


def reconcile(db, org_id):
    """Ledger check: every project charge has matching payouts (producers + platform share)."""
    charges = -int(db.scalar(select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(LedgerEntry.org_id == org_id, LedgerEntry.kind == 'charge',
                                                                                         LedgerEntry.key.like('pcharge:%'))))
    payouts = int(db.scalar(select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(LedgerEntry.org_id == org_id, LedgerEntry.kind == 'payout',
                                                                                        LedgerEntry.key.like('pp%') | LedgerEntry.key.like('pfee:%'))))
    held = int(db.scalar(select(func.coalesce(func.sum(Wallet.held), 0)).where(Wallet.org_id == org_id)))
    open_holds = int(db.scalar(select(func.coalesce(func.sum(LedgerEntry.held_delta), 0)).where(LedgerEntry.org_id == org_id)))
    return {'ok': charges == payouts and held == open_holds, 'charged_cents': charges, 'paid_out_cents': payouts,
            'held_cents': held, 'ledger_held_cents': open_holds}
