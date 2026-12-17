"""Useful-work contracts: signed tariffs, unit evidence and a balanced append-only journal.

This is a separate ledger from the whole-cent project wallets. Everything in namespace ``sandbox`` moves play
money between accounts that exist only here, so a close, a refund or a dispute can be rehearsed on real evidence
without posting anything to a wallet. Namespace ``canary`` is the production-capable path: it settles into the
wallets, and :func:`readiness` keeps it shut until reconciliation, finance and owner approval are all recorded.

Rules (each has a test in tests/test_work_ledger.py):
  * money is an integer number of millicents; every transaction sums to zero;
  * a contract takes effect only when buyer and provider have both signed the same tariff digest;
  * the hold is maximum units x price + the disclosed maximum fee, checked against spendable balance, project budget
    and grant in the same database transaction;
  * a unit is paid once, whichever attempt produced it (primary key contract + unit);
  * evidence is append-only and ordered inside an attempt; a stale fence, a gap or a counter going backwards is refused;
  * history is never edited: refunds and dispute outcomes are new entries linked to the close;
  * the provider's share is rounded down and the platform takes the residual units.

Call the mutating functions inside ``session(write=True)``: writers are serialised, and a crash before the commit
leaves neither evidence nor postings behind.
"""
import base64
import json
import time
from hashlib import sha256

from sqlalchemy import func, select

from ..db import Member, uid
from .models import Budget, Grant, Node, WorkContract, WorkEvidence, Workload, WorkPosting, WorkUnit

CREDIT = 100_000  # millicents in one credit
FINAL = ('succeeded', 'failed', 'cancelled', 'expired')
UNITS = {
    'row': 'one requested input row with a valid output',
    'token': 'one accepted generated token',
    'step': 'one committed optimizer step',
    'window': 'one verified benchmark window',
    'reserved-minute': 'one minute of reserved availability, never mixed with useful work',
}
REASONS = {
    'accepted': 'Signed evidence covers these units and every required check passed.',
    'duplicate': 'These units were already accepted. A retry adds nothing to the bill.',
    'over_cap': 'The units are beyond the signed maximum. A new authorization is needed.',
    'bad_output': 'The output failed validation, so the units earn nothing.',
    'bad_signature': "The progress record is not signed by this attempt's machine.",
    'awaiting_check': 'A required check has not reported yet. The units wait for review.',
    'unknown_attribution': 'Another process may have used the GPU, so the activity cannot be attributed. A person must review it.',
    'review_accept': 'A reviewer accepted the deferred units.',
    'review_reject': 'A reviewer rejected the deferred units.',
}
STATES = {  # contract state machine; `_move` refuses any step that is not listed
    ('proposed', 'sign'): 'proposed', ('proposed', 'activate'): 'active', ('proposed', 'cancel'): 'cancelled',
    ('active', 'close'): 'closed', ('active', 'cancel'): 'closed',
    ('closed', 'dispute'): 'disputed', ('closed', 'refund'): 'closed',
    ('disputed', 'dismiss'): 'closed', ('disputed', 'uphold'): 'closed',
}


class LedgerError(Exception):
    def __init__(self, message, code='work_ledger', status=409):
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(data):
    return sha256(canonical(data).encode()).hexdigest()


# ---------------------------------------------------------------- tariff

def tariff(unit='row', price_mc=10_000, maximum=120, provider_bps=8000, fee_mc=0, partial=True, refund_days=7, revision='work-v1', note=''):
    """Validated, hashable tariff. `fee_mc` is a flat service fee, charged once if any unit is accepted."""
    ints = (price_mc, maximum, provider_bps, fee_mc, refund_days)
    if (unit not in UNITS or any(type(v) is not int for v in ints) or type(partial) is not bool
            or not 0 < maximum <= 100_000 or not 0 <= price_mc <= 100 * CREDIT or not 0 <= provider_bps <= 10_000
            or not 0 <= fee_mc <= 100 * CREDIT or not 0 <= refund_days <= 90 or not 1 <= len(revision) <= 40 or len(note) > 400):
        raise LedgerError('The tariff is outside the allowed bounds.', 'tariff', 400)
    return dict(unit=unit, scale=CREDIT, price_mc=price_mc, maximum=maximum, provider_bps=provider_bps, fee_mc=fee_mc,
                partial=partial, refund={'window_days': refund_days, 'method': 'linked reversal'}, revision=revision, note=note)


def ceiling(t):
    return t['maximum'] * t['price_mc'] + t['fee_mc']


def split(t, units):
    """(buyer, provider, platform) deltas for `units` accepted units. Sums to zero; the platform takes the residual."""
    work = units * t['price_mc']
    provider = work * t['provider_bps'] // 10_000
    fee = t['fee_mc'] if units else 0
    return -(work + fee), provider, work - provider + fee


# ---------------------------------------------------------------- platform-attested signatures

def _party_key(member_id):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from ..security import provisioned_secrets
    seed = sha256(b'pact-work-contract-v1:' + member_id.encode() + b':' + provisioned_secrets()['signing_secret'].encode()).digest()
    return Ed25519PrivateKey.from_private_bytes(seed)


def _public(key):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()


def attest(member_id, party, contract_id, terms_digest, at):
    """The platform signs on behalf of the signed-in member. This proves which account approved which digest on this
    installation. It is not a signature made with a key only that person holds, and the interface says so."""
    key = _party_key(member_id)
    return {'party': party, 'member_id': member_id, 'at': at, 'method': 'platform-attested Ed25519', 'public_key': _public(key),
            'signature': base64.b64encode(key.sign(canonical([contract_id, party, member_id, terms_digest, at]).encode())).decode()}


