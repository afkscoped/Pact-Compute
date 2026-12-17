"""Back up a SQLite demo database and rehearse this version's schema upgrade on the copy.

    python scripts/rehearse_upgrade.py --db <live demo.db> --copy <new backup file>

The live file is only read (SQLite's backup API gives a consistent copy while the server runs). The copy then gets the
tables this version adds, as the API does at startup. Exit 0: every column this version needs exists and no existing row
count or wallet total changed. Exit 2: do not upgrade; `problems` says why. Output has counts only, no account data.
"""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def counts(connection):
    tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {t: connection.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}


def rehearse(live, copy):
    live, copy = Path(live).resolve(strict=True), Path(copy).resolve()
    if copy.exists():
        raise SystemExit('The copy already exists. Choose a new file name, so that no backup is overwritten.')
    source, target = sqlite3.connect(live.as_uri() + '?mode=ro', uri=True, timeout=10), sqlite3.connect(copy)
    try:
        source.backup(target)
        before = counts(target)
        money = target.execute('SELECT COALESCE(SUM(balance),0), COALESCE(SUM(held),0) FROM wallets').fetchone() if 'wallets' in before else None
    finally:
        source.close()
        target.close()
    from sqlalchemy import create_engine, inspect
    from pact.db import Base
    import pact.platform.models  # noqa: F401  registers the platform tables
    engine = create_engine('sqlite:///' + copy.as_posix())
    try:
        Base.metadata.create_all(engine)
        found = inspect(engine)
        problems = []
        for table in Base.metadata.tables.values():
            missing = {c.name for c in table.columns} - {c['name'] for c in found.get_columns(table.name)}
            if missing:
                problems.append(f'{table.name} has no column {", ".join(sorted(missing))}')
    finally:
        engine.dispose()
    check = sqlite3.connect(copy)
    try:
        after = counts(check)
        if check.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            problems.append('The copy fails the SQLite integrity check')
        problems += [f'{t} changed from {n} to {after.get(t)} rows' for t, n in before.items() if after.get(t) != n]
        if money and check.execute('SELECT COALESCE(SUM(balance),0), COALESCE(SUM(held),0) FROM wallets').fetchone() != money:
            problems.append('Wallet totals changed')
        active = check.execute("SELECT COUNT(*) FROM p_workloads WHERE status NOT IN ('succeeded','failed','cancelled','expired')").fetchone()[0] if 'p_workloads' in after else 0
    finally:
        check.close()
    return {'ok': not problems, 'problems': problems, 'tables_added': sorted(after.keys() - before.keys()), 'rows_kept': sum(before.values()),
            'wallet_balance_cents': money and money[0], 'wallet_held_cents': money and money[1], 'unfinished_workloads': active}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', required=True)
    parser.add_argument('--copy', required=True)
    args = parser.parse_args()
    os.environ.update(PYTHON_DOTENV_DISABLED='1', PACT_DATABASE_URL='sqlite://')  # never the team database in .env
    sys.path.insert(0, str(ROOT / 'backend'))
    result = rehearse(args.db, args.copy)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['ok'] else 2)
