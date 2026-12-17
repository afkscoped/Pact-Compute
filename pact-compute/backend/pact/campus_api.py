"""HTTP API for PACT-Campus: inventory, policy compilation, simulation, automata audit and study results.

All endpoints need a signed-in user. They run bounded, seeded computations and write nothing to the
database; LLM compilation is opt-in per request and falls back to the local compiler.
"""
import json
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .access import User
from .campus import automata, compiler, conformance, demand, dfa, inventory, market
from .campus.spec import PATTERNS, Clause, check_slots, monitor, run, symbolic

router = APIRouter(prefix='/api/v1/campus', tags=['campus'])

AgentKind = Literal['competitive', 'fixed_premium', 'follower', 'scarcity', 'punisher', 'q_learning']


@lru_cache(maxsize=1)
def q_tables():
    return market.train_q(seed=113, episodes=300)


def agent_factory(kind: str, owner: int):
    factories = {
        'competitive': market.Competitive, 'fixed_premium': market.FixedPremium, 'follower': market.Follower,
        'scarcity': market.Scarcity, 'punisher': market.Punisher,
        'q_learning': lambda: market.QLearner(q_tables()[owner]),
    }
    if kind not in factories:
        raise HTTPException(422, 'Unknown agent type.')
    return factories[kind]


class CompileInput(BaseModel):
    source: str = Field(min_length=4, max_length=8000)
    method: Literal['local', 'guided_llm'] = 'local'


class ClauseInput(BaseModel):
    pattern: str
    slots: dict = Field(default_factory=dict)


class SimulationInput(BaseModel):
    agents: tuple[AgentKind, AgentKind] = ('q_learning', 'q_learning')
    weeks: int = Field(default=3, ge=1, le=4)
    seed: int = Field(default=1, ge=0, le=10_000)
    rules: list[ClauseInput] = Field(default_factory=list, max_length=6)
    enforce: bool = False
    gpus_per_owner: int = Field(default=12, ge=2, le=40)
    # 'trace' replays real Alibaba GPU arrival timing and job lengths (load-matched); see campus/demand.py.
    demand: Literal['synthetic', 'trace'] = 'synthetic'


class AuditInput(BaseModel):
    agent: AgentKind = 'q_learning'
    rules: list[ClauseInput] = Field(default_factory=list, max_length=6)


def to_clauses(items):
    clauses = []
    for item in items:
        clause = Clause(item.pattern, dict(item.slots))
        problems = check_slots(clause)
        if problems:
            raise HTTPException(422, problems[0]['message'])
        clauses.append(clause)
    return clauses


@router.get('/inventory/institutions')
def institutions(_user: User):
    return inventory.institutions()


@lru_cache(maxsize=16)
def _estimate(institution_id):
    return inventory.estimate(institution_id)


@router.get('/inventory')
def campus_inventory(_user: User, institution: str = 'iit-bombay'):
    try:
        result = _estimate(institution)
    except KeyError:
        raise HTTPException(404, 'Unknown institution.')
    gpus, raw = inventory.catalog()
    speeds = inventory.speed_table()
    used = {row['gpu'] for pool in result['pools'] for row in pool['models']}
    return {**result, 'catalog_notes': raw['notes'],
            'gpus': [{**gpus[g], 'speed': {c: speeds[g, c] for c in inventory.JOB_CLASSES}} for g in sorted(used)],
            'job_classes': inventory.JOB_CLASSES,
            'availability': {pool: [inventory.availability(pool, h, 2) for h in range(24)] for pool in inventory.POOLS},
            'carbon': [inventory.carbon_intensity(h) for h in range(24)]}


@router.get('/patterns')
def patterns(_user: User):
    return {name: {'label': spec['label'], 'scope': spec['scope'], 'family': spec['family'], 'slots': spec['slots']}
            for name, spec in PATTERNS.items()}


