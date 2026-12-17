"""Calibration of the simulated GPUs to real telemetry, and the carbon-aware chain: estimation, deferral in the v2
scheduler, receipts and the /api/v2 routes."""
import os
import tempfile
import time
from pathlib import Path

import pytest

state = tempfile.TemporaryDirectory(prefix='pact-calibration-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ.setdefault('PACT_RUNNER_TOKEN', 'test-runner-token')

from sqlalchemy import select  # noqa: E402

from pact import security  # noqa: E402
from pact.db import Base, Member, engine, session  # noqa: E402
from pact.platform import (allocation, calibration, carbon_aware, identity, inventory, metering, orgtree, simulated,  # noqa: E402
                           verification)
from pact.platform.models import Workload, WorkloadEvent  # noqa: E402

ORG = security.ORG_ID


# ---------------------------------------------------------------- calibration

def test_fit_is_reproducible_from_the_fixture_and_matches_the_shipped_json():
    shipped = calibration.load()
    assert shipped and shipped['fit_id'].startswith('cal-')
    refit = calibration.fit()
    assert refit['fit_id'] == shipped['fit_id']  # calibration.json was produced from the committed fixture
    gtx = refit['gpus']['gtx-1650']
    assert gtx['power_line']['r2'] > 0.9 and gtx['thermal']['status'] == 'ok' and gtx['thermal']['tau_s'] > 0
    assert refit['workloads']['gemm-burn']['provenance'] == 'measured'
    assert refit['workloads']['bert-finetune']['provenance'] == 'modelled'  # no BERT trace: said so, not hidden


def test_validation_is_leave_one_gpu_out_and_reports_errors():
    v = calibration.load()['validation']
    pairs = {(p['fit_on'], p['test_on']) for p in v['leave_one_gpu_out']}
    assert pairs == {('gtx-1650', 'rtx-4050-laptop'), ('rtx-4050-laptop', 'gtx-1650')}
    for p in v['leave_one_gpu_out']:
        assert p['power']['mape_pct'] is not None and p['power']['ks'] is not None
    hold = v['temporal_holdout']
    assert hold['runs'] == 3 and hold['power_mape_pct'] < hold['old_model_power_mape_pct']


def test_small_statistics():
    assert calibration.ks_distance([0, 0, 0], [1, 1, 1]) == 1.0
    assert calibration.ks_distance([1, 2, 3], [1, 2, 3]) == 0.0
    temp = 40.0
    for _ in range(100):
        temp = calibration.thermal_step(temp, 50.0, 10, 100, 0.5, 30)
    assert abs(temp - 55.0) < 0.01  # steady state T_amb + R*P
    rho1, sd1 = calibration.one_second_params(0.1, 0.0)
    assert rho1 == 0.0 and abs(sd1 - 0.1 * 10 ** 0.5) < 1e-3


def test_simulated_samples_are_tagged_with_the_fit_and_follow_the_power_line():
    spec = {'power_w': 300, 'vram_gb': 80}
    st = {}
    rows = [simulated.sample(None, spec, 1, t, 3, template='gemm-burn', state=st, catalog_id='a100-80-pcie') for t in range(120)]
    assert all(r['source'] == calibration.tag() and r['provenance'] == 'simulated' for r in rows)
    line = calibration.gpu_params('a100-80-pcie')['power']
    mean_p = sum(r['power_w'] for r in rows) / len(rows)
    assert abs(mean_p - 300 * (line['a'] + line['b'] * 1.0)) < 0.1 * 300
    assert rows[-1]['temp_c'] > rows[0]['temp_c']  # the thermal model warms the board up from its first reading
    idle = [simulated.sample(simulated.IDLE, spec, 0, t, 3, template=None, state={}, catalog_id='a100-80-pcie') for t in range(50)]
    assert sum(r['util'] for r in idle) / 50 < 2


def test_centroids_are_refitted_from_real_windows():
    fp = calibration.load()['fingerprint']
    assert fp['provenance']['burn'].startswith('measured') and fp['provenance']['idle'].startswith('measured')
    assert verification.CENTROIDS['burn'] == tuple(fp['centroids']['burn'])
    assert fp['false_flags']['held_out_runs']['after']['windows'] == 3
    # calibrated simulated training on a datacenter GPU is still recognised as honest training work
    spec = {'power_w': 300, 'vram_gb': 80}
    st = {}
    rows = [simulated.sample(None, spec, 1, t, 9, template='resnet50-train', state=st, catalog_id='a100-80-pcie') for t in range(30)]
    assert verification.fingerprint(rows, 'train', spec)['status'] == 'ok'


# ---------------------------------------------------------------- deferral rule (pure)

def series(now, values):
    first = now - now % 1800
    return [{'start': first + k * 1800, 'end': first + (k + 1) * 1800, 'intensity': v} for k, v in enumerate(values)]


def test_plan_defers_flexible_work_to_a_cleaner_slot_within_the_deadline():
    now = 1_800_000_000.0
    s = series(now, [300] * 6 + [100] * 6 + [300] * 36)
    d = carbon_aware.plan(s, now, 3600, now + 8 * 3600, 'train', energy_kwh=1.0, pue=1.5)
    assert d['defer'] and d['chosen_start'] > now and d['chosen_start'] + 3600 <= now + 8 * 3600
    assert d['chosen_intensity'] == 100 and d['co2_saved_g'] == pytest.approx(1.0 * 1.5 * (d['intensity_now'] - 100), abs=0.2)
    assert d['slack_used_s'] == d['chosen_start'] - now


def test_plan_never_holds_interactive_or_deadline_free_work_and_respects_slack():
    now = 1_800_000_000.0
    s = series(now, [300] * 6 + [100] * 42)
    assert not carbon_aware.plan(s, now, 3600, now + 8 * 3600, 'interactive')['defer']
    assert not carbon_aware.plan(s, now, 3600, now + 8 * 3600, 'inference')['defer']
    assert not carbon_aware.plan(s, now, 3600, None, 'train')['defer']
    assert not carbon_aware.plan(s, now, 3600, now + 3600, 'train')['defer']  # no slack
    flat = series(now, [200] * 48)
    assert not carbon_aware.plan(flat, now, 3600, now + 8 * 3600, 'batch')['defer']  # nothing to gain


# ---------------------------------------------------------------- scheduler and API

@pytest.fixture(scope='module')
def world():
    Base.metadata.create_all(engine)
    security.bootstrap()
    inventory.HUB.clear()
    suffix = str(int(time.time() * 1000) % 10 ** 8)
    with session(write=True) as db:
        admin_row = db.scalar(select(Member).where(Member.username == 'admin'))
        admin = identity.Principal(admin_row.id, 'admin', ORG, 'admin')
        dept = orgtree.create_department(db, admin, f'cc{suffix}', 'Carbon')
        user, _ = identity.create_user(db, admin, f'cara{suffix}', 'consumer', 'Cara')
        project = orgtree.create_project(db, admin, dept.id, f'cp{suffix}', 'Carbon project', quota=4, limit=-1, lead_member_id=user.id)
        pool = f'cpool{suffix}'
        inventory.create_simulated_node(db, admin, f'csim{suffix}', pool, 'a100-80-pcie', count=2)
        metering.fund_project(db, admin, project.id, 50_000)
        ids = {'admin': admin, 'user': identity.Principal(user.id, user.username, ORG, 'consumer'), 'project': project.id, 'pool': pool}
    yield ids
    with session(write=True) as db:
        for w in db.scalars(select(Workload).where(Workload.status.notin_(allocation.FINAL))):
            w.status = 'cancelled'


def test_scheduler_holds_a_flexible_job_and_records_the_decision(world, monkeypatch):
    now = time.time()
    s = series(now, [320] * 4 + [90] * 8 + [320] * 36)
    monkeypatch.setattr(carbon_aware, 'gb_series', lambda at=None: (s, 'recorded', 'test series'))
    with session(write=True) as db:
        flex = allocation.submit(db, world['user'], world['project'], 'resnet50-train', pool=world['pool'], params={'sim_seconds': 1800},
                                 finish_within_s=10 * 3600, now=now)
        urgent = allocation.submit(db, world['user'], world['project'], 'llm-inference', pool=world['pool'], params={'sim_seconds': 600}, now=now)
        with pytest.raises(allocation.AllocationError):
            allocation.submit(db, world['user'], world['project'], 'workspace', pool=world['pool'], finish_within_s=3600, now=now)
        flex_id, urgent_id = flex.id, urgent.id
    with session(write=True) as db:
        allocation.tick(db, ORG, now + 1)
    with session() as db:
        flex, urgent = db.get(Workload, flex_id), db.get(Workload, urgent_id)
        assert urgent.status in ('admitted', 'running')  # inference never waits
        assert flex.status == 'pending' and flex.pending_reason['code'] == 'CARBON_DEFERRED'
        d = flex.spec['carbon']['decision']
        assert d['defer'] and d['intensity_now'] == 320 and d['chosen_intensity'] == 90 and d['co2_saved_g'] > 0
        kinds = [e.kind for e in db.scalars(select(WorkloadEvent).where(WorkloadEvent.workload_id == flex_id))]
        assert 'CarbonDeferred' in kinds
        chosen = d['chosen_start']
    with session(write=True) as db:
        allocation.tick(db, ORG, chosen + 1)
    with session() as db:
        assert db.get(Workload, flex_id).status in ('admitted', 'running')


def test_receipt_chain_multiplies_energy_pue_and_intensity(world):
    class Iv:
        def __init__(self, start, j):
            self.start, self.end, self.energy_j, self.status = start, start + 10, j, 'verified'
    with session() as db:
        w = db.scalars(select(Workload).where(Workload.project_id == world['project'])).first()
        r = carbon_aware.receipt([Iv(w.created_at + 3600, 3.6e6)], w, 'india', 1.5)
        assert r['energy_kwh'] == 1.0 and r['g_co2'] == pytest.approx(1.5 * 716.0)
        assert [c['step'] for c in r['chain']] == ['Energy', 'x PUE', 'x grid intensity', '= emissions']
        assert r['factor_info']['verified'] is False  # the India factor is flagged until checked against CEA


def test_carbon_and_calibration_routes():
    from fastapi.testclient import TestClient
    from pact.api import app
    with TestClient(app) as client:
        assert client.post('/api/v2/auth/login', json={'username': 'admin', 'password': os.environ['PACT_ADMIN_PASSWORD']}).status_code == 200
        cal = client.get('/api/v2/calibration').json()
        assert cal['tag'].startswith('calibrated:') and 'validation' in cal
        fp = client.get('/api/v2/carbon/footprint').json()
        assert len(fp['timeline']) == 96 and fp['default_job']['plan']['template'] == 'resnet50-train' and 'totals' in fp
        assert client.get('/api/v2/carbon/footprint?factor=mars').status_code == 400
        plan = client.post('/api/v2/carbon/plan', json={'template': 'workspace', 'runtime_hours': 1, 'finish_within_hours': 6}).json()
        assert plan['defer'] is False
