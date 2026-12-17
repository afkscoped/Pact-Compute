"""Scheduling-cycle log: what each embedded scheduler cycle did (allocate, backfill, consolidate, reclaim, preempt,
wait) and why, with the numbers. Kept in memory per organisation (the last CAPACITY cycles), like the live telemetry
hub: it explains the recent past and is not an audit record (the audit chain and workload events are).

A cycle whose only actions are the same waits as the previous cycle is folded into it (repeats += 1), so a job that
waits for an hour does not push every other cycle out of the log.
"""
import threading
from collections import deque

CAPACITY = 80
_LOCK = threading.Lock()
_LOGS: dict[str, deque] = {}
_SEQ = {'n': 0}


def _wait_key(actions):
    return tuple(sorted((a['workload'], a.get('code')) for a in actions))


def record(org_id, at, actions, summary=None):
    if not actions:
        return None
    with _LOCK:
        log = _LOGS.setdefault(org_id, deque(maxlen=CAPACITY))
        if all(a['kind'] == 'wait' for a in actions) and log:
            last = log[-1]
            if all(a['kind'] == 'wait' for a in last['actions']) and _wait_key(last['actions']) == _wait_key(actions):
                last['repeats'] += 1
                last['last_at'] = at
                return last
        _SEQ['n'] += 1
        counts = {}
        for a in actions:
            counts[a['kind']] = counts.get(a['kind'], 0) + 1
        entry = {'cycle': _SEQ['n'], 'at': at, 'last_at': at, 'repeats': 1, 'counts': counts, 'summary': summary or {}, 'actions': list(actions)}
        log.append(entry)
        return entry


def recent(org_id, limit=30):
    with _LOCK:
        return list(reversed(list(_LOGS.get(org_id, ()))[-limit:]))


def clear(org_id=None):
    with _LOCK:
        if org_id is None:
            _LOGS.clear()
        else:
            _LOGS.pop(org_id, None)
