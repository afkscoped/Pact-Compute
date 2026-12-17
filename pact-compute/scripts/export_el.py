"""Write a research export of chosen jobs: python scripts/export_el.py OUT_DIR --study NAME (--fixture | --job ID ...)

The database comes from PACT_DATABASE_URL and is only read. Raw IDs never leave: they become pseudonyms. Nothing is written when a check fails."""
import argparse
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('out', type=Path)
    a.add_argument('--study', required=True)
    a.add_argument('--fixture', action='store_true', help='export the built-in synthetic example')
    a.add_argument('--job', action='append', default=[])
    args = a.parse_args()
    from pact.platform import export
    if args.fixture == bool(args.job):
        a.error('Give either --fixture or at least one --job.')
    if args.fixture:
        tables = export.fixture()
    else:
        from pact.db import session
        with session() as db:
            tables = export.collect(db, args.job)
        if len(tables['jobs']) != len(set(args.job)):
            raise SystemExit('Some jobs were not found. Nothing was written.')
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    try:
        files = export.bundle(tables, args.study, revision, datetime.now(timezone.utc).isoformat(timespec='seconds'))
    except export.ExportError as error:
        raise SystemExit(f'Nothing was written. {error}')
    args.out.mkdir(parents=True, exist_ok=False)  # an old export is never overwritten
    for name, text in files.items():
        (args.out / name).write_text(text, encoding='utf-8', newline='\n')
    print(f'{len(files)} files in {args.out}')


if __name__ == '__main__':
    main()
