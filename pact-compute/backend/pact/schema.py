"""Is the database at the migration head this code expects?

SQLite creates its tables at startup (api.startup), so only migrated databases (PostgreSQL) are checked. The result is
reported by /api/health as `migrations` and logged as a warning at startup; it never stops the API, so health probes
keep working while an operator runs `alembic upgrade head`. Version numbers are not exposed (health is public).
"""
import logging
from functools import lru_cache

from sqlalchemy import text

from .config import ROOT

LOG = logging.getLogger('pact.schema')


@lru_cache(maxsize=1)
def _scripts():
    """(head revisions, every known revision) from the migrations shipped with this code; empty if unavailable."""
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        script = ScriptDirectory.from_config(Config(str(ROOT / 'alembic.ini')))
        return frozenset(script.get_heads()), frozenset(r.revision for r in script.walk_revisions())
    except Exception:  # alembic.ini or the migrations folder missing from this installation
        return frozenset(), frozenset()


def expected_heads():
    return set(_scripts()[0])


def status(connection, is_sqlite):
    """current | behind (run alembic upgrade head) | ahead (the database is newer than this code) | unknown | not_applicable"""
    if is_sqlite:
        return 'not_applicable'
    heads, known = _scripts()
    if not heads:
        return 'unknown'
    try:
        current = set(connection.execute(text('SELECT version_num FROM alembic_version')).scalars())
    except Exception:  # never migrated (no alembic_version table) or unreadable
        return 'unknown'
    if current == heads:
        return 'current'
    if current and current <= known:
        return 'behind'
    return 'ahead' if current else 'unknown'


def warn_if_mismatched(connection, is_sqlite):
    state = status(connection, is_sqlite)
    if state == 'behind':
        LOG.warning('DATABASE IS BEHIND THIS CODE: run `alembic upgrade head` (from pact-compute/) before using the app. '
                    'Console sign-in and the GPU platform need migration %s.', ', '.join(sorted(expected_heads())))
    elif state == 'ahead':
        LOG.warning('The database has a newer migration than this code knows (expected %s); deploy the newer code.',
                    ', '.join(sorted(expected_heads())))
    elif state == 'unknown':
        LOG.warning('Could not read the database migration version; run `alembic upgrade head` if this is a new database.')
    return state
