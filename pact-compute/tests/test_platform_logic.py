"""Pure platform logic: Sentinel (Nagios semantics), policy shield, verification layers, TOTP."""
import numpy as np
import pytest

from pact.platform import sentinel, shield, verification
from pact.platform.secrets_util import totp, totp_verify


# ---------------------------------------------------------------- Sentinel

def test_soft_then_hard_then_recovery_notifications():
    c = sentinel.CheckState(max_attempts=3)
    sentinel.process(c, 'OK')
    out = sentinel.process(c, 'CRITICAL')
    assert (c.state, c.state_type, c.attempt) == ('CRITICAL', 'SOFT', 1) and out.notifications == []
    sentinel.process(c, 'CRITICAL')
    out = sentinel.process(c, 'CRITICAL')
    assert c.state_type == 'HARD' and out.notifications == [('PROBLEM', None)]
    out = sentinel.process(c, 'CRITICAL')
    assert out.notifications == []  # no repeat while still HARD CRITICAL
    out = sentinel.process(c, 'OK')
    assert out.notifications == [('RECOVERY', None)] and c.state == 'OK'


def test_soft_recovery_does_not_notify():
    c = sentinel.CheckState(max_attempts=3)
    sentinel.process(c, 'OK')
    sentinel.process(c, 'WARNING')
    out = sentinel.process(c, 'OK')
    assert out.notifications == [] and out.soft_change


def test_flapping_suppresses_notifications_and_ack_and_unreachable():
    c = sentinel.CheckState(max_attempts=1)
    seen = []
    for i in range(16):
        out = sentinel.process(c, 'CRITICAL' if i % 2 else 'OK')
        seen += out.notifications
    assert c.flapping and ('FLAPPINGSTART', None) in seen
    assert any(why == 'flapping' for kind, why in seen if kind in ('PROBLEM', 'RECOVERY'))
    d = sentinel.CheckState(max_attempts=1)
    sentinel.process(d, 'OK')
    out = sentinel.process(d, 'CRITICAL', unreachable=True)
    assert out.notifications == [('PROBLEM', 'unreachable')]


def test_gpu_checks():
    assert sentinel.evaluate_temp({'temp_c': 91})[0] == 'CRITICAL'
    assert sentinel.evaluate_temp({'temp_c': 80}, owner_max=78)[0] == 'CRITICAL'
    assert sentinel.evaluate_xid({'xid': 79})[0] == 'CRITICAL'
    assert sentinel.evaluate_xid({'xid': 0})[0] == 'OK'
    assert sentinel.evaluate_idle_allocation([1, 2, 0], 50)[0] == 'CRITICAL'
    assert sentinel.parse_plugin_output('DISK OK - 40% free | free=40%;20;10', 0) == ('OK', 'DISK OK - 40% free', 'free=40%;20;10')


# ---------------------------------------------------------------- shield

def test_rules_compile_from_english():
    r = shield.compile_rule('Students may hold at most 2 GPUs between 10pm and 6am.')
    assert r.pattern == 'max_units_window' and r.params == {'who': 'consumer', 'units': 2.0, 'start_hour': 22, 'end_hour': 6}
    assert 'G(' in r.ltlf
    assert shield.compile_rule('Project med-ai runs only on site campus').params == {'project': 'med-ai', 'where': 'site', 'value': 'campus'}
    assert shield.compile_rule('No new work on GPUs hotter than 85 C').params['max_temp'] == 85
    assert shield.compile_rule('Training workloads must finish within 12 hours').params == {'kind': 'train', 'hours': 12.0}
    with pytest.raises(shield.RuleError):
        shield.compile_rule('Be nice to the GPUs')


def test_shield_blocks_with_counterexample():
    rules = [shield.compile_rule('Students may hold at most 2 GPUs between 22:00 and 06:00', 'r1'),
             shield.compile_rule('No new work on GPUs hotter than 85 C', 'r2')]
    action = {'type': 'admit', 'hour': 23, 'held_by_member': 1.5,
              'workload': {'id': 'w', 'member': 'asha', 'role': 'consumer', 'units': 1, 'kind': 'train'}}
    v = shield.check(rules, action)
    assert v['rule'] == 'r1' and 'VIOLATED' in v['counterexample'][-1]
    action['hour'] = 14
    assert shield.check(rules, action) is None
    place = {'type': 'place', 'hour': 14, 'workload': {'id': 'w', 'kind': 'train', 'units': 1},
             'gpu': {'id': 'n:0', 'temp_c': 88}}
    assert shield.check(rules, place)['rule'] == 'r2'


