"""One controlled embedded-scheduler cycle. No Kubernetes bindings or hardware measurements."""
import hashlib
import json
from dataclasses import asdict
from pact.platform.scheduler import GpuState, QueueState, Request, Running, schedule


def run():
    queues = [QueueState('borrower', None, quota=1), QueueState('owner', None, quota=1)]
    devices = [GpuState(f'g{i}', f'n{i}', 'test', 'a100-80-pcie', 'fraction', 81920) for i in range(2)]
    running = [Running('base','borrower','whole',[('g0',None)],preemptible=False),
               Running('loan','borrower','whole',[('g1',None)],over_quota=True)]
    pending = [Request('entitled','owner','whole',node_id='n1',created_at=1),
               Request('half','borrower','fraction-0.5',created_at=2),
               Request('quarter','borrower','fraction-0.25',created_at=3)]
    state = [[asdict(x) for x in items] for items in (queues,devices,running,pending)]
    plan = json.dumps(state,default=sorted,sort_keys=True)
    result = dict(provenance='embedded simulation', inputs=json.loads(plan),
                  input_sha256=hashlib.sha256(plan.encode()).hexdigest(), now=100, runs=[])
    for enabled in (False, True):
        decision = schedule(queues,devices,running,pending,now=100,allow_reclaim=enabled)
        allocated, waiting = set(decision.placements), set(decision.pending)
        if allocated & waiting or allocated | waiting != {p.id for p in pending}:
            raise ValueError('Request conservation failed')
        result['runs'].append(dict(allow_reclaim=enabled, admitted=sorted(allocated),
            waiting={k:v['code'] for k,v in decision.pending.items()}, displaced=sorted(decision.preemptions)))
    return result


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