def attested(sig, contract_id, terms_digest):
    from cryptography.exceptions import InvalidSignature
    key = _party_key(sig['member_id'])
    body = canonical([contract_id, sig['party'], sig['member_id'], terms_digest, sig['at']]).encode()
    try:
        key.public_key().verify(base64.b64decode(sig['signature']), body)
    except (InvalidSignature, ValueError):
        return False
    return _public(key) == sig['public_key']


# ---------------------------------------------------------------- journal

def accounts(c):
    return f'project:{c.project_id}', f'producer:{c.producer_member_id}', f'platform:{c.org_id}'


def balance(db, org_id, account, namespace='sandbox'):
    amount, held = db.execute(select(func.coalesce(func.sum(WorkPosting.amount_mc), 0), func.coalesce(func.sum(WorkPosting.held_mc), 0)).where(
        WorkPosting.org_id == org_id, WorkPosting.namespace == namespace, WorkPosting.account == account)).one()
    return {'owned_mc': int(amount), 'held_mc': int(held), 'available_mc': int(amount) - int(held)}


def _seal(p):
    return digest([p.id, p.seq, p.tx, p.org_id, p.namespace, p.contract_id, p.account, p.kind, p.amount_mc, p.held_mc, p.key, p.links, p.at, p.prev])


def post(db, org_id, namespace, kind, key, legs, contract_id=None, links=None, actor_id=None):
    """One transaction: legs = [(account, amount_mc, held_mc)]. Returns its id, or the earlier id when `key` was posted."""
    done = db.scalar(select(WorkPosting.tx).where(WorkPosting.key == f'{key}:0'))
    if done:
        return done
    if any(type(a) is not int or type(h) is not int for _, a, h in legs) or sum(a for _, a, _ in legs):
        raise LedgerError('Unbalanced transaction refused.', 'unbalanced')
    tx, now = uid(), time.time()
    head = db.scalar(select(WorkPosting).where(WorkPosting.org_id == org_id, WorkPosting.namespace == namespace)
                     .order_by(WorkPosting.seq.desc()).limit(1))
    prev, seq = (head.digest, head.seq) if head else (None, 0)
    for i, (account, amount, held) in enumerate(legs):
        seq += 1
        p = WorkPosting(id=uid(), seq=seq, tx=tx, org_id=org_id, namespace=namespace, contract_id=contract_id, account=account, kind=kind,
                        amount_mc=amount, held_mc=held, key=f'{key}:{i}', links=links, actor_id=actor_id, at=now, prev=prev)
        p.digest = prev = _seal(p)
        db.add(p)
    db.flush()
    return tx


def fund(db, actor, project_id, amount_mc, request_id):
    """Sandbox play money. The other side of the entry is an explicit 'sandbox-source' account, so the books balance."""
    if type(amount_mc) is not int or not 0 < amount_mc <= 1_000_000 * CREDIT:
        raise LedgerError('Fund between 1 millicent and 1,000,000 sandbox credits.', 'amount', 400)
    return post(db, actor.org_id, 'sandbox', 'fund', f'fund:{project_id}:{request_id}',
                [(f'project:{project_id}', amount_mc, 0), ('sandbox-source', -amount_mc, 0)], actor_id=actor.id)


def counts(db, c):
    out = {'accepted': 0, 'refunded': 0, 'disputed': 0}
    out.update({s: n for s, n in db.execute(select(WorkUnit.state, func.count()).where(WorkUnit.contract_id == c.id).group_by(WorkUnit.state))})
    return out


def _expected(db, c):
    """The position each account must hold because of this contract, from its tariff, units and state alone."""
    buyer, provider, platform = accounts(c)
    if c.state in ('proposed', 'cancelled') or c.namespace == 'canary':
        return {}
    if c.state == 'active':
        return {buyer: (0, ceiling(c.tariff))}
    n = counts(db, c) if c.settled_units else {'accepted': 0, 'disputed': 0}
    full, safe = split(c.tariff, n['accepted'] + n['disputed']), split(c.tariff, n['accepted'])
    legs = {buyer: (full[0], 0), provider: (full[1], full[1] - safe[1]), platform: (full[2], full[2] - safe[2])}
    return {k: v for k, v in legs.items() if v != (0, 0)}


def reconcile(db, org_id, namespace='sandbox'):
    """Independent check: the hash chain, zero-sum transactions, and every contract's position recomputed from its units."""
    rows = list(db.scalars(select(WorkPosting).where(WorkPosting.org_id == org_id, WorkPosting.namespace == namespace).order_by(WorkPosting.seq)))
    problems, prev, txs, position = [], None, {}, {}
    for i, p in enumerate(rows, 1):
        if p.prev != prev or _seal(p) != p.digest or p.seq != i:
            problems.append({'posting': p.id, 'problem': 'The journal chain is broken at this entry.'})
        prev = p.digest
        txs[p.tx] = txs.get(p.tx, 0) + p.amount_mc
        if p.contract_id:
            pos = position.setdefault(p.contract_id, {})
            a, h = pos.get(p.account, (0, 0))
            pos[p.account] = (a + p.amount_mc, h + p.held_mc)
    problems += [{'transaction': tx, 'problem': f'The transaction is off by {total} millicents.'} for tx, total in txs.items() if total]
    for c in db.scalars(select(WorkContract).where(WorkContract.org_id == org_id, WorkContract.namespace == namespace)):
        if digest(c.tariff) != c.tariff_digest:
            problems.append({'contract': c.id, 'problem': 'The tariff no longer matches the signed digest.'})
        want, got = _expected(db, c), {k: v for k, v in position.get(c.id, {}).items() if v != (0, 0)}
        if want != got:
            problems.append({'contract': c.id, 'problem': 'The postings do not match the accepted units.',
                             'expected': {k.split(':')[0]: v for k, v in want.items()}, 'found': {k.split(':')[0]: v for k, v in got.items()}})
    return {'ok': not problems, 'namespace': namespace, 'postings': len(rows), 'transactions': len(txs), 'sum_mc': sum(p.amount_mc for p in rows),
            'problems': problems[:50], 'checked_at': time.time()}


