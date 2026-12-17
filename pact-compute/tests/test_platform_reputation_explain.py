"""Reputation page: the filled-in formula equals the platform's own functions, the simulated GPUs replay the platform's
update and sampling rules, and the comparison with fixed-rate sampling is reproducible."""
import math

from pact.platform import reputation_explain as rx
from pact.platform import verification


def test_formula_matches_platform_functions():
    for alpha, beta in [(2, 1), (20, 1), (5, 9), (200, 1), (1, 40)]:
        f = rx.formula(alpha, beta)
        assert f['rep'] == round(verification.reputation(alpha, beta), 4)
        assert f['p'] == verification.sampling_rate(alpha, beta)
        assert math.isclose(f['raw'], (1 - alpha / (alpha + beta)) * 1.5 + 1 / math.sqrt(alpha + beta), abs_tol=1e-4)
    assert rx.formula(2, 1)['binds'] == 'ceiling'
    assert rx.formula(10_000, 1)['binds'] == 'floor'
    assert rx.formula(20, 1)['binds'] == 'formula'
    assert '20 / (20 + 1) = 0.952' in rx.formula(20, 1)['rep_text']


def test_caught_within_formula():
    assert rx.caught_within(0.5, 1) == 0.5
    assert math.isclose(rx.caught_within(0.1, 10), 1 - 0.9 ** 10)
    assert math.isclose(rx.caught_within(0.2, 3, cheat_rate=0.5), 1 - 0.9 ** 3)


def test_simulated_gpus_replay_the_platform_rules():
    sim = rx.simulate(jobs=60, trials=200)
    honest, cheater = sim['gpus']
    assert sim['provenance'] == 'simulated' and honest['id'] == 'sim-honest' and cheater['id'] == 'sim-cheater'
    alpha, beta = rx.NEW_GPU
    for row in honest['rows']:
        assert row['p'] == verification.sampling_rate(alpha, beta)
        assert row['sampled'] == (row['roll'] < row['p'])
        assert not row['cheated'] and row['result'] in ('passed', 'not checked')
        if row['sampled']:
            alpha, beta = verification.update_reputation(alpha, beta, True, 1)
        assert (row['alpha'], row['beta']) == (alpha, beta)
    assert honest['caught_at'] is None and honest['final']['rep'] > 0.9
    caught = [r for r in cheater['rows'] if r['result'] == 'caught']
    assert caught and cheater['caught_at'] == caught[0]['job']
    assert all(r['sampled'] and r['cheated'] for r in caught)
    assert cheater['final']['rep'] < honest['final']['rep'] and cheater['final']['p'] > honest['final']['p']
    # both GPUs used the same dice
    assert [r['roll'] for r in honest['rows']] == [r['roll'] for r in cheater['rows']]


def test_comparison_is_seeded_and_adaptive_beats_same_budget_fixed_rate_early():
    a = rx.simulate(jobs=60, trials=300)
    b = rx.simulate(jobs=60, trials=300)
    assert a['comparison'] == b['comparison']
    curve = a['comparison']['curve']
    assert all(x['adaptive'] <= y['adaptive'] for x, y in zip(curve, curve[1:]))
    tenth = curve[9]
    assert tenth['adaptive'] > tenth['fixed_same_budget'] > tenth['fixed_base']
    assert abs(tenth['fixed_same_budget'] - tenth['fixed_same_budget_formula']) < 0.08  # Monte Carlo agrees with 1-(1-pc)^m
