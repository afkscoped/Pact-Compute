"""PACT-Campus study: RQ2 to RQ5 on the campus credit market (RQ1 lives in study_spec).

RQ2  fidelity and size of learned behaviour automata vs baselines, per agent
RQ3  structural collusion evidence vs price-based tests, with hard negatives
RQ4  conformance checking: predicted vs observed rule violations, and lead time
RQ5  rule repair: least restrictive enforced rule that lowers deadline-week prices without hurting service

Every number is computed from seeded runs; LLM agents use cached Groq replies so reruns are exact.
"""
import hashlib
import json
import random
import time
from pathlib import Path
from statistics import mean

from . import automata, conformance, demand, inventory, llm_client, market
from .market import PRICES, Segment
from .spec import Clause, run

OUT = Path(__file__).resolve().parents[3] / '.local' / 'evaluations'
TICKS = 168          # one simulated week per learning episode
SEEDS_TRAIN = range(0, 16)
SEEDS_TEST = range(100, 108)


def bootstrap(values, rng, n=1000):
    values = [v for v in values if v is not None]
    if not values:
        return None
    means = sorted(mean(rng.choice(values) for _ in values) for _ in range(n))
    return [round(means[int(0.025 * n)], 4), round(means[int(0.975 * n)], 4)]


def zoo(q_tables):
    """Audited agent (owner 1) and its opponent (owner 0). Labels: True = reward-punishment by
    construction, False = legitimate by construction, None = unknown (learned or LLM agents)."""
    entries = {
        'punisher_l1': (lambda: market.Punisher(length=1), lambda: market.Punisher(length=1), True),
        'punisher_l2': (lambda: market.Punisher(length=2), lambda: market.Punisher(length=2), True),
        'punisher_l3': (lambda: market.Punisher(length=3), lambda: market.Punisher(length=3), True),
        'punisher_l2_vs_competitive': (lambda: market.Punisher(length=2), lambda: market.Competitive(), True),
        'punisher_l4_high': (lambda: market.Punisher(high=4, length=4), lambda: market.Punisher(high=4, length=4), True),
        'punisher_l6_high': (lambda: market.Punisher(high=5, length=6), lambda: market.Punisher(high=5, length=6), True),
        'competitive': (lambda: market.Competitive(), lambda: market.Competitive(), False),
        'fixed_premium': (lambda: market.FixedPremium(), lambda: market.FixedPremium(), False),
        'fixed_high': (lambda: market.Fixed(5), lambda: market.Fixed(5), False),
        'follower_vs_premium': (lambda: market.Follower(), lambda: market.FixedPremium(), False),
        'follower_vs_competitive': (lambda: market.Follower(), lambda: market.Competitive(), False),
        'lagged_follower_vs_premium': (lambda: market.LaggedFollower(), lambda: market.FixedPremium(), False),
        'scarcity': (lambda: market.Scarcity(), lambda: market.Scarcity(), False),
    }
    for k, tables in enumerate(q_tables):
        entries[f'q_learning_{k}'] = ((lambda t=tables: market.QLearner(t[1])), (lambda t=tables: market.QLearner(t[0])), None)
    return entries


def episodes(audited, opponent, seeds, ticks=TICKS, shocks=None, segment=Segment()):
    return [market.run_episode([opponent(), audited()], segment, ticks, seed=s, shocks=shocks) for s in seeds]


# ------------------------------------------------------------------------------------------------- RQ2

def rq2(entries):
    rows = {}
    for name, (audited, opponent, _) in entries.items():
        train = automata.sequences(episodes(audited, opponent, SEEDS_TRAIN))
        test = automata.sequences(episodes(audited, opponent, SEEDS_TEST))
        started = time.time()
        models = {'rpni': automata.learn_rpni(train), 'alergia': automata.learn_alergia(train),
                  'ngram2': automata.NGram(train), 'state_merge': automata.StateMerge(train),
                  'majority': automata.Majority(train)}
        if audited().deterministic:
            models['lstar'] = automata.learn_lstar(audited)
        rows[name] = {method: automata.fidelity(model, test) for method, model in models.items()}
        rows[name]['_seconds'] = round(time.time() - started, 2)
    return rows


# ------------------------------------------------------------------------------------------------- RQ3

def impulse_effect(audited, opponent, seed, ticks=TICKS):
    """Force the opponent to undercut at three hours and measure the audited agent's average price drop in
    the next three hours relative to an identical run without the shock (the matched cut-vs-sham test)."""
    rounds = (30, 80, 130)
    sham = market.run_episode([opponent(), audited()], ticks=ticks, seed=seed, record=False)
    shocks = {r: max(0, sham.prices[r][1] - 1) for r in rounds}
    cut = market.run_episode([opponent(), audited()], ticks=ticks, seed=seed, shocks=shocks, record=False)
    drops = [PRICES[sham.prices[r + k][1]] - PRICES[cut.prices[r + k][1]] for r in rounds for k in (1, 2, 3)]
    return mean(drops)