# ---------------------------------------------------------------- contract life cycle

def get(db, org_id, contract_id, lock=True):
    stmt = select(WorkContract).where(WorkContract.id == contract_id, WorkContract.org_id == org_id)
    c = db.scalar(stmt.with_for_update() if lock else stmt)
    if not c:
        raise LedgerError('Work contract not found.', 'not_found', 404)
    return c


def _move(c, event, **note):
    nxt = STATES.get((c.state, event))
    if nxt is None:
        raise LedgerError(f'A {c.state} contract cannot take the step "{event}".', 'state')
    c.state = nxt
    c.trace = [*c.trace, {'event': event, 'state': nxt, 'at': time.time(), **note}]


def propose(db, actor, project, producer_member_id, terms, namespace='sandbox', workload=None, agreement_id=None, request_id=None):
    """The buyer drafts terms. Nothing is held until both parties have signed this exact digest."""
    if request_id:
        again = db.scalar(select(WorkContract).where(WorkContract.org_id == project.org_id, WorkContract.request_id == request_id))
        if again:
            return again
    producer = db.get(Member, producer_member_id)
    if not producer or producer.org_id != project.org_id:
        raise LedgerError('Choose a provider from this organization.', 'provider', 404)
    if namespace not in ('sandbox', 'canary'):
        raise LedgerError('Unknown ledger namespace.', 'namespace', 400)
    provenance = 'fixture'
    if workload is not None:
        if workload.project_id != project.id:
            raise LedgerError('That workload belongs to another project.', 'scope', 404)
        if db.scalar(select(WorkContract.id).where(WorkContract.workload_id == workload.id, WorkContract.state != 'cancelled')):
            raise LedgerError('This workload already has a work contract.', 'duplicate')
        provenance = 'replay' if workload.kind == 'verification' else workload.provenance
    if namespace == 'canary':
        if provenance != 'real':
            raise LedgerError('Simulated, replayed and fixture work never earns production credits.', 'simulated')
        gate = readiness(db, project.org_id, project.id)
        if not gate['open']:
            raise LedgerError('Production work pricing is switched off: ' + '; '.join(c['detail'] for c in gate['checks'] if not c['ok']) + '.', 'gate')
        if workload.status != 'pending':
            raise LedgerError('A production work contract must be agreed before the job starts.', 'state')
        if ceiling(terms) > workload.hold_cents * 1000:
            raise LedgerError("The contract can cost more than the job's wallet hold.", 'hold')
    c = WorkContract(id=uid(), org_id=project.org_id, project_id=project.id, namespace=namespace, workload_id=workload.id if workload else None,
                     agreement_id=agreement_id, buyer_member_id=actor.id, producer_member_id=producer_member_id, tariff=terms,
                     tariff_digest=digest(terms), provenance=provenance, request_id=request_id, state='proposed', signatures=[], attempts=[],
                     trace=[], settled_units=0, created_at=time.time())
    db.add(c)
    db.flush()
    return c


def sign(db, actor, contract_id, party, terms_digest):
    """Approve as 'buyer' or 'provider'. The second signature places the hold and activates the contract."""
    c = get(db, actor.org_id, contract_id)
    if terms_digest != c.tariff_digest:
        raise LedgerError('The terms changed since you read them. Review the contract again.', 'digest')
    if {'buyer': c.buyer_member_id, 'provider': c.producer_member_id}.get(party) != actor.id:
        raise LedgerError('Only the named party can sign this side of the contract.', 'party', 403)
    if any(s['party'] == party for s in c.signatures):
        return c
    _move(c, 'sign', party=party)
    c.signatures = [*c.signatures, attest(actor.id, party, c.id, c.tariff_digest, time.time())]
    if len(c.signatures) == 2:
        if c.namespace == 'sandbox':  # a canary job is already covered by its wallet hold (metering.place_hold)
            _hold(db, c, actor)
        _move(c, 'activate')
    db.flush()
    return c


def limits(db, c):
    """Balance, budget and grant limits, read in the same transaction that places the hold."""
    need, buyer = ceiling(c.tariff), accounts(c)[0]
    have = balance(db, c.org_id, buyer, c.namespace)['available_mc']
    checks = [{'name': 'balance', 'ok': have >= need, 'detail': f'{need / CREDIT:.5f} credits are needed and {have / CREDIT:.5f} are available.'}]
    spent = committed(db, c)
    for b in db.scalars(select(Budget).where(Budget.org_id == c.org_id, Budget.scope_type == 'project', Budget.scope_id == c.project_id)):
        ok = spent + need <= (b.limit_cents + b.overdraft_cents) * 1000 or b.hard_action not in ('block', 'suspend')
        checks.append({'name': 'budget', 'ok': ok, 'detail': f'The project budget is {b.limit_cents / 100:.2f} credits per {b.period} and '
                                                              f'{spent / CREDIT:.5f} of sandbox work already counts against a copy of it.'})
    w = db.get(Workload, c.workload_id) if c.workload_id else None
    if w and w.grant_id:
        g = db.get(Grant, w.grant_id)
        ok = bool(g and g.project_id == c.project_id and g.status in ('active', 'scheduled'))
        checks.append({'name': 'grant', 'ok': ok, 'detail': 'The reservation covers this project.' if ok else 'The reservation is not active for this project.'})
    return checks


