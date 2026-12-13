"""Measure three default runs on an isolated real GPU pool. Set PACT_TOKEN or pass an authenticated client to measure()."""
import argparse
import json
import os
from pathlib import Path
import statistics
import time

import httpx


def measure(client, project, pool, node, output):
    def get(path):
        for attempt in range(5):
            try:
                r = client.get('/api/v2/' + path)
                break
            except httpx.TransportError:
                if attempt == 4:
                    raise
                time.sleep(2 ** attempt)
        r.raise_for_status()
        return r.json()

    device = get('nodes/' + node)
    assert device['provenance'] == 'real' and len(device['gpus']) == 1, 'Expected one real GPU on this node'
    gpu = device['gpus'][0]
    templates = get('templates')
    if isinstance(templates, dict):
        templates = templates['templates']
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    report = json.loads(output.read_text()) if output.exists() else {'gpu': gpu['model'], 'driver': device['driver_version'], 'runs': [], 'skipped': {}}

    def save():
        temp = output.with_suffix('.tmp')
        temp.write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
        temp.replace(output)

    for t in templates:
        name = t['id']
        if name in ('workspace', 'trace-job', 'distributed-train') or t['min_vram_mib'] > gpu['vram_mib']:
            report['skipped'][name] = {'workspace': 'interactive', 'trace-job': 'simulation only', 'distributed-train': 'requires multiple GPUs'}.get(name, f"requires {t['min_vram_mib']} MiB")
            save()
            continue
        for repetition in range(1, 4):
            row = next((r for r in report['runs'] if (r['template'], r['repetition']) == (name, repetition)), None)
            if row and row.get('terminal'):
                continue
            if not row:
                r = client.post('/api/v2/workloads', json={'project_id': project, 'pool': pool, 'template': name, 'params': {'seed': 42}})
                r.raise_for_status()
                row = {'template': name, 'repetition': repetition, 'id': r.json()['id'], 'seed': 42}
                report['runs'].append(row)
                save()
            path = 'workloads/' + row['id']
            rates = list(row.get('throughput_samples', []))
            last = row.get('progress_at')
            while True:
                w = get(path)
                if w['placement'] and any(p['node_id'] != node for p in w['placement']):
                    raise RuntimeError('Benchmark left the dedicated node')
                progress = w.get('progress') or {}
                marker = progress.get('step', progress.get('images', progress.get('requests')))
                if marker != last:
                    key = {'TFLOPS': 'tflops', 'tokens/s': 'tokens_per_s', 'images/s': 'images_per_s', 'samples/s': 'samples_per_s'}.get(t['metric'])
                    if progress.get(key) is not None:
                        rates.append(progress[key])
                    elif name == 'bert-finetune' and progress.get('tokens_per_s') is not None:
                        rates.append(progress['tokens_per_s'] / w['spec']['params']['seq_len'])
                    last = marker
                    row.update(throughput_samples=rates, progress_at=last)
                    save()
                if w['status'] in ('succeeded', 'failed', 'cancelled', 'expired'):
                    break
                time.sleep(5)
            m, v = get(path + '/metrics'), get(path + '/verify')
            rows = [s for series in m['live'].values() for s in series if w['started_at'] <= s['at'] <= w['finished_at']] if w['started_at'] else []
            rows += m['history']
            duration = sum(i['end'] - i['start'] for i in m['intervals'])
            energy = sum(i['energy_j'] for i in m['intervals']) if any(s.get('power_w') is not None for s in rows) else None
            power = energy / duration if duration and energy is not None else None
            throughput = statistics.mean(rates) if rates else None
            row.update(terminal=True, status=w['status'], provenance=w['provenance'], params=w['spec']['params'], metric=t['metric'],
                       throughput=throughput, mean_board_power_w=power, metered_board_energy_j=energy,
                       estimated_j_per_unit=power / throughput if power is not None and throughput else None,
                       peak_observed_vram_mib=max((s['mem_used_mib'] for s in rows if s.get('mem_used_mib') is not None), default=None),
                       physics=v['physics'], fingerprint=v['fingerprint'], verdict=v['verdict'])
            save()
            print(name, repetition, w['status'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('url', 'project', 'pool', 'node', 'output'):
        parser.add_argument('--' + key, required=True)
    a = parser.parse_args()
    with httpx.Client(base_url=a.url, headers={'Authorization': 'Bearer ' + os.environ['PACT_TOKEN']}, timeout=30) as c:
        measure(c, a.project, a.pool, a.node, a.output)
