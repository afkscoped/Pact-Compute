"""Simulated job lengths come from real Alibaba openb jobs of the same kind, inside the template's range, and stay
the same for the same workload; an explicit length always wins."""
from types import SimpleNamespace

import pytest

from pact.platform import simulated
from pact.platform.workloads import TEMPLATES


def job(template, wid='w1', **params):
    return SimpleNamespace(id=wid, template=template, kind=None, spec={'params': params})


def test_length_is_a_real_trace_job_of_the_same_kind_within_the_template_range():
    if not simulated._trace_lengths():
        pytest.skip('openb trace not present')
    lo, hi = TEMPLATES['llm-inference']['minutes']
    seconds, source = simulated.trace_length(job('llm-inference'))
    assert lo * 60 <= seconds <= hi * 60 and 'openb' in source and 'inference' in source
    assert seconds in simulated._trace_lengths()['inference']
    assert simulated.trace_length(job('llm-inference')) == (seconds, source)
    assert simulated.planned_seconds(job('llm-inference')) == seconds
    assert simulated.planned_seconds(job('llm-inference', minutes=3)) == 180
    assert simulated.planned_seconds(job('llm-inference', sim_seconds=42)) == 42