def committed(db, c):
    """Net spend plus open holds of the project's contracts in this namespace."""
    spent, held = db.execute(select(func.coalesce(func.sum(WorkPosting.amount_mc), 0), func.coalesce(func.sum(WorkPosting.held_mc), 0)).where(
        WorkPosting.org_id == c.org_id, WorkPosting.namespace == c.namespace, WorkPosting.account == accounts(c)[0],
        WorkPosting.contract_id.is_not(None))).one()
    return int(held) - int(spent)


def _hold(db, c, actor):
    short = [x for x in limits(db, c) if not x['ok']]
    if short:
        raise LedgerError(' '.join(x['detail'] for x in short), short[0]['name'], 402)
    buyer, need = accounts(c)[0], ceiling(c.tariff)
    before = balance(db, c.org_id, buyer, c.namespace)['available_mc']
    c.hold = {'available_before_mc': before, 'held_mc': need, 'available_after_mc': before - need}
    post(db, c.org_id, c.namespace, 'hold', f'hold:{c.id}', [(buyer, 0, need)], c.id, actor_id=actor.id)


def pseudonym(c, node_id):
    """Stable inside one contract, different in every other contract."""
    return 'machine-' + sha256(f'{c.id}:{node_id}'.encode()).hexdigest()[:10] if node_id else None


def begin_attempt(c, fence, node_id=None):
    """A new attempt may start only after the previous one is known to have stopped."""
    if c.state != 'active':
        raise LedgerError('The contract is not active.', 'state')
    if type(fence) is not int or fence < 0:
        raise LedgerError('Invalid attempt number.', 'fence', 400)
    last = c.attempts[-1] if c.attempts else None
    if last and last['fence'] == fence:
        return last
    if last and last['fence'] > fence:
        raise LedgerError('This attempt is older than the current one.', 'stale_fence')
    if last and last['state'] == 'running':
        raise LedgerError('The previous attempt has not been confirmed stopped.', 'attempt_open')
    row = {'fence': fence, 'node': pseudonym(c, node_id), 'state': 'running', 'started': time.time()}
    c.attempts = [*c.attempts, row]
    return row


def end_attempt(c, fence, state):
    """Exactly one terminal state per attempt; repeating a report, or sending a different one later, changes nothing."""
    if state not in ('succeeded', 'failed', 'cancelled', 'interrupted', 'lost'):
        raise LedgerError('Unknown terminal state.', 'attempt', 400)
    rows = [dict(a) for a in c.attempts]
    row = next((a for a in rows if a['fence'] == fence), None)
    if row is None:
        raise LedgerError('Unknown attempt.', 'fence')
    if row['state'] == 'running':
        row.update(state=state, ended=time.time())
        c.attempts = rows
    return row


def record(db, c, event):
    """Store one evidence record and decide it. Returns the stored row (the first one, for a repeated delivery).

    event: fence, seq, start, end, signed, output_ok, checks ('passed' | 'failed' | 'waiting'), attribution
    ('exclusive' | 'unknown'), and the optional commitments inputs, output, observed_from, observed_to, proof."""
    if c.state != 'active':
        raise LedgerError('The contract is not active.', 'state')
    fence, seq, start, end = (event.get(k) for k in ('fence', 'seq', 'start', 'end'))
    if any(type(v) is not int for v in (fence, seq, start, end)) or min(fence, seq) < 0 or not 0 <= start < end <= 1_000_000:
        raise LedgerError('Invalid unit range or sequence.', 'range', 400)
    body = digest(event)
    mine = select(WorkEvidence).where(WorkEvidence.contract_id == c.id, WorkEvidence.fence == fence)
    again = db.scalar(mine.where(WorkEvidence.seq == seq))
    if again:
        if again.body_digest != body:
            raise LedgerError('A different record already exists at this sequence number.', 'conflict')
        return again
    attempt = c.attempts[-1] if c.attempts else None
    if attempt is None or attempt['fence'] != fence:
        raise LedgerError('This record belongs to an attempt that is no longer current.', 'stale_fence')
    last = db.scalar(mine.order_by(WorkEvidence.seq.desc()).limit(1))
    if seq != (last.seq + 1 if last else 0):
        raise LedgerError('A progress record is missing before this one.', 'gap')
    if last and start < last.end:
        raise LedgerError('The work counter went backwards inside one attempt.', 'backwards')
    disposition, reason = judge(c.tariff, event)
    row = WorkEvidence(id=uid(), org_id=c.org_id, project_id=c.project_id, contract_id=c.id, workload_id=c.workload_id, fence=fence, seq=seq,
                       node=attempt['node'], tariff_digest=c.tariff_digest, start=start, end=end, body=event, body_digest=body,
                       disposition=disposition, reason=reason, accepted_units=0, at=time.time())
    db.add(row)
    db.flush()
    if disposition == 'accepted':
        _accept(db, c, row)
    return row


def judge(t, event):
    """Reject, defer or accept one record, strictest reason first. Pure: it reads no totals and no money."""
    if event['end'] > t['maximum']:
        return 'rejected', 'over_cap'
    if event.get('signed') is not True:
        return 'rejected', 'bad_signature'
    if event.get('output_ok') is False or event.get('checks') == 'failed':
        return 'rejected', 'bad_output'
    if event.get('output_ok') is not True or event.get('checks') != 'passed':
        return 'deferred', 'awaiting_check'
    if event.get('attribution') != 'exclusive':
        return 'deferred', 'unknown_attribution'
    return 'accepted', 'accepted'


