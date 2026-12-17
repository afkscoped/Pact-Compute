"""Local owner guard. A latched incident requires an agent restart after inspection."""
import math


class Guard:
    def __init__(self, limit, max_age=3):
        self.limit = float(limit)
        if not math.isfinite(self.limit) or self.limit <= 0:
            raise ValueError('Set PACT_OWNER_TEMP_C to the owner-approved stop temperature.')
        self.max_age = max_age
        self.latest = {}
        self.incident = None

    def observe(self, rows, captured):
        self.latest = {row['index']: (captured, row.get('temp_c'), tuple(row.get('throttle') or ()))
                       for row in rows}

    def reason(self, indices, now, running=False):
        if self.incident:
            return self.incident
        snapshot = self.latest
        reason = None
        for index in indices or [0]:
            at, temp, flags = snapshot.get(index, (0, None, ()))
            if type(temp) not in (int, float) or not math.isfinite(temp) or not 0 <= now - at <= self.max_age:
                reason = 'Temperature missing or stale'
            elif temp >= self.limit or any('thermal' in flag for flag in flags):
                reason = 'Owner thermal stop'
            if reason:
                if running or reason == 'Owner thermal stop':
                    self.incident = reason
                break
        return reason
