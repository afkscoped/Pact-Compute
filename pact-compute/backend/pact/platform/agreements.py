"""Contract-grounded GPU agreements between producers (GPU owners) and consumers (projects).

This is the Phase-1 governance loop, now part of the platform:

    agreement text -> compiled clauses (each tied to its source sentence) -> agreement protocol automaton
    -> allocation (a time-bound grant plus agreement-scoped shield rules) -> clause-level compliance audit
    -> explanation in the agreement's own words

A producer publishes an Offer (pool, GPU profile, price per GPU-hour, availability window). A project member writes
the service agreement in plain English. Two deterministic grammars compile it: the Phase-1 contract compiler
(pact.policy: GPU count, memory, model, price, total charge, deadline) and the policy shield (pact.platform.shield:
runtime, GPUs per workload, quiet hours, temperature, reputation). A sentence neither grammar matches is rejected and
shown to the user; nothing is guessed. The producer accepts or declines the compiled terms; acceptance creates the
grant. The terms are pinned by a SHA-256 digest that every later protocol step must carry, and an independent trace
checker replays the agreement's event log against the protocol automaton.

Producers' price histories feed the Phase-1 pricing-automaton audit (pact.audit.analyze_offers), which learns each
producer's pricing behaviour as a small state machine and flags undercut-then-recover patterns that suggest tacit
price signalling.
"""
import hashlib
import json
import time
from collections import defaultdict

from sqlalchemy import select

from .. import audit as pricing
from .. import policy
from . import audit_chain, catalog, orgtree, settings, shield
from .allocation import FINAL as ENDED, AllocationError, create_grant, revoke_grant
from .models import Agreement, Gpu, Grant, MeterInterval, Node, Offer, Project, Workload

# Shield patterns an agreement may carry: they constrain only the workloads that run on the agreement's grant.
# The other shield patterns (per-role caps, pool pinning, borrowing) govern the whole organisation and stay with
# administrators.
SCOPED_PATTERNS = ('max_runtime', 'max_gpus_per_workload', 'quiet_hours', 'temperature_guard', 'reputation_floor')
# How each contract-compiler clause is enforced inside the platform.
ENFORCED_BY = {
    'gpu_count': 'grant',            # size of the grant
    'min_vram_mib': 'offer',         # checked against the offered pool before acceptance
    'gpu_model': 'offer',
    'max_rate_cents': 'offer',       # the offer's price must be within it; metering then charges the pinned price
    'max_charge_cents': 'budget',    # admission refuses work that would take the agreement past the cap
    'deadline_seconds': 'shield',    # becomes an agreement-scoped max_runtime monitor
    'report_required': 'audit',      # checked in the compliance audit (energy reported on metered time)
    'carbon_limit_g': 'recorded',    # recorded, not enforced by the platform yet
    'prefer_low_carbon': 'recorded',
    'grid_zone': 'recorded',
    'deadline_utc': 'recorded',
    'max_deferral_seconds': 'recorded',
}
FINAL = ('completed', 'breached', 'declined', 'cancelled')

# ---------------------------------------------------------------- the agreement protocol automaton

TRANSITIONS = {
    'initial': {'Drafted': 'drafted'},
    'drafted': {'Compiled': 'compiled'},
    'compiled': {'Accepted': 'accepted', 'Declined': 'declined', 'Cancelled': 'cancelled'},
    'accepted': {'Activated': 'active', 'Cancelled': 'cancelled'},
    'active': {'Completed': 'completed', 'Breached': 'breached', 'Cancelled': 'cancelled'},
    'completed': {}, 'breached': {}, 'declined': {}, 'cancelled': {},
}
LABELS = {'drafted': 'Agreement drafted', 'compiled': 'Clauses compiled, awaiting the producer', 'accepted': 'Accepted, grant scheduled',
          'active': 'Active: the grant is running', 'completed': 'Completed: every evaluable clause kept',
          'breached': 'Breached: at least one clause broken', 'declined': 'Declined by the producer', 'cancelled': 'Cancelled'}


def check_trace(trace):
    """Independent trace checker: replay the event log against TRANSITIONS and the pinned terms. It does not trust
    the stored state; the caller compares the replayed state with it."""
    state, digest, grant_id, last = 'initial', None, None, None
    steps, errors = [], []
    for item in trace:
        kind, at, details = item['kind'], item['at'], item.get('details', {})
        problems = []
        if last is not None and at < last:
            problems.append('event_time_reversed')
        last = at
        nxt = TRANSITIONS.get(state, {}).get(kind)
        if nxt is None:
            problems.append('unexpected_transition')
        if kind == 'Compiled':
            digest = details.get('terms_digest')
        elif kind in ('Accepted', 'Activated', 'Completed', 'Breached') and details.get('terms_digest') != digest:
            problems.append('terms_changed')
        if kind == 'Accepted':
            grant_id = details.get('grant_id')
        elif kind == 'Activated' and details.get('grant_id') != grant_id:
            problems.append('grant_mismatch')
        steps.append({'event': kind, 'at': at, 'from': state, 'to': nxt or state, 'errors': problems})
        errors += [f'{kind}: {p}' for p in problems]
        state = nxt or state
    return {'state': state, 'ok': not errors, 'errors': errors, 'steps': steps}