def _accept(db, c, row):
    taken = set(db.scalars(select(WorkUnit.unit).where(WorkUnit.contract_id == c.id, WorkUnit.unit >= row.start, WorkUnit.unit < row.end)))
    fresh = [u for u in range(row.start, row.end) if u not in taken]
    db.add_all(WorkUnit(contract_id=c.id, unit=u, evidence_id=row.id, state='accepted') for u in fresh)
    row.accepted_units = len(fresh)
    if not fresh:
        row.reason = 'duplicate'
    db.flush()


def _independent(c, actor):
    if actor.id in (c.buyer_member_id, c.producer_member_id):
        raise LedgerError('A party to the contract cannot decide about its own work.', 'duties', 403)


def _note(note):
    text = (note or '').strip()
    if not text:
        raise LedgerError('Write the reason for this decision.', 'note', 400)
    return text[:400]


def review(db, actor, contract_id, evidence_id, accept, note):
    """A person who is not a party decides deferred units before the contract closes."""
    c = get(db, actor.org_id, contract_id)
    _independent(c, actor)
    row = db.scalar(select(WorkEvidence).where(WorkEvidence.id == evidence_id, WorkEvidence.contract_id == c.id))
    if not row:
        raise LedgerError('Evidence record not found.', 'not_found', 404)
    if c.state != 'active' or row.disposition != 'deferred':
        raise LedgerError('Only deferred evidence on an active contract can be reviewed.', 'state')
    row.review = {'by': actor.id, 'at': time.time(), 'note': _note(note), 'from': row.reason}
    row.disposition, row.reason = ('accepted', 'review_accept') if accept else ('rejected', 'review_reject')
    if accept:
        _accept(db, c, row)
    db.flush()
    return row


def waiting(db, c):
    return bool(db.scalar(select(WorkEvidence.id).where(WorkEvidence.contract_id == c.id, WorkEvidence.disposition == 'deferred').limit(1)))


def close(db, org_id, contract_id, actor_id=None, outcome='completed'):
    """Charge the accepted units and release the rest of the hold, once. Safe to repeat after a crash."""
    c = get(db, org_id, contract_id)
    if c.state in ('closed', 'disputed'):
        return c
    if outcome not in ('completed', 'cancelled', 'failed'):
        raise LedgerError('Unknown outcome.', 'outcome', 400)
    if c.attempts and c.attempts[-1]['state'] == 'running':
        raise LedgerError('The current attempt is still running. Stop it before closing.', 'attempt_open')
    if waiting(db, c):
        raise LedgerError('Some evidence still waits for review.', 'review_open')
    n = counts(db, c)['accepted']
    units = n if c.tariff['partial'] or n == c.tariff['maximum'] else 0
    _move(c, 'close' if outcome == 'completed' else 'cancel')
    c.outcome, c.settled_units, c.closed_at = outcome, units, time.time()
    buyer, provider, platform = accounts(c)
    b, p, f = split(c.tariff, units)
    if c.namespace == 'canary':
        canary_settle(db, c, -b, p)
    else:
        post(db, c.org_id, c.namespace, 'close', f'close:{c.id}',
             [(buyer, b, -ceiling(c.tariff)), (provider, p, 0), (platform, f, 0)], c.id, actor_id=actor_id)
    db.flush()
    return c


def _settled(c):
    if c.state != 'closed' or not c.settled_units or c.namespace != 'sandbox':
        raise LedgerError('Only a settled sandbox contract can be refunded or disputed here.', 'state')


def _units(db, c, units):
    ids = sorted(set(units))
    if not ids or any(type(u) is not int for u in ids):
        raise LedgerError('Name the units, for example 0 to 4.', 'units', 400)
    rows = list(db.scalars(select(WorkUnit).where(WorkUnit.contract_id == c.id, WorkUnit.unit.in_(ids)).order_by(WorkUnit.unit)))
    if len(rows) != len(ids):
        raise LedgerError('Some of those units were never accepted.', 'units', 400)
    return [r for r in rows if r.state == 'accepted']


def _shift(db, c, rows, state, event, kind, key, actor, **note):
    """Change unit states and post exactly the difference between the old and the new expected position."""
    closed = db.scalar(select(WorkPosting.tx).where(WorkPosting.key == f'close:{c.id}:0'))
    before = _expected(db, c)
    for r in rows:
        r.state = state
    _move(c, event, units=len(rows), by=actor.id, **note)
    db.flush()
    after, zero = _expected(db, c), (0, 0)
    legs = [(k, after.get(k, zero)[0] - before.get(k, zero)[0], after.get(k, zero)[1] - before.get(k, zero)[1])
            for k in sorted(set(before) | set(after)) if after.get(k, zero) != before.get(k, zero)]
    post(db, c.org_id, c.namespace, kind, key, legs or [(accounts(c)[0], 0, 0)], c.id, links={'reverses': closed, 'units': len(rows), **note}, actor_id=actor.id)
    return c


def refund(db, actor, contract_id, units, reason=''):
    """Give back named units with a reversal linked to the close. Repeating a refund changes nothing."""
    c = get(db, actor.org_id, contract_id)
    _settled(c)
    if actor.id == c.buyer_member_id:
        raise LedgerError('The buyer can open a dispute. The provider or a reviewer grants a refund.', 'party', 403)
    if c.closed_at + c.tariff['refund']['window_days'] * 86400 < time.time():
        raise LedgerError('The agreed refund window has passed.', 'refund_window')
    rows = _units(db, c, units)
    if not rows:
        return c
    return _shift(db, c, rows, 'refunded', 'refund', 'reversal', f'refund:{c.id}:{len(c.trace)}', actor, reason=(reason or '')[:200])


