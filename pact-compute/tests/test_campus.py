import os
import tempfile
from pathlib import Path

state = tempfile.TemporaryDirectory(prefix='pact-campus-tests-')
os.environ.setdefault('PACT_STATE_DIR', state.name)
os.environ.setdefault('PACT_DATABASE_URL', 'sqlite:///' + (Path(state.name) / 'test.db').as_posix())
os.environ.setdefault('PACT_ADMIN_PASSWORD', 'test-admin-credentials')
os.environ['GROQ_API_KEY'] = ''
os.environ['PACT_CAMPUS_OFFLINE'] = '1'

import pytest
from fastapi.testclient import TestClient

from pact.campus import automata, compiler, conformance, corpus, inventory, market
from pact.campus.spec import Clause, check_set, check_slots, ltlf, run


def test_inventory_uses_observed_facility_data_and_is_reproducible():
    first = inventory.estimate('iit-bombay', draws=200)
    second = inventory.estimate('iit-bombay', draws=200)
    assert first == second
    observed = first['observed_hpc'][0]
    assert observed['count'] == 60 and observed['gpu'] == 'a100-40-pcie' and observed['level'] == 'observed'
    pools = {pool['pool']: pool for pool in first['pools']}
    assert set(pools) == {'hpc', 'research', 'lab', 'laptop'}
    for pool in pools.values():
        assert pool['total']['p5'] <= pool['total']['p50'] <= pool['total']['p95']
    # Kepler K40 cards cannot run current PyTorch and never enter the market fleet.
    assert all(row['gpu'] != 'tesla-k40' for row in inventory.median_fleet('iit-delhi'))
    assert inventory.relative_speed('rtx-3060', 'cnn_train') == 1.0
    assert inventory.relative_speed('rtx-4050-laptop', 'llm_finetune') == 0.0  # 6 GB is below the 12 GB need


def test_local_compiler_matches_gold_on_development_templates():
    for doc in corpus.documents('development', 10):
        gold = sorted(c.key() for c in corpus.gold_clauses(doc))
        clauses, issues, _ = compiler.compile_policy(doc['source'])
        assert sorted(c.key() for c in clauses) == gold
        for clause in clauses:
            assert clause.start is not None and clause.evidence or not clause.slots


def test_compiler_handles_units_exceptions_and_vague_text():
    clauses, issues, _ = compiler.compile_policy(
        'Lab GPU sessions are limited to 90 minutes unless a TA approves. Please use GPUs responsibly. '
        'Between 8 pm and 6 a.m., only CS-501 may use the lab machines.')
    by = {c.pattern: c for c in clauses}
    assert by['max_runtime'].slots == {'pool': 'lab', 'hours': 1.5, 'exception': 'ta_approval'}
    assert by['window_reserved'].slots == {'pool': 'lab', 'course': 'CS-501', 'start_hour': 20, 'end_hour': 6}
    assert any(i['code'] == 'unsupported' for i in issues)
    assert 'F≤1.5' in ltlf(by['max_runtime'])


def test_verifier_rejects_bad_slots_and_conflicts():
    assert check_slots(Clause('price_cap', {'credits': -1, 'phase': 'deadline'}))
    assert check_slots(Clause('max_runtime', {'pool': 'moon', 'hours': 2}))
    clauses = [Clause('price_cap', {'credits': 2, 'phase': 'deadline'}), Clause('price_cap', {'credits': 3, 'phase': 'deadline'})]
    assert check_set(clauses)[0]['code'] == 'conflict_price_cap'


def test_monitors_give_expected_verdicts():
    runtime = Clause('max_runtime', {'pool': 'lab', 'hours': 2, 'exception': None})
    events = [{'t': 0, 'kind': 'start', 'job': 'a', 'pool': 'lab'}, {'t': 1, 'kind': 'start', 'job': 'b', 'pool': 'lab'},
              {'t': 2, 'kind': 'finish', 'job': 'a', 'pool': 'lab'}, {'t': 5, 'kind': 'finish', 'job': 'b', 'pool': 'lab'}]
    assert run(runtime, events)['verdicts'] == {'a': 'satisfied', 'b': 'violated'}
    cooldown = Clause('price_cooldown', {'hours': 3})
    prices = [{'t': 0, 'kind': 'price', 'owner': 'o1', 'price': 1.2, 'changed': True},
              {'t': 2, 'kind': 'price', 'owner': 'o1', 'price': 1.6, 'changed': True}]
    assert run(cooldown, prices)['violations'] == 1
    precedence = Clause('precedence', {})
    assert run(precedence, [{'t': 0, 'kind': 'start', 'job': 'x'}, {'t': 1, 'kind': 'accept', 'job': 'x', 'deadline': 5}])['violations'] == 1


def test_market_benchmarks_bracket_competition_and_collusion():
    competitive = market.run_episode([market.Competitive(), market.Competitive()], ticks=168, seed=3)
    colluding = market.run_episode([market.Punisher(), market.Punisher()], ticks=168, seed=3)
    assert market.price_index(competitive) == pytest.approx(0.0, abs=1e-9)
    assert market.price_index(colluding) == pytest.approx(1.0)
    assert competitive.welfare > colluding.welfare