def test_runtime_monitor_bounded_response():
    rules = [shield.compile_rule('Training workloads must finish within 1 hours', 'rt'),
             shield.compile_rule('No project may borrow more than 50% above its quota for longer than 2 hours', 'bb')]
    mon = shield.RuntimeMonitor(rules)
    mon.event('start', 0, id='w1', kind='train')
    mon.event('tick', 1800)
    assert not mon.violations
    mon.event('tick', 3700)
    assert mon.violations[0]['rule'] == 'rt'
    for t in range(0, 4 * 3600, 600):
        mon.event('usage', 10000 + t, project='p', used=4, quota=2)
    assert any(v['rule'] == 'bb' for v in mon.violations)


# ---------------------------------------------------------------- verification

def test_gemm_challenge_round_trip_is_exact():
    seed, n = 'ab' * 16, 256
    c, levels = verification.solve_cpu(seed, n)
    root = levels[-1][0].hex()
    rows = verification.pick_rows(n)
    reveals = [{'row': i, 'values': c[i].astype(int).tolist(), 'proof': verification.merkle_proof(levels, i)} for i in rows]
    ok, detail = verification.check_reveal(seed, n, root, rows, reveals)
    assert ok, detail
    bad = [dict(r) for r in reveals]
    bad[0] = {**bad[0], 'values': [v + 1 for v in bad[0]['values']]}
    assert not verification.check_reveal(seed, n, root, rows, bad)[0]
    assert np.abs(c).max() <= 4 * n


def test_challenge_matrices_match_torch_generator():
    torch = pytest.importorskip('torch')
    from pact.platform.agent.gpu import torch_matrix
    seed, n = '0f' * 16, 64
    assert np.array_equal(torch_matrix(torch, seed, n, 1, 'cpu').numpy().astype(np.int64), verification.matrix(seed, n, 1))


def test_deadline_separates_gpu_from_cpu():
    n = verification.challenge_size('rtx-4050-laptop', 6141)
    assert verification.cpu_time_estimate_ms(n) > verification.deadline_ms('rtx-4050-laptop', n)


def test_physics_check_flags_fabricated_and_mining_patterns():
    spec = {'power_w': 85}
    honest = [{'at': i, 'util': 95 + i % 3, 'power_w': 70 + i % 5, 'sm_clock_mhz': 2400, 'temp_c': 70 + i % 2, 'mem_used_mib': 4000 + i,
               'energy_mj': 72000 * i} for i in range(20)]
    assert verification.physics_check(honest, spec)['status'] == 'ok'
    constant = [{'at': i, 'util': 99, 'power_w': 80, 'temp_c': 70, 'mem_used_mib': 4000} for i in range(20)]
    assert verification.physics_check(constant, spec)['status'] == 'suspect'
    mining = [{'at': i, 'util': 0, 'power_w': 70 + i % 3, 'temp_c': 75, 'mem_used_mib': 2000} for i in range(20)]
    assert 'mining' in ' '.join(verification.physics_check(mining, spec)['findings'])
    no_power = [{'at': i, 'util': 99, 'power_w': 8 + (i % 2), 'temp_c': 40 + i % 2, 'mem_used_mib': 100} for i in range(20)]
    assert verification.physics_check(no_power + [{'at': 30, 'util': 0, 'power_w': 85, 'temp_c': 41}], spec)['status'] == 'suspect'


def test_physics_does_not_flag_a_gpu_busy_for_the_whole_window():
    # Regression: idle used to be the minimum power inside the window, so a GPU at steady load looked "idle" at its
    # own working power and normal sensor noise was flagged as "utilisation high but power at idle level".
    spec = {'power_w': 300}
    powers = [230, 231, 232, 233, 234, 235, 240, 250, 260, 231]
    busy = [{'at': i, 'util': 90 + i % 3, 'power_w': w, 'sm_clock_mhz': 1750, 'temp_c': 74 + i % 2, 'mem_used_mib': 30000 + i,
             'energy_mj': 1000 * sum(powers[:i + 1])} for i, w in enumerate(powers)]
    assert verification.physics_check(busy, spec)['status'] == 'ok'
    assert verification.physics_check([{**s, 'energy_mj': None} for s in busy])['status'] == 'ok'  # no spec, no idle samples
    faked = [{**s, 'power_w': 30 + i % 2, 'energy_mj': None} for i, s in enumerate(busy)]
    assert verification.physics_check(faked, spec)['status'] == 'suspect'


