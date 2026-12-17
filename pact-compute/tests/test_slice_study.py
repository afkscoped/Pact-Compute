import pytest
from pact.platform import slice_study as study


def test_registered_openb_study():
    report = study.study()
    assert report['provenance'] == 'simulated'
    assert [(r['placed'], r['requested'], r['reserved']) for r in report['snapshots'][:4]] == [
        (300, 237010, 300000), (360, 266040, 294500),
        (375, 272430, 286750), (382, 275450, 275450)]
    for r in report['chronological']:
        assert r['submitted'] + r['excluded'] == 80
        assert r['finished'] + r['running'] + r['waiting'] == r['submitted']
        assert sum(q['starts'] for q in r['queues'].values()) == r['finished'] + r['running']


def test_tampering_fails_closed(monkeypatch, tmp_path):
    path = tmp_path / study.PODS.name
    path.write_text('altered')
    monkeypatch.setattr(study, 'PODS', path)
    with pytest.raises(ValueError, match='hash mismatch'):
        study.demand()
