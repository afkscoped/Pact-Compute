"""Policy -> pattern -> LTLf -> DFA: robustness of the compiler (paraphrases, negation, unsupported sentences) and
each compiled DFA checked against the LTLf finite-trace semantics and against hand-written references."""
import itertools

import pytest

from pact.campus import compiler, dfa
from pact.platform import shield


def compile_one(sentence):
    clauses, issues = compiler.compile_local(sentence)
    return (clauses[0].pattern, clauses[0].key()) if clauses else ('REJECTED', tuple(i['code'] for i in issues))


PARAPHRASES = [
    ['Lab GPU sessions are limited to 4 hours unless a TA approves.',
     'Jobs on lab GPUs must finish within four hours unless approved by a TA.',
     'A single job cannot occupy a lab GPU for more than 4 hours unless a TA approves.'],
    ['Each student is limited to two concurrent GPUs.',
     'Students must not use over 2 GPUs simultaneously.',
     'A student may hold at most 2 GPUs at the same time.'],
    ['A job starts only after its quote is accepted.', 'Jobs must not be dispatched until the quote has been accepted.'],
    ['During assignment deadline weeks, no owner may charge more than 1.6 credits per GPU-hour.',
     'Owners must not price above 1.6 credits/GPU-hour in deadline weeks.'],
    ['Prices may be updated at most once every 4 hours.', 'An owner must not change their price more than once per 4 hours.'],
    ['No single price increase may exceed 25 percent.', 'Owners cannot increase rates by over 25 per cent in one step.'],
    ['Accepted course jobs must finish or the student is notified before the deadline.',
     'Course jobs that were accepted cannot silently miss their deadline; they finish or the student gets a warning first.'],
    ['CSE lab GPUs are reserved for CS-501 students from 8 pm to 8 a.m.', 'Lab GPUs are set aside for CS-501 between 20:00 and 08:00.'],
]


@pytest.mark.parametrize('group', PARAPHRASES, ids=lambda g: g[0][:30])
def test_paraphrases_compile_to_the_same_clause(group):
    results = {compile_one(s) for s in group}
    assert len(results) == 1, results
    assert next(iter(results))[0] != 'REJECTED'


NEGATED = ['Lab GPU sessions are not limited to 4 hours.',
           'There is no limit on lab GPU sessions longer than 4 hours.',
           'Students have unlimited concurrent GPUs.',
           'The 4 hour limit on lab GPU sessions is lifted during exams.',
           'Lab GPUs are no longer reserved for CS-501 from 8 pm to 8 a.m.']


@pytest.mark.parametrize('sentence', NEGATED)
def test_negations_are_rejected_not_compiled_as_the_rule(sentence):
    assert compile_one(sentence) == ('REJECTED', ('negated',))


def test_prohibitions_are_rules_not_negations():
    for sentence in ('Students must not use over 2 GPUs simultaneously.', 'Owners cannot increase rates by over 25 per cent in one step.',
                     'During assignment deadline weeks, no owner may charge more than 1.6 credits per GPU-hour.'):
        assert compile_one(sentence)[0] != 'REJECTED', sentence


@pytest.mark.parametrize('sentence', ['Please use the GPUs responsibly.', 'Prices should not change too often.', 'GPUs are great.'])
def test_unsupported_or_vague_sentences_are_rejected(sentence):
    assert compile_one(sentence)[0] == 'REJECTED'


def test_shield_grammar_rejects_unsupported_sentences():
    for bad in ('please be kind', 'students may hold unlimited gpus', 'no new work on gpus that look hot'):
        with pytest.raises(shield.RuleError):
            shield.compile_rule(bad)


# ------------------------------------------------------------------------------------------- DFA vs semantics

CAMPUS = [('window_reserved', {'pool': 'lab', 'course': 'CS-501', 'start_hour': 20, 'end_hour': 8}),
          ('max_runtime', {'pool': 'lab', 'hours': 4, 'exception': 'ta_approval'}),
          ('max_runtime', {'pool': 'hpc', 'hours': 2, 'exception': None}),
          ('price_cap', {'credits': 1.6, 'phase': 'deadline'}),
          ('price_cap', {'credits': 2, 'phase': 'always'}),
          ('price_cooldown', {'hours': 4}),
          ('max_price_jump', {'percent': 25}),
          ('deadline_response', {}),
          ('precedence', {}),
          ('quota', {'gpus': 2}),
          ('quota', {'gpus': 3})]
SHIELD = [(p, shield.compile_rule(s).params) for p, s in [
    ('pool_only', 'project vision runs only on pool a100'),
    ('temperature_guard', 'no new work on gpus hotter than 85 c'),
    ('reputation_floor', 'train workloads need gpus with reputation at least 0.8'),
    ('quiet_hours', 'no batch workloads start between 22:00 and 6:00'),
    ('max_runtime', 'batch workloads must finish within 4 hours'),
    ('max_gpus_per_workload', 'a workload may use at most 2 gpus'),
    ('borrow_bound', 'no project may borrow more than 50% above its quota for longer than 2 hours')]]