def _transition(agreement, kind, at, **details):
    nxt = TRANSITIONS[agreement.state].get(kind)
    if nxt is None:
        raise AllocationError(409, f'An agreement that is {agreement.state} cannot be {kind.lower()}.', 'agreement_state')
    last = agreement.trace[-1]['at'] if agreement.trace else at
    agreement.trace = agreement.trace + [{'kind': kind, 'at': max(at, last), 'details': {'terms_digest': agreement.terms_digest, **details}}]
    agreement.state = nxt


# ---------------------------------------------------------------- compiling the agreement text

def compile_text(source):
    """Compile agreement text into clauses. Returns (clauses, rejected). Each clause keeps its character span in the
    source so every enforcement decision and audit finding points back to the sentence that caused it."""
    rules, issues = policy.parse_local(source)
    clauses, rejected = [], []
    for item in issues:
        start, end = item['start'], item['end']
        text = source[start:end] if start is not None else ''
        if item['code'] != 'unsupported' or start is None:
            rejected.append({'text': text, 'start': start, 'end': end, 'reason': item['message']})
            continue
        try:
            rule = shield.compile_rule(text)
        except shield.RuleError:
            rejected.append({'text': text, 'start': start, 'end': end,
                             'reason': 'Matches neither the contract grammar nor a shield rule pattern. Rewrite it in a supported form.'})
            continue
        if rule.pattern not in SCOPED_PATTERNS:
            rejected.append({'text': text, 'start': start, 'end': end,
                             'reason': f'"{shield.PATTERNS[rule.pattern]["label"]}" governs the whole organisation; an administrator sets it under Rules.'})
            continue
        clauses.append({'engine': 'shield', 'kind': rule.pattern, 'params': rule.params, 'ltlf': rule.ltlf, 'enforced_by': 'shield',
                        'text': text, 'start': start, 'end': end})
    for rule in rules:
        clause = {'engine': 'contract', 'kind': rule.kind, 'value': rule.value, 'strict': rule.strict, 'enforced_by': ENFORCED_BY[rule.kind],
                  'text': source[rule.start:rule.end], 'start': rule.start, 'end': rule.end}
        if rule.kind == 'deadline_seconds':
            clause['pattern'], clause['params'] = 'max_runtime', {'kind': 'any', 'hours': rule.value / 3600}
            clause['ltlf'] = shield.PATTERNS['max_runtime']['ltlf'].format(**clause['params'])
        clauses.append(clause)
    for item in policy.verify(source, rules):
        if item['code'] != 'empty':
            start, end = item['start'], item['end']
            rejected.append({'text': source[start:end] if start is not None else '', 'start': start, 'end': end, 'reason': item['message']})
    seen = set()
    for clause in sorted((c for c in clauses if c['engine'] == 'shield'), key=lambda c: c['start']):
        if clause['kind'] in seen:
            rejected.append({'text': clause['text'], 'start': clause['start'], 'end': clause['end'],
                             'reason': f'Combine duplicate {clause["kind"]} clauses into one.'})
        seen.add(clause['kind'])
    clauses.sort(key=lambda c: c['start'])
    for i, clause in enumerate(clauses, 1):
        clause['id'] = f'c{i}'
    if not clauses:
        rejected.append({'text': '', 'start': None, 'end': None, 'reason': 'Add at least one supported clause.'})
    rejected.sort(key=lambda r: (r['start'] is None, r['start'] or 0))
    return clauses, rejected


def _contract(clauses):
    return {c['kind']: c for c in clauses if c['engine'] == 'contract'}


def _pool_gpus(db, org_id, pool):
    return list(db.scalars(select(Gpu).join(Node, Node.id == Gpu.node_id).where(Node.org_id == org_id, Node.pool == pool)))


def offer_rules(terms):
    """The limits an owner writes into an offer's terms, read with the agreement compiler: "All workloads must finish
    within 4 hours." caps each booking's length and "Jobs must use 1 GPU." caps the GPUs per booking. Other sentences
    stay as plain terms (listed under `ignored`); nothing is guessed."""
    if not (terms or '').strip():
        return {'max_hours': None, 'max_gpus': None, 'understood': [], 'ignored': []}
    clauses, rejected = compile_text(terms)
    c = _contract(clauses)
    return {'max_hours': c['deadline_seconds']['value'] / 3600 if 'deadline_seconds' in c else None,
            'max_gpus': int(c['gpu_count']['value']) if 'gpu_count' in c else None,
            'understood': [x['text'] for x in clauses if x['kind'] in ('deadline_seconds', 'gpu_count')],
            'ignored': [r['text'] for r in rejected if r['text']]}


HOLDING = ('accepted', 'active')
WAITING = ('compiled',)  # proposed, awaiting the owner: first come, first served for the same GPUs and hours


def bookings(db, offer, starts, ends, exclude=None, states=HOLDING):
    """Agreements on this offer in `states` whose window overlaps [starts, ends): the offer's GPUs they hold (accepted or
    running) or ask for (awaiting the owner, when `states` includes WAITING)."""
    rows = db.scalars(select(Agreement).where(Agreement.offer_id == offer.id, Agreement.state.in_(states)))
    return [a for a in rows if a.id != exclude and a.terms['starts_at'] < ends and a.terms['ends_at'] > starts]


