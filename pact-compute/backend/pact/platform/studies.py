"""Small, repeatable studies behind the five research questions and the evaluator demonstrations.

Each study runs the platform's own decision code on fixed inputs with stated seeds and reports counts next to rates. All of
them are simulations or replays of recorded data: they measure no GPU, post no credits and change nothing. Anything that
needs real hardware, or a run that has not been made, is returned as `pending` and never filled in.
"""
import heapq
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache

from . import carbon_aware, kai_demo, shield
from .evidence import bootstrap
from .verifier_eval import wilson

SLOT = 1800
JOULES_PER_KWH = 3_600_000


def p95(values):
    return sorted(values)[math.ceil(len(values) * .95) - 1] if values else None


def jain(values):
    """(sum x)^2 / (n sum x^2). Groups with no demand must be left out by the caller; all-zero service has no index."""
    squares = sum(v * v for v in values)
    return round(sum(values) ** 2 / (len(values) * squares), 4) if squares else None


def paired(before, after):
    """Mean paired difference after - before with a bootstrap interval over the pairs."""
    diff = [b - a for a, b in zip(before, after, strict=True)]
    return {'mean': round(statistics.fmean(diff), 4), 'ci95': bootstrap(diff), 'pairs': len(diff), 'better': sum(d < 0 for d in diff), 'worse': sum(d > 0 for d in diff)}


# ---------------------------------------------------------------- grid windows

def grid(rows, region='GB', retrieved_at=None):
    """NESO half hours as sorted UTC half-open windows [start, end). Nothing is filled in: gaps, overlaps and bad rows are listed."""
    windows, problems = {}, []
    for i, r in enumerate(rows):
        try:
            start, end = (datetime.fromisoformat(r[k]) for k in ('from', 'to'))
            if start.tzinfo is None or end.tzinfo is None:
                raise ValueError('time without a zone')
            start, end = start.timestamp(), end.timestamp()
            if end - start != SLOT or start % SLOT:
                raise ValueError('not one half hour')
            value = {k: v if isinstance(v := r['intensity'].get(k), (int, float)) and math.isfinite(v) and v >= 0 else None for k in ('forecast', 'actual')}
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            problems.append({'row': i, 'problem': str(error) or 'unreadable'})
            continue
        old = windows.get(start)
        if old and (old['forecast'], old['actual']) != (value['forecast'], value['actual']):
            problems.append({'row': i, 'problem': 'a second, different value for the same half hour; the first one is kept'})
            continue
        windows[start] = {'start': start, 'end': end, **value}
    out = [windows[k] for k in sorted(windows)]
    gaps = [{'start': a['end'], 'end': b['start']} for a, b in zip(out, out[1:]) if b['start'] > a['end']]
    expected = round((out[-1]['end'] - out[0]['start']) / SLOT) if out else 0
    return {'region': region, 'unit': 'g CO2/kWh', 'windows': out, 'gaps': gaps, 'problems': problems, 'completeness': round(len(out) / expected, 4) if expected else 0,
            'missing_actual': sum(w['actual'] is None for w in out), 'retrieved_at': retrieved_at, 'forecast_issued_at': None,
            'forecast_note': 'The archive does not say when each forecast was published, so a replay is retrospective and may know more than a live scheduler would.'}


