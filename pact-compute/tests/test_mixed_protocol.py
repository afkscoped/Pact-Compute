"""No hardware. All jobs, device IDs, quotes and attestations are test fixtures."""
import runpy
import time
from pathlib import Path
import pytest

from pact.platform.experiments import submit_mix

check = runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/check_t20.py'))['check']


def sample():
    jobs = []
    for i,role in enumerate(('compute','memory','training','inference','idle')):
        jobs.append(dict(parent=f'p{i}',job=f'j{i}',lease=f'l{i}',role=role,provenance='real',
                         chain_valid=True,telemetry_complete=True,status='succeeded',cancelled=False,
                         start_ms=0,end_ms=30000,uncertainty_ms=5000,progress=int(role!='idle'),charged_mc=0,
                         windows=[dict(start_ms=t,end_ms=t+10000,receipt=f'r{i}-{t}',status='verified')
                                  for t in (0,10000)]))
    return dict(jobs=jobs)


def test_lower_bound():
    data = sample()
    assert check(data)['common_ms'] == 10000
    assert check(data)['timing_eligible']
    data['jobs'][2]['uncertainty_ms'] += 1
    assert not check(data)['timing_eligible']
    assert check(dict(jobs=data['jobs'][:3]))['cohort'] == 3


@pytest.mark.parametrize('bad',[dict(parent='p2'),dict(status='queued'),dict(provenance='simulated'),
                                dict(telemetry_complete=False),dict(progress=0),dict(uncertainty_ms=-1)])
def test_reject_invalid_cohort(bad):
    data = sample()
    data['jobs'][0].update(bad)
    with pytest.raises(ValueError):
        check(data)


def test_reject_gap_or_duplicate():
    for bad in [dict(start_ms=11000),dict(receipt='r0-0')]:
        data = sample()
        data['jobs'][0]['windows'][1].update(bad)
        with pytest.raises(ValueError):
            check(data)


class Fake:
    balance = 5
    duplicate = False
    def __init__(self):
        self.created = []
        self.cancelled = []

    def get(self,path):
        name = path.split('/')[-1]
        return dict(id=name,state='ready',pool='lab',provenance='real',labels=dict(guarded_mix=70),
                    gpus=[dict(uuid='duplicate' if self.duplicate else name,model='test',sharing='whole',
                               metrics_at=time.time(),metrics=dict(temp_c=40,throttle=[]))])

    def post(self,path,item=None):
        if path.endswith('estimate'):
            return dict(node_id=item['node_id'],affordable=True,outlook='now',max_cost_cents=1,available_cents=self.balance)
        if path.endswith('cancel'):
            self.cancelled.append(path.split('/')[-2])
            return {}
        if item['node_id'] == 'b':
            raise ValueError('fixture rejection')
        self.created.append(item['node_id'])
        return dict(id=item['node_id'])


def test_budget_and_compensation():
    api = Fake()
    args = (api,'project',list('abcde'),'lab')
    api.balance = 4
    with pytest.raises(ValueError,match='Combined'):
        submit_mix(*args)
    api.balance,api.duplicate = 5,True
    with pytest.raises(ValueError,match='duplicate'):
        submit_mix(*args)
    assert not api.created
    api.duplicate = False
    with pytest.raises(ValueError,match='Partial submission'):
        submit_mix(*args)
    assert sorted(api.cancelled) == sorted(api.created) == list('acde')