def evaluate(db, offer, clauses, hours, starts_at=None, count=1, now=None, exclude=None, project_id=None, waiting=False):
    """Check compiled clauses against the offer. Returns (terms, checks); every check names the clause it comes from.
    With `waiting` (a new proposal), agreements still awaiting the owner count as taken too, so two proposals never
    ask for the same GPUs and hours; with `project_id`, a project's second agreement for overlapping hours is refused."""
    now = now or time.time()
    contract = _contract(clauses)
    count = int(contract['gpu_count']['value']) if 'gpu_count' in contract else int(count)
    units = catalog.profile_units(None, offer.profile) * count
    starts = max(starts_at or now, offer.available_from, now)
    ends = starts + hours * 3600
    checks = []

    def check(clause, ok, message, warning=False):
        checks.append({'clause': clause['id'] if clause else None, 'ok': bool(ok), 'warning': warning and bool(ok), 'message': message})

    check(None, offer.status == 'open', 'The offer is open.' if offer.status == 'open' else f'The offer is {offer.status}.')
    check(contract.get('gpu_count'), count <= offer.max_count,
          f'{count} x {offer.profile} requested; the offer allows up to {offer.max_count}.')
    check(None, ends <= offer.available_until + 1e-6,
          f'Window {hours:g} h from {time.strftime("%d %b %H:%M", time.localtime(starts))}; the offer is available until '
          f'{time.strftime("%d %b %H:%M", time.localtime(offer.available_until))}.')
    rules = offer_rules(offer.terms)
    if rules['max_hours'] is not None:
        check(None, hours <= rules['max_hours'] + 1e-9, f'The owner allows at most {rules["max_hours"]:g} h per booking '
              f'("{rules["understood"][0] if rules["understood"] else "offer terms"}"); you asked for {hours:g} h.')
    if rules['max_gpus'] is not None:
        check(None, count <= rules['max_gpus'], f'The owner allows at most {rules["max_gpus"]} GPU(s) per booking; you asked for {count}.')
    held = bookings(db, offer, starts, ends, exclude, HOLDING + WAITING if waiting else HOLDING)
    mine = [a for a in held if project_id and a.project_id == project_id]
    if mine:
        a = mine[0]
        check(None, False, f'Your project already has an agreement on this offer for these hours ({a.id[:8]}, '
              f'{"awaiting the owner" if a.state in WAITING else a.state}, until '
              f'{time.strftime("%d %b %H:%M", time.localtime(a.terms["ends_at"]))}). Open it, or cancel it before proposing again.')
    held = [a for a in held if a not in mine]
    taken = sum(int(a.terms.get('count', 1)) for a in held)
    if held:
        who = '; '.join(f'project {db.get(Project, a.project_id).slug if db.get(Project, a.project_id) else "?"}'
                        f'{" (awaiting the owner)" if a.state in WAITING else ""} until '
                        f'{time.strftime("%d %b %H:%M", time.localtime(a.terms["ends_at"]))}' for a in held)
        check(None, taken + count <= offer.max_count, f'{taken} of the offer\'s {offer.max_count} GPU(s) are already booked in this '
              f'window ({who}); {max(0, offer.max_count - taken)} left, you asked for {count}. Pick a later start or fewer GPUs.')
    if 'max_rate_cents' in contract:
        c = contract['max_rate_cents']
        ok = offer.rate_cents_hour < c['value'] if c['strict'] else offer.rate_cents_hour <= c['value']
        check(c, ok, f'Offer price {offer.rate_cents_hour / 100:.2f} credits per GPU-hour against a maximum of {c["value"] / 100:.2f}.')
    gpus = _pool_gpus(db, offer.org_id, offer.pool)
    if 'min_vram_mib' in contract:
        c = contract['min_vram_mib']
        fit = [g for g in gpus if g.vram_mib * catalog.profile_units(None, offer.profile) >= c['value'] * 0.95]
        check(c, len(fit) >= count, f'{len(fit)} GPU(s) in pool {offer.pool} have at least {c["value"]} MiB per {offer.profile} slot; {count} needed.')
    if 'gpu_model' in contract:
        c = contract['gpu_model']
        want = str(c['value']).lower()
        fit = [g for g in gpus if want in (g.model or '').lower() or want == (g.catalog_id or '').lower()]
        check(c, len(fit) >= count, f'{len(fit)} GPU(s) in pool {offer.pool} match model "{c["value"]}"; {count} needed.')
    expected = int(round(offer.rate_cents_hour * units * hours))
    budget = None
    if 'max_charge_cents' in contract:
        c = contract['max_charge_cents']
        budget = int(c['value'])
        check(c, True, f'The full window would cost at most {expected / 100:.2f} credits; admission stops new work at the '
                       f'{budget / 100:.2f}-credit cap.' if expected > budget else
                       f'The full window costs at most {expected / 100:.2f} credits, within the {budget / 100:.2f}-credit cap.',
              warning=expected > budget)
    for clause in clauses:
        limit = clause.get('params', {}).get('hours') if clause.get('pattern', clause['kind']) == 'max_runtime' else None
        if limit and rules['max_hours'] is not None and limit > rules['max_hours'] + 1e-9:
            check(clause, False, f'"{clause["text"]}" lets a job run {limit:g} h, but the owner allows at most '
                                 f'{rules["max_hours"]:g} h per booking. Write at most {rules["max_hours"]:g} hours.')
        elif limit and limit > hours + 1e-9:
            check(clause, False, f'"{clause["text"]}" lets a job run {limit:g} h, longer than the {hours:g} h you are booking. '
                                 f'Write at most {hours:g} hours, or book more hours.')
        if clause['enforced_by'] == 'recorded':
            check(clause, True, f'"{clause["text"]}" is recorded in the agreement but the platform does not enforce it yet.', warning=True)
    terms = {'offer_id': offer.id, 'pool': offer.pool, 'profile': offer.profile, 'count': count, 'gpu_units': units,
             'rate_cents_hour': offer.rate_cents_hour, 'starts_at': starts, 'ends_at': ends, 'hours': hours,
             'budget_cents': budget, 'expected_cents': expected}
    return terms, checks


