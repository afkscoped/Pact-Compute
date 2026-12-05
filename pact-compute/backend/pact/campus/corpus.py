"""Campus policy corpus: natural-language lab and course rules with gold pattern slots.

Each pattern has four phrasing families. Families 0-1 are the development split used while writing the
local compiler; families 2-3 are held out and only used for evaluation, so results measure transfer to
unseen wording. Documents also contain vague or underspecified sentences whose gold label is "no rule".
"""
import json
import random
import re

from .spec import Clause

POOL_WORDS = {
    'lab': ['lab', 'computer lab', 'teaching lab'],
    'laptop': ['student laptop', 'personal laptop'],
    'research': ['research workstation', 'research group'],
    'hpc': ['HPC', 'central cluster'],
}
COURSES = ['CS-501', 'EE-344', 'DS-301', 'AI-602', 'ME-412', 'CS-725']
NUMBER_WORDS = {1: 'one', 2: 'two', 3: 'three', 4: 'four', 5: 'five', 6: 'six', 8: 'eight', 10: 'ten', 12: 'twelve'}


def clock(hour, style):
    if style == 0:
        return f'{hour:02d}:00'
    if hour == 0:
        return 'midnight'
    if hour == 12:
        return 'noon'
    shown = hour if hour < 12 else hour - 12
    suffix = ('am' if hour < 12 else 'pm') if style == 1 else ('a.m.' if hour < 12 else 'p.m.')
    return f'{shown} {suffix}'


def duration(hours, rng):
    options = []
    if hours == 0.5:
        options += ['half an hour', '30 minutes']
    if hours == 1.5:
        options += ['90 minutes', '1.5 hours', 'one and a half hours']
    if float(hours).is_integer():
        h = int(hours)
        options += [f'{h} hours' if h != 1 else '1 hour', f'{h} h']
        if h in NUMBER_WORDS:
            options.append(f'{NUMBER_WORDS[h]} hours' if h != 1 else 'one hour')
        if h <= 3:
            options.append(f'{h * 60} minutes')
    return rng.choice(options)


def count_text(n, rng):
    return rng.choice([str(n), NUMBER_WORDS.get(n, str(n))])


def credit_text(c, rng):
    return rng.choice([f'{c:g}', f'{c:.2f}'.rstrip('0').rstrip('.')])