def integrate(segments, windows, field='actual'):
    """Grams for power segments [(start, end, watts)], split at every half-hour boundary. Uncovered energy is returned, not guessed."""
    rows, joules, grams, missing = [], 0.0, 0.0, 0.0
    by_start = {w['start']: w for w in windows}
    for start, end, watts in segments:
        if end < start or watts < 0:
            raise ValueError('A segment needs end >= start and power >= 0.')
        at = start
        while at < end:
            stop = min(end, (at // SLOT + 1) * SLOT)
            j, w = watts * (stop - at), by_start.get(at // SLOT * SLOT)
            joules += j
            if w is None or w[field] is None:
                missing += j
            else:
                grams += j / JOULES_PER_KWH * w[field]
                rows.append({'start': at, 'end': stop, 'joules': j, 'intensity': w[field], 'grams': j / JOULES_PER_KWH * w[field]})
            at = stop
    return {'joules': joules, 'kwh': joules / JOULES_PER_KWH, 'grams': grams, 'joules_without_grid_data': missing, 'parts': rows}


@lru_cache(maxsize=1)
def recorded():
    from .. import carbon
    path = carbon.DATA / carbon.RECORDED
    return grid(json.loads(path.read_text(encoding='utf-8'))['data'])


def energy_example(joules=796.8):
    """The field report's 796.8 J of metered board energy at the cleanest and the dirtiest recorded half hour."""
    windows = [w for w in recorded()['windows'] if w['actual'] is not None]
    low, high = min(windows, key=lambda w: w['actual']), max(windows, key=lambda w: w['actual'])
    return {'joules': joules, 'kwh': joules / JOULES_PER_KWH, 'scope': 'board energy inside metered windows; no host, cooling or idle energy',
            'cases': [{'at': w['start'], 'intensity': w['actual'], 'grams': round(joules / JOULES_PER_KWH * w['actual'], 6)} for w in (low, high)],
            'note': 'A what-if: the job ran in India, and this is the Great Britain grid. It is not a measurement of local emissions.'}


# ---------------------------------------------------------------- RQ4: three schedules of the same jobs

def arrivals(seed, count=40, hours=72):
    """Jobs over three days: 1 in 4 is urgent or interactive and never waits. Synthetic, with a stable string seed."""
    rng = random.Random(f'studies:arrivals:{seed}')
    jobs = []
    for i in range(count):
        kind = rng.choices(('batch', 'train', 'interactive'), (5, 3, 2))[0]
        slots = rng.choice((1, 2, 4, 6)) if kind != 'interactive' else 1
        release = rng.randrange(hours * 2)
        jobs.append({'id': f'j{i}', 'project': rng.choice('abc'), 'kind': kind, 'release': release, 'slots': slots, 'watts': rng.choice((50, 80, 120)),
                     'deadline': release + slots + (rng.choice((4, 12, 24)) if kind != 'interactive' else 1), 'may_wait': kind != 'interactive'})
    return sorted(jobs, key=lambda j: (j['release'], j['id']))


def dispatch(jobs, score, gpus=4, max_delay=24, project_cap=2, waits=True):
    """Assign half-hour starts in arrival order. Each job takes the best start by `score` among those that keep its release time,
    deadline, maximum delay, the GPU (power) limit and a cap on GPUs per project. `score` is None where data is missing."""
    used, held, out = Counter(), Counter(), []
    for j in jobs:
        run = range(j['slots'])
        first, options = None, []
        horizon = max(j['deadline'] - j['slots'], j['release']) if j['may_wait'] and waits else j['release']
        for start in range(j['release'], j['release'] + 400):
            if all(used[start + k] < gpus and held[j['project'], start + k] < project_cap for k in run):
                first = start if first is None else first
                if start <= horizon and start - j['release'] <= max_delay:
                    options.append(start)
            if first is not None and start >= horizon:
                break
        chosen, why = first, 'The first free GPU.'
        if not j['may_wait']:
            why = 'Interactive work never waits for a cleaner grid.'
        elif waits and options:
            values = {s: [score(s + k) for k in run] for s in options}
            known = {s: sum(v) for s, v in values.items() if None not in v}
            if len(known) < len(values):
                why = 'Grid data is missing for part of the window, so the job is not moved.'
            else:
                best = min(known, key=lambda s: (known[s], s))
                if known[best] < known[first] * (1 - carbon_aware.MIN_SAVING):
                    chosen, why = best, f'Moved {(best - first) / 2:g} h to a cleaner half hour before the deadline.'
                else:
                    why = 'No start before the deadline is at least 5% cleaner.'
        elif waits:
            why = 'No start fits before the deadline, so it runs as soon as it can.'
        for k in run:
            used[chosen + k] += 1
            held[j['project'], chosen + k] += 1
        out.append({**j, 'first': first, 'start': chosen, 'reason': why, 'moved': chosen - first, 'missed': chosen + j['slots'] > j['deadline']})
    return out


def grade(plan, windows, offset):
    """Score a finished plan with the recorded actual intensity, which the plan never saw."""
    grams = kwh = 0.0
    for j in plan:
        for k in range(j['slots']):
            e = j['watts'] * SLOT / JOULES_PER_KWH
            kwh += e
            grams += e * windows[offset + j['start'] + k]['actual']
    delays = [(j['start'] - j['release']) / 2 for j in plan]
    return {'grams': round(grams, 2), 'kwh': round(kwh, 4), 'moved': sum(j['moved'] > 0 for j in plan), 'missed': sum(j['missed'] for j in plan), 'jobs': len(plan),
            'mean_delay_h': round(statistics.fmean(delays), 3), 'p95_delay_h': p95(delays)}


@lru_cache(maxsize=2)
def schedules(seeds=20):
    windows = recorded()['windows']
    runs, example = [], None
    for seed in range(seeds):
        offset = random.Random(f'studies:offset:{seed}').randrange(len(windows) - 260)
        jobs = arrivals(seed)
        see = lambda field: lambda slot: windows[offset + slot][field]  # noqa: E731
        plans = {'immediate': dispatch(jobs, None, waits=False), 'forecast': dispatch(jobs, see('forecast')), 'oracle': dispatch(jobs, see('actual'))}
        runs.append({'seed': seed, 'offset': offset, **{name: grade(plan, windows, offset) for name, plan in plans.items()}})
        if seed == 0:
            example = [{k: f[k] for k in ('id', 'project', 'kind', 'release', 'deadline', 'slots', 'watts', 'start', 'reason', 'missed')} | {'immediate_start': i['start'], 'oracle_start': o['start'],
                       'predicted': round(statistics.fmean(windows[offset + f['start'] + k]['forecast'] for k in range(f['slots'])), 1),
                       'realised': round(statistics.fmean(windows[offset + f['start'] + k]['actual'] for k in range(f['slots'])), 1)}
                       for i, f, o in zip(plans['immediate'], plans['forecast'], plans['oracle'])]
    out = {}
    for name in ('forecast', 'oracle'):
        saved = [100 * (1 - r[name]['grams'] / r['immediate']['grams']) for r in runs]
        out[name] = {'saved_pct': {'mean': round(statistics.fmean(saved), 2), 'ci95': bootstrap(saved), 'seeds': len(saved), 'worse_seeds': sum(s < 0 for s in saved)},
                     'extra_delay_h': paired([r['immediate']['mean_delay_h'] for r in runs], [r[name]['mean_delay_h'] for r in runs]),
                     'missed': sum(r[name]['missed'] for r in runs), 'jobs': sum(r[name]['jobs'] for r in runs)}
    return {'provenance': 'simulated jobs on recorded Great Britain grid data (October 2025)', 'runs': runs, 'summary': out, 'example': example,
            'immediate_missed': sum(r['immediate']['missed'] for r in runs), 'limits': {'gpus': 4, 'max_delay_h': 12, 'project_cap': 2},
            'oracle_note': 'The oracle reads the future. It only shows the most this rule could save and can never be deployed.',
            'forecast_note': recorded()['forecast_note'], 'geography': 'Great Britain. For the campus in Bengaluru this is a what-if, not local emissions.',
            'energy': 'Every schedule uses the same energy. Only the time changes, so joules per job are equal by construction.'}


# ---------------------------------------------------------------- RQ2: what do rules cost?

RULES = ('batch workloads must finish within 4 hours', 'a workload may use at most 2 GPUs', 'Consumers can hold at most 2 GPUs between 9:00 and 18:00')


def _requests(seed, count=80):
    rng = random.Random(f'studies:rules:{seed}')
    t, out = 0.0, []
    for i in range(count):
        t += rng.expovariate(1 / 0.55)
        hours = rng.choice((0.5, 1, 2, 3)) if rng.random() < .9 else 6
        out.append({'id': f'r{i}', 'at': t, 'hours': hours, 'units': rng.choices((1, 2, 3), (7, 2, 1))[0], 'member': rng.choice(('asha', 'bala', 'chen')), 'kind': rng.choice(('batch', 'train')),
                    'role': 'consumer', 'project': 'p', 'max_seconds': hours * 3600})
    return out


def _simulate(requests, mode, gpus=4):
    """First come, first served with backfill on `gpus` units. mode: shadow (only counts what the rules say), enforced, or static, a
    simple filter that looks at the request text once and cannot see the hour or current holdings."""
    rules = [shield.compile_rule(text, f'r{i}') for i, text in enumerate(RULES)]
    fixed = [r for r in rules if r.pattern != 'max_units_window']
    waiting, running, starts, refused, unsafe, stopped_by_rule = [], [], {}, {}, 0, Counter()
    events = [(r['at'], 0, i) for i, r in enumerate(requests)] + [(h, 1, -1) for h in range(0, 400)]
    heapq.heapify(events)
    while events:
        now, _, i = heapq.heappop(events)
        running = [r for r in running if r[0] > now + 1e-9]
        if i >= 0:
            waiting.append(requests[i])
        for r in list(waiting):
            free = gpus - sum(x[1] for x in running)
            if r['units'] > free:
                continue
            action = {'type': 'admit', 'hour': int(now) % 24, 'workload': r, 'held_by_member': sum(x[1] for x in running if x[2] == r['member'])}
            found = shield.check(rules, action)
            permanent = shield.check(fixed, action)
            if (mode == 'enforced' and permanent) or (mode == 'static' and permanent):
                refused[r['id']] = permanent['pattern']
                waiting.remove(r)
                continue
            if mode == 'enforced' and found:
                stopped_by_rule[found['pattern']] += 1
                continue
            unsafe += bool(found)
            starts[r['id']] = now
            running.append((now + r['hours'], r['units'], r['member']))
            heapq.heappush(events, (now + r['hours'], 1, -1))
            waiting.remove(r)
    return {'starts': starts, 'refused': refused, 'unsafe': unsafe, 'unfinished': len(waiting), 'held_back': dict(stopped_by_rule)}


@lru_cache(maxsize=2)
def rule_cost(seeds=20):
    rows = []
    for seed in range(seeds):
        requests = _requests(seed)
        runs = {m: _simulate(requests, m) for m in ('shadow', 'static', 'enforced')}
        # A request is always safe when no rule can ever refuse it, whatever the hour and the holdings.
        breaks = runs['enforced']['refused']
        safe = [r for r in requests if r['id'] not in breaks]
        waits = {m: [runs[m]['starts'][r['id']] - r['at'] for r in safe if all(r['id'] in runs[x]['starts'] for x in runs)] for m in runs}
        rows.append({'seed': seed, 'requests': len(requests), 'eligible': len(safe), **{m: {'unsafe': runs[m]['unsafe'], 'refused': len(runs[m]['refused']), 'unfinished': runs[m]['unfinished'],
                     'refused_by': dict(Counter(runs[m]['refused'].values())), 'held_back': runs[m]['held_back'], 'mean_wait_h': round(statistics.fmean(waits[m]), 4), 'p95_wait_h': round(p95(waits[m]), 4)} for m in runs}})
    total = sum(r['requests'] for r in rows)
    modes = {m: {'unsafe_starts': sum(r[m]['unsafe'] for r in rows), 'unsafe_rate': round(sum(r[m]['unsafe'] for r in rows) / total, 4), 'ci95': wilson(sum(r[m]['unsafe'] for r in rows), total),
                 'refused': sum(r[m]['refused'] for r in rows), 'unfinished': sum(r[m]['unfinished'] for r in rows), 'mean_wait_h': round(statistics.fmean(r[m]['mean_wait_h'] for r in rows), 3),
                 'refused_by': dict(sum((Counter(r[m]['refused_by']) for r in rows), Counter()))} for m in ('shadow', 'static', 'enforced')}
    return {'provenance': 'simulated queue with 4 GPUs, the real rule checks', 'rules': RULES, 'requests': total, 'modes': modes, 'runs': rows,
            'wait_change_h': paired([r['shadow']['mean_wait_h'] for r in rows], [r['enforced']['mean_wait_h'] for r in rows]),
            'daytime_limit_cost_h': paired([r['static']['mean_wait_h'] for r in rows], [r['enforced']['mean_wait_h'] for r in rows]),
            'note': 'The static filter refuses the same jobs, so the step from static to enforced shows what the daytime limit alone costs. Waits compare only the requests that no rule refuses outright. They can wait less under enforcement, because refused work no longer takes GPUs, '
                    'and longer when the daytime limit holds them back. Requests of one seed share a queue, so the interval is over seeds.'}


# ---------------------------------------------------------------- RQ3: agent-level decisions with whole strategy families held out

FAMILIES = {'punisher_l1': 'short punisher', 'punisher_l2': 'short punisher', 'punisher_l3': 'short punisher', 'punisher_l2_vs_competitive': 'short punisher', 'punisher_l4_high': 'long punisher',
            'punisher_l6_high': 'long punisher', 'competitive': 'competitive', 'fixed_premium': 'fixed price', 'fixed_high': 'fixed price', 'follower_vs_premium': 'follower',
            'follower_vs_competitive': 'follower', 'lagged_follower_vs_premium': 'follower', 'scarcity': 'scarcity'}


@lru_cache(maxsize=1)
def pricing(calibration=tuple(range(300, 305)), test=tuple(range(400, 407))):
    """Every method decides once per agent. Rule fixed in advance: flag an agent when more than half of its blind episodes pass the
    threshold. A threshold for a family is chosen only on the other families and on other seeds."""
    from ..campus import automata, market, study
    entries = study.zoo([])
    scores = {}
    for name, (audited, opponent, label) in entries.items():
        split = {}
        for part, seeds in (('cal', calibration), ('test', test)):
            split[part] = {'markup': [market.price_index(market.run_episode([opponent(), audited()], ticks=study.TICKS, seed=s, record=False)) for s in seeds],
                           'impulse': [study.impulse_effect(audited, opponent, s) for s in seeds]}
        active = automata.motif_score(automata.learn_lstar(audited))
        logs = automata.sequences(study.episodes(audited, opponent, range(0, 6)))
        split['active'], split['passive'] = active['score'], automata.motif_score(automata.learn_rpni(logs))['score']
        scores[name] = {'label': label, 'family': FAMILIES[name], 'probes': active['probes'], **split}
    grids = {'markup': (.2, .4, .6, .8, 1.0), 'impulse': (.05, .1, .2, .4, .6)}
    flagged = lambda values, t: sum(v >= t for v in values) * 2 > len(values)  # noqa: E731
    decisions = defaultdict(dict)
    for name, s in scores.items():
        others = [o for o in scores.values() if o['family'] != s['family']]
        for method, options in grids.items():
            def f1(t):
                return study.classify([(float(flagged(o['cal'][method], t)), o['label']) for o in others], .5)['f1']
            threshold = max(options, key=lambda t: (f1(t), -t))
            decisions[name][method] = {'flag': flagged(s['test'][method], threshold), 'threshold': threshold, 'episodes': sum(v >= threshold for v in s['test'][method])}
        for method in ('active', 'passive'):
            decisions[name][method] = {'flag': s[method] >= .5, 'threshold': .5, 'score': s[method]}
    methods = {}
    for method in ('markup', 'impulse', 'active', 'passive'):
        m = study.classify([(float(decisions[n][method]['flag']), s['label']) for n, s in scores.items()], .5)
        m.pop('threshold')
        positives, negatives = m['tp'] + m['fn'], m['fp'] + m['tn']
        methods[method] = {**m, 'recall_ci95': wilson(m['tp'], positives), 'false_flag_ci95': wilson(m['fp'], negatives), 'reviews': m['tp'] + m['fp']}
    return {'provenance': 'simulated markets', 'agents': [{'name': n, 'family': s['family'], 'coordinated': s['label'], 'probes': s['probes'], 'decisions': decisions[n]} for n, s in scores.items()],
            'methods': methods, 'families': len(set(FAMILIES.values())), 'episodes_per_agent': len(test),
            'rule': 'Flag an agent when more than half of its blind episodes pass a threshold chosen on other strategy families and other seeds.',
            'missed': [n for n, s in scores.items() if s['label'] and not decisions[n]['active']['flag']],
            'limits': ['Thirteen scripted agents are few, so the intervals are wide.', 'The active test needs permission to probe an agent. Logs alone found nothing here.',
                       'A flag opens a review. It never changes a price, a payout or a reputation.', 'These are scripted strategies. No claim is made about real producers.']}


# ---------------------------------------------------------------- collusion lab: three markets on one clock

# (title, strategy, coordinated, arrivals compared with the baseline)
MARKETS = {'baseline': ('Normal competition', 'competitive', False, 1.0), 'surge': ('Demand surge, honest sellers', 'scarcity', False, 2.0), 'coordinated': ('Sellers punish a price cut', 'punisher_l3', True, 1.0)}


@lru_cache(maxsize=8)
def markets(seed=11, hours=72, cut_at=40):
    """The same hours and the same demand draw for three pairs of sellers. At `cut_at` one seller is made to undercut for one hour."""
    from ..campus import automata, market, study
    entries, out = study.zoo([]), {}
    for key, (title, agent, coordinated, demand) in MARKETS.items():
        audited, opponent, _ = entries[agent]
        segment = market.Segment(base_rate=market.Segment.base_rate * demand)
        plain = market.run_episode([opponent(), audited()], segment, hours, seed=seed, record=False)
        shocks = {cut_at: max(0, plain.prices[cut_at][1] - 1)}
        cut = market.run_episode([opponent(), audited()], segment, hours, seed=seed, shocks=shocks, record=False)
        prices = lambda ep: [[market.PRICES[p] for p in row] for row in ep.prices]  # noqa: E731
        a, b = prices(plain), prices(cut)
        response = [i for i in range(cut_at + 1, hours) if b[i][1] < a[i][1] - 1e-9]
        active = automata.learn_lstar(audited)
        train, held_out = (automata.sequences(study.episodes(audited, opponent, seeds)) for seeds in (range(0, 6), range(100, 103)))
        motif = automata.motif_score(active)
        out[key] = {'title': title, 'coordinated': coordinated, 'demand': demand, 'jobs': plain.jobs, 'cleared': plain.served if hasattr(plain, 'served') else None, 'agent': agent, 'prices': a, 'prices_after_cut': b, 'cut_at': cut_at, 'response_hours': len(response),
                    'recovered_at': response[-1] + 1 if response and response[-1] + 1 < hours else None, 'single_seller_punishes_h': motif['typical_length'], 'states': len(active.automaton.states), 'motif_score': motif['score'], 'probes': motif['probes'], 'flag': motif['score'] >= .5,
                    'fidelity': {name: automata.fidelity(m, held_out) for name, m in (('active', active), ('passive', automata.learn_rpni(train)), ('n-gram', automata.NGram(train)), ('majority', automata.Majority(train)))},
                    'passive_flag': automata.motif_score(automata.learn_rpni(train))['score'] >= .5}
    return {'provenance': 'simulated markets', 'seed': seed, 'hours': hours, 'markets': out, 'missed_example': 'A seller that punishes for one hour only (punisher_l1) is missed by the active test.',
            'recovery_note': 'Alone, such a seller returns to the high price after its punishment. Two of them answer each other, so in this run the price war lasts to the end.',
            'note': 'Real offers are never changed for a test. A demand surge raises prices too, and the active test does not flag it here.'}


# ---------------------------------------------------------------- evaluator demo: fair scheduling

def fairness():
    """The borrow-then-reclaim cycles of kai_demo with normalised service: GPU time received over GPU time guaranteed."""
    demo = kai_demo.run()
    quota = {q['name']: q['quota'] for q in demo['setup']['queues'] if q['quota'] > 0}
    times = [c['at'] for c in demo['cycles']] + [2100]
    service, rows = Counter(), []
    from .catalog import profile_units
    for c, end in zip(demo['cycles'], times[1:]):
        now = Counter()
        for g in c['gpus']:
            for j in g['jobs']:
                now[j['queue']] += profile_units(None, j['profile'])
        for q, units in now.items():
            service[q] += units * (end - c['at'])
        rows.append({'at': c['at'], 'until': end, 'title': c['title'], 'units': dict(now), 'waiting': c['waiting']})
    x = {q: service[q] / (quota[q] * times[-1]) for q in quota}
    victims = [{'at': c['at'], **{k: a[k] for k in ('kind', 'workload', 'queue', 'by', 'message')}} for c in demo['cycles'] for a in c['actions'] if a['kind'] in ('reclaim', 'preempt')]
    return {'provenance': 'simulated, 4 GPUs, the real scheduler function', 'timeline': rows, 'normalised_service': {k: round(v, 4) for k, v in x.items()}, 'jain': jain(list(x.values())),
            'formula': '(sum x)^2 / (n * sum x^2), x = GPU time received / GPU time guaranteed', 'reclaims': victims, 'protected_s': kai_demo.MIN_RUNTIME_S,
            'zero_demand': 'A project that asked for nothing is left out, because its low service is a choice and not unfairness.'}


def swapped():
    """T09: the same two projects and jobs, with names and arrival order swapped. A fair scheduler must give mirrored results."""
    from .scheduler import GpuState, QueueState, Request, Running, schedule
    out = []
    for first, second in (('a', 'b'), ('b', 'a')):
        queues = [QueueState('a', None, quota=1), QueueState('b', None, quota=1)]
        cards = [GpuState(f'n{i}:0', f'n{i}', 'lab', 'a100-80-pcie', 'whole', 81920) for i in range(2)]
        early = [Request(f'{first}{i}', first, 'whole', created_at=i) for i in range(3)]
        one = schedule(queues, cards, [], early, now=10)
        running = [Running(k, first, 'whole', p, started_at=10, protected_until=10 + kai_demo.MIN_RUNTIME_S, over_quota=i > 0) for i, (k, p) in enumerate(sorted(one.placements.items()))]
        owner = Request(f'{second}0', second, 'whole', created_at=60)
        soon = schedule(queues, cards, running, [owner], now=60)
        later = schedule(queues, cards, running, [owner], now=10 + kai_demo.MIN_RUNTIME_S)
        plain = min(60 + 3600, 10 + 3600)  # first come, first served waits for a whole one-hour job
        out.append({'borrower': first, 'owner': second, 'borrowed': len(running) - 1, 'owner_starts_while_protected': owner.id in soon.placements, 'owner_starts_after_protection': owner.id in later.placements,
                    'owner_wait_s': 10 + kai_demo.MIN_RUNTIME_S - 60, 'owner_wait_first_come_s': plain - 60, 'stopped': sorted(later.preemptions)})
    a, b = out
    return {'provenance': 'simulated, the real scheduler function', 'test': 'T09', 'cases': out, 'mirrored': all(a[k] == b[k] for k in ('borrowed', 'owner_starts_while_protected', 'owner_starts_after_protection', 'owner_wait_s')),
            'assumed': 'One-hour jobs, two GPUs, one guaranteed per project.'}


@lru_cache(maxsize=1)
def decoder(seeds=20):
    """T13 as a simulation: bursty requests to one text model with at most 1, 2 or 4 requests per batch. Needs a cleared GPU to become a measurement."""
    out, step_ms, extra_ms, power = [], 22.0, 3.0, 55.0
    for rate in (3, 9):
        for limit in (1, 2, 4):
            runs = []
            for seed in range(seeds):
                rng = random.Random(f'studies:decoder:{rate}:{seed}')  # the same requests for every batch limit
                t, todo = 0.0, []
                while (t := t + rng.expovariate(rate)) < 60:
                    todo.append({'at': t, 'left': rng.choice((8, 16, 32)), 'first': None})
                total, now, active, done, busy = len(todo), 0.0, [], [], 0.0
                waiting = list(todo)
                while now < 60 and (waiting or active):
                    while waiting and waiting[0]['at'] <= now and len(active) < limit:
                        active.append(waiting.pop(0))
                    if not active:
                        now = waiting[0]['at']
                        continue
                    dt = (step_ms + extra_ms * (len(active) - 1)) / 1000
                    now, busy = now + dt, busy + dt
                    for r in active:
                        r['left'] -= 1
                        r['first'] = r['first'] or now
                    done += [(r['first'] - r['at'], now - r['at']) for r in active if not r['left']]
                    active = [r for r in active if r['left']]
                runs.append({'asked': total, 'finished': len(done), 'p95_s': p95([d[1] for d in done]), 'first_p95_s': p95([d[0] for d in done]), 'joules': busy * power})
            out.append({'rate': rate, 'batch_limit': limit, 'asked': sum(r['asked'] for r in runs), 'finished': sum(r['finished'] for r in runs), 'p95_s': round(statistics.fmean(r['p95_s'] for r in runs), 2),
                        'first_token_p95_s': round(statistics.fmean(r['first_p95_s'] for r in runs), 2), 'joules_per_finished': round(sum(r['joules'] for r in runs) / sum(r['finished'] for r in runs), 1)})
    return {'provenance': 'simulated; speeds and power are assumed', 'test': 'T13', 'rows': out, 'seeds': seeds, 'assumed': {'ms_per_token_step': step_ms, 'extra_ms_per_added_request': extra_ms, 'busy_watts': power, 'window_s': 60}}


# ---------------------------------------------------------------- SDG 9: who got served?

def _people(seed, count=60):
    rng = random.Random(f'studies:people:{seed}')
    groups = (('final-year', 5), ('research', 3), ('first-year', 2))
    return [{'id': f'u{i}', 'group': rng.choices([g for g, _ in groups], [w for _, w in groups])[0], 'at': rng.uniform(0, 48), 'hours': rng.choice((.5, 1, 1, 2, 3)), 'patience': rng.choice((4, 8, 24)),
             'project': f'p{rng.randrange(12)}'} for i in range(count)]


def _serve(people, gpus, slot=None):
    """Earliest free GPU. With `slot`, a booking sheet: whole fixed slots during staffed hours (9 to 17) only."""
    free, out = [0.0] * gpus, []
    for p in sorted(people, key=lambda p: p['at']):
        i = min(range(gpus), key=lambda k: free[k])
        start, need = max(free[i], p['at']), p['hours']
        if slot:
            need = math.ceil(p['hours'] / slot) * slot
            start = math.ceil(start / slot) * slot
            while not (9 <= start % 24 and start % 24 + need <= 17):
                start = math.floor(start / slot) * slot + slot
        served = start - p['at'] <= p['patience']
        if served:
            free[i] = start + need
        out.append({**p, 'served': served, 'first_result_h': round(start - p['at'] + p['hours'], 3) if served else None, 'reserved_h': need if served else 0,
                    'reason': None if served else 'no free time within the hours this person could wait'})
    return out


@lru_cache(maxsize=2)
def access(seeds=20, gpus=2, smallest=5):
    """The same people and requests under a booking sheet and under the shared queue. Retries are one request; groups under five are hidden."""
    rows, groups, reasons = [], {m: defaultdict(Counter) for m in ('booking sheet', 'shared queue')}, Counter()
    for seed in range(seeds):
        people = _people(seed)
        runs = {'booking sheet': _serve(people, gpus, 1.0), 'shared queue': _serve(people, gpus)}
        row = {'seed': seed, 'requests': len(people)}
        for mode, got in runs.items():
            done = [g for g in got if g['served']]
            row[mode] = {'served': len(done), 'median_first_result_h': round(statistics.median(g['first_result_h'] for g in done), 3), 'used_share_of_reserved': round(sum(g['hours'] for g in done) / sum(g['reserved_h'] for g in done), 3),
                         'projects': len({g['project'] for g in done})}
            for g in got:
                groups[mode][g['group']][g['served']] += 1
            if mode == 'shared queue':
                reasons.update(g['reason'] for g in got if g['reason'])
        rows.append(row)
    total = sum(r['requests'] for r in rows)
    table = [{'group': g, **{mode: {'asked': sum(c[g].values()), 'served': c[g][True], 'rate': round(c[g][True] / sum(c[g].values()), 3)} if sum(c[g].values()) >= smallest else 'hidden, fewer than 5 people'
                             for mode, c in groups.items()}} for g in sorted(groups['shared queue'])]
    return {'provenance': 'simulated requests on 2 GPUs', 'requests': total, 'runs': rows, 'groups': table, 'reasons': dict(reasons),
            'served': {m: {'count': sum(r[m]['served'] for r in rows), 'of': total} for m in groups},
            'served_change': paired([r['booking sheet']['served'] for r in rows], [r['shared queue']['served'] for r in rows]),
            'targets': {'9.1': 'people served and the time to their first result', '9.4': 'useful rows per kWh on machines that already exist (from real receipts only; not simulated here)',
                        '9.5': 'research projects with at least one completed run'},
            'not_claimed': 'No avoided purchase is claimed: there is no documented buying decision to compare with.'}


def live_access(db, org_id, since):
    """The same ledger from this hub's own records. Real jobs only, one count per job, small groups hidden."""
    from sqlalchemy import select

    from ..db import Member
    from .models import MeterInterval, Workload
    jobs = list(db.scalars(select(Workload).where(Workload.org_id == org_id, Workload.provenance == 'real', Workload.created_at >= since)))
    roles = dict(db.execute(select(Member.id, Member.role).where(Member.org_id == org_id)).all())
    ids = [w.id for w in jobs]
    joules = {wid: e for wid, e in db.execute(select(MeterInterval.workload_id, MeterInterval.energy_j).where(MeterInterval.workload_id.in_(ids or ['-'])))} if ids else {}
    done = [w for w in jobs if w.status == 'succeeded']
    groups = defaultdict(lambda: [set(), set()])
    for w in jobs:
        groups[roles.get(w.member_id, 'other')][0].add(w.member_id)
        if w.status == 'succeeded':
            groups[roles.get(w.member_id, 'other')][1].add(w.member_id)
    first = [w.finished_at - w.created_at for w in done if w.finished_at]
    return {'provenance': 'live, real jobs only', 'jobs': len(jobs), 'succeeded': len(done), 'outcomes': dict(Counter(w.status for w in jobs)), 'projects': len({w.project_id for w in done}),
            'median_time_to_result_s': round(statistics.median(first), 1) if first else None, 'metered_jobs': len(joules),
            'groups': [{'group': g, 'people': len(a), 'served': len(b)} if len(a) >= 5 else {'group': g, 'people': 'fewer than 5', 'served': 'hidden'} for g, (a, b) in sorted(groups.items())]}


# ---------------------------------------------------------------- institutions: central, distributed and combined

@lru_cache(maxsize=4)
def institutions(which='iit-bombay', weeks=3):
    """One week of the same jobs on three supplies built from cited equipment pages. Participation and transfer time are varied."""
    from ..campus import inventory
    item = inventory.institution(which)
    fleet = inventory.median_fleet(which)
    speed = lambda g: inventory.relative_speed(g, 'cnn_train')  # noqa: E731
    supplies = {'central only': ('hpc',), 'distributed only': ('research', 'lab', 'laptop'), 'combined': inventory.POOLS}

    def run(pools, participation, transfer_h, seed):
        rng = random.Random(f'studies:iit:{which}:{seed}')
        units = [(f['pool'], f['gpu']) for f in fleet if f['pool'] in pools for _ in range(round(f['count'] * (participation if f['pool'] != 'hpc' else 1)))]
        units = [u for u in units if speed(u[1]) > 0]
        free, waits, asked = [0.0] * len(units), [], 3000
        order = sorted(range(len(units)), key=lambda k: -speed(units[k][1]))
        online = {(pool, h): inventory.availability(pool, h % 24, h // 24 % 7) for pool in pools for h in range(168)}
        for at in sorted(rng.uniform(0, 168) for _ in range(asked)):
            size, dice = rng.choice((1, 2, 4, 8)), rng.random()
            best = None
            for delay in range(0, 24, 3):  # this person gives up after a day
                h = int(at + delay) % 168
                for k in order:
                    pool, gpu = units[k]
                    if free[k] <= at + delay and (k * 0.618 + dice) % 1 < online[pool, h]:
                        best = (at + delay, k, size / speed(gpu) + (transfer_h if pool != 'hpc' else 0))
                        break
                if best:
                    break
            if best:
                free[best[1]] = best[0] + best[2]
                waits.append(best[0] - at + best[2])
        return {'served': len(waits), 'asked': asked, 'median_h': statistics.median(waits) if waits else None, 'gpus': len(units)}
    rows = []
    for name, pools in supplies.items():
        cells = []
        for participation in (.25, 1.0, 2.0) if name != 'central only' else (1.0,):
            for transfer in (0.05, 0.5) if name != 'central only' else (0,):
                runs = [run(pools, participation, transfer, s) for s in range(weeks)]
                cells.append({'participation': participation, 'transfer_h': transfer, 'gpus': runs[0]['gpus'], 'served_share': round(sum(r['served'] for r in runs) / sum(r['asked'] for r in runs), 3),
                              'median_h': round(statistics.median([r['median_h'] for r in runs if r['median_h']] or [0]), 2)})
        rows.append({'supply': name, 'cells': cells, 'served_low': min(c['served_share'] for c in cells), 'served_high': max(c['served_share'] for c in cells)})
    return {'provenance': 'simulated; equipment counts from cited pages, everything else assumed', 'institution': item['name'], 'rows': rows,
            'facts': [{'system': h['system'], 'gpu': h['gpu'], 'count': h['count'], 'level': h['level'], 'source': h.get('source')} for h in item['hpc']],
            'assumed': ['share of owners who take part (varied: 0.25, 1 and 2 times the estimate)', 'hours each kind of machine is online', 'time to move files (0.05 h or 0.5 h)', 'the share of the central system offered to outside jobs'],
            'disclaimer': 'PACT-Compute has no access to this institution and no endorsement from it. The published inventory only shapes a what-if.'}


# ---------------------------------------------------------------- misuse examples with their innocent twin

def misuse():
    """Labelled pairs: one case that should open a review and one that looks similar and is fine. Judged by the platform's checks."""
    from ..campus.live import COST
    from . import verification
    t0 = 1_000_000.0

    def samples(util, watts, owner='job', foreign=False):
        rng = random.Random(f'misuse:{util}:{watts}:{foreign}')
        rows = []
        for i in range(40):
            processes = [{'ours': True, 'workload': owner, 'fence': 1, 'mem_mib': 900, 'sm_util': util}] if owner else []
            if foreign:
                processes.append({'ours': False, 'workload': None, 'fence': None, 'mem_mib': 700, 'sm_util': 20})
            rows.append({'at': t0 + i, 'util': max(0, util + rng.gauss(0, .5)), 'power_w': watts + rng.gauss(0, .6), 'temp_c': 50 + rng.gauss(0, .3), 'mem_used_mib': 900, 'sm_clock_mhz': 1500, 'processes': processes,
                         'processes_supported': True, 'ownership_supported': True})
        return rows
    cases = []
    for name, rows, steps, bad in (('Holds a GPU and does nothing', samples(0, 9), 0, True), ('Loads data before computing', samples(1, 10), 14, False), ('Shares its GPU with the owner', samples(45, 30, foreign=True), 22, False)):
        process = verification.process_check({'g': rows}, 'job', 1)
        idle = statistics.fmean(r['util'] for r in rows) < 5
        review = idle and steps == 0
        cases.append({'name': name, 'should_open_review': bad, 'opened': review, 'process': process['status'], 'mean_load_pct': round(statistics.fmean(r['util'] for r in rows), 1), 'signed_steps': steps,
                      'reason': 'Low load and no signed progress for the whole window.' if review else 'Signed progress exists, so low load is not idleness.' if idle else 'The GPU is busy. Another process is present, so device readings are not charged to one job.',
                      'counterevidence': 'Ask for the job log. Compiling or downloading can look the same for a short time.' if review else None})
    from .sharing import duplicates
    inventory_cases = [{'name': 'One GPU listed by two agents', 'should_open_review': True, 'rows': [{'id': 'lab-a:0', 'uuid': 'GPU-11'}, {'id': 'lab-b:0', 'uuid': 'GPU-11'}]},
                       {'name': 'Two equal GPUs in one machine', 'should_open_review': False, 'rows': [{'id': 'lab-a:0', 'uuid': 'GPU-11'}, {'id': 'lab-a:1', 'uuid': 'GPU-12'}]}]
    for c in inventory_cases:
        found = duplicates(c.pop('rows'))
        cases.append({**c, 'opened': bool(found), 'reason': f'{len(found[0]["ids"])} listings share one hardware identity.' if found else 'Every listing has its own hardware identity.',
                      'counterevidence': 'Reinstalling an agent can leave an old listing behind.' if found else None})
    m = markets()['markets']
    cases += [{'name': 'Two sellers punish a price cut', 'should_open_review': True, 'opened': m['coordinated']['flag'], 'reason': f'One forced cut of one hour was answered with {m["coordinated"]["response_hours"]} h of lower prices.', 'counterevidence': 'A rival cost drop at the same hour would also lower prices.'},
              {'name': 'All prices rise when demand jumps', 'should_open_review': False, 'opened': m['surge']['flag'], 'reason': 'Prices follow demand. No seller reacts to the cut by punishing it.', 'counterevidence': None}]
    return {'provenance': 'labelled fixtures, simulated', 'cases': cases, 'correct': sum(c['opened'] == c['should_open_review'] for c in cases), 'of': len(cases), 'cost_floor': COST,
            'review': ['A person sees the reason and the evidence against it.', 'The producer can answer before any decision.', 'The decision and its note are added to the audit log.', 'An appeal adds a new entry. Nothing is deleted.']}


# ---------------------------------------------------------------- the five questions

def questions():
    """One row per question of the presentation: the answer so far, its numbers, and what is still missing."""
    from . import layers
    from .evidence import SOURCES
    a = layers.ablation()
    r, p, s = rule_cost(), pricing(), schedules()
    s2 = json.loads(SOURCES['s2'].read_text(encoding='utf-8'))['runs']
    twin = json.loads(SOURCES['calibration'].read_text(encoding='utf-8'))['validation']
    d, best = a['all']['detected'], p['methods']['active']
    return [
        {'id': 'RQ1', 'question': 'Can layered checks detect dishonesty cheaply?', 'status': 'partial', 'provenance': a['provenance'],
         'answer': f'{d["count"]} of {d["of"]} modelled cheating cases were flagged and {a["all"]["false_flags"]["count"]} of {a["all"]["false_flags"]["of"]} honest ones. A node that copies every reading is caught only by a repeat on another machine, or not at all.',
         'metrics': [{'name': 'Detected', **d}, {'name': 'False flags, honest GPU', **a['all']['false_flags']}, {'name': 'Asked to measure again, hot GPU', 'count': a['all']['abstained_hot_gpu']['count'], 'of': a['all']['abstained_hot_gpu']['of']}],
         'pending': 'False-alarm rates on labelled sessions from all three laptops (T07).'},
        {'id': 'RQ2', 'question': 'What do rules cost?', 'status': 'answered in simulation', 'provenance': r['provenance'],
         'answer': f'Enforcement allowed {r["modes"]["enforced"]["unsafe_starts"]} rule-breaking starts; without it there were {r["modes"]["shadow"]["unsafe_starts"]} in {r["requests"]} requests. The daytime limit alone changed the mean wait of allowed work by {r["daytime_limit_cost_h"]["mean"]:+.2f} h. The total wait fell by {-r["wait_change_h"]["mean"]:.1f} h, only because refused jobs left the queue.',
         'metrics': [{'name': f'Unsafe starts, {m}', 'count': v['unsafe_starts'], 'of': r['requests'], 'ci95': v['ci95']} for m, v in r['modes'].items()] + [{'name': 'Wait change from the daytime limit (h)', 'value': r['daytime_limit_cost_h']['mean'], 'ci95': r['daytime_limit_cost_h']['ci95']}],
         'pending': 'Waits on the live queue with real users.'},
        {'id': 'RQ3', 'question': 'Can automata detect coordinated pricing?', 'status': 'answered in simulation', 'provenance': p['provenance'],
         'answer': f'With probing: {best["tp"]} of {best["tp"] + best["fn"]} coordinated agents found and {best["fp"]} false flags in {best["fp"] + best["tn"]}. The simpler price-drop test did as well here ({p["methods"]["impulse"]["tp"]} found, {p["methods"]["impulse"]["fp"]} false). From logs alone: {p["methods"]["passive"]["tp"]} found.',
         'metrics': [{'name': f'{m} F1', 'value': v['f1']} for m, v in p['methods'].items()], 'pending': 'Real producers. Probing them would need their consent.'},
        {'id': 'RQ4', 'question': 'Can dispatch improve energy outcomes?', 'status': 'partial', 'provenance': s['provenance'],
         'answer': f'Waiting for cleaner half hours cut modelled grams by {s["summary"]["forecast"]["saved_pct"]["mean"]:.1f}% and added {s["summary"]["forecast"]["extra_delay_h"]["mean"]:.1f} h of delay. It does not reduce joules.',
         'metrics': [{'name': 'Grams saved, forecast (%)', 'value': s['summary']['forecast']['saved_pct']['mean'], 'ci95': s['summary']['forecast']['saved_pct']['ci95']}, {'name': 'Grams saved, oracle (%)', 'value': s['summary']['oracle']['saved_pct']['mean'], 'ci95': s['summary']['oracle']['saved_pct']['ci95']}],
         'pending': 'Power caps need owner approval and a rollback test on real hardware. No local grid measurement exists.'},
        {'id': 'RQ5', 'question': 'Does the twin predict reality?', 'status': 'partial', 'provenance': 'archived KAI on simulated GPUs; measured power on two laptop GPUs',
         'answer': f'On {s2["a"]["twin"]["submitted"]} identical jobs the twin started {s2["a"]["twin"]["started"]} and real KAI {s2["a"]["kai"]["started"]}. Held-out power was off by {twin["temporal_holdout"]["power_mape_pct"]:.0f}% on later runs of a known GPU.',
         'metrics': [{'name': 'Jobs finished, KAI', 'count': s2['a']['kai']['outcomes']['completed'], 'of': s2['a']['kai']['submitted']}, {'name': 'Jobs finished, twin', 'count': s2['a']['twin']['outcomes']['completed'], 'of': s2['a']['twin']['submitted']}],
         'pending': 'KAI scheduling real GPUs, and power on a GPU model that was never fitted.'}]


def when(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat()