def digest(source, clauses, terms):
    body = {'source': source, 'clauses': [{k: c.get(k) for k in ('kind', 'value', 'strict', 'params', 'start', 'end')} for c in clauses],
            'terms': {k: terms[k] for k in sorted(terms) if k != 'starts_at'}}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


# ---------------------------------------------------------------- offers (producers)

def create_offer(db, actor, pool, profile, max_count, rate_cents_hour, hours, starts_at=None, terms='', now=None):
    now = now or time.time()
    nodes = list(db.scalars(select(Node).where(Node.org_id == actor.org_id, Node.pool == pool)))
    if not nodes:
        raise AllocationError(400, f'Pool {pool} has no enrolled machines.')
    if actor.role != 'admin' and any(n.owner_member_id != actor.id for n in nodes):
        raise AllocationError(403, 'You can offer only a pool whose machines are all yours.', 'not_owner')
    try:
        catalog.profile_units(None, profile)
    except ValueError as error:
        raise AllocationError(400, str(error)) from error
    if not 1 <= max_count <= 64:
        raise AllocationError(400, 'Count must be between 1 and 64.')
    if rate_cents_hour < 1:
        raise AllocationError(400, 'The price must be at least 0.01 credits per GPU-hour.')
    start = max(starts_at or now, now)
    offer = Offer(org_id=actor.org_id, producer_member_id=actor.id, pool=pool, profile=profile, max_count=max_count,
                  rate_cents_hour=rate_cents_hour, available_from=start, available_until=start + hours * 3600, terms=terms,
                  status='open', prices=[{'at': now, 'rate_cents_hour': rate_cents_hour}], created_at=now)
    db.add(offer)
    db.flush()
    audit_chain.append(db, actor.org_id, actor, 'offer.publish', 'offer', offer.id, pool=pool, profile=profile, max_count=max_count,
                       rate_cents_hour=rate_cents_hour, available_until=offer.available_until)
    return offer


def offer_or_404(db, actor, offer_id, manage=False):
    offer = db.get(Offer, offer_id)
    if not offer or offer.org_id != actor.org_id:
        raise AllocationError(404, 'Offer not found.')
    if manage and actor.role != 'admin' and offer.producer_member_id != actor.id:
        raise AllocationError(403, 'Only the producer who published this offer can change it.')
    return offer


def reprice(db, actor, offer_id, rate_cents_hour, now=None):
    """A new price applies to agreements compiled from now on; accepted agreements keep the price they pinned."""
    now = now or time.time()
    offer = offer_or_404(db, actor, offer_id, manage=True)
    if offer.status != 'open':
        raise AllocationError(409, 'The offer is withdrawn.')
    if rate_cents_hour < 1:
        raise AllocationError(400, 'The price must be at least 0.01 credits per GPU-hour.')
    offer.rate_cents_hour = rate_cents_hour
    offer.prices = offer.prices + [{'at': max(now, offer.prices[-1]['at'] if offer.prices else now), 'rate_cents_hour': rate_cents_hour}]
    audit_chain.append(db, actor.org_id, actor, 'offer.reprice', 'offer', offer.id, rate_cents_hour=rate_cents_hour)
    return offer


def withdraw(db, actor, offer_id):
    offer = offer_or_404(db, actor, offer_id, manage=True)
    offer.status = 'withdrawn'
    audit_chain.append(db, actor.org_id, actor, 'offer.withdraw', 'offer', offer.id)
    return offer


def offer_view(db, offer):
    return {'id': offer.id, 'producer_member_id': offer.producer_member_id, 'producer': _username(db, offer.producer_member_id),
            'pool': offer.pool, 'profile': offer.profile, 'max_count': offer.max_count, 'rate_credits_hour': offer.rate_cents_hour / 100,
            'available_from': offer.available_from, 'available_until': offer.available_until, 'terms': offer.terms, 'status': offer.status,
            'gpus': len(_pool_gpus(db, offer.org_id, offer.pool)), 'price_changes': len(offer.prices), 'created_at': offer.created_at,
            'rules': offer_rules(offer.terms),
            'booked': [{'project': (db.get(Project, a.project_id).slug if db.get(Project, a.project_id) else None), 'count': a.terms.get('count', 1),
                        'starts_at': a.terms['starts_at'], 'ends_at': a.terms['ends_at']}
                       for a in bookings(db, offer, time.time(), offer.available_until)]}


