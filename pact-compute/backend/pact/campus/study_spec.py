"""RQ1: does slot-filling into temporal patterns compile campus policies faithfully?

Metrics per method and test set:
  slot F1            exact match of (pattern, all slots) against gold clauses
  pattern F1         pattern only (were the right kinds of rules found?)
  unsupported rate   share of produced rules that match no gold sentence (hallucinated or misread rules)
  behavioural agree  share of random event traces on which the compiled monitor and the gold monitor give
                     identical per-instance verdicts (a wrong slot only counts if it changes behaviour)
95% intervals are bootstrap intervals over documents.
"""
import random
from collections import Counter
from statistics import mean

from . import corpus
from .compiler import compile_policy
from .spec import Clause, run

POOLS = ('lab', 'laptop', 'research', 'hpc')
COURSES = corpus.COURSES


def random_trace(rng, length=72):
    """Mixed job and owner events over three simulated days, covering every pattern's vocabulary."""
    events = []
    for job in range(rng.randint(4, 10)):
        student = f's{rng.randrange(4)}'
        course = rng.choice(COURSES + [None])
        pool = rng.choice(POOLS)
        accept = rng.randrange(0, length - 6)
        start = accept + rng.choice([-1, 0, 1, 2, 3]) if rng.random() < .9 else accept + rng.randrange(6)
        start = max(0, start)
        runtime = rng.choice([0.5, 1, 2, 3, 4, 5, 7, 9, 13])
        finish = start + max(1, round(runtime))
        deadline = accept + rng.choice([2, 4, 8, 16])
        jid = f'j{job}'
        common = {'job': jid, 'student': student, 'course': course, 'pool': pool}
        events.append({'t': accept, 'kind': 'accept', 'deadline': deadline, **common})
        events.append({'t': start, 'kind': 'start', 'hour': start % 24, **common})
        if rng.random() < .15:
            events.append({'t': start + 1, 'kind': 'approve', **common})
        events.append({'t': finish if rng.random() < .85 else deadline + 1, 'kind': rng.choice(['finish', 'finish', 'notify']), **common})
    for owner in ('o1', 'o2'):
        price = rng.choice([0.8, 1.2, 2.0, 3.0])
        for t in range(0, length, 1):
            if rng.random() < .25:
                previous = price
                price = round(max(0.3, price * rng.choice([0.7, 0.9, 1.1, 1.2, 1.5, 2.0])), 2)
                phase = 'deadline' if (t // 24) % 3 == 2 else 'normal'
                events.append({'t': t, 'kind': 'price', 'owner': owner, 'price': price, 'previous': previous,
                               'changed': True, 'phase': phase})
    events.sort(key=lambda e: (e['t'], e['kind'] != 'accept'))
    return events


def verdicts(clause, events):
    if clause is None:
        return {}
    result = run(clause, events)['verdicts']
    return {k: v for k, v in result.items() if v == 'violated'}


def match(gold, predicted, source):
    """Pair each gold clause with a predicted clause of the same pattern, preferring span overlap."""
    pairs, used = [], set()
    for g in gold:
        best = None
        for index, p in enumerate(predicted):
            if index in used or p.pattern != g.pattern:
                continue
            overlap = p.start is not None and g.start is not None and p.start < g.end and g.start < p.end
            score = (overlap, p.key() == g.key())
            if best is None or score > best[0]:
                best = (score, index)
        if best is not None and (best[0][0] or predicted[best[1]].start is None):
            used.add(best[1])
            pairs.append((g, predicted[best[1]]))
        else:
            pairs.append((g, None))
    extra = [p for i, p in enumerate(predicted) if i not in used]
    return pairs, extra


def score_document(doc, method, traces):
    gold = corpus.gold_clauses(doc)
    predicted, issues, status = compile_policy(doc['source'], method)
    print(f'rq1 {method} {doc["id"]} {status}', flush=True)
    g, p = Counter(c.key() for c in gold), Counter(c.key() for c in predicted)
    gp, pp = Counter(c.pattern for c in gold), Counter(c.pattern for c in predicted)
    pairs, extra = match(gold, predicted, doc['source'])
    agreement = []
    for gold_clause, pred_clause in pairs:
        agreement.append(mean(verdicts(gold_clause, ev) == verdicts(pred_clause, ev) for ev in traces))
    return {'tp': sum((g & p).values()), 'fp': sum((p - g).values()), 'fn': sum((g - p).values()),
            'ptp': sum((gp & pp).values()), 'pfp': sum((pp - gp).values()), 'pfn': sum((gp - pp).values()),
            'predicted': len(predicted), 'unsupported': len(extra), 'agreement': agreement,
            'asks': sum(1 for i in issues if i['code'] != 'unsupported'), 'status': status}


def f1(rows, a='tp', b='fp', c='fn'):
    tp, fp, fn = (sum(r[k] for r in rows) for k in (a, b, c))
    return 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0


def summarise(rows, rng):
    agreement = [x for r in rows for x in r['agreement']]
    predicted = sum(r['predicted'] for r in rows)
    boots = sorted(f1([rows[rng.randrange(len(rows))] for _ in rows]) for _ in range(1000))
    return {'documents': len(rows), 'slot_f1': round(f1(rows), 4), 'slot_f1_ci95': [round(boots[25], 4), round(boots[974], 4)],
            'pattern_f1': round(f1(rows, 'ptp', 'pfp', 'pfn'), 4),
            'unsupported_rate': round(sum(r['unsupported'] for r in rows) / predicted, 4) if predicted else 0.0,
            'behavioural_agreement': round(mean(agreement), 4) if agreement else None,
            'review_requests': sum(r['asks'] for r in rows),
            'llm_status': dict(Counter(r['status'].split('+')[0] for r in rows))}


def run_rq1(count=40, methods=('local', 'direct_llm', 'guided_llm'), seed=11):
    rng = random.Random(seed)
    traces = [random_trace(random.Random(f'rq1-trace-{i}')) for i in range(30)]
    template_docs = corpus.documents('heldout', count)
    para_docs, para_report = corpus.paraphrased('heldout', count)
    results = {'corpus': {'template_heldout': corpus.stats(template_docs),
                          'paraphrased_heldout': {**para_report, 'clauses': sum(len(d['gold']) for d in para_docs)}},
               'traces': len(traces), 'methods': {}}
    for method in methods:
        results['methods'][method] = {
            'template_heldout': summarise([score_document(d, method, traces) for d in template_docs], rng),
            'paraphrased_heldout': summarise([score_document(d, method, traces) for d in para_docs], rng),
        }
    examples = []
    for doc in para_docs[:3]:
        clauses, issues, _ = compile_policy(doc['source'], 'guided_llm')
        examples.append({'source': doc['source'], 'gold': doc['gold'], 'compiled': [c.as_dict() for c in clauses],
                         'issues': issues[:6]})
    results['examples'] = examples
    return results
