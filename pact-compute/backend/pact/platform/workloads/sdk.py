"""Progress SDK for workload programs run by the PACT node agent.

A workload writes JSON lines to stdout; the agent turns them into progress reports, signed receipts and
checkpoints. Plain text lines are kept as logs.

    from pact.platform.workloads import sdk
    params = sdk.params()
    for step in range(start, total):
        ...
        sdk.progress(step=step, loss=loss, images_per_s=rate, fraction=step / total)
        if sdk.should_checkpoint():
            sdk.checkpoint(path_written)
        if sdk.stop_requested():
            sdk.checkpoint(path_written); break
"""
import json
import os
import signal
import sys
import time

_STOP = False
_LAST_CHECKPOINT = time.time()


def _on_stop(*_):
    global _STOP
    _STOP = True


for _sig in ('SIGTERM', 'SIGBREAK', 'SIGINT'):
    if hasattr(signal, _sig):
        try:
            signal.signal(getattr(signal, _sig), _on_stop)
        except (ValueError, OSError):
            pass


def params():
    raw = os.getenv('PACT_PARAMS') or (sys.argv[1] if len(sys.argv) > 1 else '{}')
    return json.loads(raw)


def workdir():
    path = os.getenv('PACT_WORKDIR') or os.path.join(os.getcwd(), '.pact-work')
    os.makedirs(path, exist_ok=True)
    return path


def resume_from():
    """Path of the checkpoint to resume from, if the platform requeued this workload after preemption."""
    path = os.getenv('PACT_RESUME_FROM')
    return path if path and os.path.exists(path) else None


def emit(kind, **data):
    sys.stdout.write(json.dumps({'pact': kind, 'at': time.time(), **data}) + '\n')
    sys.stdout.flush()


def progress(**metrics):
    emit('progress', **metrics)


def checkpoint(path, **meta):
    global _LAST_CHECKPOINT
    _LAST_CHECKPOINT = time.time()
    emit('checkpoint', path=os.path.abspath(path), **meta)


def should_checkpoint():
    minutes = float(os.getenv('PACT_CHECKPOINT_MINUTES', '10'))
    return time.time() - _LAST_CHECKPOINT >= minutes * 60 or _STOP


def stop_requested():
    return _STOP or os.path.exists(os.path.join(workdir(), 'STOP'))


def device():
    """torch device honouring the allocation: CUDA_VISIBLE_DEVICES is set by the agent, fractions cap memory."""
    import torch
    if torch.cuda.is_available():
        fraction = os.getenv('PACT_MEMORY_FRACTION')
        if fraction:
            torch.cuda.set_per_process_memory_fraction(float(fraction), 0)
        return torch.device('cuda:0')
    return torch.device('cpu')


def deadline():
    seconds = os.getenv('PACT_MAX_SECONDS')
    return time.time() + float(seconds) if seconds else None
