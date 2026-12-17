"""The studies behind the research questions: grid data handling, schedules, rule cost, pricing decisions and access counts."""
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pact.platform import studies

ROOT = Path(__file__).resolve().parents[1]


def row(start, end, forecast=100, actual=100):
    return {'from': start, 'to': end, 'intensity': {'forecast': forecast, 'actual': actual}}


def test_grid_keeps_gaps_and_reports_conflicts():
    g = studies.grid([row('2025-10-01T01:00Z', '2025-10-01T01:30Z'), row('2025-10-01T00:00Z', '2025-10-01T00:30Z'), row('2025-10-01T00:00Z', '2025-10-01T00:30Z', 100, 999),
                      row('2025-10-01T00:10Z', '2025-10-01T00:40Z'), row('2025-10-01T02:00', '2025-10-01T02:30'), {'from': 'x'}])
    assert [w['actual'] for w in g['windows']] == [100, 100] and len(g['gaps']) == 1 and g['completeness'] == 0.6667
    assert [p['row'] for p in g['problems']] == [2, 3, 4, 5]


def test_clock_change_hours_are_distinct_in_utc():
    """In London 01:00 to 02:00 happens twice on 26 October 2025. With offsets the two hours are separate windows."""
    g = studies.grid([row('2025-10-26T01:00+01:00', '2025-10-26T01:30+01:00', actual=10), row('2025-10-26T01:30+01:00', '2025-10-26T01:00+00:00', actual=20), row('2025-10-26T01:00+00:00', '2025-10-26T01:30+00:00', actual=30)])
    assert [w['actual'] for w in g['windows']] == [10, 20, 30] and not g['gaps'] and not g['problems']


def test_energy_is_split_at_grid_boundaries_and_missing_data_is_not_guessed():
    windows = [{'start': 0, 'end': 1800, 'actual': 100}, {'start': 1800, 'end': 3600, 'actual': 300}]
    r = studies.integrate([(1700, 1900, 36)], windows)
    assert [p['joules'] for p in r['parts']] == [3600, 3600] and r['grams'] == pytest.approx(0.1 + 0.3)
    r = studies.integrate([(3500, 3700, 36)], windows)
    assert r['joules_without_grid_data'] == 3600 and r['joules'] == 7200 and r['grams'] == pytest.approx(0.3)


def test_field_report_example():
    e = studies.energy_example()
    assert e['kwh'] == pytest.approx(0.000221333, abs=1e-9) and [c['intensity'] for c in e['cases']] == [32, 279]
    assert [c['grams'] for c in e['cases']] == [0.007083, 0.061752]


def test_schedules_respect_limits_and_the_forecast_never_sees_actuals():
    windows = studies.recorded()['windows']
    jobs = studies.arrivals(4)
    plan = studies.dispatch(jobs, lambda s: windows[s]['forecast'])
    used = {}
    for j in plan:
        assert j['start'] >= j['release']
        if not j['may_wait']:
            assert j['moved'] == 0
        if j['moved']:
            assert not j['missed'] and j['start'] - j['release'] <= 24
        for k in range(j['slots']):
            used.setdefault(j['start'] + k, []).append(j['project'])
    assert max(map(len, used.values())) <= 4 and max(v.count(p) for v in used.values() for p in v) <= 2
    changed = copy.deepcopy(windows)
    for w in changed:
        w['actual'] = 1
    assert studies.dispatch(jobs, lambda s: changed[s]['forecast']) == plan


def test_missing_grid_data_switches_the_optimisation_off():
    plan = studies.dispatch(studies.arrivals(4), lambda s: None)
    assert not any(j['moved'] for j in plan) and any('missing' in j['reason'] for j in plan)


def test_schedule_study_is_paired():
    r = studies.schedules()
    assert len(r['runs']) == 20 and all(len({round(run[m]['kwh'], 6) for m in ('immediate', 'forecast', 'oracle')}) == 1 for run in r['runs'])
    assert r['summary']['oracle']['saved_pct']['mean'] >= r['summary']['forecast']['saved_pct']['mean'] > 0


def test_rules_stop_every_unsafe_start_and_the_static_filter_does_not():
    r = studies.rule_cost()
    m = r['modes']
    assert m['enforced']['unsafe_starts'] == 0 < m['static']['unsafe_starts'] < m['shadow']['unsafe_starts']
    assert m['enforced']['refused'] == m['static']['refused'] and r['daytime_limit_cost_h']['mean'] > 0


def test_pricing_decides_once_per_agent_with_the_family_held_out():
    r = studies.pricing()
    assert all(sum(m[k] for k in ('tp', 'fp', 'fn', 'tn')) == 13 for m in r['methods'].values())
    assert r['missed'] == ['punisher_l1'] and r['methods']['passive']['tp'] == 0


def test_a_surge_is_not_flagged_and_coordination_is():
    m = studies.markets()['markets']
    assert [m[k]['flag'] for k in ('baseline', 'surge', 'coordinated')] == [False, False, True]
    assert m['surge']['jobs'] > 1.5 * m['baseline']['jobs']


def test_jain_and_swapped_names():
    assert studies.jain([1, 1]) == 1 and studies.jain([1, 0]) == .5 and studies.jain([0, 0]) is None
    s = studies.swapped()
    assert s['mirrored'] and not s['cases'][0]['owner_starts_while_protected'] and s['cases'][0]['owner_starts_after_protection']
    f = studies.fairness()
    assert f['jain'] == .9 and [v['kind'] for v in f['reclaims']] == ['reclaim', 'preempt']


def test_access_counts_every_request_once_and_hides_small_groups():
    r = studies.access()
    assert sum(g['shared queue']['asked'] for g in r['groups']) == r['requests']
    small = studies.access.__wrapped__(1, 2, 500)
    assert all(isinstance(g['shared queue'], str) for g in small['groups'])


def test_misuse_fixtures_and_decoder():
    m = studies.misuse()
    assert m['correct'] == m['of'] == 7
    d = studies.decoder()
    assert all(x['finished'] <= x['asked'] for x in d['rows']) and len({x['asked'] for x in d['rows'] if x['rate'] == 9}) == 1


def test_questions_name_what_is_missing():
    q = studies.questions()
    assert [x['id'] for x in q] == ['RQ1', 'RQ2', 'RQ3', 'RQ4', 'RQ5'] and all(x['pending'] and x['provenance'] for x in q)


def test_two_interpreters_with_different_hash_seeds_agree(tmp_path):
    code = ('import json,hashlib;from pact.platform import studies as s,sharing;'
            'print(hashlib.sha256(json.dumps([s.schedules(),s.rule_cost(),s.access(),s.markets(),s.institutions(),sharing.lab()],sort_keys=True,default=str).encode()).hexdigest())')
    seen = {subprocess.run([sys.executable, '-c', code], env={**os.environ, 'PYTHONPATH': str(ROOT / 'backend'), 'PYTHONHASHSEED': h}, capture_output=True, text=True, check=True).stdout.strip() for h in ('1', '77')}
    assert len(seen) == 1 and len(seen.pop()) == 64


def test_everything_is_json():
    json.dumps([studies.questions(), studies.misuse(), studies.institutions()], allow_nan=False)
