import pytest
from pact.platform.work_tariff import Tariff, example, replay


def test_close_and_duplicate_reversal():
    result = example()
    assert not result['posted']
    assert (result['held_mc'], result['released_mc'], result['net_mc']) == (1200000, 300000, 850000)
    assert result['journal'] == [
        dict(kind='close', project=-900000, producer=720000, platform=180000),
        dict(kind='reversal', project=50000, producer=-40000, platform=-10000)]


def test_retries_split_and_scope():
    t = Tariff(120, 231)
    e = dict(fence=1, seq=0, start=0, end=120, tariff=t.digest, status='accepted')
    for n in (1, 6, 12):
        events = [dict(e, seq=i, start=120*i//n, end=120*(i+1)//n) for i in range(n)]
        result = replay(t, events + events + [dict(e, fence=2)])
        assert result['net_mc'] == 120*231 and result['decisions'][-1]['delta'] == 0
    for altered in (dict(e, end=121), dict(e, fence=0), dict(e, seq=2), dict(e, tariff='other'), dict(e, end=1)):
        with pytest.raises(ValueError):
            replay(t, [e, altered])
    with pytest.raises(ValueError):
        replay(t, [dict(e, status='rejected')], [[0]])
    assert replay(t, [dict(e, status='deferred')])['net_mc'] == 0
