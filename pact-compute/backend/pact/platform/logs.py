"""Workload log lines reported by agents: kept in memory for live tails and appended to a file per workload."""
import threading
from collections import deque

from ..config import STATE

LOCK = threading.Lock()
TAILS = {}
DIR = STATE / 'workload-logs'


def append(workload_id, lines):
    if isinstance(lines, str):
        lines = lines.splitlines()
    lines = [str(line)[:2000] for line in lines][-500:]
    with LOCK:
        TAILS.setdefault(workload_id, deque(maxlen=2000)).extend(lines)
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        with (DIR / f'{workload_id}.log').open('a', encoding='utf-8') as handle:
            handle.write('\n'.join(lines) + '\n')
    except OSError:
        pass


def tail(workload_id, n=200):
    with LOCK:
        buf = TAILS.get(workload_id)
        if buf:
            return list(buf)[-n:]
    path = DIR / f'{workload_id}.log'
    if path.exists():
        return path.read_text(encoding='utf-8', errors='replace').splitlines()[-n:]
    return []
