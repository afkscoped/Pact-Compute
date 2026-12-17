"""Local owner guard. A latched incident requires an agent restart after inspection."""
import math
import os

GTX_1650_MAX_LIMIT = 70  # this card reached 86-87 C under load; its owner may allow work only with a stop at or below 70 C
SOFT_MARGIN = 10  # laptop drivers report sw_thermal_slowdown at idle, so it counts only this close to the limit


def _limit(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def monitor_only(gpus, approved_limit, allow_1650=None):
    # A mixed laptop inventory is restricted as a unit, including CUDA warm-up.
    if allow_1650 is None:
        allow_1650 = os.getenv('PACT_ALLOW_GTX1650') == '1'
    names = [str(g.get('name') or '').upper() for g in gpus]
    limit = _limit(approved_limit)
    gtx_ok = allow_1650 and limit is not None and limit <= GTX_1650_MAX_LIMIT
    return (not names or any(not n or ('1650' in n and not gtx_ok) for n in names)
            or (not approved_limit and any('3060' in n or '4050' in n for n in names)))



class Guard:
    def __init__(self, limit, max_age=3):
        self.limit = float(limit)
        if not math.isfinite(self.limit) or not 0 < self.limit < 100:
            raise ValueError('Set PACT_OWNER_TEMP_C to the owner-approved stop temperature.')
        self.max_age = max_age
        self.latest = {}
        self.incident = None

    def observe(self, rows, captured):
        latest = {}
        for row in rows:
            flags = row.get('throttle')
            if (not isinstance(flags, list) or not all(isinstance(f, str) for f in flags)
                    or row.get('throttle_available') is False):
                continue
            latest[row['index']] = (captured, row.get('temp_c'), tuple(flags))
        self.latest = latest

    def reason(self, indices, now, running=False):
        if self.incident:
            return self.incident
        snapshot = self.latest
        reason = None
        for index in indices or [0]:
            at, temp, flags = snapshot.get(index, (0, None, ()))
            if type(temp) not in (int, float) or temp < 0 or not math.isfinite(temp) or not 0 <= now - at <= self.max_age:
                reason = 'Temperature missing or stale'
            elif temp >= self.limit or any(('thermal' in flag.lower() or 'slowdown' in flag.lower())
                                           and (flag != 'sw_thermal_slowdown' or temp >= self.limit - SOFT_MARGIN) for flag in flags):
                reason = 'Owner thermal stop'
            if reason:
                if running or reason == 'Owner thermal stop':
                    self.incident = reason
                break
        return reason