def test_physics_judges_each_gpu_of_a_gang_separately():
    # Regression: a multi-GPU workload's samples were concatenated, so each board's own energy counter appeared to run
    # backwards at the joins and every interval of every multi-GPU workload became suspect.
    from pact.platform import simulated
    spec = {'power_w': 400, 'vram_gb': 80}
    model = {'util': 0.92, 'power': 0.85, 'mem': 0.6}

    def series(seed, offset_mj):
        energy, rows = offset_mj, []
        for i in range(10):
            m = simulated.sample(model, spec, 1, 1000 + i, seed)
            energy += m['power_w'] * 1000
            rows.append({**m, 'at': 1000 + i, 'energy_mj': energy})
        return rows
    gang = {'g0': (series(3, 9e9), spec), 'g1': (series(11, 1e6), spec)}
    combined = verification.physics_multi(gang)
    assert combined['status'] == 'ok' and combined['gpus'] == {'g0': 'ok', 'g1': 'ok'}
    gang['g1'] = ([{**s, 'power_w': 50.0} for s in gang['g1'][0]], spec)
    flagged = verification.physics_multi(gang)
    assert flagged['status'] == 'suspect' and all(f.startswith('g1: ') for f in flagged['findings'])
    assert verification.physics_multi({'g0': ([], spec)}) is None


def test_simulated_telemetry_passes_physics_window_after_window():
    from pact.platform import simulated
    from pact.platform.workloads import TEMPLATES
    spec = {'power_w': 300, 'vram_gb': 80}
    for template in ('resnet50-train', 'lora-finetune', 'bert-finetune', 'gemm-burn', 'llm-inference', 'embeddings'):
        model = TEMPLATES[template]['model']
        energy, rows = 0.0, []
        for t in range(300):
            m = simulated.sample(model, spec, 1, t, 5)
            energy += m['power_w'] * 1000
            rows.append({**m, 'at': t, 'energy_mj': energy})
        statuses = [verification.physics_check(rows[i:i + 10], spec)['status'] for i in range(0, 300, 10)]
        assert statuses.count('ok') == len(statuses), (template, statuses)


def test_fingerprint_and_reputation():
    train = [{'util': 92 + i % 4, 'power_w': 70, 'mem_used_mib': 4500} for i in range(10)]
    fp = verification.fingerprint(train, 'train', {'power_w': 85, 'vram_gb': 6})
    assert fp['label'] == 'training' and fp['status'] == 'ok'
    idle = [{'util': 0, 'power_w': 9, 'mem_used_mib': 300} for _ in range(10)]
    assert verification.fingerprint(idle, 'train', {'power_w': 85, 'vram_gb': 6})['status'] == 'suspect'
    assert verification.sampling_rate(2, 1) > verification.sampling_rate(200, 1)


def test_receipt_chain_signatures():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    key = Ed25519PrivateKey.generate()
    pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    chain, prev = [], '0' * 64
    for step in range(5):
        payload = {'step': step * 10, 'loss': 2.0 / (step + 1)}
        h = verification.receipt_hash(prev, payload)
        chain.append({'seq': step, 'payload': payload, 'prev_hash': prev, 'hash': h, 'signature': key.sign(h.encode()).hex()})
        prev = h
    assert verification.verify_receipts(chain, pem)['ok']
    chain[2]['payload']['loss'] = 0.01
    assert not verification.verify_receipts(chain, pem)['ok']


def test_totp_rfc6238_vector():
    secret = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'  # RFC 6238 SHA-1 test key "12345678901234567890"
    assert totp(secret, 59 // 30)[-6:] == '287082'
    assert totp_verify(secret, '287082', 0, at=59) == 1
    assert totp_verify(secret, '287082', 1, at=59) is None  # replay rejected


def test_agent_runs_only_shipped_templates_and_stays_in_its_work_tree(tmp_path):
    # A compromised or spoofed server must not be able to start arbitrary modules or escape the work directory.
    from pact.platform.agent.executor import ALLOWED_MODULES, Executor
    assert 'pact.platform.workloads.resnet_train' in ALLOWED_MODULES and 'http.server' not in ALLOWED_MODULES
    root = tmp_path / 'work'
    executor = Executor(root, lambda digest: 'sig')
    refused = executor.start({'id': 'w1', 'fence': 1, 'module': 'http.server', 'params': {}})
    assert refused.state == 'failed' and 'Refused' in refused.message and refused.process is None
    assert executor.start({'id': '../escape', 'fence': 1, 'module': 'pact.platform.workloads.gemm_burn'}) is None
    assert not (tmp_path / 'escape').exists()
    outside = tmp_path / 'elsewhere.pt'
    outside.write_text('x')
    task = executor.start({'id': 'w2', 'fence': 1, 'module': None, 'checkpoint': str(outside)})
    assert task.checkpoint is None and task.state == 'failed'
    inside = root / 'w3' / 'ckpt.pt'
    inside.parent.mkdir(parents=True)
    inside.write_text('x')
    assert executor.start({'id': 'w3', 'fence': 1, 'module': None, 'checkpoint': str(inside)}).checkpoint == str(inside.resolve())
