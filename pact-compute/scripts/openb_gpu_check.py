"""Short, fixed-work FP32 GEMM proxies sized from single-GPU OpenB jobs. Run with PYTHONPATH=backend."""
import argparse
import json
import random
import statistics
import time
from pathlib import Path
from types import SimpleNamespace

from pact.platform import catalog
from pact.platform.agent.gpu import Probe
from pact.platform.agent.health import HealthProbe
from pact.platform.agent.metrics import record
from pact.platform.twin import traces
from pact.platform.twin.engine import UTIL


def plan(seed=17):
    jobs = [j for j in traces.openb_jobs() if j.count == 1 and j.profile == 'whole' and 120 <= j.duration <= 240]
    return random.Random(seed).sample(jobs, 20)


def mape(rows, key):
    errors = [abs(r['predicted_' + key] / r[key] - 1) for r in rows if r.get(key)]
    return round(statistics.mean(errors) * 100, 3) if errors else None


def main(out):
    import torch
    probe = Probe()
    if not probe.nvml:
        raise SystemExit('NVML is required')
    if 'GTX 1650' not in torch.cuda.get_device_name(0):
        raise SystemExit('This experiment targets the GTX 1650')
    health = HealthProbe(probe.nvml)
    jobs = plan()
    spec = catalog.gpus()['gtx-1650']
    power = spec['power_w'] * (0.12 + 0.88 * UTIL['batch'] / 5)
    size = 2048
    ops = 2 * size ** 3
    out.mkdir(parents=True, exist_ok=False)
    runs = []
    data = dict(gpu=torch.cuda.get_device_name(0), driver=probe.inventory()['driver_version'],
                source='openb_pod_list_default.csv', seed=17, template='gemm-burn FP32 proxy', size=size,
                method='Sample 20 whole single-GPU jobs of 120-240 s. Scale by 1/60. 20% fixed work from prior 1.55 TFLOPS passport, 80% scheduled idle. Twin power model at 20% duty. No original code or tenant data.',
                runs=runs)
    torch.manual_seed(17)
    a = torch.randn(size, size, device='cuda')
    b = torch.randn_like(a)
    torch.cuda.synchronize()
    try:
        for i, job in enumerate(jobs):
            def sample():
                row = probe._nvml_sample(0, time.time())
                health.observe([row])
                if row.get('temp_c', 100) >= 79 or any('thermal' in t or 'hw_slowdown' in t for t in row.get('throttle', [])):
                    raise SystemExit(f"Thermal stop: {row.get('temp_c')} C, {row.get('throttle')}")
                return row
            cool = time.monotonic()
            while sample()['temp_c'] > 67:
                if time.monotonic() - cool > 90:
                    raise SystemExit('Cooling timeout')
                time.sleep(2)
            name = f'proxy-{i:02}'
            task = SimpleNamespace(id=name, fence=1, finished=False, progress={},
                                   spec={'gpu_indices': [0], 'template': 'gemm-burn'})
            predicted = job.duration / 60
            count = round(predicted * 1.55e12 / ops / 5)
            watts = []
            start = time.monotonic()
            next_read = start + 1
            for j in range(0, count, 5):
                for _ in range(min(count-j, 5)):
                    torch.mm(a, b)
                torch.cuda.synchronize()
                time.sleep(0.8 * predicted * min(5, count-j) / count)
                now = time.monotonic()
                if now - start > 10:
                    raise SystemExit('Exceeded short-job time limit')
                if now >= next_read:
                    row = sample()
                    if row.get('power_w') is not None:
                        watts.append(row['power_w'])
                    task.progress = dict(step=min(j+5, count), tflops=ops*min(j+5, count)/(now-start)/1e12)
                    record(out, [task], [row], 'nvml')
                    next_read += 1
            runs.append(dict(id=name, trace_id=job.id, trace_seconds=job.duration, iterations=count,
                             predicted_seconds=predicted, seconds=round(now-start, 5),
                             predicted_power_w=power, power_w=statistics.mean(watts) if watts else None))
            data.update(duration_mape=mape(runs, 'seconds'), power_mape=mape(runs, 'power_w'))
            (out / 'summary.json').write_text(json.dumps(data, indent=2) + '\n', encoding='utf8')
            print(name, round(now-start, 2), 'seconds', flush=True)
            time.sleep(2)
    finally:
        health.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    main(parser.parse_args().output)
