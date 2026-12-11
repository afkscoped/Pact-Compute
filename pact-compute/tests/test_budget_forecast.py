"""Budget forecasting and alerts (task C3): when a budget will run out, alerts at 50/80/100 %, and the webhook channel."""
import os
import tempfile
import time
from pathlib import Path

state = tempfile.TemporaryDirectory(prefix='pact-budget-forecast-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')

import pytest  # noqa: E402
from sqlalchemy import select  # noqa: E402

from pact import security  # noqa: E402
from pact.db import Base, Member, engine, session  # noqa: E402
from pact.platform import identity, metering, monitoring, orgtree, settings  # noqa: E402
from pact.platform.models import Alert, Budget, MeterInterval  # noqa: E402

ORG = security.ORG_ID


def setup_module():
    Base.metadata.create_all(engine)
    security.bootstrap()


@pytest.fixture(autouse=True)
def no_webhook_left_behind():
    """The full suite shares one database: a webhook left in this org's settings made later tests' alerts send real
    HTTP requests from background threads. Clear it after every test here."""
    yield
    with session(write=True) as db:
        row = db.scalar(select(Member).where(Member.username == 'admin'))
        settings.put(db, identity.Principal(row.id, 'admin', ORG, 'admin'), 'monitoring', {'webhook_url': None})


def test_forecast_says_when_the_limit_is_reached():
    now = 1_000_000.0
    f = metering.forecast(spent=5000, limit=10000, rate=1000, now=now, ends_at=now + 10 * 3600)
    assert f['ratio'] == 0.5 and f['limit_at'] == now + 5 * 3600 and f['before_period_end'] is True
    later = metering.forecast(spent=5000, limit=10000, rate=100, now=now, ends_at=now + 10 * 3600)
    assert later['limit_at'] == now + 50 * 3600 and later['before_period_end'] is False
    assert metering.forecast(spent=5000, limit=10000, rate=0, now=now, ends_at=None)['limit_at'] is None
    assert metering.forecast(spent=12000, limit=10000, rate=0, now=now, ends_at=None)['limit_at'] == now
    assert metering.forecast(spent=0, limit=0, rate=50, now=now, ends_at=None)['ratio'] is None


def test_period_end_follows_the_period():
    start = metering.period_start('month')
    end = metering.period_end('month')
    assert end > time.time() > start and 27 * 86400 < end - start < 32 * 86400
    assert metering.period_end('total') is None


def _project(s):
    with session(write=True) as db:
        row = db.scalar(select(Member).where(Member.username == 'admin'))
        admin = identity.Principal(row.id, 'admin', ORG, 'admin')
        dept = orgtree.create_department(db, admin, f'b{s}', 'Budget dept')
        project = orgtree.create_project(db, admin, dept.id, f'bp{s}', 'Budget project', quota=1)
        return admin, project.id


def _spend(project_id, cents, at):
    with session(write=True) as db:
        db.add(MeterInterval(workload_id=f'w{at}', org_id=ORG, project_id=project_id, member_id='m', start=at, end=at + 10,
                             gpu_units=1, rate_cents_hour=100, cost_millicents=int(cents * 1000), status='verified', charged=True))


def test_alerts_fire_once_at_50_80_and_100_percent_and_reach_the_webhook(monkeypatch):
    sent = []
    monkeypatch.setattr(monitoring, '_post', lambda url, body: sent.append((url, body)))
    s = str(time.time_ns() % 10 ** 9)
    admin, project_id = _project(s)
    with session(write=True) as db:
        settings.put(db, admin, 'monitoring', {'webhook_url': 'https://discord.example/api/webhooks/test'})
        # An older budget saved with 95 % as its top threshold still alerts at 100 %.
        db.add(Budget(org_id=ORG, scope_type='project', scope_id=project_id, period='total', limit_cents=10000,
                      soft_thresholds=[0.5, 0.8, 0.95]))
    now = time.time()

    def run():
        with session(write=True) as db:
            metering.enforce_budgets(db, ORG, now)
        deadline = time.time() + 3
        while time.time() < deadline and len(sent) < expected:
            time.sleep(0.02)
        with session() as db:
            return [a.message for a in db.scalars(select(Alert).where(Alert.service == f'budget/{project_id}').order_by(Alert.at))]

    _spend(project_id, 5500, now - 600)
    expected = 1
    assert len(run()) == 1
    _spend(project_id, 3000, now - 300)
    expected = 2
    assert len(run()) == 2
    assert len(run()) == 2  # nothing new: each threshold alerts once
    _spend(project_id, 2000, now - 60)
    expected = 4
    alerts = run()
    assert len(alerts) == 4  # 95 % and 100 % both crossed
    assert '100%' in alerts[-1] or '105%' in alerts[-1]
    assert len(sent) == 4 and all(url.endswith('/test') for url, _ in sent)
    body = sent[-1][1]
    assert b'"content"' in body and b'"text"' in body and b'budget' in body


def test_new_budgets_default_to_50_80_100():
    assert metering.DEFAULT_THRESHOLDS == [0.5, 0.8, 1.0]


def test_budget_status_carries_the_forecast():
    s = str(time.time_ns() % 10 ** 9)
    _, project_id = _project(s)
    now = time.time()
    _spend(project_id, 250, now - 100)  # 2.5 credits in the last 15 minutes: 10 credits per hour
    with session(write=True) as db:
        b = Budget(org_id=ORG, scope_type='project', scope_id=project_id, period='total', limit_cents=1000, soft_thresholds=[0.5])
        db.add(b)
        db.flush()
        status = metering.budget_status(db, b, now)
    assert status['spent_cents'] == 250 and status['period_ends_at'] is None
    assert abs(status['limit_at'] - (now + 0.75 * 3600)) < 5


def test_no_webhook_is_left_set_for_later_tests():
    # Runs last in this module, after the alert test set a webhook (pytest keeps file order).
    with session() as db:
        assert settings.get(db, ORG, 'monitoring')['webhook_url'] is None