def _username(db, member_id):
    from ..db import Member
    member = db.get(Member, member_id) if member_id else None
    return member.username if member else None


# ---------------------------------------------------------------- agreements (consumers propose, producers accept)

def preview(db, actor, offer_id, text, hours, starts_at=None, count=1, now=None, project_id=None):
    """Dry run: compile the text and check it against the offer as a new proposal would be. Nothing is written."""
    offer = offer_or_404(db, actor, offer_id)
    clauses, rejected = compile_text(text)
    terms, checks = evaluate(db, offer, clauses, hours, starts_at, count, now, project_id=project_id, waiting=True)
    return {'clauses': clauses, 'rejected': rejected, 'checks': checks, 'terms': terms,
            'ok': not rejected and all(c['ok'] for c in checks)}


def propose(db, actor, offer_id, project_id, text, hours, starts_at=None, count=1, now=None):
    now = now or time.time()
    project = db.get(Project, project_id)
    if not project or project.org_id != actor.org_id:
        raise AllocationError(404, 'Project not found.')
    if actor.role != 'admin' and orgtree.membership(db, actor.id, project.id) not in ('lead', 'member'):
        raise AllocationError(403, 'You can propose agreements only for your own projects.', 'not_member')
    db.scalar(select(Offer).where(Offer.id == offer_id).with_for_update())  # one proposal at a time per offer (PostgreSQL)
    result = preview(db, actor, offer_id, text, hours, starts_at, count, now, project_id=project.id)
    if result['rejected']:
        raise AllocationError(400, f'{len(result["rejected"])} sentence(s) could not be compiled. Nothing was guessed; rewrite them in a supported form.',
                              'agreement_rejected', {'rejected': result['rejected'], 'clauses': result['clauses']})
    failed = [c for c in result['checks'] if not c['ok']]
    if failed:
        raise AllocationError(409, 'The offer cannot satisfy this agreement: ' + ' '.join(c['message'] for c in failed),
                              'agreement_unsatisfiable', {'checks': result['checks']})
    offer = db.get(Offer, offer_id)
    terms, clauses = result['terms'], result['clauses']
    pinned = digest(text, clauses, terms)
    agreement = Agreement(org_id=actor.org_id, offer_id=offer.id, project_id=project.id, consumer_member_id=actor.id,
                          producer_member_id=offer.producer_member_id, source=text, clauses=clauses, terms=terms, terms_digest=pinned,
                          state='initial', trace=[], created_at=now)
    db.add(agreement)
    db.flush()
    _transition(agreement, 'Drafted', now, by=actor.username, source_sha256=hashlib.sha256(text.encode()).hexdigest())
    _transition(agreement, 'Compiled', now, clauses=len(clauses), checks=result['checks'])
    audit_chain.append(db, actor.org_id, actor, 'agreement.propose', 'agreement', agreement.id, offer_id=offer.id, project=project.slug,
                       terms_digest=pinned, clauses=len(clauses))
    return agreement


def agreement_or_404(db, actor, agreement_id):
    a = db.get(Agreement, agreement_id)
    if not a or a.org_id != actor.org_id:
        raise AllocationError(404, 'Agreement not found.')
    if actor.role in ('admin', 'operator', 'auditor') or actor.id in (a.consumer_member_id, a.producer_member_id):
        return a
    if orgtree.membership(db, actor.id, a.project_id) is not None:
        return a
    raise AllocationError(404, 'Agreement not found.')


def _producer_side(actor, a):
    if actor.role != 'admin' and actor.id != a.producer_member_id:
        raise AllocationError(403, 'Only the producer of the offer can do this.')


def accept(db, actor, agreement_id, now=None):
    now = now or time.time()
    a = agreement_or_404(db, actor, agreement_id)
    _producer_side(actor, a)
    if a.state != 'compiled':
        raise AllocationError(409, f'An agreement that is {a.state} cannot be accepted.', 'agreement_state')
    offer = db.get(Offer, a.offer_id)
    if not offer or offer.status != 'open':
        raise AllocationError(409, 'The offer has been withdrawn.')
    t = a.terms
    if t['ends_at'] <= now:
        raise AllocationError(409, 'The agreement window has already passed.')
    _, checks = evaluate(db, offer, a.clauses, t['hours'], t['starts_at'], t['count'], now, exclude=a.id)
    failed = [c['message'] for c in checks if not c['ok'] and c['clause'] is None and 'already booked' in c['message']]
    if failed:  # another agreement was accepted first for the same GPUs and hours
        raise AllocationError(409, failed[0], 'offer_booked')
    grant = create_grant(db, actor, a.project_id, t['pool'], t['profile'], t['count'], max(t['starts_at'], now), t['ends_at'],
                         budget_cents=t.get('budget_cents'), reason=f'Agreement {a.id[:8]} on offer {offer.id[:8]}', now=now)
    a.grant_id = grant.id
    _transition(a, 'Accepted', now, by=actor.username, grant_id=grant.id)
    if grant.status == 'active':
        _transition(a, 'Activated', now, grant_id=grant.id)
    audit_chain.append(db, actor.org_id, actor, 'agreement.accept', 'agreement', a.id, grant_id=grant.id, terms_digest=a.terms_digest)
    db.flush()
    for other in bookings(db, offer, t['starts_at'], t['ends_at'], a.id, WAITING):  # proposals these GPUs no longer fit
        _, rest = evaluate(db, offer, other.clauses, other.terms['hours'], other.terms['starts_at'], other.terms['count'], now, exclude=other.id)
        if any(not c['ok'] and 'already booked' in c['message'] for c in rest):
            _transition(other, 'Declined', now, by=actor.username, reason=f'The GPUs were booked by agreement {a.id[:8]} for these hours.')
            audit_chain.append(db, actor.org_id, actor, 'agreement.decline', 'agreement', other.id, reason='booked by ' + a.id[:8])
    return a


