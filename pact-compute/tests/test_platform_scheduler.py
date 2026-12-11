"""KAI-semantics scheduler model: quota, borrowing, reclaim, gangs, fractions, MIG and the shield hook."""
from pact.platform import catalog
from pact.platform.scheduler import GpuState, QueueState, Request, Running, schedule


def queues():
    return [QueueState('dept', None, quota=-1, limit=-1, leaf=False),
            QueueState('vision', 'dept', quota=2, limit=4, weight=2),
            QueueState('nlp', 'dept', quota=2, limit=-1, weight=1)]


def gpus(n=4, node_size=2, sharing='fraction', pool='a100', catalog_id='a100-80-pcie'):
    return [GpuState(f'n{i // node_size}:{i % node_size}', f'n{i // node_size}', pool, catalog_id, sharing) for i in range(n)]


def test_in_quota_request_is_placed_and_limit_blocks():
    d = schedule(queues(), gpus(), [], [Request('a', 'vision', count=2, preemptible=False)])
    assert len(d.placements['a']) == 2
    d = schedule(queues(), gpus(8), [], [Request('b', 'vision', count=5)])
    assert d.pending['b']['code'] == 'OVER_LIMIT'


def test_over_quota_needs_preemptible():
    d = schedule(queues(), gpus(), [], [Request('x', 'vision', count=3, preemptible=False)])
    assert d.pending['x']['code'] == 'OVER_QUOTA_NON_PREEMPTIBLE'
    d = schedule(queues(), gpus(), [], [Request('y', 'vision', count=3, preemptible=True)])
    assert len(d.placements['y']) == 3


def test_reclaim_borrowed_gpus_for_guaranteed_quota():
    cluster = gpus(4)
    borrowed = [Running('v1', 'vision', 'whole', [('n0:0', None)], started_at=1),
                Running('v2', 'vision', 'whole', [('n0:1', None)], started_at=2),
                Running('v3', 'vision', 'whole', [('n1:0', None)], started_at=3),
                Running('v4', 'vision', 'whole', [('n1:1', None)], started_at=4)]
    d = schedule(queues(), cluster, borrowed, [Request('n1', 'nlp', count=1, preemptible=False)], now=10)
    assert 'n1' in d.placements
    assert list(d.preemptions) == ['v4']  # newest borrower first
    assert d.preemptions['v4']['code'] == 'RECLAIMED'



def test_reclaim_takes_borrowed_work_before_in_quota_work_on_equal_start():
    # Found in CI on Windows: jobs started in the same clock tick tied, and an in-quota job could be reclaimed while
    # a job running on borrowed capacity kept its GPU.
    cluster = gpus(4)
    running = [Running('q1', 'vision', 'whole', [('n0:0', None)], started_at=5),
               Running('q2', 'vision', 'whole', [('n0:1', None)], started_at=5),
               Running('b1', 'vision', 'whole', [('n1:0', None)], started_at=5, over_quota=True),
               Running('b2', 'vision', 'whole', [('n1:1', None)], started_at=5, over_quota=True)]
    d = schedule(queues(), cluster, running, [Request('n1', 'nlp', count=1, preemptible=False)], now=10)
    assert 'n1' in d.placements and len(d.preemptions) == 1 and set(d.preemptions) <= {'b1', 'b2'}


def test_min_runtime_protects_from_reclaim():
    borrowed = [Running(f'v{i}', 'vision', 'whole', [(g.id, None)], started_at=1, protected_until=100) for i, g in enumerate(gpus(4))]
    d = schedule(queues(), gpus(4), borrowed, [Request('n1', 'nlp', preemptible=False)], now=10)
    assert d.pending['n1']['code'] == 'NO_CAPACITY'


def test_gang_is_all_or_nothing_and_prefers_one_node():
    d = schedule(queues(), gpus(4), [Running('r', 'nlp', 'whole', [('n0:0', None)])], [Request('g', 'vision', count=3)])
    assert len(d.placements['g']) == 3
    d = schedule(queues(), gpus(4), [Running('r', 'nlp', 'whole', [('n0:0', None)]), Running('s', 'nlp', 'whole', [('n1:0', None)])],
                 [Request('g', 'vision', count=3)])
    assert d.pending['g']['code'] == 'GANG_WAIT'
    d = schedule(queues(), gpus(4), [], [Request('pair', 'vision', count=2)])
    assert len({gid.split(':')[0] for gid, _ in d.placements['pair']}) == 1


def test_fractions_share_a_gpu_and_binpack():
    pending = [Request(f'f{i}', 'vision', profile='fraction-0.5', created_at=i) for i in range(4)]
    d = schedule(queues(), gpus(4), [], pending)
    used = {gid for p in d.placements.values() for gid, _ in p}
    assert len(d.placements) == 4 and len(used) == 2  # four halves packed on two GPUs


