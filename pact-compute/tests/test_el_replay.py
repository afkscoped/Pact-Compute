import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from compare_s2 import index, measure


def test_censored_and_failed_are_distinct():
    rows = index([dict(name=f'{i}-j{i}', arrival=2, started=start, outcome=state)
                  for i, (state, start) in enumerate([('waiting', None), ('completed', 2), ('failed', None)])])
    m = measure(rows, 10)
    assert m['pending_age_s'] == [8] and m['never_started'] == 2 and m['p95'] == 0
    with pytest.raises(ValueError):
        index([{'name': '1-job'}, {'name': '2-job'}])