def automata():
    for pattern, slots in CAMPUS:
        yield f'campus:{pattern}', dfa.campus(pattern, slots)
    for pattern, params in SHIELD:
        yield f'shield:{pattern}', dfa.shield(pattern, params)


def traces(letters, longest):
    for n in range(1, longest + 1):
        yield from (list(t) for t in itertools.product(letters, repeat=n))


@pytest.mark.parametrize('name,automaton', list(automata()), ids=lambda x: x if isinstance(x, str) else '')
def test_dfa_is_complete_and_violations_are_sinks(name, automaton):
    letters = [a['letter'] for a in automaton['alphabet']]
    ids = {s['id'] for s in automaton['states']}
    assert automaton['initial'] in ids
    for state in ids:
        assert set(automaton['delta'][state]) == set(letters), (name, state)
        assert set(automaton['delta'][state].values()) <= ids
    for s in automaton['states']:
        if s['violation']:
            assert not s['accepting'] and set(automaton['delta'][s['id']].values()) == {s['id']}
    assert automaton['dwyer']['template'] and automaton['dwyer']['binding']
    for verdict, trace in automaton['examples'].items():
        assert dfa.accepts(automaton, trace) == (verdict == 'satisfied'), (name, verdict, trace)


@pytest.mark.parametrize('name,automaton', [(n, a) for n, a in automata() if a['formula']], ids=lambda x: x if isinstance(x, str) else '')
def test_dfa_accepts_exactly_the_traces_the_ltlf_formula_holds_on(name, automaton):
    letters = [a['letter'] for a in automaton['alphabet']]
    for trace in traces(letters, 6 if len(letters) <= 3 else 5):
        assert dfa.accepts(automaton, trace) == dfa.holds(automaton['formula'], trace), (name, trace)


# Hand-written references: what each rule means, written directly over the event list, independent of the DFA builder.

def ref_window(trace):
    inside = False
    for e in trace:
        if e == 'window_opens':
            inside = True
        elif e == 'window_closes':
            inside = False
        elif e == 'other_course_starts' and inside:
            return False
    return True


def ref_runtime(trace, done=('job_finishes', 'ta_approves')):
    owed = False
    for e in trace:
        if e == 'job_starts':
            owed = True
        elif e in done:
            owed = False
        elif e == 'limit_reached' and owed:
            return False
    return not owed


def ref_precedence(trace):
    for e in trace:
        if e == 'quote_accepted':
            return True
        if e == 'job_starts':
            return False
    return True


def ref_cooldown(trace):
    cooling = False
    for e in trace:
        if e == 'price_changes':
            if cooling:
                return False
            cooling = True
        elif e == 'cooldown_over':
            cooling = False
    return True


def ref_quota(limit):
    def check(trace):
        held = 0
        for e in trace:
            held = held + 1 if e == 'gpu_taken' else max(0, held - 1)
            if held > limit:
                return False
        return True
    return check


REFERENCES = [(('window_reserved', CAMPUS[0][1]), ref_window), (('max_runtime', CAMPUS[1][1]), ref_runtime),
              (('max_runtime', CAMPUS[2][1]), lambda t: ref_runtime(t, ('job_finishes',))),
              (('precedence', {}), ref_precedence), (('price_cooldown', {'hours': 4}), ref_cooldown),
              (('quota', {'gpus': 2}), ref_quota(2)), (('quota', {'gpus': 3}), ref_quota(3)),
              (('max_price_jump', {'percent': 25}), lambda t: 'big_increase' not in t)]


@pytest.mark.parametrize('case,reference', REFERENCES, ids=lambda x: x[0] if isinstance(x, tuple) else '')
def test_compiled_dfa_matches_hand_written_reference(case, reference):
    automaton = dfa.campus(*case)
    letters = [a['letter'] for a in automaton['alphabet']]
    for trace in traces(letters, 6):
        assert dfa.accepts(automaton, trace) == reference(trace), (case, trace)


def test_compiled_sentence_reaches_its_dfa_end_to_end():
    clauses, _ = compiler.compile_local('Lab GPU sessions are limited to 4 hours unless a TA approves.')
    automaton = dfa.campus(clauses[0].pattern, clauses[0].slots)
    assert automaton['dwyer']['pattern'] == 'Response'
    steps = dfa.run(automaton, ['job_starts', 'limit_reached'])
    assert [s['verdict'] for s in steps] == ['open', 'violated']
    assert [s['verdict'] for s in dfa.run(automaton, ['job_starts', 'ta_approves'])] == ['open', 'accepting']


def test_per_user_cap_has_no_finite_dfa_and_says_why():
    rule = shield.compile_rule('students may hold at most 2 gpus between 9:00 and 17:00')
    assert dfa.shield(rule.pattern, rule.params) is None
    assert 'no finite DFA' in dfa.NO_DFA[rule.pattern]
