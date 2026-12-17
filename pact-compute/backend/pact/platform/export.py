"""Allowlisted research exports. A table is written only when every check passes; names become pseudonyms that differ per study."""
import csv
import hashlib
import io
import json
import re

SCHEMA = 'pact-el-export/1'
WINDOW_S = 10
# table: (columns in order, unique key, required numeric columns)
TABLES = {
    'jobs': (('job', 'provenance', 'template', 'status', 'created_at', 'started_at', 'finished_at', 'node'), ('job',), ('created_at',)),
    'windows': (('job', 'start', 'end', 'status', 'energy_j', 'cost_millicents'), ('job', 'start'), ('start', 'end')),
    'receipts': (('job', 'fence', 'seq', 'hash'), ('job', 'fence', 'seq'), ('seq',)),
}
PERSONAL = (('email', re.compile(r'[\w.+-]+@[\w-]+\.[\w.]+')), ('private address', re.compile(r'\b(?:(?:10|100|127)\.\d{1,3}|169\.254|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}\b')), ('host name', re.compile(r'[\w-]+\.ts\.net|\.local\b', re.I)),
            ('token', re.compile(r'pact_\w{8,}|gsk_\w+|eyJ[\w-]{10,}|BEGIN [A-Z ]*PRIVATE KEY')), ('home folder', re.compile(r'[A-Za-z]:\\+Users\\+\w+|/home/\w+|/Users/\w+')))


class ExportError(ValueError):
    pass


def pseudonym(study, kind, value):
    return f'{kind}-{hashlib.sha256(f"{study}|{kind}|{value}".encode()).hexdigest()[:10]}'


def scan(text):
    return [name for name, pattern in PERSONAL if pattern.search(text)]


def check(tables):
    """Problems that stop an export: unknown or missing columns, repeated keys, orphans, order and broken windows."""
    out = []
    for name, (columns, key, numbers) in TABLES.items():
        if name not in tables:
            out.append(f'{name}: input is missing')
            continue
        seen, last = set(), {}
        for i, row in enumerate(tables[name]):
            if set(row) != set(columns):
                out.append(f'{name} row {i}: columns must be exactly {", ".join(columns)}')
                continue
            if any(type(row[c]) not in (int, float) for c in numbers):
                out.append(f'{name} row {i}: {", ".join(numbers)} must be numbers')
                continue
            k = tuple(row[c] for c in key)
            if k in seen:
                out.append(f'{name} row {i}: repeated key {k}')
            seen.add(k)
            if len(key) > 1:
                if k[:-1] in last and k[-1] < last[k[:-1]]:
                    out.append(f'{name} row {i}: not sorted by {key[-1]}')
                last[k[:-1]] = k[-1]
            if name == 'windows' and not row['start'] < row['end']:
                out.append(f'windows row {i}: the window is empty or reversed')
            elif name == 'windows' and abs(row['end'] - row['start'] - WINDOW_S) > 1e-6:
                out.append(f'windows row {i}: a partial window cannot be published')
    if not out:
        jobs = {r['job'] for r in tables['jobs']}
        out += [f'{name}: job {r["job"]} is not in the job table' for name in ('windows', 'receipts') for r in tables[name] if r['job'] not in jobs]
        ends = {}
        for r in tables['windows']:
            k = r['job']
            if r['start'] < ends.get(k, float('-inf')):
                out.append(f'windows: overlapping windows for job {r["job"]}')
            ends[k] = r['end']
    return out


def captions(tables):
    """Every number in a caption is counted from the input, so no caption can be out of date."""
    jobs, windows = tables['jobs'], tables['windows']
    joules = [r['energy_j'] for r in windows if r['energy_j'] is not None]
    return {'jobs': f'{len(jobs)} jobs, {sum(j["status"] == "succeeded" for j in jobs)} succeeded, provenance: {", ".join(sorted({str(j["provenance"]) for j in jobs}))}.',
            'windows': f'{len(windows)} meter windows, {len(joules)} with an energy reading, {sum(joules):.1f} J in total. Missing readings are left out and not counted as zero.',
            'receipts': f'{len(tables["receipts"])} signed receipts from {len({r["job"] for r in tables["receipts"]})} jobs.'}


