"""Offline timing check on redacted, already verified T20 records. No network or GPU."""
import hashlib
import json
import sys
from pathlib import Path


def check(record):
    jobs = record['jobs']
    if len(jobs) not in (3,5):
        raise ValueError('A separate three- or five-device cohort is required')
    roles = {'compute','memory','training','inference','idle'}
    if len({j['role'] for j in jobs} & roles) != len(jobs):
        raise ValueError('Require unique workload roles')
    for field in ('parent','job','lease'):
        ids = {j[field].strip().lower() for j in jobs}
        if '' in ids or len(ids) != len(jobs):
            raise ValueError('Missing or repeated ' + field)
    seen, starts, ends = set(), [], []
    for j in jobs:
        if (j['provenance'] != 'real' or j['status'] != 'succeeded' or j['chain_valid'] is not True
                or j['telemetry_complete'] is not True or j['cancelled'] is not False):
            raise ValueError('Missing physical completion, chain or telemetry evidence')
        if any(type(j[k]) is not int or j[k] < 0 for k in
               ('start_ms','end_ms','uncertainty_ms','progress','charged_mc')):
            raise ValueError('Expected nonnegative integers')
        if (j['role'] == 'idle') != (j['progress'] == 0):
            raise ValueError('Progress contradicts workload role')
        windows = j['windows']
        if not windows:
            raise ValueError('No verified meter windows')
        cursor = windows[0]['start_ms']
        if cursor < j['start_ms']:
            raise ValueError('Window before execution')
        starts.append(cursor + j['uncertainty_ms'])
        for window in windows:
            receipt = window['receipt'].strip().lower()
            if not receipt or receipt in seen:
                raise ValueError('Missing or repeated receipt')
            seen.add(receipt)
            if (window['status'] != 'verified' or type(window['start_ms']) is not int
                    or type(window['end_ms']) is not int or window['start_ms'] != cursor
                    or window['end_ms'] != cursor+10000 or window['end_ms'] > j['end_ms']):
                raise ValueError('Non-contiguous or unverified meter interval')
            cursor += 10000
        ends.append(cursor - j['uncertainty_ms'])
    common = max(0,min(ends)-max(starts))
    return dict(scope='offline timing only, input attestations not authenticated',
                cohort=len(jobs), common_ms=common, timing_eligible=common >= 10000,
                charged_mc=sum(j['charged_mc'] for j in jobs))


if __name__ == '__main__':
    data = Path(sys.argv[1]).read_bytes()
    try:
        result = check(json.loads(data))
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        sys.exit('Invalid or incomplete evidence. Check the T20 schema and verified windows.')
    print(json.dumps(dict(result, sha256=hashlib.sha256(data).hexdigest()), indent=2))
    sys.exit(0 if result['timing_eligible'] else 1)
