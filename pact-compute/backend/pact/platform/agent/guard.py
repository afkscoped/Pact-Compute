"""Local owner guard. A latched incident requires an agent restart after inspection."""
import math


def monitor_only(gpus, approved_limit):
    # A mixed laptop inventory is restricted as a unit, including CUDA warm-up.
    names = [str(g.get('name') or '').upper() for g in gpus]
    return (not names or any(not n or '1650' in n for n in names)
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
            elif temp >= self.limit or any('thermal' in flag.lower() or 'slowdown' in flag.lower() for flag in flags):
                reason = 'Owner thermal stop'
            if reason:
                if running or reason == 'Owner thermal stop':
                    self.incident = reason
                break
        return reason
