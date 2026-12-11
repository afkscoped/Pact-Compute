"""Live feed for the console: platform changes published to the transactional outbox and read back as Server-Sent Events.

Publishing: the writers call `workload`, `alert` or `metered` inside the same write transaction as the change, so a
notice exists if and only if its change committed, and the outbox's sequence numbers give a total order (see
pact.outbox: writers serialise before sequence numbers are allocated).

Reading (`GET /api/v2/stream`): the same shape as the market notice stream (pact.market_api.events). Each poll is a
short read-only session; the cursor is the outbox sequence, resumable with Last-Event-ID; a connection lasts WINDOW
seconds and the browser reconnects. Notices carry only a topic, a kind and the id of something the reader may already
see; the console then refetches the scoped REST route, so the stream itself never carries tenant data. The reader's
session or API token is re-checked on every poll: a suspended, signed-out or revoked user is cut off.
"""
import json
import secrets
import threading
import time

from sqlalchemy import select

from .. import outbox
from ..db import Event, record
from . import identity
from .models import Node, ProjectMember

TOPICS = {'p_workload': 'workload', 'p_alert': 'alert', 'p_meter': 'meter'}
READ_ALL = ('admin', 'operator', 'auditor')
WINDOW = 24.0  # seconds per connection; EventSource reconnects with Last-Event-ID
PAUSE = 0.9
TELEMETRY_EVERY = 5.0
PAGE = 100
MAX_STREAMS = 3  # per member; a slot expires on its own if a stream never starts or never closes cleanly
SLOT_GRACE = 30.0


# ---------------------------------------------------------------- publishing (inside the caller's write transaction)

def workload(db, w, kind):
    if w.id is None:  # a workload added in this transaction gets its id at flush
        db.flush()
    record(db, w.org_id, 'p_workload', w.id, kind, project_id=w.project_id, member_id=w.member_id)


def alert(db, a):
    record(db, a.org_id, 'p_alert', a.check_id, a.kind, host=a.host, service=a.service, state=a.state)


def metered(db, w, intervals):
    record(db, w.org_id, 'p_meter', w.id, 'Metered', project_id=w.project_id, member_id=w.member_id, intervals=intervals)


# ---------------------------------------------------------------- who sees what (mirrors the REST routes' scoping)

def scope(db, principal):
    """None = the whole organisation (admin, operator, auditor); otherwise the ids this member may see."""
    if principal.role in READ_ALL:
        return None
    projects = set(db.scalars(select(ProjectMember.project_id).where(ProjectMember.member_id == principal.id)))
    nodes = set(db.scalars(select(Node.id).where(Node.org_id == principal.org_id, Node.owner_member_id == principal.id)))
    budgets = {f'budget/{p}' for p in projects} | {f'budget/{principal.id}'}
    return {'member': principal.id, 'projects': projects, 'nodes': nodes, 'budgets': budgets}


def visible(row, allowed):
    if allowed is None:
        return True
    d = row.details or {}
    if row.entity_type in ('p_workload', 'p_meter'):
        return d.get('member_id') == allowed['member'] or d.get('project_id') in allowed['projects']
    if row.entity_type == 'p_alert':
        return d.get('host') in allowed['nodes'] or d.get('service') in allowed['budgets']
    return False


def notice(row):
    return f'id: {row.seq}\nevent: {TOPICS[row.entity_type]}\ndata: {json.dumps({"kind": row.kind, "id": row.entity_id})}\n\n'


# ---------------------------------------------------------------- authentication, re-checked on every poll

def authenticate(db, raw_cookie=None, bearer=None):
    """Read-only: never touches last-seen times (a stream poll is not a sign of activity and must not write)."""
    if bearer and bearer.startswith('pact_'):
        return identity.token_principal(db, bearer, touch=False)
    return identity.session_principal(db, raw_cookie, touch=False) if raw_cookie else None


def still_signed_in(db, principal, raw_cookie=None, bearer=None):
    current = authenticate(db, raw_cookie, bearer)
    return current is not None and current.id == principal.id and current.org_id == principal.org_id and current.role == principal.role


def poll(db, principal, cursor, gaps, raw_cookie=None, bearer=None):
    """One short read: (still allowed?, new cursor, notices to send, more rows waiting?)."""
    if not still_signed_in(db, principal, raw_cookie, bearer):
        return False, cursor, [], False
    safe = outbox.horizon(db, cursor, gaps)
    if safe <= cursor:
        return True, cursor, [], False
    rows = list(db.scalars(select(Event).where(Event.seq > cursor, Event.seq <= safe, Event.org_id == principal.org_id,
                                               Event.entity_type.in_(list(TOPICS))).order_by(Event.seq).limit(PAGE)))
    allowed = scope(db, principal)
    # A full page may leave more rows below `safe`: advance only past what was read, and read again without pausing.
    full = len(rows) == PAGE
    return True, (rows[-1].seq if full else safe), [notice(r) for r in rows if visible(r, allowed)], full


# ---------------------------------------------------------------- concurrent streams per member

_slots: dict[str, dict[str, float]] = {}
_slots_lock = threading.Lock()


def acquire(member_id, now=None):
    now = now or time.monotonic()
    with _slots_lock:
        for member in list(_slots):
            _slots[member] = {k: t for k, t in _slots[member].items() if t > now}
            if not _slots[member]:
                del _slots[member]
        mine = _slots.setdefault(member_id, {})
        if len(mine) >= MAX_STREAMS:
            return None
        slot = secrets.token_hex(8)
        mine[slot] = now + WINDOW + SLOT_GRACE
        return slot


def release(member_id, slot):
    with _slots_lock:
        mine = _slots.get(member_id)
        if mine is not None:
            mine.pop(slot, None)
            if not mine:
                del _slots[member_id]
