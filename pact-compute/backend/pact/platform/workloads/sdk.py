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
import hashlib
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
    sys.stdout.write(json.dumps({'pact': kind, 'at': time.time(), **data}, allow_nan=False) + '\n')
    sys.stdout.flush()


def progress(**metrics):
    emit('progress', **metrics)


def seed(parameters):
    """Stable per-workload seed; the server persists it when scheduling a re-execution."""
    return int(parameters.get('seed', int(hashlib.sha256(os.getenv('PACT_WORKLOAD_ID', 'standalone').encode()).hexdigest()[:8], 16)))


def result(digest, summary, **meta):
    emit('result', digest=digest, summary=summary, **meta)


def summary_digest(summary):
    return hashlib.sha256(json.dumps([round(float(x), 6) for x in summary], separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def checkpoint(path, **meta):
    global _LAST_CHECKPOINT
    _LAST_CHECKPOINT = time.time()
    emit('checkpoint', path=os.path.abspath(path), **meta)


def save(torch, path, state, generator=None):
    """Write a checkpoint that a kill cannot damage, with the random state, so a resumed job sees the next batch and not the first one again."""
    state = {**state, 'rng': torch.get_rng_state(), 'data_rng': generator.get_state() if generator is not None else None,
             'cuda_rng': torch.cuda.get_rng_state() if torch.cuda.is_available() else None}
    torch.save(state, path + '.part')
    os.replace(path + '.part', path)


def restore_random(torch, state, generator=None):
    """Older checkpoints have no random state; they resume as before."""
    if state.get('rng') is not None:
        torch.set_rng_state(state['rng'].cpu())
    if generator is not None and state.get('data_rng') is not None:
        generator.set_state(state['data_rng'].cpu())
    if torch.cuda.is_available() and state.get('cuda_rng') is not None:
        torch.cuda.set_rng_state(state['cuda_rng'].cpu())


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


def try_allocation(gib, dev):
    """Exercise the job's real allocator cap; never allocate outside the child process."""
    import torch
    if dev.type != 'cuda':
        raise RuntimeError('The memory-share validation requires a CUDA GPU.')
    if not 0 < float(gib) <= 128:
        raise ValueError('try_alloc_gb must be between 0 and 128 GiB.')
    try:
        return torch.empty(int(float(gib) * 1024 ** 3), dtype=torch.uint8, device=dev)
    except torch.cuda.OutOfMemoryError as error:
        fraction = float(os.getenv('PACT_MEMORY_FRACTION', '1'))
        raise RuntimeError(f'Allocation exceeded its {fraction:.0%} memory share or available device memory; reduce try_alloc_gb or request a larger share.') from error
