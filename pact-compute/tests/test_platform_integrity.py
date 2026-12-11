"""Integrity detectors: the behaviour automaton (pure) and the money/allocation scans over a database."""
import os
import random
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-platform-integrity-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')

from sqlalchemy import select  # noqa: E402

from pact import security  # noqa: E402
from pact.db import Base, Member, engine, session  # noqa: E402
from pact.platform import identity, integrity, orgtree  # noqa: E402
from pact.platform.models import MeterInterval, Node, Queue, Workload  # noqa: E402

ORG = security.ORG_ID


def node_trace(gaming, seed, minutes=60):
    """Allocated the whole time; a challenge every ~3 minutes. Honest: busy throughout. Gaming: idle except on challenges."""
    rng = random.Random(seed)
    samples, challenges, t = [], [], 0.0
    while t < minutes * 60:
        if rng.random() < 10 / 180:
            challenges.append(t)
        challenged = challenges and challenges[-1] == t
        util = (95 if challenged else rng.uniform(0, 4)) if gaming else rng.uniform(80, 99)
        samples.append((t, util, True))
        t += 10
    return samples, challenges


@pytest.mark.parametrize('gaming', [True, False])
def test_behaviour_automaton_separates_gaming_from_honest(gaming):
    samples, challenges = node_trace(gaming, seed=3)
    seqs = integrity.behaviour_sequences(samples, challenges)
    verdict = integrity.gaming_probe(integrity.learn(seqs))
    busy = integrity.conditional_busy(seqs)
    assert verdict['decided'] and verdict['gaming'] is gaming
    if gaming:
        assert busy['chal'] == 1.0 and busy['none'] == 0.0
    else:
        assert busy['none'] == 1.0


def _interval(db, w, start, units=1.0, active=0.9, cost=60_000, charged=True):
    db.add(MeterInterval(workload_id=w.id, org_id=ORG, project_id=w.project_id, member_id=w.member_id, start=start, end=start + 3600,
                         gpu_units=units, rate_cents_hour=100, cost_millicents=cost, status='verified', charged=charged, active_fraction=active))


def test_scans_find_hoarding_self_dealing_and_rings():
    Base.metadata.create_all(engine)
    security.bootstrap()
    s = str(int(time.time() * 1000) % 10 ** 7)
    now = time.time()
    with session(write=True) as db:
        row = db.scalar(select(Member).where(Member.username == 'admin'))
        admin = identity.Principal(row.id, 'admin', ORG, 'admin')
        dept = orgtree.create_department(db, admin, f'i{s}', 'Integrity dept')
        a, _ = identity.create_user(db, admin, f'ia{s}', 'researcher')
        b, _ = identity.create_user(db, admin, f'ib{s}', 'researcher')
        pa = orgtree.create_project(db, admin, dept.id, f'ipa{s}', 'A', quota=1, lead_member_id=a.id)
        pb = orgtree.create_project(db, admin, dept.id, f'ipb{s}', 'B', quota=1, lead_member_id=b.id)
        for nid, owner in ((f'na{s}', a.id), (f'nb{s}', b.id)):
            db.add(Node(id=nid, org_id=ORG, owner_member_id=owner, name=nid, kind='bridge', provenance='real', lifecycle='ready', pool='lab'))
        db.flush()
        def workload(member, project, node, name):
            q = db.scalar(select(Queue.id).where(Queue.project_id == project.id, Queue.kind == 'project'))
            w = Workload(org_id=ORG, project_id=project.id, member_id=member.id, queue_id=q, name=name, template='gemm-burn', kind='batch',
                         priority_class='batch', spec={}, status='succeeded', placement=[{'gpu_id': f'{node}:0', 'node_id': node, 'units': 1}])
            db.add(w)
            db.flush()
            return w
        # A's job runs on B's GPU and B's job on A's GPU (a ring); A also bills its own GPU (self-dealing); one idle hog.
        w1 = workload(a, pa, f'nb{s}', 'a-on-b')
        w2 = workload(b, pb, f'na{s}', 'b-on-a')
        w3 = workload(a, pa, f'na{s}', 'a-on-a')
        w4 = workload(b, pb, f'nb{s}', 'idle-hog')
        for i in range(3):
            _interval(db, w1, now - 7200 - i * 3600)
            _interval(db, w2, now - 7200 - i * 3600)
            _interval(db, w3, now - 7200 - i * 3600)
            _interval(db, w4, now - 7200 - i * 3600, active=0.02, charged=False)
    with session() as db:
        report = integrity.scan(db, ORG, days=1, now=now)
    assert not report['errors']
    kinds = {(f['kind'], f['severity']) for f in report['findings']}
    assert ('ring', 'critical') in kinds and ('self_dealing', 'warning') in kinds and ('hoarding', 'warning') in kinds
    ring = next(f for f in report['findings'] if f['kind'] == 'ring')
    assert set(ring['evidence']['members']) == {a.id, b.id} and ring['evidence']['reciprocity'] == 1.0
    hog = next(f for f in report['findings'] if f['kind'] == 'hoarding')
    assert hog['evidence']['workload_id'] == w4.id
    assert report['findings'][0]['severity'] == 'critical'