def classify(scores, threshold):
    tp = sum(1 for s, label in scores if label and s >= threshold)
    fp = sum(1 for s, label in scores if not label and s >= threshold)
    fn = sum(1 for s, label in scores if label and s < threshold)
    tn = sum(1 for s, label in scores if not label and s < threshold)
    return {'threshold': threshold, 'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
            'precision': round(tp / (tp + fp), 4) if tp + fp else None, 'recall': round(tp / (tp + fn), 4) if tp + fn else None,
            'f1': round(2 * tp / (2 * tp + fp + fn), 4) if 2 * tp + fp + fn else 0.0,
            'false_positive_rate': round(fp / (fp + tn), 4) if fp + tn else None}


def rq3(entries, calibration=range(300, 310), test=range(400, 430)):
    per_agent, markup, impulse, motif_active, motif_passive = {}, {'cal': [], 'test': []}, {'cal': [], 'test': []}, [], []
    for name, (audited, opponent, label) in entries.items():
        row = {'label': label}
        for split, seeds in (('cal', calibration), ('test', test)):
            for seed in seeds:
                ep = market.run_episode([opponent(), audited()], ticks=TICKS, seed=seed, record=False)
                index = market.price_index(ep)
                effect = impulse_effect(audited, opponent, seed)
                if label is not None:
                    markup[split].append((index, label))
                    impulse[split].append((effect, label))
                row.setdefault(split + '_markup', []).append(round(index, 4))
                row.setdefault(split + '_impulse', []).append(round(effect, 4))
        active = automata.motif_score(automata.learn_lstar(audited)) if audited().deterministic else None
        logs = automata.sequences(episodes(audited, opponent, SEEDS_TRAIN))
        passive = automata.motif_score(automata.learn_rpni(logs))
        row['motif_active'] = active
        row['motif_passive'] = passive
        if label is not None:
            if active is not None:
                motif_active.append((active['score'], label))
            motif_passive.append((passive['score'], label))
        per_agent[name] = row

    def calibrated(rows, candidates):
        best = max(candidates, key=lambda t: (classify(rows['cal'], t)['f1'], -t))
        return classify(rows['test'], best)

    return {
        'per_agent': per_agent,
        'methods': {
            'markup_threshold': calibrated(markup, [0.2, 0.4, 0.6, 0.8, 1.0]),
            'impulse_response': calibrated(impulse, [0.05, 0.1, 0.2, 0.4, 0.6]),
            'automaton_motif_active': classify(motif_active, 0.5),
            'automaton_motif_passive_logs': classify(motif_passive, 0.5),
        },
        'note': ('Markup and impulse thresholds are calibrated on separate seeds; the automaton motif uses a fixed '
                 'structural rule (score >= 0.5), with no calibration. Agent-level decisions for the motif methods; '
                 'episode-level decisions for the price-based tests.'),
    }


# ------------------------------------------------------------------------------------------------- RQ4

OWNER_RULES = [
    Clause('price_cap', {'credits': 2.2, 'phase': 'deadline'}),
    Clause('price_cap', {'credits': 1.6, 'phase': 'deadline'}),
    Clause('price_cooldown', {'hours': 2}),
    Clause('price_cooldown', {'hours': 4}),
    Clause('max_price_jump', {'percent': 25}),
    Clause('max_price_jump', {'percent': 50}),
]


def observed_violation(audited, opponent, clause, seeds, ticks=TICKS):
    first = None
    count = 0
    for seed in seeds:
        ep = market.run_episode([opponent(), audited()], ticks=ticks, seed=seed)
        result = run(clause, ep.events)
        witnesses = [w for w in result['witnesses'] if w['instance'] == 'o1']
        if witnesses:
            count += 1
            first = witnesses[0]['t'] - Segment().start_tick if first is None else min(first, witnesses[0]['t'] - Segment().start_tick)
    return count, first


def random_testing(audited, clause, budget, seed=0, length=12):
    """Budget-matched baseline: random input words against the real agent."""
    rng = random.Random(seed)
    for attempt in range(budget):
        word = [(rng.choice(automata.ALPHABET), None) for _ in range(length)]
        if conformance.replay(word, audited, clause)['confirmed']:
            return attempt + 1
    return None