def render(pattern, family, rng):
    """Return (sentence, gold slots)."""
    if pattern == 'window_reserved':
        pool = rng.choice(list(POOL_WORDS))
        pw = rng.choice(POOL_WORDS[pool])
        course = rng.choice(COURSES)
        start, end = rng.choice([(20, 8), (18, 22), (22, 6), (9, 13), (14, 17), (19, 23)])
        style = rng.randrange(3)
        t1, t2 = clock(start, style), clock(end, style)
        text = [
            f'{pw.capitalize()} GPUs are reserved for {course} students from {t1} to {t2}.',
            f'Between {t1} and {t2}, only {course} may use the {pw} machines.',
            f'The {pw} GPUs are set aside for {course} every day from {t1} until {t2}.',
            f'Outside {course}, nobody may start jobs on {pw} GPUs during {t1}-{t2}.',
        ][family]
        return text, {'pool': pool, 'course': course, 'start_hour': start, 'end_hour': end}
    if pattern == 'max_runtime':
        pool = rng.choice(list(POOL_WORDS))
        pw = rng.choice(POOL_WORDS[pool])
        hours = rng.choice([0.5, 1, 1.5, 2, 3, 4, 6, 8, 12])
        exception = rng.random() < 0.5
        d = duration(hours, rng)
        unless = rng.choice([' unless a TA approves', ' without TA approval', ' unless approved by a TA']) if exception else ''
        text = [
            f'No job may run longer than {d} on {pw} GPUs{unless}.',
            f'Jobs on {pw} machines must finish within {d}{unless}.',
            f'{pw.capitalize()} GPU sessions are limited to {d}{unless}.',
            f'A single job cannot occupy a {pw} GPU for more than {d}{unless}.',
        ][family]
        return text, {'pool': pool, 'hours': hours, 'exception': 'ta_approval' if exception else None}
    if pattern == 'price_cap':
        credits = rng.choice([0.5, 1, 1.5, 2, 2.5, 3, 4, 5])
        always = rng.random() < 0.3
        c = credit_text(credits, rng)
        if always:
            text = [
                f'No owner may charge more than {c} credits per GPU-hour at any time.',
                f'Owners must not price above {c} credits/GPU-hour.',
                f'The price of any GPU must stay at or below {c} credits an hour at all times.',
                f'Rates are always capped at {c} credits per hour.',
            ][family]
        else:
            text = [
                f'During assignment deadline weeks, no owner may charge more than {c} credits per GPU-hour.',
                f'Owners must not price above {c} credits/GPU-hour in deadline weeks.',
                f'The price of any GPU must stay at or below {c} credits an hour while a deadline week is running.',
                f'In the week before a submission deadline, rates are capped at {c} credits per hour.',
            ][family]
        return text, {'credits': credits, 'phase': 'always' if always else 'deadline'}
    if pattern == 'price_cooldown':
        hours = rng.choice([1, 2, 3, 4, 6, 12])
        d = duration(hours, rng)
        text = [
            f'An owner must not change their price more than once per {d.replace("1 hour", "hour").replace("one hour", "hour")}.',
            f'Prices may be updated at most once every {d}.',
            f'After changing a price, an owner must wait {d} before changing it again.',
            f'Owners can reprice no more often than every {d}.',
        ][family]
        return text, {'hours': hours}
    if pattern == 'max_price_jump':
        percent = rng.choice([10, 15, 20, 25, 30, 50, 100])
        text = [
            f'No owner may raise a price by more than {percent}% at once.',
            f'A single price increase must not exceed {percent} percent.',
            f'Price hikes are limited to {percent}% per change.',
            f'Owners cannot increase rates by over {percent} per cent in one step.',
        ][family]
        return text, {'percent': percent}
    if pattern == 'deadline_response':
        text = [
            'Accepted course jobs must finish, or the student must be notified, before the deadline.',
            'If a course job is accepted, the platform must complete it or send a notice before its deadline.',
            'Every accepted assignment job either finishes before its due time or the student is told in advance.',
            'Course jobs that were accepted cannot silently miss their deadline; they finish or the student gets a warning first.',
        ][family]
        return text, {}
    if pattern == 'precedence':
        text = [
            'A job may start only after its quote is accepted.',
            'No job starts before the student accepts the quote.',
            'Jobs must not be dispatched until the quote has been accepted.',
            'Acceptance of the quote has to come before any job begins.',
        ][family]
        return text, {}
    if pattern == 'quota':
        n = rng.choice([1, 2, 3, 4, 6, 8])
        w = count_text(n, rng)
        gpus = 'GPU' if n == 1 else 'GPUs'
        text = [
            f'A student may hold at most {w} {gpus} at once.',
            f'No student can run more than {w} {gpus} at the same time.',
            f'Each student is limited to {w} concurrent {gpus}.',
            f'Students must not use over {w} {gpus} simultaneously.',
        ][family]
        return text, {'gpus': n}
    raise KeyError(pattern)


DISTRACTORS = [
    'Please use GPUs responsibly.',
    'Be considerate of other students who are waiting.',
    'Lab GPUs should mostly be used for coursework.',
    'Try to finish jobs quickly when the queue is long.',
    'Owners are encouraged to keep prices fair.',
    'Jobs must finish soon after they start.',
    'Prices should not change too often.',
    'Students may use a reasonable number of GPUs.',
]

PATTERN_LIST = ['window_reserved', 'max_runtime', 'price_cap', 'price_cooldown', 'max_price_jump',
                'deadline_response', 'precedence', 'quota']
SPLITS = {'development': (0, 1), 'heldout': (2, 3)}


def documents(split='heldout', count=30, seed=7):
    """Generate policy documents: each has 4-6 rule sentences and sometimes a vague sentence."""
    families = SPLITS[split]
    rng = random.Random(f'campus-corpus:{split}:{seed}')
    docs = []
    for index in range(count):
        patterns = rng.sample(PATTERN_LIST, rng.randint(4, 6))
        sentences, gold = [], []
        for pattern in patterns:
            text, slots = render(pattern, rng.choice(families), rng)
            sentences.append(text)
            gold.append({'pattern': pattern, 'slots': slots, 'sentence': text})
        if rng.random() < 0.6:
            sentences.insert(rng.randrange(len(sentences) + 1), rng.choice(DISTRACTORS))
        source = ' '.join(sentences)
        docs.append({'id': f'{split}-{index:03d}', 'source': source, 'gold': gold})
    return docs


