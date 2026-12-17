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
    guard.observe([dict(index=0, temp_c=0)], 11)
    assert guard.reason([0], 12) is None
    assert guard.reason([0, 1], 12)


def test_duration():
    assert probe_duration({}) == 12
    assert probe_duration({}, 8) == 8
    assert probe_duration({'duration_s': 60}) == 60
    with pytest.raises(ValueError):
        probe_duration({'duration_s': 10}, 9)