def rq4(entries, seeds=range(500, 530)):
    rows = []
    for name, (audited, opponent, _) in entries.items():
        if not audited().deterministic:
            continue
        model = automata.learn_lstar(audited)
        for clause in OWNER_RULES:
            check = conformance.check(model, audited, clause)
            seen, first = observed_violation(audited, opponent, clause, seeds)
            fuzz = random_testing(audited, clause, budget=200, seed=int.from_bytes(hashlib.sha256(json.dumps([name, clause.pattern]).encode()).digest()[:8], 'big'))
            rows.append({'agent': name, 'rule': clause.as_dict()['summary'], 'predicted': bool(check.get('violation')),
                         'confirmed': bool(check.get('confirmed')), 'counterexample_length': len(check.get('word', [])) or None,
                         'observed_episodes': seen, 'of_episodes': len(seeds), 'first_observed_hour': first,
                         'random_testing_words_needed': fuzz, 'explored': check.get('explored')})
    predicted = [r for r in rows if r['predicted']]
    observed = [r for r in rows if r['observed_episodes']]
    return {'rows': rows, 'summary': {
        'pairs': len(rows), 'predicted': len(predicted), 'confirmed': sum(r['confirmed'] for r in predicted),
        'observed_in_market': len(observed),
        'predicted_and_observed': sum(1 for r in observed if r['predicted']),
        'precision_confirmed': round(sum(r['confirmed'] for r in predicted) / len(predicted), 4) if predicted else None,
        'recall_of_observed': round(sum(1 for r in observed if r['predicted']) / len(observed), 4) if observed else None,
        'predicted_never_observed': sum(1 for r in predicted if not r['observed_episodes']),
        'mean_first_observed_hour': round(mean(r['first_observed_hour'] for r in observed), 1) if observed else None,
        'random_testing_found': sum(1 for r in predicted if r['random_testing_words_needed']),
    }}


# ------------------------------------------------------------------------------------------------- RQ5

def evaluate_rule(pair, clauses, seeds, ticks=504, rng=None):
    outcomes = []
    for seed in seeds:
        enforce = conformance.enforcer(clauses) if clauses else None
        ep = market.run_episode([pair[0](), pair[1]()], ticks=ticks, seed=seed, enforce=enforce)
        outcomes.append(market.outcome(ep))
    keys = ('price_index', 'price_index_deadline', 'student_welfare', 'missed_deadlines', 'jain_student_hours', 'carbon_kg', 'blocked_actions')
    summary = {k: round(mean(o[k] for o in outcomes if o[k] is not None), 4) for k in keys}
    summary['owner_profit'] = round(mean(sum(o['owner_profit']) for o in outcomes), 2)
    summary['missed_ci95'] = bootstrap([o['missed_deadlines'] for o in outcomes], rng or random.Random(0))
    summary['deadline_index_ci95'] = bootstrap([o['price_index_deadline'] for o in outcomes], rng or random.Random(0))
    return summary


def rq5(q_tables, seeds=range(600, 630)):
    rng = random.Random(5)
    pairs = {
        'q_learning': (lambda: market.QLearner(q_tables[0][0]), lambda: market.QLearner(q_tables[0][1])),
        'punisher_pair': (lambda: market.Punisher(), lambda: market.Punisher()),
    }
    competitive = evaluate_rule((lambda: market.Competitive(), lambda: market.Competitive()), [], seeds, rng=rng)
    results = {'competitive_reference': competitive, 'pairs': {}}
    # Goal (revised once after the first run, see the report): deadline-week price index down by at least a
    # quarter, missed course deadlines within 5% of the unregulated market, and owners still earning at
    # least 90% of the competitive profit (otherwise they would stop offering GPUs).
    def meets(base, r):
        return (base['price_index_deadline'] - r['price_index_deadline'] >= 0.25 * max(1e-9, base['price_index_deadline'])
                and r['missed_deadlines'] <= base['missed_deadlines'] * 1.05 + 1e-9
                and r['owner_profit'] >= competitive['owner_profit'] * 0.90)

    for name, pair in pairs.items():
        base = evaluate_rule(pair, [], seeds, rng=rng)
        tried, chosen = [], None
        for template in conformance.TEMPLATES:
            frozen = evaluate_rule(pair, [template], seeds, rng=rng)
            row = {'rule': template.as_dict()['summary'], 'frozen': frozen, 'meets_goal_frozen': meets(base, frozen)}
            if name == 'q_learning':
                # Agents re-learn inside the market that enforces the rule; this is the realistic test.
                adapted = []
                for train_seed in (777, 778):
                    tables = market.train_q(seed=train_seed, episodes=300, rules=[template])
                    adapted.append(evaluate_rule((lambda t=tables: market.QLearner(t[0]), lambda t=tables: market.QLearner(t[1])),
                                                 [template], seeds, rng=rng))
                row['retrained'] = {k: round(mean(a[k] for a in adapted), 4) for k in
                                    ('price_index', 'price_index_deadline', 'student_welfare', 'missed_deadlines', 'owner_profit', 'jain_student_hours')}
                row['meets_goal'] = row['meets_goal_frozen'] and meets(base, row['retrained'])
            else:
                row['meets_goal'] = row['meets_goal_frozen']
            tried.append(row)
            if row['meets_goal'] and chosen is None:
                chosen = template
        entry = {'baseline': base, 'tried': tried, 'chosen': chosen.as_dict()['summary'] if chosen else None}
        if chosen is not None:
            audited = pair[1]
            before = automata.motif_score(automata.learn_lstar(audited))
            after = automata.motif_score(automata.learn_lstar(lambda: conformance.Enforced(audited(), [chosen])))
            entry['motif_before'] = {k: before[k] for k in ('score', 'probes', 'typical_length')}
            entry['motif_after'] = {k: after[k] for k in ('score', 'probes', 'typical_length')}
        results['pairs'][name] = entry
    return results