def decline(db, actor, agreement_id, reason='', now=None):
    a = agreement_or_404(db, actor, agreement_id)
    _producer_side(actor, a)
    _transition(a, 'Declined', now or time.time(), by=actor.username, reason=reason)
    audit_chain.append(db, actor.org_id, actor, 'agreement.decline', 'agreement', a.id, reason=reason)
    return a


def cancel(db, actor, agreement_id, reason='', now=None):
    now = now or time.time()
    a = agreement_or_404(db, actor, agreement_id)
    party = actor.id in (a.consumer_member_id, a.producer_member_id) or orgtree.membership(db, actor.id, a.project_id) in ('lead', 'member')
    if actor.role != 'admin' and not party:
        raise AllocationError(403, 'Only the parties or an administrator can cancel an agreement.')
    if a.state in FINAL:
        raise AllocationError(409, f'The agreement is already {a.state}.', 'agreement_state')
    grant = db.get(Grant, a.grant_id) if a.grant_id else None
    if grant and grant.status in ('scheduled', 'active'):
        revoke_grant(db, actor, grant.id, f'Agreement {a.id[:8]} cancelled. {reason}'.strip())
    a.findings = audit(db, a, now)
    _transition(a, 'Cancelled', now, by=actor.username, reason=reason)
    audit_chain.append(db, actor.org_id, actor, 'agreement.cancel', 'agreement', a.id, reason=reason)
    return a


def refresh(db, a, now=None):
    """Advance an agreement along the time-driven edges of the automaton: Activated when its grant starts, then
    Completed or Breached (decided by the compliance audit) when the window ends."""
    now = now or time.time()
    if a.state == 'accepted' and now >= a.terms['starts_at']:
        _transition(a, 'Activated', a.terms['starts_at'], grant_id=a.grant_id)
    if a.state == 'active' and now >= a.terms['ends_at']:
        a.findings = audit(db, a, now)
        verdict = 'Breached' if a.findings['verdict'] == 'breached' else 'Completed'
        _transition(a, verdict, a.terms['ends_at'], broken=[f['clause'] for f in a.findings['findings'] if f['status'] == 'broken'])
        audit_chain.append(db, a.org_id, 'controller', f'agreement.{verdict.lower()}', 'agreement', a.id, terms_digest=a.terms_digest)
    return a


def tick(db, org_id, now=None):
    for a in db.scalars(select(Agreement).where(Agreement.org_id == org_id, Agreement.state.in_(('accepted', 'active')))):
        refresh(db, a, now)


# ---------------------------------------------------------------- enforcement hooks used by allocation and metering

def _for_grant(db, grant_id):
    if not grant_id:
        return None
    a = db.scalar(select(Agreement).where(Agreement.grant_id == grant_id))
    return a if a and a.state in ('accepted', 'active') else None


def rules_for_grant(db, grant_id):
    """Shield rules compiled from the agreement behind this grant. They apply only to work on that grant."""
    a = _for_grant(db, grant_id)
    if not a:
        return []
    return [shield.Rule(f'agreement:{a.id}:{c["id"]}', c.get('pattern', c['kind']), c['params'], c['text'])
            for c in a.clauses if c['enforced_by'] == 'shield']


def admit_budget(db, grant_id, hold_cents):
    """The agreement's total-charge clause: refuse new work whose hold would take the agreement past its cap."""
    a = _for_grant(db, grant_id)
    cap = a.terms.get('budget_cents') if a else None
    if cap is None:
        return
    # A finished job's hold went back to the wallet; only its charge still counts.
    committed = sum(w.charged_cents + (0 if w.status in ENDED else w.hold_cents) for w in db.scalars(select(Workload).where(Workload.grant_id == grant_id)))
    if committed + hold_cents > cap:
        clause = next((c for c in a.clauses if c['kind'] == 'max_charge_cents'), {})
        raise AllocationError(409, f'Agreement clause "{clause.get("text", "total charge")}": {committed / 100:.2f} credits are already committed and '
                                   f'this workload holds {hold_cents / 100:.2f} more, above the {cap / 100:.2f}-credit cap.',
                              'agreement_budget', {'agreement_id': a.id, 'clause': clause.get('id'), 'committed_cents': committed, 'cap_cents': cap})


