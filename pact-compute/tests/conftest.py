"""Release pooled SQLite handles before Windows cleans up test directories."""
import sys


def pytest_sessionfinish(session, exitstatus):
    db = sys.modules.get('pact.db')
    engine = getattr(db, 'engine', None)
    if engine is not None and engine.dialect.name == 'sqlite':
        engine.dispose()
