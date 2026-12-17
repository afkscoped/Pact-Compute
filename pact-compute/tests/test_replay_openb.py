"""S1 replay script: its calculations on a tiny run worked out by hand, and its safety checks. No cluster is needed."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('replay_openb_k8s', ROOT / 'scripts' / 'replay_openb_k8s.py')
before = list(sys.path)
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)
sys.path[:] = before

T0 = 1000.0


def job(name, arrival, duration, profile='whole', count=1, project=0, kind='batch'):
    return {'name': name, 'arrival': arrival, 'duration': duration, 'profile': profile, 'count': count, 'kind': kind, 'project': project,
            'sim_seconds': duration / 2}


def line(at, kind, uid, workload, node='', group=''):
    return f'{at}\t{kind}|{uid}|id-{workload}|w-{uid}|2026-12-16T00:00:00Z|{node}|{group}|Running\n'


@pytest.fixture
def tiny():
    """4 GPUs, 2 projects with a quota of 1.6 each, speed 2, a window of 200 trace seconds = 100 real seconds."""
    plan = {'settings': {'nodes': 1, 'gpus': 4, 'projects': 2, 'speed': 2.0, 'quota_per_project': 1.6},
            'jobs': [job('a', 0, 100), job('b', 20, 1000, project=1), job('c', 40, 1000, 'fraction-0.25', project=1, kind='inference'),
                     job('d', 60, 1000, count=2), job('e', 180, 50), job('f', 199, 50)]}
    submitted = {n: {'name': n, 'id': f'id-{n}', 'at': T0 + at} for n, at in (('a', 0), ('b', 10), ('c', 21), ('d', 30), ('e', 91))}
    lines = [line(1001, 'ADDED', 'a1', 'a'), line(1002, 'MODIFIED', 'a1', 'a', 'n1'), line(1054, 'DELETED', 'a1', 'a', 'n1'),
             # b is evicted by KAI after 20 s and placed again 10 s later
             line(1012, 'ADDED', 'b1', 'b', 'n1'), line(1032, 'DELETED', 'b1', 'b', 'n1'), line(1032, 'ADDED', 'b2', 'b'),
             line(1042, 'MODIFIED', 'b2', 'b', 'n1'),
             line(1022, 'ADDED', 'c1', 'c', 'n1', 'g1'),
             # d is a gang: it starts with its second pod
             line(1031, 'ADDED', 'd1', 'd', 'n1'), line(1031, 'ADDED', 'd2', 'd'), line(1035, 'MODIFIED', 'd2', 'd', 'n1'),
             line(1093, 'ADDED', 'e1', 'e'), '1099.0\tMODI']
    final = {'id-a': {'status': 'succeeded', 'finished_at': 1055.0}, 'id-b': {'status': 'running', 'finished_at': None, 'evicted_events': 1},
             'id-e': {'status': 'succeeded', 'finished_at': 1130.0}}  # after the window: it does not count
    return plan, submitted, lines, final


def test_results_match_the_numbers_worked_out_by_hand(tiny):
    plan, submitted, lines, final = tiny
    out = replay.analyse(plan, submitted, replay.read_pods(lines), final, T0, T0 + 100)
    s = out['summary']
    assert (s['jobs_planned'], s['jobs_submitted'], s['jobs_completed'], s['jobs_waiting_at_end'], s['jobs_running_at_end_then_cancelled']) == (6, 5, 1, 1, 3)
    assert s['totals_agree'] and s['jobs_failed'] == 0 and s['jobs_waiting_never_started'] == 1
    # GPU seconds: a 52, b 20 + 58, c 0.25 x 78 = 19.5, d 69 + 65 -> 283.5 of 4 x 100
    assert s['gpu_allocation'] == pytest.approx(283.5 / 400, abs=1e-4)
    assert s['evictions'] == s['jobs_evicted'] == out['evictions_seen_by_pact'] == 1
    # Waits in trace seconds: a 4, b 24-20 = 4, c 44-40 = 4, d 70-60 = 10
    assert out['wait_seconds']['all'] == {'p50': 4.0, 'p95': 10.0, 'p99': 10.0, 'mean': 5.5, 'n': 4}
    x, y = (52 + 134) / 160, (78 + 19.5) / 160  # each project's GPU time / its quota
    assert s['jain_fairness'] == pytest.approx((x + y) ** 2 / (2 * (x * x + y * y)), abs=1e-4)
    assert [r['outcome'] for r in out['jobs']] == ['completed', 'running_at_end', 'running_at_end', 'running_at_end', 'waiting']
    assert out['platform_delay_wall_s']['overrun']['mean'] == pytest.approx(52 - 50)
    at = {p['t']: p for p in out['series']}
    assert at[60]['allocated_gpus'] == 2.25  # second 1030: a, b and a quarter of a GPU for c
    assert at[60]['fragmentation'] == pytest.approx(0.75 / 1.75, abs=1e-4)  # 0.75 free beside c, 1 whole GPU free
    assert at[180]['allocated_gpus'] == 3.25 and at[180]['waiting_jobs'] == 0  # second 1090: b, c and both pods of d
    assert at[180]['fragmentation'] == 1.0  # the only free GPU space is beside c
    # samples at 0, 80 (b is evicted and waits) and 160; and at 0, 100 and 200, the last moment of the window (e waits)
    by_80, by_100 = (replay.analyse(plan, submitted, replay.read_pods(lines), final, T0, T0 + 100, step)['series'] for step in (80, 100))
    assert [(p['allocated_gpus'], p['waiting_jobs']) for p in by_80] == [(0, 1), (3.25, 1), (3.25, 0)]
    assert (by_100[-1]['allocated_gpus'], by_100[-1]['waiting_jobs']) == (3.25, 1)


def test_the_plan_is_the_twins_own_sample():
    from pact.platform.twin import traces
    plan = replay.make_plan(4, 1, 1, 0.85, 3, 4)
    again = replay.make_plan(4, 1, 1, 0.85, 3, 4)
    nodes, jobs, _ = traces.sample_openb(4, 1, 1, load=0.85)
    assert json.dumps(plan) == json.dumps(again) and plan['jobs'] != replay.make_plan(4, 1, 2, 0.85, 3, 4)['jobs']
    assert plan['settings']['gpus'] == sum(n.gpus for n in nodes) and [j['duration'] for j in plan['jobs']] == [j.duration for j in jobs]
    assert plan['settings']['quota_per_project'] == round(plan['settings']['gpus'] * .8 / 3, 2)
    assert all(n['id'].startswith('s1-replay-') for n in plan['nodes']) and len({j['name'] for j in plan['jobs']}) == len(jobs)
    assert [j['project'] for j in plan['jobs']] == [j.tenant % 3 for j in jobs]


def test_it_refuses_any_other_cluster(monkeypatch):
    calls = []
    monkeypatch.setattr(replay, 'kubectl', lambda *a, **k: calls.append(a) or 'https://10.0.0.5:6443')
    for action in (['--clean'], ['--nodes', '2']):
        with pytest.raises(SystemExit, match='not at the local dev cluster'):
            replay.main(action)
    assert all(c[0] == 'config' for c in calls)


def test_cleanup_goes_by_name_and_label_only(monkeypatch):
    deleted = []

    def kubectl(*args, **_):
        if args[0] == 'config':
            return replay.SERVER
        if args[0] == 'delete':
            deleted.extend(x for x in args[1:] if not x.startswith('--'))
            return ''
        if args[1] == 'queues.scheduling.run.ai':
            return 'queue/dept-cse\nqueue/proj-vision-lab\nqueue/dept-s1-replay\nqueue/proj-s1-replay-00\n'
        assert args[2:4] in (('-l', 'pact.io/pool=s1-replay'), ('-l', 'pact.io/department=s1-replay'))
        return {'nodes': 'node/s1-replay-openb-1', 'namespaces': 'namespace/pact-s1-replay-00'}[args[1]]
    monkeypatch.setattr(replay, 'kubectl', kubectl)
    replay.clean()
    assert deleted == ['namespace/pact-s1-replay-00', 'node/s1-replay-openb-1', 'queue/proj-s1-replay-00', 'queue/dept-s1-replay']


def test_a_crashed_run_can_still_be_analysed(tiny, tmp_path):
    plan, submitted, lines, _ = tiny
    plan.update(nodes=[], trace={}, run={'t0': T0, 't_end': T0 + 100})
    (tmp_path / 'plan.json').write_text(json.dumps(plan))
    (tmp_path / 'submitted.jsonl').write_text('\n'.join(map(json.dumps, submitted.values())))
    (tmp_path / 'pods.tsv').write_text(''.join(lines))
    report = replay.results(tmp_path, tmp_path / 'copy' / 'x.json')
    assert report['summary']['totals_agree'] and 'SIMULATED' in report['label'] and 'REAL KAI' in report['label']
    assert json.loads((tmp_path / 'copy' / 'x.json').read_text())['jobs'] == report['jobs']


def test_a_job_that_ends_in_the_last_second_is_completed_not_evicted(tiny):
    # Found in the 2-node run: PACT notes the end one cycle after KAI freed the GPU, so the window closed in between.
    plan, submitted, lines, final = tiny
    lines = lines[:-1] + [line(1099, 'DELETED', 'b2', 'b', 'n1')]
    for status, outcome, evictions in (('stopping', 'completed', 1), ('admitted', 'waiting', 2)):
        final['id-b'] = {'status': status, 'finished_at': None}
        out = replay.analyse(plan, submitted, replay.read_pods(lines), final, T0, T0 + 100)
        assert (out['jobs'][1]['outcome'], out['jobs'][1]['evictions']) == (outcome, evictions) and out['summary']['totals_agree']


def test_a_pod_evicted_before_it_had_a_node_explains_the_failed_job(tiny):
    # Seen live: Kubernetes marks such a pod Failed while removing it, and PACT then fails the whole job.
    plan, submitted, lines, final = tiny
    lines = lines[:-1] + [line(1094, 'MODIFIED', 'e1', 'e').replace('Running', 'Failed'), line(1095, 'DELETED', 'e1', 'e').replace('Running', 'Failed')]
    final['id-e'] = {'status': 'failed', 'finished_at': 1094.5}
    s = replay.analyse(plan, submitted, replay.read_pods(lines), final, T0, T0 + 100)['summary']
    assert (s['jobs_failed'], s['jobs_failed_because_evicted_before_start'], s['evictions']) == (1, 1, 1) and s['totals_agree']


def test_kais_reasons_for_evictions_are_grouped():
    assert replay.eviction_reasons(['1|Pod a/b was preempted and rescheduled due to bin packing (resource consolidation) procedure',
                                    '7|(combined from similar events): Pod a/c was preempted and rescheduled due to bin packing (resource consolidation) procedure',
                                    '2|Pod a/d was preempted by higher priority workload a/e', '3|Pod a/f was preempted by workload b/g.', '|something new']) == {
        'bin packing (consolidation)': 8, 'GPU taken back for another project\'s share': 3, 'higher priority work of the same project': 2, 'other': 1}


def test_without_final_states_a_job_that_held_its_gpu_long_enough_is_completed(tiny):
    plan, submitted, lines, _ = tiny
    out = replay.analyse(plan, submitted, replay.read_pods(lines), {}, T0, T0 + 100)
    assert (out['summary']['jobs_completed'], out['summary']['evictions']) == (1, 1)


def test_a_pod_that_never_got_a_node_does_not_turn_a_finished_job_into_a_failed_one(tiny):
    plan, submitted, lines, final = tiny  # found in the 20-node runs: 5 jobs that succeeded were counted as failed
    lines = [line(1000.5, 'ADDED', 'a0', 'a'), line(1000.8, 'DELETED', 'a0', 'a'), *lines]
    out = replay.analyse(plan, submitted, replay.read_pods(lines), final, T0, T0 + 100)
    assert (out['jobs'][0]['outcome'], out['jobs'][0]['evictions']) == ('completed', 0)


def test_gpu_time_of_jobs_that_pact_left_on_the_cluster_is_shown(tiny):
    # Found in the 20-node runs: PACT ended a job in the moment KAI evicted its pod, and never deleted the Job.
    plan, submitted, lines, final = tiny
    lines = lines[:-1] + [line(1056, 'ADDED', 'a2', 'a', 'n1')]
    out = replay.analyse(plan, submitted, replay.read_pods(lines), final, T0, T0 + 100)
    s = out['summary']
    assert out['jobs'][0]['outcome'] == 'completed' and out['jobs'][0]['finished'] == 110.0 and s['totals_agree']
    assert s['jobs_left_on_the_cluster_after_their_end'] == 1
    assert s['gpu_allocation_to_jobs_already_ended_in_pact'] == pytest.approx(44 / 400, abs=1e-4)


def test_the_report_is_made_from_the_result_files(tiny, tmp_path):
    spec = importlib.util.spec_from_file_location('replay_report', ROOT / 'scripts' / 'replay_report.py')
    report = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(report)
    plan, submitted, lines, final = tiny
    plan['settings'].update(seed=1)
    plan.update(nodes=[], trace={}, run={'t0': T0, 't_end': T0 + 100, 'started': '2026-12-17T00:00:00+05:30', 'commit': 'abcdef123', 'command': 'python x --work C:/me --nodes 1',
                                         'uncommitted_changes': False, 'stop_reason': 'window ended'})
    for name, text in (('plan.json', json.dumps(plan)), ('submitted.jsonl', '\n'.join(map(json.dumps, submitted.values()))), ('pods.tsv', ''.join(lines)),
                       ('final.json', json.dumps(final)), ('system.jsonl', '{"cycles": 1, "cycle_ms": 500, "free_gb": 3, "error": null}')):
        (tmp_path / name).write_text(text)
    out = tmp_path / 's1'
    for name in 'ab':
        replay.results(tmp_path, out / f'{name}.json')
    (out / 'README.md').write_text(f'# Mine\n{report.BEGIN}\nold\n{report.END}\nkept\n')
    report.main(out)
    text = (out / 'README.md').read_text(encoding='utf-8')
    assert text.startswith('# Mine\n') and text.endswith('kept\n') and 'old' not in text and 'C:/me' not in text
    assert '| GPU allocation | 70.9 % | 70.9 % |' in text and 'real KAI scheduler' in text and 'scaling trend' in text
    assert 'SIMULATED nodes' in (out / '1n.svg').read_text(encoding='utf-8')


def test_a_busy_server_does_not_end_the_run(monkeypatch):
    # Found in the first 100-node run: one cycle held the database for over 15 s, and a status read was answered with 500.
    class Answer:
        headers, text = {'content-type': 'application/json'}, 'busy'

        def __init__(self, status_code):
            self.status_code = status_code

        def json(self):
            return {'ok': True}
    monkeypatch.setattr(replay.time, 'sleep', lambda _s: None)
    api = replay.Api.__new__(replay.Api)
    answers = [Answer(500), Answer(500), Answer(200)]
    api.client = type('Client', (), {'request': lambda self, *a, **k: answers.pop(0)})()
    assert api.call('GET', '/controller/status') == {'ok': True} and api.refused == 2
    answers[:] = [Answer(500), Answer(200)]
    with pytest.raises(RuntimeError, match='500'):  # a write is never repeated blindly
        api.call('POST', '/departments')


def test_a_reconnected_watch_does_not_end_the_pods_that_are_still_there(tiny):
    # Found in the 100-node run: after a reconnect kubectl sends the existing pods as lists the watch cannot read, and
    # an earlier version wrote them all down as deleted, stamped with the moment of the reconnect (second 1060).
    plan, submitted, lines, final = tiny
    del final['id-a']
    lines = [x for x in lines if '\tDELETED|a1' not in x]
    i = next(k for k, x in enumerate(lines) if '|e1|' in x)
    marks = [line(1060, 'DELETED', u, w, 'n1') for u, w in (('a1', 'a'), ('b2', 'b'), ('c1', 'c'), ('d1', 'd'), ('d2', 'd'))]
    lines[i:i] = [line(1066, 'MODIFIED', 'd1', 'd', 'n1'), *marks, line(1067, 'MODIFIED', 'c1', 'c', 'n1', 'g1'), line(1068, 'ADDED', 'b3', 'b')]
    final['id-a'] = {'status': 'succeeded', 'finished_at': 1061.0}
    pods = replay.read_pods(lines)
    out = replay.analyse(plan, submitted, pods, final, T0, T0 + 100)
    by = {r['name']: r for r in out['jobs']}
    assert by['a']['finished'] == 120.0 and by['a']['outcome'] == 'completed'  # PACT ended it: gone during the gap
    assert by['b']['outcome'] == 'waiting' and by['b']['evictions'] == 2  # it has a new pod, so the old one is gone
    assert by['c']['outcome'] == by['d']['outcome'] == 'running_at_end' and by['c']['evictions'] == by['d']['evictions'] == 0
    assert out['summary']['totals_agree']


def test_the_watch_lists_the_pods_itself_after_a_reconnect():
    alive = {'u1': 'u1|id-a|w-a|t|n1||Running', 'u2': 'u2|id-b|w-b|t|n1||Running'}
    listed = ['u2|id-b|w-b|t|n1||Running', 'u3|id-c|w-c|t|||Pending']
    assert replay.after_reconnect(alive, listed) == ['DELETED|u1|id-a|w-a|t|n1||Running', 'ADDED|' + listed[0], 'ADDED|' + listed[1]]
    assert sorted(alive) == ['u2', 'u3']
