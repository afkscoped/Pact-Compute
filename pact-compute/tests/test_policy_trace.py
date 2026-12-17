"""Rule traces: text spans, the automaton against the enforcing check, unknown evidence, and the independent monitor."""
import itertools
import math

import pytest

from pact.platform import policy_trace as trace
from pact.platform import shield

GPU = {'id': 'g', 'pool': 'campus', 'site': 'campus', 'temp_c': 60, 'temp_age_s': 1, 'reputation': 0.9}
JOB = {'id': 'w', 'member': 'asha', 'role': 'consumer', 'project': 'vision', 'kind': 'train', 'units': 1, 'max_seconds': 3600}
H = 3600
CLOCK = lambda at: int(at // H) % 24  # noqa: E731


def rule(text):
    return shield.compile_rule(text, 'r')


def starts(*jobs, kind='train'):
    return [{'name': 'start', 'at': at, 'id': i, 'kind': kind, 'workload': {**JOB, 'id': i, 'kind': kind}} for i, at in jobs]


def test_slots_point_at_the_words_the_person_wrote():
    text = '  Students can hold at most 2 GPUs  between 9:00 and 18:00.'
    part, = trace.segments(text)
    assert part['supported'] and text[part['start']:part['end']] == part['text']
    for slot in part['slots']:
        assert text[slot['start']:slot['end']] == slot['text'] and slot['text'].strip()


def test_unsupported_text_is_kept_word_for_word_and_never_guessed():
    parts = trace.segments('Students should usually be nice; a workload may use at most 2 GPUs')
    assert [p['supported'] for p in parts] == [False, True]
    assert parts[0]['text'] == 'Students should usually be nice' and parts[0]['reason']


def test_automaton_and_enforcement_agree_on_every_combination():
    rules = [rule(t) for t in ('project vision runs only on pool campus', 'no new work on GPUs hotter than 80 C', 'a workload may use at most 2 GPUs',
                               'train workloads must finish within 2 hours', 'Students can hold at most 2 GPUs between 9:00 and 18:00')]
    seen = set()
    for pool, temp, units, seconds, kind, hour, held in itertools.product(('campus', 'twin'), (60, 80, 86, None), (0.5, 2, 3), (H, 2 * H, 3 * H), ('train', 'batch'), (8, 9, 17, 18), (0, 1.5)):
        for kind_of in ('admit', 'place'):
            action = {'type': kind_of, 'hour': hour, 'held_by_member': held, 'workload': {**JOB, 'units': units, 'max_seconds': seconds, 'kind': kind}, 'gpu': {**GPU, 'pool': pool, 'temp_c': temp}}
            for r in rules:
                d = trace.decide(r, action)
                assert d['consistent'] is not False, (r.text, action)
                if d['repair']:
                    assert d['repair']['works'], (r.text, action, d['repair'])
                seen.add(d['verdict'])
    assert seen == {'allowed', 'denied', 'unknown', 'not_applicable'}


@pytest.mark.parametrize('reading', [{'temp_c': None}, {'temp_c': math.nan}, {'temp_c': 50, 'temp_age_s': 31}])
def test_a_missing_or_old_temperature_is_unknown_and_still_stops_the_placement(reading):
    action = {'type': 'place', 'hour': 10, 'workload': JOB, 'gpu': {**GPU, **reading}}
    found = shield.check([rule('no new work on GPUs hotter than 80 C')], action)
    assert found['verdict'] == 'unknown'
    assert trace.decide(rule('no new work on GPUs hotter than 80 C'), action)['verdict'] == 'unknown'


def test_contradictory_pool_rules_are_reported():
    found = trace.explain('project vision runs only on pool campus. project vision runs only on pool twin')['conflicts']
    assert [c['kind'] for c in found] == ['conflict']


def test_monitor_handles_order_repeats_and_missing_ends():
    limit = rule('train workloads must finish within 2 hours')
    events = [{'name': 'end', 'at': 2 * H, 'id': 'ok', 'event_id': 'e2'}, {'name': 'end', 'at': 5, 'id': 'ghost'}, *starts(('ok', 0), ('lost', 10))]
    events += [{'name': 'end', 'at': 2 * H, 'id': 'ok', 'event_id': 'e2'}]
    r = trace.replay([limit], events, until=3 * H, clock=CLOCK)
    assert r['notes'] == {'repeated': 1, 'out_of_order': 3, 'end_without_start': 1}
    assert len(r['violations']) == 1 and 'lost' in r['violations'][0]['message'] and r['still_running'] == ['lost']


def test_an_end_exactly_at_the_limit_is_in_time_and_one_second_later_is_not():
    limit = rule('train workloads must finish within 2 hours')
    for end, broken in ((2 * H, 0), (2 * H + 1, 1)):
        r = trace.replay([limit], [*starts(('a', 0)), {'name': 'tick', 'at': end}, {'name': 'end', 'at': end, 'id': 'a'}], clock=CLOCK)
        assert len(r['violations']) == broken


def test_monitor_survives_a_restart_without_repeating_itself():
    limit = rule('train workloads must finish within 2 hours')
    first = trace.replay([limit], starts(('a', 0), ('b', H)), until=2.5 * H, clock=CLOCK)
    assert len(first['violations']) == 1
    second = trace.replay([limit], [{'name': 'end', 'at': 4 * H, 'id': 'b'}], until=5 * H, clock=CLOCK, state=first['state'])
    assert len(second['violations']) == 0 or all('b' in v['message'] for v in second['violations'])
    assert second['still_running'] == ['a']


def test_monitor_hour_comes_from_the_given_clock():
    quiet = rule('no train workloads between 9:00 and 18:00') if _supported('no train workloads between 9:00 and 18:00') else None
    if quiet is None:
        pytest.skip('phrase not in the grammar')
    assert trace.replay([quiet], starts(('a', 0)), clock=lambda at: 10)['violations']
    assert not trace.replay([quiet], starts(('a', 0)), clock=lambda at: 20)['violations']


def _supported(text):
    try:
        return rule(text)
    except shield.RuleError:
        return None


def test_refused_starts_never_reach_the_committed_list():
    cap = rule('a workload may use at most 2 GPUs')
    big = [{'name': 'start', 'at': 0, 'id': 'big', 'kind': 'train', 'workload': {**JOB, 'id': 'big', 'units': 4}}, {'name': 'end', 'at': 9, 'id': 'big'}]
    r = trace.compare([cap], big, until=10, clock=CLOCK)
    assert r['planned'][0]['verdict'] == 'denied' and r['committed']['events'] == 0 and not r['committed']['violations']
    assert len(r['without_prevention']['violations']) == 1 and len(r['without_prevention']['shortest_violating_prefix']) == 1


def test_fixed_scenarios_cover_all_three_verdicts():
    s = trace.scenarios()
    assert {c['verdict'] for d in s['decisions'] for c in d['cases']} == {'allowed', 'denied', 'unknown'}
    late, borrow = s['runtime']
    assert len(late['committed']['violations']) == 1 and borrow['committed']['violations']
    assert s['conflict'] and [x['supported'] for x in s['refused_text']] == [False, True]
