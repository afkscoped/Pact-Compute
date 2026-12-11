"""Sybil check (task R4): one physical GPU (NVIDIA UUID) claimed by several nodes or accounts.

The earliest claim keeps working; later claims are flagged as integrity findings and are kept out of scheduling and of
the pool capacity that grants are sized against. A claim in another organisation is reported without naming it."""
import os
import tempfile
import time
from pathlib import Path

state = tempfile.TemporaryDirectory(prefix='pact-platform-sybil-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')

from pact import security  # noqa: E402
from pact.db import Base, Organization, engine, session  # noqa: E402
from pact.platform import allocation, integrity, inventory  # noqa: E402
from pact.platform.models import Gpu, Node  # noqa: E402

ORG = security.ORG_ID


def setup_module():
    Base.metadata.create_all(engine)
    security.bootstrap()


def suffix():
    return str(time.time_ns() % 10 ** 9)


def add_node(db, org, node_id, uuid, created_at, pool='sybil', lifecycle='ready'):
    db.add(Node(id=node_id, org_id=org, name=node_id, kind='bridge', provenance='real', lifecycle=lifecycle, pool=pool,
                last_seen=time.time(), created_at=created_at))
    db.flush()
    db.add(Gpu(id=f'{node_id}:0', node_id=node_id, index=0, uuid=uuid, model='NVIDIA GeForce RTX 4050 Laptop GPU',
               catalog_id='rtx-4050-laptop', vram_mib=6144))
    db.flush()


def sybil_findings(org):
    with session() as db:
        report = integrity.scan(db, org, days=1, only={'sybil'})
    assert not report['errors']
    return report['findings']


def schedulable_ids(org):
    with session() as db:
        _, gpus, _, _, _ = allocation.build_state(db, org, time.time())
    return {g.id for g in gpus if g.schedulable}


def test_later_claim_of_the_same_gpu_is_flagged_and_blocked():
    s = suffix()
    uuid = f'GPU-{s}-same-org'
    first, second = f'first{s}', f'second{s}'
    now = time.time()
    with session(write=True) as db:
        add_node(db, ORG, first, uuid, now - 3600, pool=f'p{s}')
        add_node(db, ORG, second, uuid, now, pool=f'p{s}')
    ok = schedulable_ids(ORG)
    assert f'{first}:0' in ok and f'{second}:0' not in ok
    with session() as db:
        assert allocation.pool_capacity_units(db, ORG, f'p{s}') == 1.0
        views = {n['id']: n for n in inventory.fleet(db, ORG)}
    assert views[first]['gpus'][0]['sybil'] is None
    assert 'earlier' in views[second]['gpus'][0]['sybil']
    findings = [f for f in sybil_findings(ORG) if f['evidence']['uuid'] == uuid]
    by_node = {f['evidence']['node_id']: f for f in findings}
    assert by_node[second]['severity'] == 'critical' and by_node[second]['evidence']['blocked'] is True
    assert by_node[first]['severity'] == 'warning' and by_node[first]['evidence']['blocked'] is False
    assert by_node[first]['evidence']['same_org_nodes'] == [second]


def test_claim_in_another_organisation_is_reported_without_naming_it():
    s = suffix()
    uuid = f'GPU-{s}-cross-org'
    other = f'org{s}'
    with session(write=True) as db:
        db.add(Organization(id=other, name='Another lab'))
        db.flush()
        add_node(db, ORG, f'home{s}', uuid, time.time() - 60)
        add_node(db, other, f'away{s}', uuid, time.time())
    assert f'away{s}:0' not in schedulable_ids(other)
    assert f'home{s}:0' in schedulable_ids(ORG)
    mine = next(f for f in sybil_findings(ORG) if f['evidence']['uuid'] == uuid)
    assert mine['evidence']['other_org_claims'] == 1 and mine['evidence']['same_org_nodes'] == []
    text = repr(mine)
    assert other not in text and f'away{s}' not in text
    theirs = next(f for f in sybil_findings(other) if f['evidence']['uuid'] == uuid)
    assert theirs['severity'] == 'critical' and ORG not in repr(theirs) and f'home{s}' not in repr(theirs)


def test_unique_missing_and_retired_claims_raise_nothing():
    s = suffix()
    with session(write=True) as db:
        add_node(db, ORG, f'solo{s}', f'GPU-{s}-solo', time.time())
        add_node(db, ORG, f'nouuid-a{s}', None, time.time())
        add_node(db, ORG, f'nouuid-b{s}', None, time.time())
        add_node(db, ORG, f'old{s}', f'GPU-{s}-moved', time.time() - 600, lifecycle='retired')
        add_node(db, ORG, f'new{s}', f'GPU-{s}-moved', time.time())
    uuids = {f['evidence']['uuid'] for f in sybil_findings(ORG)}
    assert not {f'GPU-{s}-solo', f'GPU-{s}-moved', None} & uuids
    ok = schedulable_ids(ORG)
    assert {f'solo{s}:0', f'nouuid-a{s}:0', f'nouuid-b{s}:0', f'new{s}:0'} <= ok
