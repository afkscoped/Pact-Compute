"""Live collusion watch on the platform: sessions of the seeded campus market (campus/live.py), the real producers' offer
stream, and the Integrity finding an alert opens.

A watch is a small in-process object owned by the person who started it (other people, even in the same organisation,
get 404). The page advances it a few simulated hours per request, so the speed control is just how many hours a
request asks for and how often it polls. Sessions are capped and expire when idle; they are simulations, so losing one
on a restart loses nothing.

When the detector confirms a reward-and-punishment pair, the watch appends one entry to the organisation's hash-chained
audit log (action `integrity.collusion_alert`) with the evidence. The Integrity scan turns those entries into findings
(`collusion_watch`) for an admin or auditor to review. Nothing is punished automatically, and the evidence says the
producers were simulated agents.
"""
import secrets
import threading
import time
from collections import defaultdict

from sqlalchemy import select

from . import audit_chain
from .models import AuditEntry, Offer

ACTION = 'integrity.collusion_alert'
IDLE_S = 30 * 60
PER_PERSON = 3
TOTAL = 32

_lock = threading.Lock()
_watches = {}   # id -> {'watch', 'owner', 'org', 'at'}


class NotFound(Exception):
    pass


def _prune(now):
    for key in [k for k, v in _watches.items() if now - v['at'] > IDLE_S]:
        _watches.pop(key, None)


def start(p, cast, seed, demand, shield):
    from ..campus import live
    watch = live.Watch(cast, seed=seed, demand_mode=demand, shield=shield)
    now = time.time()
    with _lock:
        _prune(now)
        mine = sorted((v['at'], k) for k, v in _watches.items() if v['owner'] == p.id)
        for _, key in mine[:max(0, len(mine) - PER_PERSON + 1)]:
            _watches.pop(key, None)
        if len(_watches) >= TOTAL:
            _watches.pop(min(_watches, key=lambda k: _watches[k]['at']))
        key = 'cw_' + secrets.token_hex(8)
        _watches[key] = {'watch': watch, 'owner': p.id, 'org': p.org_id, 'at': now, 'lock': threading.Lock()}
    return key, watch


def get(p, key):
    with _lock:
        entry = _watches.get(key)
        if not entry or entry['owner'] != p.id or entry['org'] != p.org_id:
            raise NotFound()
        entry['at'] = time.time()
        return entry


def open_findings(db, p, key, watch):
    """Write one audit entry per new alert; returns how many were opened."""
    opened = 0
    for alert in watch.alerts:
        if alert.get('finding'):
            continue
        entry = audit_chain.append(db, p.org_id, p, ACTION, 'collusion_watch', key, pair=alert['pair'], hour=alert['t'],
                                   evidence=alert['evidence'])
        alert['finding'] = entry.seq
        opened += 1
    return opened


def findings(db, org_id, since):
    """Integrity detector: the alerts the live watch opened in this window."""
    from .integrity import finding
    out = []
    for e in db.scalars(select(AuditEntry).where(AuditEntry.org_id == org_id, AuditEntry.action == ACTION, AuditEntry.at >= since)
                        .order_by(AuditEntry.seq.desc()).limit(50)):
        d = e.details or {}
        evidence = d.get('evidence') or {}
        producers = evidence.get('producers') or []
        scores = ', '.join(f'{x.get("producer")} {x.get("motif_score")}' for x in producers)
        out.append(finding('collusion_watch', 'warning', f'producers {" and ".join(d.get("pair") or [])} (simulated)',
                           f'Live collusion watch, hour {d.get("hour")}: each producer cut its price in response to the other\'s probe '
                           f'undercut and stayed down after the rival was back (automaton motif score {scores}). Simulated agents, seed '
                           f'{evidence.get("seed")}; review before any action.',
                           audit_seq=e.seq, opened_by=e.actor, watch=e.target_id, **evidence))
    return out


def offer_stream(db, org_id, since):
    """The real producers' price changes per pool, oldest first, as rounds the page can replay, plus the platform's
    passive price-signalling audit of the same offers (agreements.pricing_audit)."""
    from .agreements import _username, pricing_audit
    pools = defaultdict(list)
    names = {}
    for offer in db.scalars(select(Offer).where(Offer.org_id == org_id)):
        for price in offer.prices or []:
            if price['at'] >= since:
                pools[offer.pool].append((price['at'], offer.producer_member_id, price['rate_cents_hour']))
        if offer.producer_member_id not in names:
            names[offer.producer_member_id] = _username(db, offer.producer_member_id) or 'producer'
    audit = defaultdict(list)
    for row in pricing_audit(db, org_id, since):
        audit[row['pool']].append({'producer': row['producer'], 'status': row['status'], 'exposures': row['exposures'],
                                   'responses': len(row['motifs']), 'matched_controls': row['matched_controls'],
                                   'states': row['states'], 'summary': row['summary']})
    out = []
    for pool, changes in sorted(pools.items()):
        changes.sort()
        current, rounds = {}, []
        for at, producer, cents in changes:
            current[names[producer]] = round(cents / 100, 2)
            rounds.append({'at': at, 'changed': names[producer], 'prices': dict(current)})
        out.append({'pool': pool, 'producers': sorted({names[c[1]] for c in changes}), 'rounds': rounds[-500:], 'audit': audit.get(pool, [])})
    return out