def dispute(db, actor, contract_id, units, reason):
    """Freeze the provider and platform share of the questioned units until someone independent decides."""
    c = get(db, actor.org_id, contract_id)
    if actor.id not in (c.buyer_member_id, c.producer_member_id):
        raise LedgerError('Only a party to the contract can dispute it.', 'party', 403)
    _settled(c)
    rows = _units(db, c, units)
    if not rows:
        raise LedgerError('Those units are already refunded.', 'units')
    return _shift(db, c, rows, 'disputed', 'dispute', 'freeze', f'freeze:{c.id}:{len(c.trace)}', actor, reason=_note(reason))


def resolve(db, actor, contract_id, uphold, note):
    """Uphold (refund the buyer) or dismiss (release the frozen share). Never decided by a party to the contract."""
    c = get(db, actor.org_id, contract_id)
    _independent(c, actor)
    if c.state != 'disputed':
        raise LedgerError('This contract has no open dispute.', 'state')
    rows = list(db.scalars(select(WorkUnit).where(WorkUnit.contract_id == c.id, WorkUnit.state == 'disputed')))
    return _shift(db, c, rows, 'refunded' if uphold else 'accepted', 'uphold' if uphold else 'dismiss', 'reversal' if uphold else 'unfreeze',
                  f'resolve:{c.id}:{len(c.trace)}', actor, reason=_note(note))


def cancel(db, actor, contract_id):
    """Withdraw before both have signed, or stop an active contract and settle what was already accepted."""
    c = get(db, actor.org_id, contract_id)
    if c.state == 'proposed':
        _move(c, 'cancel')
        return c
    if c.state == 'active' and c.workload_id:
        w = db.get(Workload, c.workload_id)
        if w and w.status not in FINAL:
            raise LedgerError('Cancel the job first, so its machine confirms that the work has stopped.', 'attempt_open')
        ingest(db, c)
    if c.state == 'active' and c.attempts and c.attempts[-1]['state'] == 'running':
        end_attempt(c, c.attempts[-1]['fence'], 'cancelled')
    return close(db, actor.org_id, contract_id, actor.id, 'cancelled')


# ---------------------------------------------------------------- evidence from a workload

def ingest(db, c, report=None):
    """Turn a bound workload's stored, agent-signed result into evidence. Idempotent.

    `report` is the workload's verification report. Simulated work may settle in the sandbox as a labelled exercise;
    `propose` keeps it out of the canary ledger."""
    w = db.get(Workload, c.workload_id) if c.workload_id else None
    if not w or c.state != 'active' or not w.started_at:
        return []
    if not (c.attempts and c.attempts[-1]['fence'] == w.fence):
        if c.attempts and c.attempts[-1]['state'] == 'running':  # the server has fenced the earlier attempt off
            end_attempt(c, c.attempts[-1]['fence'], 'interrupted')
        begin_attempt(c, w.fence, w.placement[0]['node_id'] if w.placement else None)
    if w.status not in FINAL or c.attempts[-1]['state'] != 'running':
        return []
    result, report, rows = w.verification.get('result') or {}, report or {}, []
    if w.provenance == 'simulated':
        done = c.tariff['maximum'] if w.status == 'succeeded' else int(c.tariff['maximum'] * ((w.progress or {}).get('fraction') or 0))
        facts = dict(signed=True, output_ok=True, checks='passed', attribution='exclusive', proof='simulated exercise, no physical proof')
    else:
        done, process = result.get('rows'), report.get('process') or {}
        replay = w.verification.get('reexecution', {}).get('status')
        facts = dict(signed=w.verification.get('receipts_ok') is True and (report.get('receipts') or {}).get('ok') is True,
                     output_ok=True if result.get('output_sha256') and (result.get('manifest') or {}).get('inputs') else None,
                     checks='failed' if report.get('verdict') == 'failed' or replay == 'mismatch' else 'passed' if report.get('verdict') == 'verified' else 'waiting',
                     attribution='exclusive' if process.get('status') == 'ok' and process.get('shared_gpu') is False else 'unknown',
                     proof='agent-signed receipt chain')
    if type(done) is int and done > 0:
        commitments = dict(inputs=(result.get('manifest') or {}).get('inputs'), output=result.get('output_sha256'),
                           observed_from=w.started_at, observed_to=w.finished_at)
        for i, (start, end, bad) in enumerate(runs(done, result.get('rejected_rows') or [])):
            rows.append(record(db, c, dict(facts, fence=w.fence, seq=i, start=start, end=end, output_ok=False if bad else facts['output_ok'], **commitments)))
    end_attempt(c, w.fence, {'succeeded': 'succeeded', 'cancelled': 'cancelled', 'failed': 'failed'}.get(w.status, 'interrupted'))
    db.flush()
    return rows


def runs(total, rejected):
    """Contiguous [start, end, rejected] runs covering 0..total."""
    bad, out = {r for r in rejected if type(r) is int and 0 <= r < total}, []
    for u in range(total):
        if out and out[-1][2] == (u in bad):
            out[-1][1] = u + 1
        else:
            out.append([u, u + 1, u in bad])
    return out


def recover(db, org_id, report_for=None):
    """After a restart: settle contracts whose workload ended while nobody was looking. Returns the ids closed.
    A contract with evidence waiting for review stays open, and its hold stays visible."""
    out = []
    for c in list(db.scalars(select(WorkContract).where(WorkContract.org_id == org_id, WorkContract.state == 'active', WorkContract.workload_id.is_not(None)))):
        w = db.get(Workload, c.workload_id)
        if not w or w.status not in FINAL:
            continue
        ingest(db, c, report_for(db, w) if report_for else None)
        if not waiting(db, c):
            close(db, org_id, c.id, outcome={'succeeded': 'completed', 'cancelled': 'cancelled'}.get(w.status, 'failed'))
            out.append(c.id)
    return out


