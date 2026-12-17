"""Is the database at the migration head this code expects? (/api/health 'migrations' and a startup warning.)

The batch made console sign-in read the v2 tables of migration 0009; a PostgreSQL database still at 0008 must be
upgraded first. SQLite creates its tables at startup, so the check does not apply there."""
import os
import tempfile
from pathlib import Path

state = tempfile.TemporaryDirectory(prefix='pact-schema-check-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from pact import schema  # noqa: E402
from pact.api import app  # noqa: E402


def tracked_db(version=None):
    """A scratch database standing in for PostgreSQL: only the alembic_version table matters here."""
    engine = create_engine('sqlite:///' + (Path(tempfile.mkdtemp(dir=state.name)) / 'x.db').as_posix())
    if version is not None:
        with engine.begin() as c:
            c.execute(text('CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)'))
            c.execute(text('INSERT INTO alembic_version VALUES (:v)'), {'v': version})
    return engine


def check(engine):
    with engine.connect() as c:
        return schema.status(c, is_sqlite=False)


def test_the_code_expects_the_current_head():
    assert schema.expected_heads() == {'0012'}


def test_a_database_behind_ahead_or_unstamped_is_reported():
    assert check(tracked_db('0012')) == 'current'
    assert check(tracked_db('0011')) == 'behind'
    assert check(tracked_db('0010')) == 'behind'
    assert check(tracked_db('0008')) == 'behind'
    assert check(tracked_db('0099_from_newer_code')) == 'ahead'
    assert check(tracked_db()) == 'unknown'  # no alembic_version table: never migrated


def test_sqlite_creates_its_own_tables_so_the_check_does_not_apply():
    with tracked_db('0008').connect() as c:
        assert schema.status(c, is_sqlite=True) == 'not_applicable'


def test_health_reports_it_without_failing():
    with TestClient(app) as client:
        body = client.get('/api/health').json()
    assert body['status'] == 'ok' and body['migrations'] == 'not_applicable'


def test_startup_warning_names_the_fix(caplog):
    with tracked_db('0008').connect() as c:
        schema.warn_if_mismatched(c, is_sqlite=False)
    assert 'alembic upgrade head' in caplog.text