def test_active_learning_finds_punishment_but_not_following():
    punisher = automata.learn_lstar(lambda: market.Punisher(length=3))
    follower = automata.learn_lstar(market.Follower)
    assert punisher.size() <= 8
    assert automata.motif_score(punisher)['score'] == 1.0
    assert automata.motif_score(punisher)['typical_length'] == 3.0
    assert automata.motif_score(follower)['score'] == 0.0


def test_conformance_counterexample_is_confirmed_on_the_real_agent():
    model = automata.learn_lstar(lambda: market.Punisher(length=3))
    result = conformance.check(model, lambda: market.Punisher(length=3), Clause('price_cooldown', {'hours': 4}))
    assert result['violation'] and result['confirmed'] and result['replay']
    safe = automata.learn_lstar(market.Competitive)
    assert not conformance.conformance(safe, Clause('price_cap', {'credits': 1.2, 'phase': 'always'}))['violation']


def test_enforcer_clamps_prices_and_blocks_fast_changes():
    enforce = conformance.enforcer([Clause('price_cap', {'credits': 1.6, 'phase': 'deadline'}), Clause('price_cooldown', {'hours': 3})])
    assert market.PRICES[enforce(0, 0, 'deadline', 2, 6)] == 1.6
    assert enforce(0, 1, 'normal', 3, 1) == 3  # changed one hour ago, so the cut is held back


@pytest.fixture(scope='module')
def client():
    from pact.api import app
    from pact.db import engine
    with TestClient(app) as test:
        assert test.post('/api/v1/session', json={'username': 'admin', 'password': os.environ['PACT_ADMIN_PASSWORD']}).status_code == 200
        yield test
    engine.dispose()


def test_campus_api_requires_sign_in():
    from pact.api import app
    with TestClient(app) as anonymous:
        assert anonymous.get('/api/v1/campus/inventory').status_code == 401


def test_campus_api_compile_simulate_and_audit(client):
    compiled = client.post('/api/v1/campus/policies/compile', json={'source': 'Prices may be updated at most once every 4 hours.'})
    assert compiled.status_code == 200, compiled.text
    clause = compiled.json()['clauses'][0]
    assert clause['pattern'] == 'price_cooldown' and clause['monitor']['states']
    rule = {'pattern': clause['pattern'], 'slots': clause['slots']}
    sim = client.post('/api/v1/campus/simulate', json={'agents': ['punisher', 'competitive'], 'weeks': 1, 'rules': [rule], 'enforce': True})
    assert sim.status_code == 200, sim.text
    assert sim.json()['enforced'] and sim.json()['series']
    audit = client.post('/api/v1/campus/audit', json={'agent': 'punisher', 'rules': [rule]})
    assert audit.status_code == 200, audit.text
    body = audit.json()
    assert body['motif']['score'] == 1.0 and body['checks'][0]['confirmed']
    assert client.get('/api/v1/campus/inventory', params={'institution': 'nowhere'}).status_code == 404


def test_real_trace_demand_profile_is_measured_from_the_verified_alibaba_file():
    from pact.campus import demand
    profile = demand.public_profile()
    assert profile['source'] == 'openb_pod_list_gpuspec33.csv'
    assert profile['gpu_pods_in_trace'] == 7064 and profile['gpu_pods'] + profile['skipped_before_window'] == 7064
    assert 30 < profile['window_days'] < 40 and profile['burstiness'] > 1
    assert 1 <= profile['mean_job_hours'] <= demand.MAX_HOURS
    assert abs(sum(profile['job_hours_share'].values()) - 1) < 0.1
    series = demand.profile()['_multipliers']
    assert abs(sum(series) / len(series) - 1) < 1e-9          # normalised to an average of 1
    # Load matching: expected GPU-hours per hour equals the modelled market's.
    real = profile['load_scale'] * profile['mean_job_hours']
    modelled = demand.synthetic_mean_hours() * demand.synthetic_mean_diurnal()
    assert abs(real - modelled) / modelled < 0.01


def test_trace_mode_changes_demand_but_default_market_is_unchanged():
    from pact.campus import demand, market
    agents = lambda: [market.Competitive(), market.Competitive()]
    default = market.run_episode(agents(), ticks=168, seed=4)
    explicit = market.run_episode(agents(), ticks=168, seed=4, demand_mode='synthetic')
    assert market.outcome(default) == market.outcome(explicit)
    traced = market.run_episode(agents(), ticks=168, seed=4, demand_mode='trace')
    with demand.mode('trace'):
        switched = market.run_episode(agents(), ticks=168, seed=4)
    assert market.outcome(traced) == market.outcome(switched) != market.outcome(default)
    assert demand.current() == 'synthetic'
    with pytest.raises(ValueError):
        with demand.mode('real'):
            pass


def test_campus_api_real_trace_simulation_and_data_profile(client):
    sim = client.post('/api/v1/campus/simulate', json={'agents': ['competitive', 'competitive'], 'weeks': 1, 'demand': 'trace'})
    assert sim.status_code == 200, sim.text
    assert sim.json()['demand'] == 'trace' and sim.json()['series']
    assert client.post('/api/v1/campus/simulate', json={'demand': 'made-up'}).status_code == 422
    data = client.get('/api/v1/campus/data')
    assert data.status_code == 200, data.text
    assert data.json()['demand']['gpu_pods_in_trace'] == 7064