def to_csv(columns, rows):
    out = io.StringIO(newline='')
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(columns)
    writer.writerows([['' if r[c] is None else r[c] for c in columns] for r in rows])
    return out.getvalue()


def bundle(tables, study, revision, captured_at):
    """{file name: text}. Raises when any check fails or when the result still holds something personal."""
    problems = check(tables)
    if problems:
        raise ExportError('; '.join(problems[:20]))
    if not re.fullmatch(r'[0-9a-f]{40}', revision or ''):
        raise ExportError('The full commit of the producing code is required.')
    clean = {name: [{**r, 'job': pseudonym(study, 'job', r['job']), **({'node': pseudonym(study, 'node', r['node'])} if r.get('node') else {})} for r in rows] for name, rows in tables.items() if name in TABLES}
    files = {f'{name}.csv': to_csv(TABLES[name][0], rows) for name, rows in clean.items()}
    for name, text in files.items():
        if found := scan(text):
            raise ExportError(f'{name} still contains: {", ".join(found)}')
    files['manifest.json'] = json.dumps({'schema': SCHEMA, 'study': study, 'producer_commit': revision, 'captured_at': captured_at, 'captions': captions(clean),
                                         'files': {n: {'sha256': hashlib.sha256(t.encode()).hexdigest(), 'rows': t.count('\n') - 1} for n, t in files.items()}}, indent=2, sort_keys=True) + '\n'
    return files


def fixture():
    """A small synthetic study with every field filled, one missing reading and one failed job."""
    jobs = [{'job': f'w{i}', 'provenance': 'simulated', 'template': 'embeddings', 'status': 'failed' if i == 2 else 'succeeded', 'created_at': 100.0 + i, 'started_at': 110.0 + i, 'finished_at': 140.0 + i, 'node': 'n1'} for i in range(3)]
    windows = [{'job': f'w{i}', 'start': 110.0 + i + 10 * k, 'end': 120.0 + i + 10 * k, 'status': 'verified', 'energy_j': None if (i, k) == (1, 2) else 300.0 + k, 'cost_millicents': 250} for i in range(3) for k in range(3)]
    receipts = [{'job': f'w{i}', 'fence': 1, 'seq': k, 'hash': hashlib.sha256(f'{i}{k}'.encode()).hexdigest()} for i in range(3) for k in range(4)]
    return {'jobs': jobs, 'windows': windows, 'receipts': receipts}


def collect(db, job_ids):
    from sqlalchemy import select

    from .models import MeterInterval, Receipt, Workload
    jobs = list(db.scalars(select(Workload).where(Workload.id.in_(job_ids)).order_by(Workload.created_at)))
    return {'jobs': [{'job': w.id, 'provenance': w.provenance, 'template': w.template, 'status': w.status, 'created_at': w.created_at, 'started_at': w.started_at, 'finished_at': w.finished_at,
                      'node': w.placement[0]['node_id'] if w.placement else None} for w in jobs],
            'windows': [{'job': m.workload_id, 'start': m.start, 'end': m.end, 'status': m.status, 'energy_j': m.energy_j or None,  # a stored 0 means no reading
                          'cost_millicents': m.cost_millicents}
                        for m in db.scalars(select(MeterInterval).where(MeterInterval.workload_id.in_(job_ids)).order_by(MeterInterval.workload_id, MeterInterval.start))],
            'receipts': [{'job': r.workload_id, 'fence': r.payload.get('fence', 0), 'seq': r.seq, 'hash': r.hash} for r in db.scalars(select(Receipt).where(Receipt.workload_id.in_(job_ids)).order_by(Receipt.workload_id, Receipt.seq))]}


def workload_csv(db, w):
    rows = collect(db, [w.id])['windows']
    return to_csv(TABLES['windows'][0], [{**r, 'job': pseudonym('job-export', 'job', w.id)} for r in rows])
