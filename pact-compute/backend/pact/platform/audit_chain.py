"""Hash-chained audit log. Every administrative change appends an entry whose hash covers the previous hash, so an
edited or deleted entry breaks the chain from that point on. `verify` recomputes the chain."""
import hashlib
import json
import time

from sqlalchemy import func, select

from .models import AuditEntry

GENESIS = '0' * 64


def _digest(entry_fields, prev_hash):
    canonical = json.dumps({**entry_fields, 'prev_hash': prev_hash}, sort_keys=True, separators=(',', ':'), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _fields(e):
    return {'seq': e.seq, 'org_id': e.org_id, 'actor_id': e.actor_id, 'actor': e.actor, 'action': e.action,
            'target_type': e.target_type, 'target_id': e.target_id, 'details': e.details, 'at': round(e.at, 6)}


def append(db, org_id, actor, action, target_type, target_id, **details):
    """`actor` is a Principal, a Member, or a plain string for system actions. Call inside a write session."""
    last = db.scalar(select(AuditEntry).order_by(AuditEntry.seq.desc()).limit(1).with_for_update())
    seq = (last.seq + 1) if last else 1
    prev = last.hash if last else GENESIS
    actor_id = getattr(actor, 'id', None)
    actor_name = getattr(actor, 'username', None) or str(actor)
    entry = AuditEntry(seq=seq, org_id=org_id, actor_id=actor_id, actor=actor_name, action=action,
                       target_type=target_type, target_id=str(target_id), details=details, at=round(time.time(), 6), prev_hash=prev)
    entry.hash = _digest(_fields(entry), prev)
    db.add(entry)
    db.flush()
    return entry


def verify(db):
    prev, count = GENESIS, 0
    for entry in db.scalars(select(AuditEntry).order_by(AuditEntry.seq)):
        count += 1
        if entry.prev_hash != prev:
            return {'ok': False, 'entries': count, 'broken_at': entry.seq, 'reason': 'previous hash does not match'}
        if _digest(_fields(entry), prev) != entry.hash:
            return {'ok': False, 'entries': count, 'broken_at': entry.seq, 'reason': 'entry content was changed'}
        prev = entry.hash
    return {'ok': True, 'entries': count, 'head': prev}


def recent(db, org_id, limit=100, target_type=None, target_id=None):
    stmt = select(AuditEntry).where(AuditEntry.org_id == org_id)
    if target_type:
        stmt = stmt.where(AuditEntry.target_type == target_type)
    if target_id:
        stmt = stmt.where(AuditEntry.target_id == target_id)
    return [{'seq': e.seq, 'at': e.at, 'actor': e.actor, 'action': e.action, 'target_type': e.target_type,
             'target_id': e.target_id, 'details': e.details, 'hash': e.hash[:16]}
            for e in db.scalars(stmt.order_by(AuditEntry.seq.desc()).limit(limit))]


def count(db):
    return db.scalar(select(func.count()).select_from(AuditEntry))
