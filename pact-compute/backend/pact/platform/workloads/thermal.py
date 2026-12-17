"""Thermal pacing inside a workload: smaller batches and pauses as the card warms, so the owner's hard stop is rarely hit.

The agent's guard still stops the job at the owner's limit (PACT_OWNER_TEMP_C). This module acts earlier: from 10 C
below the limit it halves the batch for every 3 C and pauses between batches; from 3 C below it waits for the card to
cool. Free memory caps the batch as well. Every decision is reported with the job's progress, so the dashboard can show it."""
import os
import subprocess
import time

SOFT_MARGIN, COOL_MARGIN = 10.0, 3.0
PER_IMAGE_MIB = 60  # MobileNetV3-Large, fp32, 224 px, activations per image with headroom
MAX_COOL_S = 90


def owner_limit():
    try:
        value = float(os.getenv('PACT_OWNER_TEMP_C', ''))
        return value if 0 < value < 100 else None
    except ValueError:
        return None


def read_temp():
    """Temperature of the allocated GPU in C, or None. NVML when installed, else nvidia-smi."""
    index = (os.getenv('CUDA_VISIBLE_DEVICES') or '0').split(',')[0]
    index = index if index.isdigit() else '0'
    try:
        import pynvml
        pynvml.nvmlInit()
        return float(pynvml.nvmlDeviceGetTemperature(pynvml.nvmlDeviceGetHandleByIndex(int(index)), 0))
    except Exception:
        pass
    try:
        out = subprocess.run(['nvidia-smi', '-i', index, '--query-gpu=temperature.gpu', '--format=csv,noheader,nounits'],
                             capture_output=True, text=True, timeout=5)
        return float(out.stdout.strip().splitlines()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def plan(temp, limit, base, free_mib=None):
    """Batch size, pause in seconds and state for the next batch. Sizes stay in 1, 2, 4, 8."""
    size = base
    if free_mib is not None:
        while size > 1 and size * PER_IMAGE_MIB > free_mib * 0.5:
            size //= 2
    if limit is None:
        return {'batch': size, 'pause_s': 0.0, 'state': 'normal', 'why': 'No owner limit set on this machine.'}
    if temp is None:
        return {'batch': 1, 'pause_s': 1.0, 'state': 'paced', 'why': 'Temperature unknown, so the smallest batch with pauses.'}
    soft, cool = limit - SOFT_MARGIN, limit - COOL_MARGIN
    if temp >= cool:
        return {'batch': 0, 'pause_s': 2.0, 'state': 'cooldown',
                'why': f'{temp:.0f} C is within {COOL_MARGIN:.0f} C of the {limit:.0f} C stop: waiting for the card to cool.'}
    if temp >= soft:
        steps = int((temp - soft) // 3) + 1
        size = max(1, size >> steps)
        pause = round(0.5 + 2.5 * (temp - soft) / (cool - soft), 2)
        return {'batch': size, 'pause_s': pause, 'state': 'paced',
                'why': f'{temp:.0f} C is at or above {soft:.0f} C: batch {size} with {pause} s pauses.'}
    return {'batch': size, 'pause_s': 0.0, 'state': 'normal', 'why': f'{temp:.0f} C, well below the {limit:.0f} C stop.'}


def next_batch(base, free_mib=None, report=None, sleep=time.sleep, now=time.monotonic):
    """Wait out any cooldown (at most MAX_COOL_S, then go on with one image), then return the plan for the next batch."""
    limit, began = owner_limit(), now()
    while True:
        temp = read_temp()
        step = {**plan(temp, limit, base, free_mib), 'limit_c': limit, 'temp_c': temp}
        if report:
            report(step)
        if step['batch']:
            if step['pause_s']:
                sleep(step['pause_s'])
            return step
        if now() - began > MAX_COOL_S:
            return {**step, 'batch': 1, 'state': 'paced', 'why': 'Still warm after 90 s of cooling: one image at a time.'}
        sleep(step['pause_s'])
