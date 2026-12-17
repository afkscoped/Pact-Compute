"""Campus credit wallets and an append-only ledger (numbers only, no real money).

Amounts are integer centi-credits, the same unit as offer rates (`rate_cents`): 100 = 1 credit.
- Every member has a wallet in each workspace; each workspace also has a treasury wallet (member_id NULL)
  that receives producer earnings.
- Consumers get a weekly grant, applied lazily the first time their wallet is read in a new ISO week.
- Confirming a market booking holds the quote's maximum charge; when the job reaches a final state the hold is
  released, the actual usage is charged to the consumer and paid to the producer workspace's treasury.
Each ledger row carries a unique `key`, so every grant, hold and settlement is idempotent.
"""
import datetime as dt
import os
import time

from fastapi import HTTPException
from sqlalchemy import func, select

from .db import Attempt, LedgerEntry, MarketBooking, Member, Membership, Wallet, record

WEEKLY_GRANT = int(round(float(os.getenv('PACT_WEEKLY_GRANT_CREDITS', '50')) * 100))
GRANTEES = ('admin', 'consumer', 'submitter')  # the roles that may book (market.BUYERS)
FINAL = ('succeeded', 'failed', 'cancelled', 'expired', 'rejected')


def week_label(now=None):
    year, week, _ = dt.date.fromtimestamp(now or time.time()).isocalendar()
    return f'{year}-W{week:02d}'


def owner_key(org_id, member_id=None):
    return f'{org_id}:{member_id or "treasury"}'


def wallet(db, org_id, member_id=None, lock=False):
    key = owner_key(org_id, member_id)
    stmt = select(Wallet).where(Wallet.owner_key == key)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        row = Wallet(org_id=org_id, member_id=member_id, owner_key=key, balance=0, held=0)
        db.add(row)
        db.flush()
    return row


def post(db, account, kind, amount, key, held_delta=0, ref_type=None, ref_id=None, note=None, actor_id=None):
    """Append one ledger row and update the wallet. Returns None when the key was already posted."""
    if db.scalar(select(LedgerEntry.id).where(LedgerEntry.key == key)):
        return None
    account.balance += amount
    account.held += held_delta
    # Entries written in the same clock tick (Windows ticks are coarse) must still list in posting order.
    last = db.scalar(select(func.max(LedgerEntry.created_at)).where(LedgerEntry.wallet_id == account.id))
    entry = LedgerEntry(wallet_id=account.id, org_id=account.org_id, kind=kind, amount=amount, held_delta=held_delta,
                        balance_after=account.balance, ref_type=ref_type, ref_id=ref_id, key=key, note=note,
                        actor_id=actor_id, created_at=max(time.time(), (last or 0) + 1e-6))
    db.add(entry)
    db.flush()
    return entry


def role_in(db, member_id, org_id):
    member = db.get(Member, member_id)
    if member and member.org_id == org_id:
        return member.role
    extra = db.scalar(select(Membership).where(Membership.member_id == member_id, Membership.org_id == org_id))
    return extra.role if extra else None


def apply_weekly_grant(db, account, role, now=None):
    if account.member_id is None or role not in GRANTEES or WEEKLY_GRANT <= 0:
        return None
    label = week_label(now)
    return post(db, account, 'grant', WEEKLY_GRANT, f'grant:{account.id}:{label}', ref_type='week', ref_id=label,
                note=f'Weekly student grant {label}')


def view(account, entries=()):
    return {'id': account.id, 'org_id': account.org_id, 'member_id': account.member_id,
            'kind': 'treasury' if account.member_id is None else 'member',
            'balance_cents': account.balance, 'held_cents': account.held,
            'available_cents': account.balance - account.held, 'weekly_grant_cents': WEEKLY_GRANT,
            'entries': [entry_view(e) for e in entries]}


def entry_view(entry):
    return {'id': entry.id, 'kind': entry.kind, 'amount_cents': entry.amount, 'held_delta_cents': entry.held_delta,
            'balance_after_cents': entry.balance_after, 'ref_type': entry.ref_type, 'ref_id': entry.ref_id,
            'note': entry.note, 'at': entry.created_at}


def recent(db, account, limit=50):
    stmt = (select(LedgerEntry).where(LedgerEntry.wallet_id == account.id)
            .order_by(LedgerEntry.created_at.desc(), LedgerEntry.id.desc()).limit(limit))
    return list(db.scalars(stmt))


