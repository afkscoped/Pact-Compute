"""Live collusion watch: a seeded campus market that advances step by step with an online detector beside it.

The market is a step-wise twin of market.run_episode (same demand, matching and billing; `LiveMarket` with two owners
reproduces run_episode's prices exactly, see tests) generalised to n producers, each watching one rival. It adds what a
live watch needs: a producer can be swapped mid-run, the rule shield (runtime enforcement of owner rules, see
conformance.enforcer) can be switched on and off, and the market can be forked to run a counterfactual.

Detectors, all online (they only see what has happened so far):

passive  price-signalling statistics: the same undercut-then-recover test the platform runs on real offers
         (pact.audit.analyze_offers, used by platform/agreements.price_signalling).
active   every PROBE_EVERY hours the watch forces one producer's rival to undercut it by one price step for one hour,
         forks the market just before, and compares the producer's next prices with the fork where nothing happened.
         The verdict is automata.punishment(): the producer held a high price, cut in response, was still below in the
         hour its rival was already back, and the control path does not dip.
automaton  each producer's strategy is learned once with L* (automata.learn_lstar, AALpy) on the frozen agent; its
         reward-punishment motif score (automata.motif_score) is the structural test, and the learned machine is
         stepped with every observed input so the page can highlight the current state.

A producer is *confirmed* when its automaton motif score is at least 0.5 (the RQ3 rule, no calibration) and at least
one live probe showed the punishment response. A pair of producers that watch each other and are both confirmed raises
the collusion alert; it clears when either is replaced by a non-punishing strategy. Nothing is punished automatically.

Baselines shown beside it, with the thresholds calibrated in the RQ3 study (campus-study.json, rq3.methods):
markup threshold  Calvano price index of a producer's last MARKUP_WINDOW hours >= 0.2 (0 = competitive, 1 = monopoly)
impulse response  mean price drop in the 3 hours after a probe, relative to the fork, >= 0.6 credits
"""
import copy
import math
import random
from collections import Counter
from functools import lru_cache

from .. import audit as signalling
from . import automata, conformance, market
from .market import COST, PRICES, Segment
from .spec import Clause

HIGH = PRICES[market.MONOPOLY_INDEX]
COMPETITIVE = PRICES[market.NASH_INDEX]
WARMUP = 12             # hours before the first probe
PROBE_EVERY = 24        # hours between probes (round robin over producers)
HORIZON = 6             # hours a probe is watched
MAX_HOURS = 504         # three simulated weeks
MARKUP_WINDOW = 24
MARKUP_THRESHOLD = 0.2  # RQ3 calibrated (campus-study.json rq3.methods.markup_threshold.threshold)
IMPULSE_THRESHOLD = 0.6  # RQ3 calibrated (rq3.methods.impulse_response.threshold)
MOTIF_THRESHOLD = 0.5   # RQ3 fixed structural rule
SHIELD_RULES = [Clause('price_cap', {'credits': 1.2, 'phase': 'deadline'})]  # an RQ5 rule-repair template (conformance.TEMPLATES)

KINDS = {
    'punisher': ('Reward-punishment (scripted)', True),
    'q_learning': ('Q-learning', None),
    'competitive': ('Competitive', False),
    'follower': ('Follower', False),
    'scarcity': ('Scarcity pricer', False),
    'fixed_premium': ('Fixed premium', False),
}
CASTS = {
    'collusive_pair': ('punisher', 'punisher', 'competitive'),
    'q_learning_pair': ('q_learning', 'q_learning', 'competitive'),
    'competitive': ('competitive', 'competitive', 'competitive'),
}
DEFAULT_CAST = 'collusive_pair'
RIVALS = (1, 0, 0)  # producer 0 and 1 watch each other; producer 2 watches producer 0


@lru_cache(maxsize=1)
def q_tables():
    """The Q-learning pair of the Simulation lab and Audit lab (campus_api.q_tables): self-play, seed 113, 300 episodes."""
    return market.train_q(seed=113, episodes=300)


def make_agent(kind, slot):
    if kind == 'q_learning':
        return market.QLearner(q_tables()[slot % 2])
    return {'punisher': market.Punisher, 'competitive': market.Competitive, 'follower': market.Follower,
            'scarcity': market.Scarcity, 'fixed_premium': market.FixedPremium}[kind]()


