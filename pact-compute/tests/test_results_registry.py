"""The results registry reads every number from a committed result file, with its hash and provenance, so the console,
the deck and the paper quote the same, traceable values."""
import hashlib
import json

from pact.platform import evidence

PROVENANCE = {'measured', 'real-trace', 'calibrated', 'modelled', 'simulated'}


def test_every_entry_is_traceable_and_unique():
    reg = evidence.registry()
    assert reg['missing'] == [] and len(reg['entries']) >= 25
    ids = [e['id'] for e in reg['entries']]
    assert len(ids) == len(set(ids))
    for e in reg['entries']:
        source = evidence.ROOT / e['source']
        assert source.exists() and hashlib.sha256(source.read_bytes()).hexdigest() == e['sha256']
        assert e['provenance'] in PROVENANCE and e['objective'] in evidence.OBJECTIVES and e['command']
        if e['ci95']:
            low, high = e['ci95']
            assert low <= e['value'] <= high or e['id'].startswith('real-')


def test_headline_numbers_match_their_sources():
    by_id = {e['id']: e for e in evidence.registry()['entries']}
    twin = json.loads(evidence.SOURCES['twin'].read_text(encoding='utf-8'))['results']
    off = [twin['dishonest_unverified'][s]['integrity']['fake_share_of_billing'] for s in twin['dishonest_unverified']]
    assert abs(by_id['twin-fake-billing-unverified']['value'] - sum(off) / len(off)) < 1e-4
    assert by_id['twin-fake-billing-verified']['value'] < 0.01 < by_id['twin-fake-billing-unverified']['value']
    assert by_id['rq3-automaton_motif_active-f1']['value'] > by_id['rq3-markup_threshold-f1']['value']
    assert by_id['verifier-cpu_only-naive-caught']['value'] == 1.0
    assert by_id['s1-2026-12-17-20n-s1-a-allocation']['provenance'] == 'simulated'  # KWOK nodes, real KAI


def test_bootstrap_is_reproducible_and_brackets_the_mean():
    values = [0.1, 0.4, 0.2, 0.3, 0.5]
    assert evidence.bootstrap(values) == evidence.bootstrap(values)
    low, high = evidence.bootstrap(values)
    assert low <= 0.3 <= high and evidence.bootstrap([1.0]) is None


def test_openb_proxy_evidence():
    entries = {e['id']: e for e in evidence.registry()['entries']}
    for key in ('duration', 'power'):
        item = entries['real-openb-' + key]
        data = json.loads((evidence.ROOT / item['source']).read_text())
        metric = 'seconds' if key == 'duration' else 'power_w'
        errors = [abs(r['predicted_' + metric] / r[metric] - 1) for r in data['runs']]
        assert len(errors) == 20 and round(sum(errors) * 100 / 20, 3) == item['value']


def test_calibration_and_carbon_entries_match_their_reports():
    by_id = {e['id']: e for e in evidence.registry()['entries']}
    val = json.loads(evidence.SOURCES['calibration'].read_text(encoding='utf-8'))['validation']
    pair = val['leave_one_gpu_out'][0]
    key = f'calibration-{pair["fit_on"]}-to-{pair["test_on"]}-power-mape'
    assert by_id[key]['value'] == pair['power']['mape_pct'] and by_id[key]['provenance'] == 'calibrated'
    assert by_id['calibration-holdout-burn-power-mape']['value'] == val['temporal_holdout']['power_mape_pct']
    carbon = json.loads(evidence.SOURCES['carbon'].read_text(encoding='utf-8'))['summary']
    saved = by_id['carbon-aware-job-co2-saved']
    assert saved['value'] == carbon['job_co2_saved_pct']['mean'] and saved['ci95'] == carbon['job_co2_saved_pct']['ci95']
    assert by_id['carbon-deadline-miss-aware']['provenance'] == 'simulated'


def test_twin_validation_numbers_come_from_the_validation_report():
    by_id = {e['id']: e for e in evidence.registry()['entries']}
    d = json.loads(evidence.SOURCES['twin_validation'].read_text(encoding='utf-8'))
    rc = d['known_answers']['quota reclaim and inference p95 wait (paper setup)']
    rows = rc['per_seed']
    ratio = sum(r['reclaim']['p95_started_s'] for r in rows) / sum(r['no_reclaim']['p95_started_s'] for r in rows) - 1
    assert abs(by_id['twinval-reclaim-inference-p95-pooled']['value'] - ratio) < 1e-4 and by_id['twinval-reclaim-inference-p95-pooled']['n'] == len(rows) == 10
    censored = by_id['twinval-reclaim-inference-p95-censored']
    assert censored['ci95'][1] < 0 and censored['provenance'] == 'simulated'  # reclaim helps once unstarted jobs are counted
    kai = {c['s1_file']: c for c in d['against_real_kai'] if not c['twin_overrides']}
    run = kai['2026-12-17-20n-s1-a.json']
    assert by_id['twinval-2026-12-17-20n-s1-a-allocation-error']['value'] == round(run['twin']['gpu_allocation'] - run['kai']['gpu_allocation'], 4)
    assert abs(by_id['twinval-2026-12-17-100n-s1-allocation-error']['value']) < 0.02
    assert not any(e['id'].startswith('twinval-') and 'cycle' in e['claim'] for e in by_id.values())  # sensitivity rows are not headline numbers