def agreed_rate(db, grant_id):
    """The price per GPU-hour pinned by the agreement behind this grant, or None."""
    if not grant_id:
        return None
    terms = db.scalar(select(Agreement.terms).where(Agreement.grant_id == grant_id))
    return terms.get('rate_cents_hour') if terms else None


# ---------------------------------------------------------------- clause-level compliance audit

def _units(w):
    return sum(p.get('units', 1) for p in w.placement) if w.placement else \
        catalog.profile_units(None, w.spec.get('profile', 'whole')) * w.spec.get('count', 1)


def audit(db, a, now=None):
    """Evaluate every clause against what actually ran on the agreement's grant: kept, broken, not yet evaluable
    (nothing relevant has happened) or not evaluable (the platform does not observe it). Each finding quotes the
    clause's own sentence and lists the workloads that are its evidence."""
    now = now or time.time()
    work = list(db.scalars(select(Workload).where(Workload.grant_id == a.grant_id))) if a.grant_id else []
    ids = [w.id for w in work]
    intervals = list(db.scalars(select(MeterInterval).where(MeterInterval.workload_id.in_(ids)))) if ids else []
    started = [w for w in work if w.started_at]
    gpus = {}
    for w in work:
        for p in w.placement:
            gpus.setdefault(p['gpu_id'], db.get(Gpu, p['gpu_id']))
    findings = []

    def add(clause, status, observed, expected, note, evidence=()):
        findings.append({'clause': clause['id'], 'text': clause['text'], 'span': [clause['start'], clause['end']], 'kind': clause['kind'],
                         'enforced_by': clause['enforced_by'], 'status': status, 'observed': observed, 'expected': expected,
                         'note': note, 'evidence': list(evidence)[:20]})

    for c in a.clauses:
        kind, pattern = c['kind'], c.get('pattern', c['kind'])
        params = c.get('params', {})
        if kind == 'gpu_count':
            peak = defaultdict(float)
            for iv in intervals:
                peak[round(iv.start)] += iv.gpu_units
            top = max(peak.values(), default=None)
            limit = a.terms['gpu_units']
            add(c, 'not_yet' if top is None else ('kept' if top <= limit + 1e-9 else 'broken'), top, limit,
                'Peak GPU units held at once by work on this agreement.', ids)
        elif kind == 'max_rate_cents':
            rates = [iv.rate_cents_hour / iv.gpu_units for iv in intervals if iv.gpu_units > 0]
            top = max(rates, default=None)
            ok = top is not None and (top < c['value'] if c['strict'] else top <= c['value'] + 1e-6)
            add(c, 'not_yet' if top is None else ('kept' if ok else 'broken'), None if top is None else round(top / 100, 4),
                c['value'] / 100, 'Highest metered price per GPU-hour, in credits.', ids)
        elif kind == 'max_charge_cents':
            charged = sum(w.charged_cents for w in work)
            ok = charged < c['value'] if c['strict'] else charged <= c['value']
            add(c, 'not_yet' if not started else ('kept' if ok else 'broken'), charged / 100, c['value'] / 100,
                'Credits charged to the project for work on this agreement.', ids)
        elif pattern == 'max_runtime':
            limit = params['hours'] * 3600
            over = [w.id for w in started if _applies(w.kind, params['kind']) and ((w.finished_at or now) - w.started_at) > limit + 60]
            done = [w for w in started if w.finished_at]
            longest = max(((w.finished_at or now) - w.started_at for w in started), default=None)
            add(c, 'broken' if over else ('kept' if done else 'not_yet'), None if longest is None else round(longest / 3600, 3),
                params['hours'], 'Longest workload runtime in hours (one metering interval of grace).', over or [w.id for w in done])
        elif pattern == 'max_gpus_per_workload':
            biggest = max((_units(w) for w in work if w.placement), default=None)
            over = [w.id for w in work if w.placement and _units(w) > params['units'] + 1e-9]
            add(c, 'broken' if over else ('kept' if biggest is not None else 'not_yet'), biggest, params['units'],
                'Largest number of GPU units one workload held.', over or ids)
        elif pattern == 'quiet_hours':
            bad = [w.id for w in started if _applies(w.kind, params['kind'])
                   and shield._in_window(time.localtime(w.started_at).tm_hour, params['start_hour'], params['end_hour'])]
            add(c, 'broken' if bad else ('kept' if started else 'not_yet'), len(bad), 0, 'Workloads that started inside the quiet hours.', bad or ids)
        elif kind == 'min_vram_mib':
            small = [g.id for g in gpus.values() if g and g.vram_mib and g.vram_mib * catalog.profile_units(None, a.terms['profile']) < c['value'] * 0.95]
            add(c, 'broken' if small else ('kept' if gpus else 'not_yet'), min((g.vram_mib for g in gpus.values() if g), default=None), c['value'],
                'Smallest GPU memory (MiB) that work on this agreement was placed on.', small or list(gpus))
        elif kind == 'gpu_model':
            want = str(c['value']).lower()
            other = [g.id for g in gpus.values() if g and want not in (g.model or '').lower() and want != (g.catalog_id or '').lower()]
            add(c, 'broken' if other else ('kept' if gpus else 'not_yet'), sorted({g.model for g in gpus.values() if g}), c['value'],
                'GPU models that work on this agreement was placed on.', other or list(gpus))
        elif kind == 'report_required':
            reported = [iv for iv in intervals if iv.energy_j > 0]
            add(c, 'not_yet' if not intervals else ('kept' if len(reported) == len(intervals) else 'broken'),
                f'{len(reported)}/{len(intervals)}', 'all', 'Metered intervals with GPU energy reported by the node agent.', ids)
        elif pattern in ('temperature_guard', 'reputation_floor'):
            add(c, 'not_evaluable', None, params, 'Checked by the shield before every placement on this agreement; '
                'temperatures and reputations at placement time are not stored for a later audit.')
        else:
            add(c, 'not_evaluable', None, c.get('value'), 'Recorded in the agreement; the platform does not observe it yet.')
    billed = sum(iv.end - iv.start for iv in intervals)
    verified = sum(iv.end - iv.start for iv in intervals if iv.status == 'verified')
    statuses = {f['status'] for f in findings}
    verdict = 'breached' if 'broken' in statuses else ('compliant' if 'kept' in statuses and 'not_yet' not in statuses else 'pending')
    words = {'kept': 'kept', 'broken': 'BROKEN', 'not_yet': 'not yet evaluable', 'not_evaluable': 'not evaluable'}
    explanation = [f'Clause {f["clause"]} "{f["text"]}" was {words[f["status"]]}: {f["note"]} Observed {f["observed"]}, agreed {f["expected"]}.'
                   for f in findings]
    explanation.append(f'Verification: {verified / 3600:.3f} of {billed / 3600:.3f} metered GPU-hours passed verification; '
                       'only verified time is charged.' if intervals else 'Verification: no metered time yet.')
    return {'generated_at': now, 'verdict': verdict, 'findings': findings, 'workloads': len(work),
            'verified_share': round(verified / billed, 4) if billed else None, 'explanation': explanation}


