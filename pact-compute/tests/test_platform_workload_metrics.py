import json
import pytest

from pact.platform.workloads import sdk


def test_sdk_rejects_nonfinite_progress_before_writing(capsys):
    with pytest.raises(ValueError, match='JSON compliant'):
        sdk.progress(loss=float('nan'))
    assert capsys.readouterr().out == ''


def test_historical_nonfinite_metrics_remain_readable():
    from pact.platform.allocation import finite_metrics
    value = {'loss': float('nan'), 'nested': [float('inf'), -float('inf'), 4.5]}
    result = finite_metrics(value)
    assert result == {'loss': None, 'nested': [None, None, 4.5]}
    json.dumps(result, allow_nan=False)
    assert value['loss'] != value['loss']  # do not mutate signed source data