def my_wallet(db, member):
    account = wallet(db, member.org_id, member.id, lock=True)
    apply_weekly_grant(db, account, member.role)
    return view(account, recent(db, account))


def hold_for_booking(db, member, job, amount):
    """Called inside market.confirm before the booking is stored. Raises 402 when credits are short."""
    account = wallet(db, member.org_id, member.id, lock=True)
    apply_weekly_grant(db, account, member.role)
    if account.balance - account.held < amount:
        raise HTTPException(402, f'Not enough credits: this booking can cost up to {amount / 100:.2f} credits and '
                                 f'{(account.balance - account.held) / 100:.2f} are available.')
    post(db, account, 'hold', 0, f'hold:{job.id}', held_delta=amount, ref_type='job', ref_id=job.id,
         note='Maximum charge held for a confirmed booking', actor_id=member.id)
    record(db, member.org_id, 'wallet', account.id, 'CreditsHeld', amount_cents=amount, job_id=job.id)


def settle(db, job):
    """Release the hold and move the actual charge once a booked job is final. Safe to call more than once."""
    if job.status not in FINAL:
        return None
    booking = db.scalar(select(MarketBooking).where(MarketBooking.job_id == job.id))
    if booking is None:
        return None
    hold = db.scalar(select(LedgerEntry).where(LedgerEntry.key == f'hold:{job.id}'))
    if hold is None or db.scalar(select(LedgerEntry.id).where(LedgerEntry.key == f'release:{job.id}')):
        return None
    attempt = db.scalar(select(Attempt).where(Attempt.job_id == job.id).order_by(Attempt.ordinal.desc()).limit(1))
    charged = ((attempt.result or {}).get('charged_cents') if attempt else None) or 0
    charged = max(0, min(int(charged), hold.held_delta))
    consumer = db.scalar(select(Wallet).where(Wallet.id == hold.wallet_id).with_for_update())
    post(db, consumer, 'release', 0, f'release:{job.id}', held_delta=-hold.held_delta, ref_type='job', ref_id=job.id,
         note=f'Hold released ({job.status})')
    if charged:
        post(db, consumer, 'charge', -charged, f'charge:{job.id}', ref_type='job', ref_id=job.id,
             note='GPU usage charged')
        treasury = wallet(db, booking.producer_org_id, None, lock=True)
        post(db, treasury, 'payout', charged, f'payout:{job.id}', ref_type='job', ref_id=job.id,
             note='GPU usage earned')
    record(db, consumer.org_id, 'wallet', consumer.id, 'CreditsSettled', charged_cents=charged, released_cents=hold.held_delta, job_id=job.id)
    return charged


def grant(db, actor, amount, member_ids=None, note=None):
    """Operator or admin top-up (for example a TA grant). Without member_ids, every consumer in the workspace."""
    if member_ids:
        targets = list(dict.fromkeys(member_ids))
    else:
        home = db.scalars(select(Member.id).where(Member.org_id == actor.org_id, Member.role.in_(GRANTEES)))
        extra = db.scalars(select(Membership.member_id).where(Membership.org_id == actor.org_id,
                                                               Membership.role.in_(GRANTEES)))
        targets = sorted(set(home) | set(extra))
    stamp = f'{time.time():.6f}'
    done = []
    for member_id in targets:
        if role_in(db, member_id, actor.org_id) is None:
            raise HTTPException(404, 'Member not found in this workspace.')
        account = wallet(db, actor.org_id, member_id, lock=True)
        post(db, account, 'adjust', amount, f'adjust:{account.id}:{stamp}', ref_type='member', ref_id=member_id,
             note=note or 'Credit top-up', actor_id=actor.id)
        done.append(view(account))
    record(db, actor.org_id, 'wallet', actor.org_id, 'CreditsGranted', amount_cents=amount, members=len(done),
           actor=actor.id)
    return {'granted_cents': amount, 'wallets': done}


def workspace(db, member):
    rows = list(db.scalars(select(Wallet).where(Wallet.org_id == member.org_id).order_by(Wallet.owner_key)))
    names = {m.id: m.username for m in db.scalars(select(Member).where(
        Member.id.in_([r.member_id for r in rows if r.member_id])))}
    treasury = next((r for r in rows if r.owner_key == owner_key(member.org_id)), None)  # not a v2 project wallet
    return {'treasury': view(treasury, recent(db, treasury, 20)) if treasury else None,
            'wallets': [{**view(r), 'username': names.get(r.member_id)} for r in rows if r.member_id],
            'weekly_grant_cents': WEEKLY_GRANT}
