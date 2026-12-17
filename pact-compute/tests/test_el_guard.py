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
    guard.observe([dict(index=0, temp_c=0, throttle=[])], 11)
    assert guard.reason([0], 12) is None
    assert guard.reason([0, 1], 12)


def test_duration():
    assert probe_duration({}) == 12
    assert probe_duration({}, 8) == 8
    assert probe_duration({'duration_s': 60}) == 60
    with pytest.raises(ValueError):
        probe_duration({'duration_s': 10}, 9)


@pytest.mark.parametrize('field,changed', [('rows', 65), ('seed', 7), ('manifest', {'model': 'changed'})])
def test_matching_prefix_does_not_clear_different_batch(field, changed):
    from pact.platform.verification import compare_results
    a = dict(rows=64, seed=1, manifest={'model': 'a'}, summary=[1.0]*72)
    assert compare_results(a, {**a, field: changed})['status'] == 'incomplete'


@pytest.mark.parametrize('model,limit,restricted', [('GTX 1650', '70', True), ('RTX 3060', None, True),
                                                   ('RTX 4050', None, True), ('RTX 4050', '70', False)])
def test_restricted_inventory(model, limit, restricted):
    from pact.platform.agent.guard import monitor_only
    assert monitor_only([dict(name=model)], limit) is restricted


@pytest.mark.parametrize('flags', [None, [None], ['hw_slowdown'], ['THERMAL'], 'invalid'])
def test_guard_requires_valid_throttle_signal(flags):
    guard = Guard(70)
    guard.observe([dict(index=0, temp_c=40, throttle=flags)], 10)
    assert guard.reason([0], 11, running=True)
    assert guard.incident


def test_summary_prefix_does_not_establish_output_equality():
    from pact.platform.verification import embedding_evidence, compare_results
    from pact.platform.workloads.sdk import summary_digest
    from pact.platform.work_tariff import shadow
    from types import SimpleNamespace
    params = dict(images=128, batch_size=4, row_start=0, seed=12)
    manifest = dict(version=1, row_start=0, template='embeddings', precision='fp16',
                    preprocessing='synthetic-f32-chw-224-v1', inputs='a'*64, model='b'*64, batch=4)
    values = [1.0]*72
    a = dict(rows=128, seed=12, summary=values, digest=summary_digest(values), manifest=manifest,
             output_sha256='c'*64)
    assert embedding_evidence(a, params)
    assert not embedding_evidence(dict(a, digest='d'*64), params)
    assert not embedding_evidence(dict(a, manifest=dict(manifest, row_start=1)), params)
    assert not embedding_evidence(dict(a, summary=values[:-1]), params)
    assert compare_results(a, dict(a, output_sha256='d'*64))['status'] == 'incomplete'
    assert compare_results(a, a)['status'] == 'identical'
    replay = dict(status='identical')
    w = SimpleNamespace(template='embeddings', kind='batch', provenance='real', status='succeeded', fence=1,
                        spec=dict(params=params), verification=dict(result=a, receipts_ok=True, reexecution=replay))
    assert shadow(w, dict(ok=True), ['verified'])['status'] == 'deferred'
    replay['full_output_match'] = True
    assert shadow(w, dict(ok=True), ['verified'])['status'] == 'candidate'


def test_physical_vote_rejects_duplicate_keys_and_parent_ids():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from types import SimpleNamespace as Item
    from pact.platform.reexecution import independent_devices
    def key():
        return Ed25519PrivateKey.generate().public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
    records = {}
    jobs = []
    for name in ('a','b','c'):
        records[name] = Item(id=name, org_id='o', public_key=key())
        records[name+'0'] = Item(node_id=name, uuid='GPU-'+name)
        jobs.append(Item(org_id='o', placement=[dict(node_id=name, gpu_id=name+'0')]))
    db = Item(get=lambda cls, ident: records[ident])
    assert independent_devices(db, jobs)
    records['c0'].uuid = 'gpu-A'
    assert not independent_devices(db, jobs)
    records['c0'].uuid = 'GPU-c'
    records['c'].public_key = records['b'].public_key.replace('\n', '\r\n')
    assert not independent_devices(db, jobs)


@pytest.mark.parametrize('temp,stops', [(40, False), (64, False), (65, True), (75, True)])
def test_software_thermal_flag_counts_near_the_limit(temp, stops):
    # Laptop drivers report sw_thermal_slowdown at idle temperatures; hardware flags still stop at once.
    guard = Guard(75)
    guard.observe([dict(index=0, temp_c=temp, throttle=['sw_power_cap', 'sw_thermal_slowdown'])], 10)
    assert bool(guard.reason([0], 11)) is stops


@pytest.mark.parametrize('allow,limit,restricted', [(True, '70', False), (True, '65', False), (True, '75', True),
                                                    (True, None, True), (False, '70', True)])
def test_gtx_1650_needs_owner_opt_in_and_a_low_limit(allow, limit, restricted):
    from pact.platform.agent.guard import monitor_only
    assert monitor_only([dict(name='NVIDIA GeForce GTX 1650')], limit, allow_1650=allow) is restricted


def test_thermal_pacing_slows_down_before_the_stop():
    from pact.platform.workloads.thermal import plan
    assert plan(50, 70, 8)['state'] == 'normal' and plan(50, 70, 8)['batch'] == 8
    warm = plan(62, 70, 8)
    assert warm['state'] == 'paced' and warm['batch'] < 8 and warm['pause_s'] > 0
    assert plan(66, 70, 8)['batch'] < warm['batch']
    assert plan(67, 70, 8) == {**plan(67, 70, 8), 'state': 'cooldown', 'batch': 0}
    assert plan(None, 70, 8)['batch'] == 1  # temperature unknown: smallest batch
    assert plan(40, 70, 8, free_mib=200)['batch'] == 1  # little free memory caps the batch
    assert plan(40, None, 8)['state'] == 'normal'


def test_cooldown_waits_then_resumes(monkeypatch):
    from pact.platform.workloads import thermal
    temps, slept, seen = iter([68, 68, 55]), [], []
    monkeypatch.setenv('PACT_OWNER_TEMP_C', '70')
    monkeypatch.setattr(thermal, 'read_temp', lambda: next(temps))
    step = thermal.next_batch(8, None, seen.append, sleep=slept.append, now=lambda: 0)
    assert [s['state'] for s in seen] == ['cooldown', 'cooldown', 'normal'] and step['batch'] == 8 and slept == [2.0, 2.0]


def test_throttling_makes_a_late_challenge_inconclusive_not_fraud():
    from pact.platform.verification import thermal_excuse
    assert thermal_excuse({'throttle': ['sw_power_cap', 'hw_thermal_slowdown']})
    assert thermal_excuse({'throttle': ['sw_power_cap']}) is None and thermal_excuse(None) is None
