"""Evidence cards keep failure, absence, age and sampling apart; the ablation and the appeal example add up."""
import pytest

from pact.platform import layers, verification

NOW = 1_000_000.0


def report(**change):
    base = {'provenance': 'real', 'sample_count': 60, 'gpus': [{'id': 'g', 'passport': {'status': 'ok', 'detail': 'fp32 60% of spec'}}],
            'challenges': [{'status': 'passed', 'deadline_ms': 900, 'issued_at': NOW - 60}], 'process': {'status': 'ok', 'shared_gpu': False},
            'physics': {'status': 'ok', 'findings': ['Consistent.']}, 'fingerprint': {'status': 'ok', 'label': 'batch'},
            'receipts': {'ok': True, 'count': 12, 'detail': '12 receipts'}, 'reexecution': {'status': 'equivalent', 'rel_tol': 1e-3}}
    return {**base, **change}


def status(name, r, **kw):
    return next(c for c in layers.cards(r, NOW, **{'passport_at': NOW - 100, **kw})['cards'] if c['layer'] == name)['status']


def test_a_complete_job_passes_all_six():
    r = layers.cards(report(), NOW, NOW - 100, 60)
    assert r['counts'] == {'passed': 6} and all(c['threshold'] and c['cannot_show'] for c in r['cards'])


@pytest.mark.parametrize('layer,change,expected', [
    ('L1', {'gpus': [{'id': 'g', 'passport': {'status': 'mismatch', 'detail': 'slow'}}]}, 'failed'),
    ('L1', {'gpus': [{'id': 'g', 'passport': {'status': 'retest', 'detail': 'hot'}}]}, 'unknown'),
    ('L1', {'gpus': [{'id': 'g', 'passport': None}]}, 'unknown'),
    ('L2', {'challenges': []}, 'not_sampled'),
    ('L2', {'challenges': [{'status': 'failed', 'deadline_ms': 900, 'issued_at': NOW - 9}]}, 'failed'),
    ('L2', {'challenges': [{'status': 'passed', 'deadline_ms': 900, 'issued_at': NOW - 7 * 3600}]}, 'stale'),
    ('L3', {'physics': {'status': 'unknown', 'findings': []}}, 'unknown'),
    ('L3', {'process': {'status': 'absent'}}, 'suspect'),
    ('L4', {'process': {'status': 'shared', 'shared_gpu': True}}, 'unknown'),
    ('L4', {'fingerprint': {'status': 'suspect', 'label': 'idle'}}, 'suspect'),
    ('L5', {'receipts': {'ok': False, 'count': 3, 'detail': 'broken'}}, 'failed'),
    ('L5', {'receipts': {'ok': None, 'count': 0}}, 'unknown'),
    ('L6', {'reexecution': {'status': 'not_sampled'}}, 'not_sampled'),
    ('L6', {'reexecution': {'status': 'mismatch'}}, 'failed'),
    ('L6', {'reexecution': {'status': 'inconclusive'}}, 'suspect')])
def test_each_outcome_has_its_own_state(layer, change, expected):
    assert status(layer, report(**change)) == expected


def test_an_old_passport_is_stale_and_a_failure_is_never_hidden():
    assert status('L1', report(), passport_at=NOW - 40 * 86400) == 'stale'
    r = layers.cards(report(reexecution={'status': 'mismatch'}), NOW, NOW - 1)
    assert r['overall']['layer'] == 'L6' and r['overall']['status'] == 'failed'


def test_simulated_jobs_never_claim_a_hardware_check():
    r = layers.cards(report(provenance='simulated', receipts={'ok': None, 'count': 0}), NOW)
    by = {c['layer']: c for c in r['cards']}
    assert by['L1']['status'] == by['L2']['status'] == 'not_applicable' and all(c['simulated'] for c in r['cards'])
    assert 'modelled' in by['L3']['scope']


def test_ablation_adds_up():
    r = layers.ablation(60)
    assert r == layers.ablation.__wrapped__(60)  # repeatable from the seed
    assert r['none']['detected']['count'] == 0
    for layer in verification_layers():
        assert r['without'][layer]['detected']['count'] <= r['all']['detected']['count']
        assert r['single'][layer]['detected']['count'] <= r['all']['detected']['count']
    assert r['all']['false_flags']['count'] == 0
    assert r['all']['abstained_hot_gpu']['count'] > 0 and r['without']['L1']['abstained_hot_gpu']['count'] == 0


def verification_layers():
    from pact.platform.verifier_eval import LAYERS
    return LAYERS


def test_appeal_reverses_by_adding_and_keeps_history():
    a = layers.appeal()
    wrong, undo, fresh = a['reputation_ledger']
    assert undo['reverses'] == 1 and undo['after'] == a['starting'] and wrong['after'] != wrong['before']
    assert fresh['after'] == verification.update_reputation(*a['starting'], True)
    assert a['comparison']['status'] == 'mismatch'
