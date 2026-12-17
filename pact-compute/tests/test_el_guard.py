import pytest
from pact.platform.agent.guard import Guard
from pact.platform.workloads import probe_duration


@pytest.mark.parametrize('row,age', [({}, 1), ({'temp_c': 42}, 4), ({'temp_c': 75}, 1),
                                    ({'temp_c': 55, 'throttle': ['hw_thermal_slowdown']}, 1)])
def test_local_stop_latches(row, age):
    guard = Guard(75)
    guard.observe([dict(index=0, **row)], 10)
    assert guard.reason([0], 10 + age, running=True)
    guard.observe([dict(index=0, temp_c=40)], 20)
    assert guard.reason([0], 20)


def test_guard_recovery_before_work():
    guard = Guard(75)
    assert guard.reason([0], 10)
    guard.observe([dict(index=0, temp_c=0, throttle=[])], 11)
    assert guard.reason([0], 12) is None
    assert guard.reason([0, 1], 12)


def test_duration():
    assert probe_duration({}) == 12
    assert probe_duration({}, 8) == 8
    assert probe_duration({'duration_s': 60}) == 60
    with pytest.raises(ValueError):
        probe_duration({'duration_s': 10}, 9)


@pytest.mark.parametrize('field,changed', [('rows', 65), ('seed', 7), ('manifest', {'model': 'changed'})])
def test_matching_prefix_does_not_clear_different_batch(field, changed):
    from pact.platform.verification import compare_results
    a = dict(rows=64, seed=1, manifest={'model': 'a'}, summary=[1.0]*72)
    assert compare_results(a, {**a, field: changed})['status'] == 'incomplete'


@pytest.mark.parametrize('model,limit,restricted', [('GTX 1650', '70', True), ('RTX 3060', None, True),
                                                   ('RTX 4050', None, True), ('RTX 4050', '70', False)])
def test_restricted_inventory(model, limit, restricted):
    from pact.platform.agent.guard import monitor_only
    assert monitor_only([dict(name=model)], limit) is restricted


@pytest.mark.parametrize('flags', [None, [None], ['hw_slowdown'], ['THERMAL'], 'invalid'])
def test_guard_requires_valid_throttle_signal(flags):
    guard = Guard(70)
    guard.observe([dict(index=0, temp_c=40, throttle=flags)], 10)
    assert guard.reason([0], 11, running=True)
    assert guard.incident
