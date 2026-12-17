"""The platform controller loop: grants, scheduling, metering, budgets and monitoring on a timer.

Runs in a background thread of the API process (one per deployment; with several API replicas set
PACT_CONTROLLER=0 on all but one, or rely on the database write lock, which serialises cycles). Each cycle is one
write transaction per organisation, so a failure rolls back cleanly and is retried on the next cycle.
"""
import logging
import os
import sys
import threading
import time
import traceback

from sqlalchemy import select

from ..db import Organization, session
from . import allocation, monitoring
from .k8s import backend as kubernetes

LOG = logging.getLogger('pact.platform.controller')
INTERVAL = float(os.getenv('PACT_CONTROLLER_INTERVAL', '2'))
MONITOR_EVERY = 15.0
STATUS = {'running': False, 'cycles': 0, 'last_cycle_at': None, 'last_duration_ms': None, 'last_summary': None, 'last_error': None}
_stop = threading.Event()
_thread = None
_last_monitor = 0.0


def run_once(org_id=None, now=None):
    global _last_monitor
    now = now or time.time()
    started = time.perf_counter()
    summary = {}
    try:
        with session() as db:
            orgs = [org_id] if org_id else [o.id for o in db.scalars(select(Organization))]
        for org in orgs:
            cluster = kubernetes.observe(org, now)  # kubectl may take seconds: never while holding the write lock
            with session(write=True) as db:
                summary[org] = allocation.tick(db, org, now, cluster)
            if now - _last_monitor >= MONITOR_EVERY or org_id:
                with session(write=True) as db:
                    monitoring.tick(db, org, now)
        if now - _last_monitor >= MONITOR_EVERY:
            _last_monitor = now
        STATUS['last_error'] = None
    except Exception as error:  # keep the loop alive; report in /controller/status
        STATUS['last_error'] = f'{type(error).__name__}: {error}'
        LOG.error('controller cycle failed: %s', traceback.format_exc())
    STATUS['cycles'] += 1
    STATUS['last_cycle_at'] = now
    STATUS['last_duration_ms'] = round((time.perf_counter() - started) * 1000, 1)
    STATUS['last_summary'] = summary
    return {**STATUS}


def _loop():
    STATUS['running'] = True
    while not _stop.wait(INTERVAL):
        run_once()
    STATUS['running'] = False


def enabled():
    value = os.getenv('PACT_CONTROLLER')
    if value is not None:
        return value == '1'
    return 'pytest' not in sys.modules  # tests drive cycles explicitly


def start():
    global _thread
    if _thread and _thread.is_alive() or not enabled():
        return False
    _stop.clear()
    _thread = threading.Thread(target=_loop, name='pact-controller', daemon=True)
    _thread.start()
    return True


def stop():
    _stop.set()
    if _thread:
        _thread.join(timeout=5)