def test_whole_only_gpu_refuses_fractions():
    d = schedule(queues(), gpus(2, sharing='whole'), [], [Request('f', 'vision', profile='fraction-0.5')])
    assert d.pending['f']['code'] == 'NO_CAPACITY'


def test_mig_profiles_respect_slot_layout():
    assert catalog.place_mig('a100-80-pcie', [], '4g.40gb') == 0
    assert catalog.place_mig('a100-80-pcie', [('4g.40gb', 0)], '4g.40gb') is None
    assert catalog.place_mig('a100-80-pcie', [('3g.40gb', 0)], '3g.40gb') == 4
    assert catalog.profile_units(None, 'mig-3g.40gb') == 0.5
    cluster = gpus(1, sharing='mig')
    d = schedule([QueueState('q', None, quota=-1)], cluster, [],
                 [Request('m1', 'q', profile='mig-3g.40gb'), Request('m2', 'q', profile='mig-3g.40gb', created_at=1),
                  Request('m3', 'q', profile='mig-1g.10gb', created_at=2)])
    assert set(d.placements) == {'m1', 'm2'}
    assert d.pending['m3']['code'] == 'NO_CAPACITY'  # memory slices exhausted after two 3g.40gb


def test_shield_veto_moves_or_blocks_placement():
    cluster = gpus(2)
    hot = {'n0:0'}

    def veto(req, chosen):
        gpu = chosen[0][0]
        return {'gpu_id': gpu.id, 'rule': 'temp', 'message': 'GPU above 85 C'} if gpu.id in hot else None

    d = schedule(queues(), cluster, [], [Request('a', 'vision')], veto=veto)
    assert d.placements['a'][0][0] != 'n0:0'
    hot.update({'n0:1', 'n1:0', 'n1:1'})
    d = schedule(queues(), cluster, [], [Request('b', 'vision')], veto=veto)
    assert d.pending['b']['code'] == 'SHIELD_BLOCKED'


def test_catalog_matches_nvml_names():
    assert catalog.match('NVIDIA GeForce RTX 4050 Laptop GPU') == 'rtx-4050-laptop'
    assert catalog.match('NVIDIA GeForce RTX 4060') == 'rtx-4060'
    assert catalog.match('NVIDIA A100 80GB PCIe') == 'a100-80-pcie'
    assert catalog.estimated_perf_factor('rtx-3060-laptop') == 1.0
    assert catalog.estimated_perf_factor('a100-80-pcie') > 3


def test_priority_preemption_within_a_queue_restores_quota():
    # vision (quota 2) runs two low-priority batch jobs; an inference job (non-preemptible, higher priority) arrives.
    running = [Running('b1', 'vision', 'whole', [('n0:0', None)], priority=20, started_at=1),
               Running('b2', 'vision', 'whole', [('n0:1', None)], priority=20, started_at=2)]
    d = schedule(queues(), gpus(4), running, [Request('inf', 'vision', preemptible=False, priority=90)], now=10)
    assert 'inf' in d.placements and list(d.preemptions) == ['b2']  # newest batch job yields, the queue is back at quota
    assert d.preemptions['b2']['code'] == 'PREEMPTED'
    # equal priority never displaces, and non-preemptible work is never a victim
    d = schedule(queues(), gpus(4), running, [Request('t', 'vision', preemptible=False, priority=20)], now=10)
    assert d.pending['t']['code'] == 'OVER_QUOTA_NON_PREEMPTIBLE' and not d.preemptions
    fixed = [Running(r.id, r.queue, r.profile, r.placement, preemptible=False, priority=20) for r in running]
    d = schedule(queues(), gpus(4), fixed, [Request('inf', 'vision', preemptible=False, priority=90)], now=10)
    assert 'inf' in d.pending and not d.preemptions


def test_work_placed_in_a_cycle_is_not_preempted_in_the_same_cycle():
    # Both vision requests look in-quota when sorted; the second ends up borrowing. The nlp request that follows
    # must wait for the next cycle rather than "reclaim" a job that was placed a moment ago and never started.
    pending = [Request('v1', 'vision', count=2, created_at=1), Request('v2', 'vision', count=2, created_at=2),
               Request('n', 'nlp', created_at=3)]
    qs = [QueueState('dept', None, quota=-1, leaf=False), QueueState('vision', 'dept', quota=2, weight=1),
          QueueState('nlp', 'dept', quota=2, weight=10)]  # nlp's larger weight sorts it after vision's requests
    d = schedule(qs, gpus(4), [], pending, now=10)
    assert {'v1', 'v2'} <= set(d.placements) and not d.preemptions and d.pending['n']['code'] == 'NO_CAPACITY'