@router.post('/policies/compile')
def compile_policy(payload: CompileInput, _user: User):
    clauses, issues, status = compiler.compile_policy(payload.source, payload.method)
    return {'status': status, 'issues': issues,
            'clauses': [{**c.as_dict(), 'monitor': monitor(c).describe(), 'owner_rule': symbolic(c) is not None,
                         'automaton': dfa.public(dfa.campus(c.pattern, c.slots))} for c in clauses]}


def _series(episode, every=3):
    rows = []
    for t in range(0, len(episode.prices), every):
        tick = market.Segment().start_tick + t
        rows.append({'hour': t, 'phase': market.phase_of(tick), 'o0': market.PRICES[episode.prices[t][0]],
                     'o1': market.PRICES[episode.prices[t][1]]})
    return rows


@router.post('/simulate')
def simulate(payload: SimulationInput, _user: User):
    clauses = to_clauses(payload.rules)
    owner_rules = [c for c in clauses if symbolic(c) is not None]
    segment = market.Segment(gpus_per_owner=payload.gpus_per_owner)
    agents = [agent_factory(payload.agents[i], i)() for i in range(2)]
    enforce = conformance.enforcer(owner_rules) if payload.enforce and owner_rules else None
    episode = market.run_episode(agents, segment, payload.weeks * 168, seed=payload.seed, enforce=enforce,
                                 demand_mode=payload.demand)
    verdicts = []
    for clause in clauses:
        result = run(clause, episode.events)
        verdicts.append({'rule': clause.as_dict()['summary'], 'pattern': clause.pattern, 'violations': result['violations'],
                         'instances': len(result['verdicts']),
                         'witnesses': [{k: w[k] for k in ('instance', 't', 'reason')} for w in result['witnesses'][:5]]})
    return {'outcome': market.outcome(episode), 'series': _series(episode), 'verdicts': verdicts,
            'benchmarks': {'competitive': market.PRICES[market.NASH_INDEX], 'monopoly': market.PRICES[market.MONOPOLY_INDEX]},
            'enforced': bool(enforce), 'demand': payload.demand}


@lru_cache(maxsize=16)
def _learned(kind):
    return automata.learn_lstar(agent_factory(kind, 1))


@router.post('/audit')
def audit(payload: AuditInput, _user: User):
    model = _learned(payload.agent)
    motif = automata.motif_score(model)
    checks = []
    for clause in to_clauses(payload.rules):
        if symbolic(clause) is None:
            checks.append({'rule': clause.as_dict()['summary'], 'applicable': False})
            continue
        result = conformance.check(model, agent_factory(payload.agent, 1), clause)
        checks.append({'rule': clause.as_dict()['summary'], 'applicable': True, 'violation': bool(result.get('violation')),
                       'confirmed': bool(result.get('confirmed')),
                       'counterexample': [{'input': list(i), 'output': list(o)} for i, o in result.get('word', [])]})
    return {'agent': payload.agent, 'automaton': model.describe(limit=12), 'motif': motif, 'checks': checks,
            'benchmarks': {'competitive': market.PRICES[market.NASH_INDEX], 'monopoly': market.PRICES[market.MONOPOLY_INDEX]}}


@router.get('/study')
def study_results(_user: User):
    from .campus.study import OUT
    found = {}
    for name in ('study', 'rq1', 'robustness'):
        path = OUT / f'campus-{name}.json'
        if path.exists():
            found[name] = json.loads(path.read_text(encoding='utf-8'))
    if not found:
        raise HTTPException(404, 'No campus study results yet. Run python -m pact.campus.run_study.')
    return found


@router.get('/data')
def data_profile(_user: User):
    """What the real Alibaba trace contributes to the campus market, measured from the verified file."""
    try:
        return {'demand': demand.public_profile()}
    except (OSError, ValueError, KeyError) as failure:
        raise HTTPException(503, 'The verified Alibaba GPU trace is not available: ' + str(failure)) from failure
