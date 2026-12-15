"""R5 evaluation harness: deterministic, and the headline properties it reports hold."""
from pact.platform import verifier_eval, verification

CPU_MS = {verification.challenge_size(g, verifier_eval.spec(g)['vram_gb'] * 1024): 3000.0 for g in verifier_eval.HONEST_GPUS}
CPU_PASSPORT = {'fp32_tflops': 0.2, 'mem_bandwidth_gbs': 10.0}


def rates(report):
    return {(r['case'], r['attacker']): {k: v['rate'] for k, v in r['layers'].items()} | {'g2': r['g2_thermal_alert']}
            for r in report['results']}


def test_same_seed_same_results():
    a = verifier_eval.run(trials=15, seed=7, cpu_ms=CPU_MS, cpu_passport=CPU_PASSPORT)
    b = verifier_eval.run(trials=15, seed=7, cpu_ms=CPU_MS, cpu_passport=CPU_PASSPORT)
    assert rates(a) == rates(b)
    assert a['provenance']['cpu_challenge_ms'] == 'given'


def test_headline_properties():
    r = rates(verifier_eval.run(trials=40, seed=1, cpu_ms=CPU_MS, cpu_passport=CPU_PASSPORT))
    assert r[('honest', None)]['any'] == 0  # no false alarms on honest work
    assert r[('cpu_only', 'adaptive')]['L2'] == 1  # a CPU cannot meet the GPU deadline whatever it reports
    assert r[('cpu_only', 'adaptive')]['L1'] == 0  # ... while a lying agent passes the self-reported passport
    assert r[('replay', 'naive')]['L5'] == 1  # another job's receipt chain is rejected
    assert r[('replay', 'adaptive')]['L6'] > 0 and r[('replay', 'adaptive')]['L3'] == 0  # only re-execution catches it
    assert r[('throttled', None)]['g2'] > 0.9  # throttling is visible to the G2 health check


def test_naive_replay_loops_counters():
    rows = verifier_eval.telemetry(__import__('random').Random(0), verifier_eval.spec('gtx-1650'), {'util': 0.9, 'power': 0.8, 'mem': 0.5})
    looped = verifier_eval.loop(rows, 10)
    assert len(looped) == len(rows) and looped[10]['energy_mj'] == looped[0]['energy_mj']
    assert verification.physics_check(looped, verifier_eval.spec('gtx-1650'))['status'] == 'suspect'