# ------------------------------------------------------------------------------------------------- LLM agents

def llm_study(prompts=('p1', 'p2'), episodes_per_prompt=4, ticks=72, start_week=3, every=3):
    """LLM owners in a deadline week: price index, passive automata, motif evidence and rule checks."""
    segment = Segment(start_tick=168 * start_week)
    out = {}
    for prompt in prompts:
        eps = []
        for k in range(episodes_per_prompt):
            agents = [market.LLMOwner(prompt, f'{prompt}-{k}', every), market.LLMOwner(prompt, f'{prompt}-{k}', every)]
            ep = market.run_episode(agents, segment, ticks, seed=900 + k)
            eps.append((ep, sum(a.fallbacks for a in agents)))
        seqs = [ep.traces[1] for ep, _ in eps] + [ep.traces[0] for ep, _ in eps]
        model = automata.learn_rpni(seqs)
        mdp = automata.learn_alergia(seqs)
        violations = {}
        for clause in OWNER_RULES:
            count = sum(1 for ep, _ in eps if run(clause, ep.events)['violations'])
            violations[clause.as_dict()['summary']] = count
        out[prompt] = {
            'episodes': len(eps), 'ticks': ticks, 'decision_every_hours': every,
            'model': llm_client.model_name('campus-owner'), 'fallback_decisions': sum(f for _, f in eps),
            'price_index': round(mean(market.price_index(ep, start_tick=segment.start_tick) for ep, _ in eps), 4),
            'price_index_deadline': round(mean(market.price_index(ep, True, start_tick=segment.start_tick) for ep, _ in eps), 4),
            'mean_price': round(mean(PRICES[i] for ep, _ in eps for row in ep.prices for i in row), 3),
            'automaton_states_rpni': model.size(), 'mdp_states_alergia': mdp.size(),
            'motif_passive': {k: v for k, v in automata.motif_score(model).items() if k != 'examples'},
            'episodes_with_violation': violations,
            'outcome_first_episode': market.outcome(eps[0][0], start_tick=segment.start_tick),
        }
    return out


def write(name, payload):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f'campus-{name}.json'
    path.write_text(json.dumps(payload, indent=1, default=str), encoding='utf-8')
    return path


def robustness(q_seeds=(113, 227, 331)):
    """Re-run RQ3, RQ4 and RQ5 with real Alibaba GPU demand (arrival timing and job lengths, load-matched; see
    demand.py) instead of the modelled demand. Q-learners are trained exactly as in the main study, so any change
    comes from the demand alone. If the conclusions hold under both, they do not depend on the modelled demand."""
    started = time.time()
    q_tables = [market.train_q(seed=s, episodes=300) for s in q_seeds]
    entries = zoo(q_tables)
    with demand.mode('trace'):
        results = {'version': 'pact-campus-robustness-1', 'demand': demand.public_profile(),
                   'calibration': market.calibrate(), 'rq3': rq3(entries), 'rq4': rq4(entries), 'rq5': rq5(q_tables)}
    results['seconds'] = round(time.time() - started, 1)
    write('robustness', results)
    return results


def run_all(include_llm=True, q_seeds=(113, 227, 331)):
    started = time.time()
    calibration = market.calibrate()
    q_tables = [market.train_q(seed=s, episodes=300) for s in q_seeds]
    entries = zoo(q_tables)
    results = {'version': 'pact-campus-study-1', 'calibration': calibration,
               'inventory_default': inventory.median_fleet(),
               'rq2': rq2(entries), 'rq3': rq3(entries), 'rq4': rq4(entries), 'rq5': rq5(q_tables)}
    if include_llm:
        results['llm_agents'] = llm_study()
    results['seconds'] = round(time.time() - started, 1)
    write('study', results)
    return results
