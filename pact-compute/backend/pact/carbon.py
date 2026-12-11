import json
import os
import sys
import threading
import time
from datetime import datetime, timezone

import httpx

from .config import DATA, STATE
from .datasets import write_atomic


LIVE_CARBON = STATE / 'live-carbon.json'


def forecast_snapshot(zone, now):
    if not zone or not LIVE_CARBON.exists():
        return None
    try:
        data = json.loads(LIVE_CARBON.read_bytes())
    except (OSError, ValueError):
        return None
    if data['zone'] == zone and 0 <= now - data['retrieved_at'] <= 3600:
        return data
    return None


def refresh_gb():
    # NESO's public Great Britain national signal uses gCO2/kWh.
    now = time.time()
    start = datetime.fromtimestamp(now, timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    url = f'https://api.carbonintensity.org.uk/intensity/{start}/fw24h'
    response = httpx.get(url, timeout=10)
    response.raise_for_status()
    intervals = []
    for row in response.json()['data']:
        intensity = row['intensity']['forecast']
        if isinstance(intensity, (int, float)) and 0 <= intensity <= 2000:
            intervals.append({'start': datetime.fromisoformat(row['from']).timestamp(),
                              'end': datetime.fromisoformat(row['to']).timestamp(), 'intensity': intensity})
    if not intervals:
        raise ValueError('The forecast source returned no usable intervals.')
    snapshot = {'source': url, 'zone': 'GB', 'retrieved_at': now, 'unit': 'gCO2/kWh', 'intervals': intervals}
    write_atomic(LIVE_CARBON, json.dumps(snapshot).encode())
    return snapshot


def estimate(snapshot, start, end, power_w):
    if not snapshot or end <= start:
        return None
    total = 0.0
    cursor = start
    for interval in sorted(snapshot['intervals'], key=lambda item: item['start']):
        begin = max(cursor, interval['start'])
        finish = min(end, interval['end'])
        if finish <= begin:
            continue
        if begin > cursor:
            return None
        total += (finish - begin) * power_w * interval['intensity'] / 3_600_000
        cursor = finish
        if cursor >= end:
            return total
    return None


# ---------------------------------------------------------------- GB feed for the platform (/api/v2/carbon, twin)

MAX_AGE = 1800.0  # refetch the 24 h forecast after 30 minutes
RETRY_S = 300.0  # after a failed fetch, wait this long before trying again (a down API must not slow every page)
RECORDED = 'neso_gb_2025-10-01_to_2025-10-29.json'
_lock = threading.Lock()
_last_attempt = 0.0


def live_enabled():
    """PACT_LIVE_CARBON=0 turns the network fetch off. Tests never fetch unless they set it to 1."""
    value = os.getenv('PACT_LIVE_CARBON')
    if value is not None:
        return value == '1'
    return 'pytest' not in sys.modules


def _cached():
    try:
        return json.loads(LIVE_CARBON.read_bytes())
    except (OSError, ValueError):
        return None


def _covers(snap, now):
    return bool(snap and snap.get('zone') == 'GB' and any(i['start'] <= now < i['end'] for i in snap.get('intervals', [])))


def _recorded(now):
    """The recorded NESO sample mapped onto the next 24 h by time of day (UTC). Not today's grid: labelled as such."""
    try:
        rows = json.loads((DATA / RECORDED).read_text(encoding='utf-8'))['data']
        by_slot = {}
        for r in rows:  # later days overwrite earlier ones: the last recorded value for each half hour of the day
            value = r['intensity'].get('actual') or r['intensity'].get('forecast')
            if isinstance(value, (int, float)):
                start = datetime.fromisoformat(r['from']).timestamp()
                by_slot[int(start % 86400 // 1800)] = float(value)
    except (OSError, ValueError, KeyError):
        by_slot = {}
    first = now - now % 1800
    return [{'start': first + k * 1800, 'end': first + (k + 1) * 1800, 'intensity': by_slot.get(int((first + k * 1800) % 86400 // 1800), 200.0)}
            for k in range(48)]


def gb_feed(now=None):
    """GB grid carbon intensity now and for the next 24 h, with where it came from:
    live (NESO forecast fetched within 30 min), cached (an older fetch that still covers now) or recorded (the stored
    October 2025 sample by time of day, when nothing better is available)."""
    global _last_attempt
    now = now or time.time()
    snap = _cached()
    fresh = _covers(snap, now) and now - snap.get('retrieved_at', 0) <= MAX_AGE
    if not fresh and live_enabled() and now - _last_attempt >= RETRY_S and _lock.acquire(blocking=False):
        try:
            _last_attempt = now
            snap = refresh_gb()
            fresh = _covers(snap, now)
        except Exception:  # unreachable, slow or malformed: fall back below
            snap = _cached()
        finally:
            _lock.release()
    off = not live_enabled()
    if fresh:
        source, intervals, note = 'live', snap['intervals'], 'NESO national forecast for Great Britain.'
    elif _covers(snap, now):
        age = (now - snap.get('retrieved_at', now)) / 3600
        source, intervals = 'cached', snap['intervals']
        note = (f'Live fetching is switched off (PACT_LIVE_CARBON=0); showing the NESO forecast fetched {age:.1f} h ago.' if off else
                f'NESO forecast fetched {age:.1f} h ago; the live source could not be reached since.')
    else:
        source, intervals = 'recorded', _recorded(now)
        note = ('Live fetching is switched off (PACT_LIVE_CARBON=0); showing recorded NESO data from October 2025 by time of day, '
                'not today\'s grid.' if off else
                'Recorded NESO data from October 2025 by time of day, not today\'s grid: the live source is unavailable.')
    upcoming = sorted((i for i in intervals if i['end'] > now), key=lambda i: i['start'])[:48]
    current = next((i['intensity'] for i in upcoming if i['start'] <= now < i['end']), None)
    cleanest = min(upcoming, key=lambda i: i['intensity'], default=None)
    return {'zone': 'GB', 'unit': 'gCO2/kWh', 'source': source, 'note': note,
            'retrieved_at': snap.get('retrieved_at') if snap and source != 'recorded' else None,
            'intensity_now': current, 'cleanest': cleanest, 'intervals': upcoming}


def power_bound():
    raw = os.getenv('PACT_RUNNER_POWER_BOUND_W')
    if raw:
        bound = int(raw)
        if not 1 <= bound <= 10_000:
            raise ValueError('PACT_RUNNER_POWER_BOUND_W must be between 1 and 10000.')
        return bound
    return None