def _applies(kind, wanted):
    return wanted == 'any' or kind == wanted


def agreement_view(db, a, detail=False):
    project = db.get(Project, a.project_id)
    replay = check_trace(a.trace)
    view = {'id': a.id, 'offer_id': a.offer_id, 'project_id': a.project_id, 'project': project.slug if project else None,
            'consumer': _username(db, a.consumer_member_id), 'producer': _username(db, a.producer_member_id),
            'state': a.state, 'state_label': LABELS.get(a.state, a.state), 'grant_id': a.grant_id, 'terms': a.terms,
            'terms_digest': a.terms_digest, 'clauses': len(a.clauses), 'created_at': a.created_at,
            'verdict': (a.findings or {}).get('verdict'),
            'protocol_ok': replay['ok'] and replay['state'] == a.state}
    if detail:
        view.update({'source': a.source, 'clauses': a.clauses, 'trace': a.trace,
                     'protocol': {**replay, 'stored_state': a.state, 'transitions': TRANSITIONS}, 'findings': a.findings})
    return view


# ---------------------------------------------------------------- pricing-automaton audit (Phase-1 behaviour auditor)

def pricing_audit(db, org_id, since=0.0):
    """Learn each producer's pricing behaviour per pool as a small transducer (pact.audit.learned_transducer) from the
    offers' price histories, and flag producers who repeatedly cut right after a rival's undercut and then raise
    again (a tacit price-signalling motif). Rounds are the moments any producer in the pool changed a price; the
    reference cost is the organisation's reference GPU-hour rate. Pool scarcity is not modelled here (pressure 0)."""
    cost = settings.get(db, org_id, 'rate_card')['cents_per_reference_gpu_hour']
    pools = defaultdict(list)
    for offer in db.scalars(select(Offer).where(Offer.org_id == org_id)):
        for p in offer.prices:
            if p['at'] >= since:
                pools[offer.pool].append((p['at'], offer.producer_member_id, p['rate_cents_hour']))
    out = []
    for pool, changes in sorted(pools.items()):
        changes.sort()
        current, rounds = {}, []
        for i, (_, producer, rate) in enumerate(changes):
            current[producer] = rate
            rounds.append({'round': i, 'pressure': 0.0, 'offers': [{'provider': who, 'price': price, 'cost': cost} for who, price in current.items()]})
        for row in pricing.analyze_offers(rounds):
            out.append({'pool': pool, 'producer_member_id': row['provider'], 'producer': _username(db, row['provider']),
                        'rivals': len(current) - 1, 'price_changes': sum(1 for c in changes if c[1] == row['provider']), **row})
    return out


def price_signalling(db, org_id, since):
    """Integrity-lab detector over pricing_audit."""
    from .integrity import finding
    return [finding('price_signalling', 'warning', f'member {r["producer_member_id"]}',
                    f'Pool {r["pool"]}: {r["summary"]} ({len(r["motifs"])} undercut-response motifs in {r["exposures"]} exposures).',
                    producer_member_id=r['producer_member_id'], pool=r['pool'], motifs=r['motifs'], states=r['states'],
                    heldout_accuracy=r['heldout_accuracy'])
            for r in pricing_audit(db, org_id, since) if r['status'] == 'review']