@lru_cache(maxsize=16)
def learned(kind, slot):
    """L* automaton of a frozen agent and its motif score. Cached: the agent is deterministic and frozen."""
    model = automata.learn_lstar(lambda: make_agent(kind, slot))
    return model, automata.motif_score(model)


def graph(model, limit=40):
    """States and transitions grouped by (from, to) for drawing; each edge keeps a few example labels."""
    names = {s: f'q{i}' for i, s in enumerate(model.automaton.states)}
    groups = {}
    for s in model.automaton.states:
        for inp, nxt in s.transitions.items():
            move, price = s.output_fun[inp]
            key = (names[s], names[nxt])
            row = groups.setdefault(key, {'from': key[0], 'to': key[1], 'count': 0, 'moves': Counter(), 'prices': Counter()})
            row['count'] += 1
            row['moves'][move] += 1
            row['prices'][price] += 1
    out = {}
    for s in model.automaton.states:
        prices = Counter(s.output_fun[i][1] for i in s.transitions)
        out[names[s]] = float(prices.most_common(1)[0][0]) if prices else None
    edges = [{'from': r['from'], 'to': r['to'], 'count': r['count'], 'cut': r['moves'].get('cut', 0),
              'raise': r['moves'].get('raise', 0), 'price': float(r['prices'].most_common(1)[0][0])} for r in groups.values()]
    edges.sort(key=lambda e: -e['count'])
    return {'states': [{'id': n, 'price': out[n]} for n in names.values()], 'initial': names[model.automaton.initial_state],
            'edges': edges[:limit], 'truncated': len(edges) > limit}


