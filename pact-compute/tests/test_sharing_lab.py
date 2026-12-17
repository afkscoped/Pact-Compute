"""Sharing experiments: one parent per card, memory next to share, outages, stream repair, one energy total and rollback."""
import itertools
from types import SimpleNamespace as NS

from pact.platform import sharing

CARD = {'memory_mib': 6144}


def test_aliases_count_once_and_simulated_cards_have_no_parent():
    rows = [{'id': 'a', 'uuid': 'GPU-1', 'provenance': 'real'}, {'id': 'b', 'uuid': ' gpu-1 ', 'provenance': 'real'}, {'id': 'c', 'uuid': None, 'provenance': 'real'}, {'id': 's', 'uuid': 'GPU-1', 'provenance': 'simulated'}]
    c = sharing.capacity(rows)
    assert (c['physical_gpus'], c['listings_without_identity'], c['simulated_gpus']) == (1, 1, 1) and c['duplicates'] == [{'parent': 'gpu-1', 'ids': ['a', 'b']}]


def test_capability_marks_unknown_and_refuses_mig_and_the_monitor_only_card():
    gpu = NS(id='n:0', node_id='n', uuid='GPU-1', model='NVIDIA GeForce GTX 1650', catalog_id='gtx-1650', sharing='whole')
    node = NS(provenance='real', labels={'guarded_embeddings': 70}, agent_version='2', driver_version='1')
    c = sharing.capability(gpu, node, {})
    facts = {f['name']: f for f in c['facts']}
    assert not any(m['allowed'] for m in c['modes']) and facts['Usable memory now (MiB)']['known'] is False and facts['Rows merged into one batch']['value'] is False
    assert c['observed_share'] is None


def test_shares_and_memory_must_both_fit_and_the_way_out_works():
    for share, memory, other, other_memory in itertools.product((.25, .5, .75, 1.0), (500, 2000, 6000), (.25, .5, 1.0), (1000, 4000)):
        running = [{'share': other, 'memory_mib': other_memory}]
        r = sharing.admit(CARD, running, {'share': share, 'memory_mib': memory})
        fits = other < 1 and share < 1 and share + other <= 1 and memory + other_memory <= 6144 - 1024
        assert r['allowed'] == fits and (r['decided_by'] is None) == fits
        if r['alternative'] and r['alternative']['change'] == 'request':
            assert sharing.admit(CARD, running, {k: r['alternative'][k] for k in ('share', 'memory_mib')})['allowed']
    assert not sharing.admit({**CARD, 'monitor_only': True}, [], {'share': .5, 'memory_mib': 100})['allowed']


def test_sharing_never_creates_capacity_or_overlap():
    r = sharing.modes()
    assert len({m['rows'] for m in r['modes']}) == 1 and all(m['overlaps'] == 0 and m['finished'] == 480 for m in r['modes'])
    by = {m['mode']: m for m in r['modes']}
    assert by['four quarters']['mean_wait_s'] < by['one whole card']['mean_wait_s'] and by['four quarters']['switch_s'] > by['one whole card']['switch_s']


def test_predicted_rows_never_pay():
    r = sharing.hybrid()
    assert r['passed'] and r['frozen_at'] == 36 and r['predicted_during_outage'] > 0


def test_stream_repair_keeps_gaps_visible():
    r = sharing.stream_fixture()
    assert r['before']['missing'] == [7, 8, 20, 21, 22, 23] and r['before']['repeated'] == 4 and r['csv'].count(',gap') == 6
    assert r['matches_server'] and not r['after_resume']['missing'] and r['stale_after_silence'] == 'stale'


def test_shared_interval_conserves_units_and_energy():
    r = sharing.shared_bill()
    assert r['passed'] and r['charged_mc'] == 1000 and all(line['energy_j'] is None for line in r['lines'])
    assert sum(sharing.shared_bill(rate_mc_per_s=rate)['charged_mc'] == rate * 10 for rate in range(1, 60)) == 59


def test_whole_mode_returns_only_after_the_drain():
    steps = sharing.rollback()
    assert [s['whole_job_fits'] for s in steps] == [False, False, True, True] and steps[-1]['free_memory_mib'] == 81920 - 1024