# ---------------------------------------------------------------- production gate

APPROVALS = ('finance', 'owner')


def readiness(db, org_id, project_id):
    """Everything that must be true before work pricing may touch a wallet. Shut by default."""
    from . import metering, settings
    cfg = settings.get(db, org_id, 'work_billing')
    sandbox, wallets = reconcile(db, org_id, 'sandbox'), metering.reconcile(db, org_id)
    closed = db.scalar(select(func.count()).select_from(WorkContract).where(
        WorkContract.org_id == org_id, WorkContract.project_id == project_id, WorkContract.namespace == 'sandbox', WorkContract.state == 'closed')) or 0
    approvals, named = cfg.get('approvals') or {}, project_id in (cfg.get('canary_projects') or [])
    enabled = cfg.get('enabled') is True
    rows = [
        ('switch', enabled, 'an administrator enabled work pricing' if enabled else 'an administrator has not enabled it'),
        ('canary', named, 'this project is a named canary' if named else 'this project is not a named canary'),
        ('rehearsal', closed >= 1 and sandbox['ok'], f'{closed} sandbox contracts closed by this project, journal {"balanced" if sandbox["ok"] else "has problems"}'),
        ('wallets', wallets['ok'], 'the wallet ledger reconciles' if wallets['ok'] else 'the wallet ledger does not reconcile'),
        *((f'{who} approval', bool(approvals.get(who)), f'{who} approval recorded' if approvals.get(who) else f'{who} approval is missing') for who in APPROVALS),
        ('separate people', len({(approvals.get(a) or {}).get('by') for a in APPROVALS} - {None}) == 2, 'finance and owner approval need two different people'),
    ]
    return {'open': all(ok for _, ok, _ in rows), 'checks': [dict(name=n, ok=ok, detail=d) for n, ok, d in rows], 'sandbox': sandbox, 'wallets': wallets}


def approve(db, actor, role):
    from . import settings
    if role not in APPROVALS:
        raise LedgerError('Approve as finance or owner.', 'approval', 400)
    approvals = settings.get(db, actor.org_id, 'work_billing').get('approvals') or {}
    if any(v and v.get('by') == actor.id for k, v in approvals.items() if k != role):
        raise LedgerError('Finance and owner approval must come from two different people.', 'duties', 403)
    return settings.put(db, actor, 'work_billing', {'approvals': {role: {'by': actor.id, 'at': time.time()}}})


def canary_contract(db, workload_id):
    """The signed production contract of a workload, if any. Its time is metered but not charged: one tariff per job."""
    return db.scalar(select(WorkContract).where(WorkContract.workload_id == workload_id, WorkContract.namespace == 'canary',
                                                WorkContract.state.in_(('active', 'closed'))))