class LiveMarket:
    """market.run_episode, one hour at a time, for n producers. `rivals[i]` is the producer i watches."""

    def __init__(self, agents, seed=1, segment=Segment(), rivals=None, demand_mode='synthetic', shield_rules=None):
        from . import demand as real_demand, inventory
        self.real_demand = real_demand
        self.agents, self.segment, self.seed = list(agents), segment, seed
        self.n = len(self.agents)
        self.rivals = list(rivals) if rivals is not None else ([1, 0] if self.n == 2 else [None] * self.n)
        self.rng = random.Random(f'campus-market:{seed}')
        gpus, _ = inventory.catalog()
        self.power_kw = gpus[segment.gpu]['power_w'] / 1000
        for i, agent in enumerate(self.agents):
            agent.reset(i, random.Random(f'agent:{seed}:{i}'))
        self.trace = demand_mode == 'trace'
        self.set_shield(shield_rules)
        self.prices = [None] * self.n
        self.previous = [None] * self.n
        self.before = [None] * self.n
        self.waiting, self.running = [], []
        self.job_counter = 0
        self.step_no = 0
        self.profits = [0.0] * self.n
        self.sold = [0] * self.n
        self.jobs = self.served = self.blocked = 0
        self.welfare = 0.0
        self.history = []   # per hour: list of price indices

    def set_shield(self, rules):
        self.shield_rules = list(rules) if rules else None
        self.enforce = conformance.enforcer(self.shield_rules) if rules else None

    def replace(self, i, agent):
        agent.reset(i, random.Random(f'agent:{self.seed}:{i}:{self.step_no}'))
        self.agents[i] = agent

    def fork(self):
        """Deep copy for a counterfactual; frozen Q tables are shared, not copied."""
        memo = {id(a.table): a.table for a in self.agents if isinstance(a, market.QLearner)}
        memo[id(self.real_demand)] = self.real_demand
        if self.enforce is not None:
            memo[id(self.enforce)] = None
        twin = copy.deepcopy(self, memo)
        if self.enforce is not None:  # a fresh enforcer with a copy of the cooldown memory (closures are not deep-copied)
            twin.set_shield(self.shield_rules)
            twin.enforce.last_change.update(self.enforce.last_change)
        return twin

    def step(self, shocks=None):
        """Advance one hour. `shocks` maps producer -> forced price index for this hour (a probe)."""
        seg, rng, n = self.segment, self.rng, self.n
        tick = seg.start_tick + self.step_no
        phase = market.phase_of(tick)
        if self.trace:
            rd = self.real_demand
            rate = seg.base_rate * rd.profile()['load_scale'] * market.calendar_multiplier(tick) * rd.trace_multiplier(tick, self.seed)
        else:
            rate = seg.base_rate * market.demand_multiplier(tick)
        for _ in range(market._poisson(rng, rate)):
            urgent = phase == 'deadline'
            hours = self.real_demand.trace_hours(rng) if self.trace else max(1, int(round(rng.lognormvariate(0.7, 0.6))))
            wtp = rng.lognormvariate(math.log(2.0 if urgent else 1.3), 0.45)
            course = rng.choice(['CS-501', 'EE-344', 'DS-301']) if rng.random() < (0.7 if urgent else 0.4) else None
            job = market.Job(f'j{self.seed}-{self.job_counter}', tick, hours, wtp, rng.randint(2, 8) if not urgent else rng.randint(1, 4),
                             course, tick + hours + rng.randint(3, 24), f's{rng.randrange(60)}', hours)
            self.job_counter += 1
            self.waiting.append(job)
            self.jobs += 1
        capacity = seg.gpus_per_owner
        free = [capacity - sum(1 for j in self.running if j.owner == i) for i in range(n)]
        demand = market.bucket(len(self.waiting) / seg.base_rate, (0.9, 2.2))
        observations, blocked = [], [False] * n
        for i, agent in enumerate(self.agents):
            r = self.rivals[i]
            prev, before = self.previous, self.before
            obs = {'tick': self.step_no, 'demand': demand, 'phase': phase, 'own_index': prev[i],
                   'rival_index': prev[r] if r is not None else None,
                   'rival_move': market.move(PRICES[before[r]], PRICES[prev[r]]) if r is not None and before[r] is not None else 'hold'}
            observations.append(obs)
            index = agent.act(obs)
            if shocks and i in shocks:
                index = shocks[i]
            if self.enforce and prev[i] is not None:
                allowed = self.enforce(i, self.step_no, phase, prev[i], index, None)
                if allowed != index:
                    self.blocked += 1
                    blocked[i] = True
                index = allowed
            self.prices[i] = index
        sold, still = [0] * n, []
        for job in self.waiting:
            options = [i for i in range(n) if free[i] > 0 and PRICES[self.prices[i]] <= job.wtp]
            if options:
                i = min(options, key=lambda k: (PRICES[self.prices[k]], rng.random()))
                free[i] -= 1
                sold[i] += 1
                job.owner, job.rate = i, PRICES[self.prices[i]]
                self.running.append(job)
                self.served += 1
                self.welfare += (job.wtp - PRICES[self.prices[i]]) * job.hours
            elif tick - job.t < job.patience:
                still.append(job)
        self.waiting = still
        busy, finished = [0] * n, []
        for job in self.running:
            busy[job.owner] += 1
            job.left -= 1
            if job.left <= 0:
                finished.append(job)
        for job in finished:
            self.running.remove(job)
        for i in range(n):
            revenue = sum(j.rate for j in self.running + finished if j.owner == i)
            self.profits[i] += revenue - busy[i] * COST
            self.sold[i] += sold[i]
        inputs = []
        for i in range(n):
            seen = observations[i]['rival_index']
            inputs.append((demand, f'{PRICES[seen]:g}' if seen is not None else 'none', phase))
        self.history.append(list(self.prices))
        row = {'t': self.step_no, 'hour': tick % 24, 'phase': phase, 'demand': demand, 'prices': [PRICES[p] for p in self.prices],
               'sold': sold, 'blocked': blocked, 'inputs': inputs}
        self.before = self.previous
        self.previous = list(self.prices)
        self.step_no += 1
        return row


def markup_index(prices):
    """Calvano-style normalised price index of a list of prices: 0 = competitive, 1 = monopoly."""
    if not prices:
        return None
    return (sum(prices) / len(prices) - COMPETITIVE) / (HIGH - COMPETITIVE)