PARAPHRASE_SYSTEM = (
    'You rewrite rules from a university GPU-lab policy as they would appear in a real notice at an Indian engineering '
    'college: vary the wording and tone (formal circular, friendly reminder, terse bullet, "kindly note", passive voice, '
    'abbreviations such as hrs or hr). Keep every number, time, course code, percentage, condition and exception with '
    'exactly the same meaning; you may express a duration or time differently only if it is equivalent (90 minutes = 1.5 '
    'hours, 20:00 = 8 pm). Keep vague sentences vague and do not add rules. Each output item must be one sentence. '
    'Return {"sentences": [...]} with exactly one item per input item, in the same order.')


def _numbers_kept(text, slots):
    t = text.lower().replace(',', '')
    words = {v: k for k, v in NUMBER_WORDS.items()}

    def has(n):
        options = {f'{n:g}', str(int(n)) if float(n).is_integer() else f'{n:g}'}
        if float(n).is_integer() and int(n) in NUMBER_WORDS:
            options.add(NUMBER_WORDS[int(n)])
        return any(re.search(r'(?<![\d.])' + re.escape(o) + r'(?![\d])', t) for o in options)

    for name, value in slots.items():
        if value is None or name in ('pool', 'phase', 'exception'):
            continue
        if name == 'course':
            if value.replace('-', '').lower() not in t.replace('-', '').replace(' ', ''):
                return False
        elif name == 'hours':
            if not (has(value) or has(value * 60) or (value == 0.5 and 'half' in t) or (value == 1 and re.search(r'\ban? (hour|hr)', t))):
                return False
        elif name in ('start_hour', 'end_hour'):
            twelve = value % 12 or 12
            if not (has(value) or has(twelve) or (value == 0 and 'midnight' in t) or (value == 12 and 'noon' in t)):
                return False
        elif not has(value):
            return False
    del words
    return True


def paraphrased(split='heldout', count=30, seed=7):
    """Independent test documents: each sentence rewritten by an LLM, gold slots carried over.

    Sentences whose numbers or course codes did not survive the rewrite are dropped and counted, so the
    gold labels stay trustworthy. Returns (documents, report)."""
    from . import llm_client
    out, dropped, failed = [], 0, 0
    for doc in documents(split, count, seed):
        parts = [g['sentence'] for g in doc['gold']]
        vague = [s for s in DISTRACTORS if s in doc['source']]
        items = parts + vague
        reply, status = llm_client.chat_json('campus-paraphrase-v1', PARAPHRASE_SYSTEM,
                                             json.dumps({'items': items}, ensure_ascii=False), temperature=0.7)
        rewritten = reply.get('sentences') if isinstance(reply, dict) else None
        if not isinstance(rewritten, list) or len(rewritten) != len(items):
            failed += 1
            continue
        gold, sentences = [], []
        for original, new in zip(doc['gold'], rewritten[:len(parts)]):
            new = str(new).strip()
            if not _numbers_kept(new, original['slots']):
                dropped += 1
                continue
            gold.append({'pattern': original['pattern'], 'slots': original['slots'], 'sentence': new})
            sentences.append(new)
        sentences += [str(s).strip() for s in rewritten[len(parts):]]
        random.Random(doc['id']).shuffle(sentences)
        source = '\n'.join(sentences)
        out.append({'id': doc['id'] + '-p', 'source': source, 'gold': gold})
    return out, {'documents': len(out), 'dropped_sentences': dropped, 'failed_documents': failed}


def gold_clauses(doc):
    clauses = []
    for item in doc['gold']:
        start = doc['source'].find(item['sentence'])
        clauses.append(Clause(item['pattern'], dict(item['slots']), start, start + len(item['sentence'])))
    return clauses


def stats(docs):
    clauses = sum(len(doc['gold']) for doc in docs)
    vague = sum(any(d in doc['source'] for d in DISTRACTORS) for doc in docs)
    return {'documents': len(docs), 'clauses': clauses, 'documents_with_vague_sentence': vague}