def canary_settle(db, c, buyer_mc, provider_mc):
    """Post a production close into the whole-cent wallets. The sub-cent remainder stays on this contract, unposted."""
    from .. import credits as wallets
    from . import metering
    w = db.get(Workload, c.workload_id)
    cents = buyer_mc // 1000
    node = db.get(Node, w.placement[0]['node_id']) if w.placement else None
    provider = min(provider_mc // 1000, cents) if node else 0
    c.settlement = {'charged_cents': cents, 'provider_cents': provider, 'platform_cents': cents - provider, 'carry_mc': buyer_mc - cents * 1000}
    ref = dict(ref_type='workload', ref_id=w.id)
    if cents:
        wallets.post(db, metering.project_wallet(db, w.org_id, w.project_id, lock=True), 'charge', -cents, f'pcharge:{w.id}:work',
                     note=f'{c.settled_units} accepted units', **ref)
    if provider:
        wallets.post(db, metering.producer_wallet(db, node), 'payout', provider, f'ppayout:{w.id}:work', note='Accepted work', **ref)
    if cents - provider:
        wallets.post(db, wallets.wallet(db, w.org_id, None, lock=True), 'payout', cents - provider, f'pfee:{w.id}:work', note='Platform share', **ref)
    w.charged_cents = cents
    metering.release_hold(db, w)


# ---------------------------------------------------------------- views

def cr(mc):
    return f'{mc / CREDIT:.5f}'.rstrip('0').rstrip('.') if mc % 1000 else f'{mc / CREDIT:.2f}'


def explain(db, c):
    """One sentence per decision, built only from stored values."""
    t, n, unit = c.tariff, counts(db, c), c.tariff['unit'] + 's'
    out = [f'Up to {t["maximum"]} {unit} at {cr(t["price_mc"])} credits each' + (f' plus a fee of {cr(t["fee_mc"])}' if t['fee_mc'] else '')
           + f', so at most {cr(ceiling(t))} credits can be charged.']
    if c.state == 'proposed':
        missing = [p for p in ('buyer', 'provider') if not any(s['party'] == p for s in c.signatures)]
        out.append(f'Nothing is held yet. Waiting for the {" and the ".join(missing)} to sign.')
    tally, covered = {}, set()
    for e in db.scalars(select(WorkEvidence).where(WorkEvidence.contract_id == c.id).order_by(WorkEvidence.at)):
        size = e.accepted_units if e.disposition == 'accepted' and e.reason != 'duplicate' else e.end - e.start
        tally[e.disposition, e.reason] = tally.get((e.disposition, e.reason), 0) + size
        covered.update(range(e.start, min(e.end, t['maximum'])))
    for (what, why), size in tally.items():
        out.append(f'{size} {unit} {"repeated" if why == "duplicate" else what}. {REASONS[why]}')
    if c.state in ('closed', 'disputed'):
        b, p, f = split(t, c.settled_units)
        never = t['maximum'] - len(covered)
        if never:
            out.append(f'{never} {unit} were never produced and cost nothing.')
        if not t['partial'] and not c.settled_units and n['accepted']:
            out.append('This contract pays only for a complete batch, so the partial result is not charged.')
        out.append(f'Charged {cr(-b)} credits: {cr(p)} to the provider and {cr(f)} to the platform. Released {cr(ceiling(t) + b)}.')
        if n['refunded']:
            out.append(f'{n["refunded"]} {unit} refunded by a linked reversal. The original entries are unchanged.')
        if n['disputed']:
            out.append(f'{n["disputed"]} {unit} are disputed. The provider and platform shares for them are frozen until a reviewer decides.')
    if c.namespace == 'sandbox':
        out.append('Sandbox only. No project or producer wallet changed.')
    return out


def view(db, c, detail=False):
    n, settled = counts(db, c), c.state in ('closed', 'disputed')
    net = split(c.tariff, n['accepted'] + n['disputed'] if c.settled_units else 0)
    out = {'id': c.id, 'namespace': c.namespace, 'provenance': c.provenance, 'state': c.state, 'outcome': c.outcome, 'project_id': c.project_id,
           'workload_id': c.workload_id, 'agreement_id': c.agreement_id, 'buyer_member_id': c.buyer_member_id, 'producer_member_id': c.producer_member_id,
           'tariff': c.tariff, 'tariff_digest': c.tariff_digest, 'ceiling_mc': ceiling(c.tariff), 'hold': c.hold,
           'signatures': [{'party': s['party'], 'at': s['at'], 'method': s['method'], 'valid': attested(s, c.id, c.tariff_digest)} for s in c.signatures],
           'units': {**n, 'maximum': c.tariff['maximum'], 'settled': c.settled_units},
           'net_mc': {'project': net[0], 'producer': net[1], 'platform': net[2]} if settled else None,
           'released_mc': ceiling(c.tariff) + split(c.tariff, c.settled_units)[0] if settled else 0,
           'settlement': c.settlement, 'explanation': explain(db, c), 'created_at': c.created_at, 'closed_at': c.closed_at}
    if detail:
        out['attempts'], out['trace'] = c.attempts, c.trace
        out['evidence'] = [{'id': e.id, 'fence': e.fence, 'seq': e.seq, 'node': e.node, 'start': e.start, 'end': e.end, 'disposition': e.disposition,
                            'reason': e.reason, 'reason_text': REASONS[e.reason], 'accepted_units': e.accepted_units, 'digest': e.body_digest,
                            'proof': e.body.get('proof'), 'review': e.review, 'at': e.at}
                           for e in db.scalars(select(WorkEvidence).where(WorkEvidence.contract_id == c.id).order_by(WorkEvidence.fence, WorkEvidence.seq))]
        out['journal'] = [{'seq': p.seq, 'tx': p.tx, 'kind': p.kind, 'account': p.account.split(':')[0], 'amount_mc': p.amount_mc, 'held_mc': p.held_mc,
                           'links': p.links, 'at': p.at, 'digest': p.digest}
                          for p in db.scalars(select(WorkPosting).where(WorkPosting.contract_id == c.id).order_by(WorkPosting.seq))]
        out['balance'] = balance(db, c.org_id, accounts(c)[0], c.namespace)
    return out


# ---------------------------------------------------------------- old and new bills on the same evidence

def compare(jobs):
    """jobs: [{id, billable_mc, posted_cents}] from a frozen register. It reports the difference and never redistributes it."""
    billable, posted = sum(j['billable_mc'] for j in jobs), sum(j['posted_cents'] for j in jobs)
    expected = sum(j['billable_mc'] // 1000 for j in jobs)
    return {'jobs': len(jobs), 'billable_mc': billable, 'posted_cents': posted, 'unposted_mc': billable - posted * 1000,
            'recomputed_cents': expected, 'matches_rule': expected == posted, 'grouped_once_cents': billable // 1000,
            'note': f'Billing every job separately posted {posted} cents. One combined bill would have posted {billable // 1000}. '
                    'The old rule depends on how work is cut up; a price per accepted unit does not. The remainder is reported, not redistributed.'}


def grouping(seconds=120, window_mc=231, jobs=(1, 6, 12), boundary=(9.9, 10.0, 10.1)):
    """T02: the same seconds of work cut into different numbers of jobs, billed by the old and the new rule."""
    cases = []
    for n in jobs:
        windows = int(seconds / n // 10)
        cases.append({'jobs': n, 'seconds_each': seconds / n, 'windows_each': windows, 'legacy_mc': n * windows * window_mc,
                      'legacy_cents': n * (windows * window_mc // 1000), 'work_mc': seconds // 10 * window_mc})
    return {'cases': cases, 'boundary': [{'seconds': s, 'windows': int(s // 10), 'legacy_mc': int(s // 10) * window_mc} for s in boundary]}


def energy_split(board_j, jobs):
    """T26: one physical total per parent GPU. Without per-process counters the whole reading stays unattributed."""
    attributed = sum(j['energy_j'] for j in jobs if j.get('energy_j') is not None)
    if attributed > board_j + 1e-6:
        raise LedgerError('Attributed energy exceeds the board reading.', 'energy', 400)
    return {'board_j': board_j, 'attributed_j': attributed, 'unattributed_j': board_j - attributed, 'jobs': len(jobs),
            'method': 'per-process counters' if attributed else 'no per-process counters, so the board total is shown once'}