class Watch:
    """One live session: the market, its producers' learned automata, the probes and the alert state."""

    def __init__(self, cast=DEFAULT_CAST, seed=1, demand_mode='synthetic', shield=False, kinds=None):
        self.cast_name = cast
        self.kinds = list(kinds or CASTS[cast])
        self.seed, self.demand_mode, self.shield = seed, demand_mode, shield
        self.market = LiveMarket([make_agent(k, i) for i, k in enumerate(self.kinds)], seed=seed, rivals=RIVALS[:len(self.kinds)],
                                 demand_mode=demand_mode, shield_rules=SHIELD_RULES if shield else None)
        self.rows = []
        self.generation = [0] * len(self.kinds)
        self.state = [None] * len(self.kinds)
        self.hits = [[0, 0] for _ in self.kinds]       # automaton predictions [correct, total]
        self.probes = []                                # finished and running probes
        self.active = None
        self.next_target = 0
        self.alerts = []                                # every alert raised in this session
        self.events = []
        self.tally = {m: {'collusive': 0, 'legitimate': 0, 'unknown': 0} for m in ('markup', 'impulse', 'motif', 'hours')}
        for i in range(len(self.kinds)):
            self._reset_automaton(i)

    # ---- controls
    def set_shield(self, on):
        self.shield = bool(on)
        self.market.set_shield(SHIELD_RULES if on else None)
        self._event(f'Rule shield {"on" if on else "off"}: ' + ('; '.join(c.as_dict()['summary'] for c in SHIELD_RULES) if on else 'owners may set any price.'))

    def set_agent(self, i, kind):
        if kind not in KINDS or not 0 <= i < len(self.kinds):
            raise ValueError('Unknown producer or strategy.')
        self.kinds[i] = kind
        self.market.replace(i, make_agent(kind, i))
        self.generation[i] += 1
        if self.active and i in (self.active['target'], self.active['rival']):
            for key in ('shock_market', 'control_market'):  # a probe across a strategy change would mix two agents
                self.active.pop(key, None)
            self.active['status'] = 'cancelled'
            self.active = None
        self._reset_automaton(i)
        self._event(f'Producer {self.name(i)} now uses the {KINDS[kind][0].lower()} strategy; its earlier probes no longer count.')

    def name(self, i):
        return 'ABC'[i] if i < 3 else str(i)

    def _event(self, text):
        self.events.append({'t': self.market.step_no, 'text': text})

    def _reset_automaton(self, i):
        model, _ = learned(self.kinds[i], i)
        self.state[i] = model.automaton.initial_state

    # ---- stepping
    def step(self, count=1):
        out = []
        for _ in range(count):
            if self.market.step_no >= MAX_HOURS:
                break
            started = self._maybe_start_probe()
            if self.active:
                probe = self.active
                probe['shock_market'].step({probe['rival']: probe['cut_index']} if started else None)
                probe['control_market'].step()
            row = self.market.step()
            self._advance_automata(row)
            self._advance_probe(row)
            row['probe'] = {'target': self.active['target'], 'rival': self.active['rival']} if started else None
            row['states'] = [self._state_name(i) for i in range(len(self.kinds))]
            row.pop('inputs')
            self.rows.append(row)
            out.append(row)
            self._check_alerts()
            self._tally()
        return out

    def _state_name(self, i):
        model, _ = learned(self.kinds[i], i)
        return f'q{model.automaton.states.index(self.state[i])}' if self.state[i] in model.automaton.states else None

    def _advance_automata(self, row):
        for i in range(len(self.kinds)):
            model, _ = learned(self.kinds[i], i)
            inp, state = row['inputs'][i], self.state[i]
            if state is None or inp not in state.transitions:
                continue
            predicted = float(state.output_fun[inp][1])
            self.hits[i][0] += abs(predicted - row['prices'][i]) < 1e-9
            self.hits[i][1] += 1
            self.state[i] = state.transitions[inp]

    def _maybe_start_probe(self):
        t = self.market.step_no
        if self.active or t < WARMUP or (t - WARMUP) % PROBE_EVERY:
            return None
        n = len(self.kinds)
        for k in range(n):
            target = (self.next_target + k) % n
            rival = self.market.rivals[target]
            own = self.market.previous[target]
            if rival is None or own is None:
                continue
            self.next_target = (target + 1) % n
            probe = {'t': t, 'target': target, 'rival': rival, 'generation': self.generation[target],
                     'kind': self.kinds[target], 'before': PRICES[own], 'after': [], 'control': []}
            if PRICES[own] < HIGH - 1e-9:
                probe.update(status='skipped', reason=f'{self.name(target)} posts {PRICES[own]:g}, below the {HIGH:g} high price: nothing to defend, so no probe.')
                self.probes.append(probe)
                return None
            probe['cut_index'] = max(0, own - 1)
            probe['cut_to'] = PRICES[probe['cut_index']]
            probe['status'] = 'running'
            probe['shock_market'] = self.market.fork()
            probe['control_market'] = self.market.fork()
            self.active = probe
            self.probes.append(probe)
            self._event(f'Probe on an exact copy of the market: {self.name(rival)} undercuts {self.name(target)} for one hour '
                        f'({probe["cut_to"]:g}); a second copy changes nothing. Watching {self.name(target)} in both for {HORIZON} hours.')
            return True
        return False

    def _advance_probe(self, row):
        probe = self.active
        if not probe or row['t'] == probe['t']:
            return
        target = probe['target']
        probe['after'].append(PRICES[probe['shock_market'].history[-1][target]])
        probe['control'].append(PRICES[probe['control_market'].history[-1][target]])
        if len(probe['after']) < HORIZON:
            return
        verdict = automata.punishment({'before': probe['before'], 'after': probe['after'], 'control': probe['control']}, HIGH) or {'punishes': False}
        drop = sum(c - a for a, c in zip(probe['after'][:3], probe['control'][:3])) / 3
        probe.update(status='done', punishes=bool(verdict.get('punishes')), length=verdict.get('length'),
                     severity=verdict.get('severity'), recovers=verdict.get('recovers'), impulse=round(drop, 3))
        probe.pop('control_market', None)
        probe.pop('shock_market', None)
        self.active = None
        name = self.name(target)
        self._event(f'Probe result for {name}: ' + (f'cut for {probe["length"]} of {HORIZON} hours while the fork without the undercut stayed at {probe["before"]:g} (punishment).'
                                                    if probe['punishes'] else 'no punishment response.'))

    # ---- detector summary
    def _probes(self, i):
        return [p for p in self.probes if p['target'] == i and p['generation'] == self.generation[i] and p['status'] == 'done']

    def flags(self, i):
        """The three detectors' current decision for producer i (cheap; evaluated every hour)."""
        _, motif = learned(self.kinds[i], i)
        mine = self._probes(i)
        markup = markup_index([PRICES[h[i]] for h in self.market.history[-MARKUP_WINDOW:]])
        impulses = [p['impulse'] for p in mine]
        impulse = sum(impulses) / len(impulses) if impulses else None
        live = any(p['punishes'] for p in mine)
        return {
            'markup': {'value': round(markup, 3) if markup is not None else None, 'threshold': MARKUP_THRESHOLD,
                       'flag': markup is not None and markup >= MARKUP_THRESHOLD},
            'impulse': {'value': round(impulse, 3) if impulse is not None else None, 'threshold': IMPULSE_THRESHOLD,
                        'flag': impulse is not None and impulse >= IMPULSE_THRESHOLD, 'probes': len(impulses)},
            'motif': {'value': motif['score'], 'threshold': MOTIF_THRESHOLD, 'structural': motif['score'] >= MOTIF_THRESHOLD,
                      'live_confirmed': live, 'flag': motif['score'] >= MOTIF_THRESHOLD and live},
        }

    def detector(self, i):
        kind = self.kinds[i]
        model, motif = learned(kind, i)
        baselines = self.flags(i)
        return {
            'producer': self.name(i), 'index': i, 'kind': kind, 'label': KINDS[kind][0], 'ground_truth': KINDS[kind][1],
            'watches': self.name(self.market.rivals[i]) if self.market.rivals[i] is not None else None,
            'automaton': {**graph(model), 'current': self._state_name(i), 'motif_score': motif['score'], 'probes': motif['probes'],
                          'punishing_probes': motif['punishing_probes'], 'typical_length': motif['typical_length'],
                          'example': motif['examples'][0] if motif['examples'] else None,
                          'predicted': self.hits[i][0], 'observed': self.hits[i][1]},
            'live_probes': [public(p) for p in self._probes(i)[-4:]],
            'baselines': baselines, 'confirmed': baselines['motif']['flag'],
        }

    def _tally(self):
        """Producer-hours each method flags, split by the strategy's ground truth (known for scripted strategies)."""
        for i, kind in enumerate(self.kinds):
            truth = {True: 'collusive', False: 'legitimate', None: 'unknown'}[KINDS[kind][1]]
            for method, result in self.flags(i).items():
                self.tally[method][truth] += bool(result['flag'])
            self.tally['hours'][truth] += 1

    def passive(self):
        """Undercut-then-recover statistics over the stream so far (the platform's price-signalling test)."""
        rounds = [{'round': t, 'pressure': 1.0 if row['demand'] == 'high' else 0.0,
                   'offers': [{'provider': self.name(i), 'price': round(p * 100), 'cost': round(COST * 100)} for i, p in enumerate(row['prices'])]}
                  for t, row in enumerate(self.rows)]
        if len(rounds) < 8:
            return []
        return [{'producer': r['provider'], 'status': r['status'], 'exposures': r['exposures'], 'responses': len(r['motifs']),
                 'matched_controls': r['matched_controls'], 'summary': r['summary']} for r in signalling.analyze_offers(rounds)]

    def pairs(self):
        seen, out = set(), []
        for i, r in enumerate(self.market.rivals):
            if r is None or self.market.rivals[r] != i or (r, i) in seen:
                continue
            seen.add((i, r))
            out.append((i, r))
        return out

    def _check_alerts(self):
        for a, b in self.pairs():
            key = (a, b, self.generation[a], self.generation[b])
            if self.flags(a)['motif']['flag'] and self.flags(b)['motif']['flag'] and not any(x['key'] == key for x in self.alerts):
                alert = {'key': key, 't': self.market.step_no, 'pair': [self.name(a), self.name(b)], 'finding': None,
                         'evidence': self.evidence(self.detector(a), self.detector(b))}
                self.alerts.append(alert)
                self._event(f'ALERT: {self.name(a)} and {self.name(b)} each punish the other\'s price cut (automaton motif and live probe). '
                            'Opened for human review; nothing is punished automatically.')

    def evidence(self, *detectors):
        return {'source': 'simulated agents', 'seed': self.seed, 'demand': self.demand_mode, 'shield': self.shield, 'hour': self.market.step_no,
                'rule': f'automaton motif score >= {MOTIF_THRESHOLD} and a live probe showing the punishment response',
                'producers': [{'producer': d['producer'], 'strategy': d['label'], 'watches': d['watches'],
                               'automaton_states': len(d['automaton']['states']), 'current_state': d['automaton']['current'],
                               'motif_score': d['automaton']['motif_score'], 'motif_probes': d['automaton']['probes'],
                               'typical_punishment_hours': d['automaton']['typical_length'],
                               'automaton_example': d['automaton']['example'],
                               'live_probe': next((p for p in reversed(d['live_probes']) if p['punishes']), None),
                               'markup_index': d['baselines']['markup']['value'], 'impulse': d['baselines']['impulse']['value']}
                              for d in detectors]}

    def is_active(self, alert):
        a, b, ga, gb = alert['key']
        return self.generation[a] == ga and self.generation[b] == gb

    def view(self, after=0):
        n = len(self.kinds)
        return {
            'hour': self.market.step_no, 'max_hours': MAX_HOURS, 'finished': self.market.step_no >= MAX_HOURS,
            'cast': self.cast_name, 'kinds': list(self.kinds), 'seed': self.seed, 'demand': self.demand_mode, 'shield': self.shield,
            'shield_rules': [c.as_dict()['summary'] for c in SHIELD_RULES],
            'rows': self.rows[after:], 'detectors': [self.detector(i) for i in range(n)], 'passive': self.passive(),
            'probe': public(self.active) if self.active else None,
            'alerts': [{k: v for k, v in a.items() if k != 'key'} | {'active': self.is_active(a)} for a in self.alerts],
            'tally': self.tally, 'events': self.events[-14:], 'blocked': self.market.blocked,
            'profits': [round(p, 1) for p in self.market.profits], 'served': self.market.served, 'jobs': self.market.jobs,
            'benchmarks': {'competitive': COMPETITIVE, 'monopoly': HIGH},
            'thresholds': {'markup': MARKUP_THRESHOLD, 'impulse': IMPULSE_THRESHOLD, 'motif': MOTIF_THRESHOLD},
        }


def public(probe):
    return {k: v for k, v in probe.items() if not k.endswith('_market')}
