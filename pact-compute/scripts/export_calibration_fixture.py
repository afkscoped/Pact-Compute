"""Export real GPU telemetry from a PACT database's p_telemetry table to an anonymised CSV fixture.

The calibration (pact.platform.calibration) is then fitted from the CSV alone, so it is reproducible without the
database. Only the p_telemetry table is read, through a read-only SQLite connection. Node names, GPU ids, workload
ids and process lists are dropped; times become seconds since each GPU's first sample.

Usage (from pact-compute/):
  python scripts/export_calibration_fixture.py --db <path to demo.db> \
      --gpu lab-rtx:0=rtx-4050-laptop --gpu nithesh-gtx1650:0=gtx-1650 \
      --label <workload id>=gemm-burn --out ../reports/calibration/real-telemetry.csv

Labels: a row whose workload id (column or our process in the process samples) is in --label gets that template
name; a row with no workload and utilisation under 5 % is 'idle'; anything else is 'unlabelled' (background or
desktop activity on a GPU that is also someone's laptop display adapter).
"""
import argparse
import csv
import json
import sqlite3
from pathlib import Path

COLUMNS = ['gpu', 'catalog_id', 't_s', 'label', 'samples', 'util', 'power_w', 'power_limit_w', 'temp_c', 'sm_clock_mhz',
           'mem_used_mib', 'mem_total_mib', 'throttle']


def export(db_path, gpus, labels, out):
    conn = sqlite3.connect(f'file:{Path(db_path).as_posix()}?mode=ro', uri=True)
    rows_out = []
    for gpu_id, catalog_id in gpus.items():
        rows = conn.execute('select at, workload_id, metrics from p_telemetry where gpu_id = ? order by at', (gpu_id,)).fetchall()
        if not rows:
            continue
        t0 = rows[0][0]
        alias = f'{catalog_id}#1'
        for at, workload_id, raw in rows:
            m = json.loads(raw)
            ours = {p.get('workload') for s in m.get('process_samples') or [] for p in s.get('processes') or [] if p.get('ours')}
            ids = ({workload_id} | ours) - {None}
            label = next((labels[i] for i in ids if i in labels), None)
            if label is None:
                label = 'idle' if not ids and (m.get('util') or 0) < 5 else 'unlabelled'
            if m.get('util') is None or m.get('power_w') is None:
                continue
            rows_out.append({
                'gpu': alias, 'catalog_id': catalog_id, 't_s': round(at - t0, 1), 'label': label, 'samples': m.get('samples'),
                'util': m.get('util'), 'power_w': m.get('power_w'), 'power_limit_w': m.get('power_limit_w'), 'temp_c': m.get('temp_c'),
                'sm_clock_mhz': m.get('sm_clock_mhz'), 'mem_used_mib': m.get('mem_used_mib'),
                'mem_total_mib': round((m.get('mem_used_mib') or 0) + (m.get('mem_free_mib') or 0), 1),
                'throttle': '|'.join(m.get('throttle') or [])})
    conn.close()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, COLUMNS, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows_out)
    return len(rows_out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--db', required=True)
    parser.add_argument('--gpu', action='append', default=[], help='gpu_id=catalog_id')
    parser.add_argument('--label', action='append', default=[], help='workload_id=template')
    parser.add_argument('--out', default='../reports/calibration/real-telemetry.csv')
    args = parser.parse_args()
    gpus = dict(item.split('=', 1) for item in args.gpu)
    labels = dict(item.split('=', 1) for item in args.label)
    print(f'{export(args.db, gpus, labels, args.out)} rows written to {args.out}')


if __name__ == '__main__':
    main()
