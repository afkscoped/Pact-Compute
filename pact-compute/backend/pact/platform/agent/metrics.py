"""Local per-attempt CSVs. Device counters are shared by concurrent jobs."""
import csv
import json

from .executor import SAFE_ID

DEVICE = ('at', 'index', 'util', 'mem_util', 'mem_used_mib', 'mem_free_mib', 'sm_clock_mhz',
          'mem_clock_mhz', 'power_w', 'energy_mj', 'energy_source', 'temp_c', 'fan_pct',
          'pstate', 'throttle', 'pcie_tx_kbs', 'pcie_rx_kbs', 'xid')
APP = ('step', 'bandwidth_gbs', 'tflops', 'images_per_s', 'samples_per_s', 'tokens_per_s', 'fraction')
FIELDS = ('workload', 'fence', 'template', 'source', *DEVICE, *APP)


def record(directory, tasks, rows, source):
    for task in tasks:
        if task.finished or not SAFE_ID.fullmatch(task.id) or type(task.fence) is not int:
            continue
        assigned = [r for r in rows if r['index'] in task.spec.get('gpu_indices', [])]
        if not assigned:
            continue
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f'{task.id}-{task.fence}.csv'
        progress = task.progress
        with path.open('a', encoding='utf8', newline='') as stream:
            writer = csv.DictWriter(stream, FIELDS)
            if stream.tell() == 0:
                writer.writeheader()
            for sample in assigned:
                row = {k: sample.get(k) for k in DEVICE}
                if row['throttle'] is not None:
                    row['throttle'] = json.dumps(row['throttle'])
                row.update({k: progress.get(k) for k in APP})
                writer.writerow(dict(row, workload=task.id, fence=task.fence,
                                     template=task.spec['template'], source=source))
