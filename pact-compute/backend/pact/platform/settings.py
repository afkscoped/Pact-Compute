"""Per-organisation platform settings with defaults (rate card, cluster backend, security, monitoring)."""
import copy

from sqlalchemy import select

from . import audit_chain
from .models import Setting

DEFAULTS = {
    'rate_card': {
        'cents_per_reference_gpu_hour': 100,  # 1 credit = 1 hour of the reference GPU (RTX 3060 Laptop)
        'class_multiplier': {'batch': 0.8, 'train': 1.0, 'distributed': 1.0, 'interactive': 1.2, 'inference': 1.3},
        'borrowed_multiplier': 0.6,  # over-quota, preemptible capacity is cheaper
        'energy_cents_per_kwh': 0,
        'producer_share': 1.0,  # share of each charge paid to the node owner (rest stays in the platform treasury)
        'default_hold_hours': 1.0,
    },
    'cluster': {
        'backend': 'embedded',  # embedded | kubernetes
        'strategy': 'binpack',
        'min_runtime_s': 120,
        'preempt_grace_s': 30,
        'node_lost_grace_s': 45,
        'checkpoint_minutes': 10,
        'kube_context': None,
        'namespace_prefix': 'pact-',
        'kubernetes_pools': [],  # pools scheduled by KAI on the cluster; all other pools use the embedded scheduler
        'image': 'pact-workloads:latest',
        'server_url': None,
    },
    'security': {'admin_mfa_required': False, 'session_hours': 8},
    'monitoring': {'idle_warn_minutes': 15, 'idle_crit_minutes': 45, 'idle_reclaim': False, 'temp_warn': 83, 'temp_crit': 90,
                   'webhook_url': None},
    'verification': {'challenge_every_s': 900, 'challenge_rows': 8, 'reexecution_base_rate': 0.05, 'charge_unverified': False},
    # Price per accepted unit in the real wallets. Stays off until work_ledger.readiness passes every check.
    'work_billing': {'enabled': False, 'canary_projects': [], 'approvals': {'finance': None, 'owner': None}},
    # Carbon = metered GPU energy x PUE x grid intensity. The default intensity is an approximate global average and is
    # labelled as such in every report; set your own grid's figure (and source) here.
    'energy': {'grid_g_per_kwh': 475.0, 'grid_source': 'approximate global average; set your grid figure', 'pue': 1.0},
}


def get(db, org_id, key):
    row = db.scalar(select(Setting).where(Setting.org_id == org_id, Setting.key == key))
    value = copy.deepcopy(DEFAULTS.get(key, {}))
    if row:
        _merge(value, row.value)
    return value


def _merge(base, override):
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v


def put(db, actor, key, value):
    if key not in DEFAULTS:
        raise KeyError(key)
    row = db.scalar(select(Setting).where(Setting.org_id == actor.org_id, Setting.key == key))
    before = row.value if row else {}
    if row:
        merged = copy.deepcopy(row.value)
        _merge(merged, value)
        row.value = merged
    else:
        db.add(Setting(org_id=actor.org_id, key=key, value=value))
    audit_chain.append(db, actor.org_id, actor, f'settings.{key}', 'settings', key, before=before, change=value)
    return get(db, actor.org_id, key)
