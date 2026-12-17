"""The six verification layers of one job as separate evidence cards, an ablation study of the layers, and an appeal example.

A card never hides a layer that failed, was not sampled or has old evidence, and there is no combined green badge: `overall`
only names the weakest card. Verdicts come from the existing checks in `verification`; this module adds how many readings a
check had, how old they are, what would change the result, and what to do next.
"""
import json
import random
from functools import lru_cache

from . import verification, verifier_eval

# layer: (name, when it runs, what it can show, what it cannot show, oldest useful evidence in seconds)
LAYERS = {
    'L1': ('Hardware passport', 'when a machine joins, after a driver change and on request', 'the card is roughly as fast as its model should be', 'that this job ran', 30 * 86400),
    'L2': ('Timed challenge', 'periodically on an idle-enough GPU', 'a real GPU of this class answered in time', 'that the GPU did this job', 6 * 3600),
    'L3': ('Power and clock physics', 'on the sensor readings taken during the job', 'power, clocks and load fit together', 'useful output: an idle GPU also looks consistent', None),
    'L4': ('Workload fingerprint', 'on the sensor readings taken during the job', 'the load looks like this kind of job', 'correct output', None),
    'L5': ('Signed progress receipts', 'every few seconds while the job runs', 'this machine signed this progress in this order', 'that the signed numbers are true', None),
    'L6': ('Repeat on another machine', 'on a random sample of eligible jobs', 'a second machine got the same result', 'anything about jobs that were not sampled', None),
}
WORDS = {'passed': 'Passed', 'failed': 'Failed', 'suspect': 'Needs review', 'unknown': 'Not enough evidence', 'not_sampled': 'Not sampled', 'stale': 'Evidence is old',
         'pending': 'Waiting for a result', 'not_applicable': 'Does not apply'}
ORDER = ('failed', 'suspect', 'unknown', 'stale', 'pending', 'not_sampled', 'not_applicable', 'passed')


def _card(layer, status, observed, threshold, samples=None, missing=None, age=None, action=None, scope='this job'):
    name, when, shows, limit, oldest = LAYERS[layer]
    if status == 'passed' and oldest and age is not None and age > oldest:
        status, action = 'stale', f'The last check is {age / 3600:.0f} h old. Run it again before relying on it.'
    return {'layer': layer, 'name': name, 'status': status, 'status_text': WORDS[status], 'observed': observed, 'threshold': threshold, 'samples': samples,
            'missing_share': None if missing is None else round(missing, 3), 'evidence_age_s': None if age is None else round(age, 1), 'oldest_useful_s': oldest, 'scope': scope, 'runs': when,
            'shows': shows, 'cannot_show': limit, 'next_action': action or {'passed': 'Nothing to do.', 'not_applicable': 'Nothing to do.'}.get(status, 'Ask a reviewer to look at this job.')}


def cards(report, judged_at, passport_at=None, expected_samples=None):
    """`report` is the platform's verification report. `judged_at` is the job's end, or now while it runs."""
    out, simulated = [], report.get('provenance') == 'simulated'
    modelled = 'modelled telemetry of a simulated GPU' if simulated else 'sensor readings of this GPU'

    checks = [g.get('passport') for g in report.get('gpus', []) if g.get('passport')]
    state = 'not_applicable' if simulated else 'unknown' if not checks else 'failed' if any(c['status'] == 'mismatch' for c in checks) else 'passed' if all(c['status'] == 'ok' for c in checks) else 'unknown'
    out.append(_card('L1', state, checks[0]['detail'] if checks else 'No passport measurement is stored.', 'at least 35% of the speed in the specification', len(checks),
                     age=judged_at - passport_at if passport_at else None, scope='the GPU, not this job',
                     action='Ask the owner to measure the passport when the GPU is idle and cool.' if state == 'unknown' else 'Compare the card with its model name before paying for more work.' if state == 'failed' else None))

    done = [c for c in report.get('challenges', []) if c['status'] in ('passed', 'failed')]
    waiting = [c for c in report.get('challenges', []) if c not in done]
    state = 'not_applicable' if simulated else 'failed' if any(c['status'] == 'failed' for c in done) else 'passed' if done else 'pending' if waiting else 'not_sampled'
    last = max((c['issued_at'] for c in done), default=None)
    out.append(_card('L2', state, f'{sum(c["status"] == "passed" for c in done)} of {len(done)} answers were correct and in time.' if done else 'No challenge was answered around this job.',
                     f'{done[-1]["deadline_ms"]:.0f} ms and four correct rows' if done else 'a deadline for this GPU model and four correct rows', len(done),
                     missing=len(waiting) / (len(waiting) + len(done)) if waiting or done else None, age=judged_at - last if last else None, scope='the GPU around the time of this job',
                     action={'failed': 'Hold new verified work on this GPU and repeat the challenge.', 'not_sampled': 'The next periodic challenge covers the GPU. It cannot cover this job afterwards.'}.get(state)))

    readings = report.get('sample_count', 0)
    missing = max(0.0, 1 - readings / expected_samples) if expected_samples else None
    process = report.get('process', {})
    physics, fp = report.get('physics', {}), report.get('fingerprint', {})
    state = {'ok': 'passed', 'suspect': 'suspect'}.get(physics.get('status'), 'unknown')
    absent = process.get('status') == 'absent'
    out.append(_card('L3', 'suspect' if absent else state, 'The job\'s process was not on the GPU.' if absent else ' '.join(physics.get('findings', [])) or 'No readings.',
                     'at least 3 readings; more than half of the busy ones must draw more than idle power', readings, missing, scope=modelled,
                     action='Look at the process list: the GPU may be shared, or the job may not have used it.' if absent or state == 'suspect' else 'Needs at least 3 readings from a GPU that is not shared.' if state == 'unknown' else None))
    state = 'unknown' if process.get('shared_gpu') else {'ok': 'passed', 'suspect': 'suspect'}.get(fp.get('status'), 'unknown')
    out.append(_card('L4', state, 'The GPU is shared, so its readings mix several jobs.' if process.get('shared_gpu') else f'Looks like {fp["label"]}.' if fp.get('label') else fp.get('detail') or 'Not enough readings.',
                     'nearest load pattern must fit the declared kind', readings, missing, scope=modelled,
                     action='Compare the declared kind with the progress log before deciding anything.' if state == 'suspect' else 'Nothing can be concluded from the load pattern here.' if state == 'unknown' else None))

    r = report.get('receipts', {})
    state = {True: 'passed', False: 'failed'}.get(r.get('ok'), 'not_applicable' if simulated and not r.get('count') else 'unknown')
    out.append(_card('L5', state, r.get('detail') or f'{r.get("count", 0)} receipts in one unbroken signed chain.', 'every link and every signature must be valid', r.get('count', 0),
                     action={'failed': 'Do not pay for this attempt until a reviewer has read the broken receipt.', 'unknown': 'The machine signed no usable progress, so progress is unproven.'}.get(state)))

    re = report.get('reexecution', {})
    state = {'identical': 'passed', 'equivalent': 'passed', 'mismatch': 'failed', 'pending': 'pending', 'not_sampled': 'not_sampled', 'inconclusive': 'suspect'}.get(re.get('status'), 'unknown')
    seen = {'identical': 'A second machine returned exactly the same result.', 'equivalent': 'A second machine agreed within the stated tolerance.', 'mismatch': 'A second machine returned a different result.',
            'pending': 'The repeat is queued or running.', 'not_sampled': re.get('reason') or 'This job was not chosen for a repeat.'}.get(re.get('status'), re.get('reason') or 'The repeat did not give a usable result.')
    out.append(_card('L6', state, seen, f'relative difference at most {re.get("rel_tol", 1e-3):g}', int(state in ('passed', 'failed')), scope='the output of this job',
                     action={'failed': 'The disputed amount is frozen. Nobody is blamed until a third machine or a reviewer decides.', 'not_sampled': 'Not a pass. Name a second machine when you need this proof.',
                             'suspect': 'Two results disagree and no third one settles it. A reviewer decides.'}.get(state)))
    for card in out:
        card['simulated'] = simulated
    weakest = min(out, key=lambda c: ORDER.index(c['status']))
    tally = {s: sum(c['status'] == s for c in out) for s in ORDER if any(c['status'] == s for c in out)}
    return {'cards': out, 'counts': tally, 'overall': {'layer': weakest['layer'], 'status': weakest['status'],
                                                      'text': f'{tally.get("passed", 0)} of 6 layers passed. Weakest: {weakest["layer"]} {weakest["name"].lower()}, {weakest["status_text"].lower()}.'},
            'note': 'A charge for ten seconds uses the newest evidence that applies. It does not mean six new checks ran in those ten seconds.'}


# ---------------------------------------------------------------- what each layer adds (RQ1)

@lru_cache(maxsize=4)
def ablation(trials=200, seed=42):
    """The same labelled cases judged by all layers, by each layer alone and with each layer withheld.

    The evidence is modelled as in verifier_eval; the checks are the platform's own code. The processor timings are the
    archived measurements, so the study is repeatable on any computer. Layers share inputs, so their rates are never multiplied."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from .evidence import SOURCES, sha
    archive = json.loads(SOURCES['verifier'].read_text(encoding='utf-8'))
    cpu_ms = {int(k): v for k, v in archive['cpu_challenge_ms'].items()}
    key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))  # a fixed test key, so reruns sign identically
    pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    keys = {'node': key, 'pem': pem, 'old_workload': 'w-previous-job'}
    rows = []
    for case, attacker in verifier_eval.CASES:
        rng = random.Random(f'{seed}:{case}:{attacker}')
        rows += [{'case': case, 'attacker': attacker, 'bad': case not in ('honest', 'throttled'),
                  **verifier_eval.trial(rng, case, attacker, cpu_ms, archive['cpu_passport'], keys)} for _ in range(trials)]
    layers = verifier_eval.LAYERS

    def judge(use):
        out = {'layers': list(use)}
        for name, group in (('detected', [r for r in rows if r['bad']]), ('false_flags', [r for r in rows if r['case'] == 'honest']), ('hot_gpu_flags', [r for r in rows if r['case'] == 'throttled'])):
            k = sum(any(r['flags'][layer] for layer in use) for r in group)
            out[name] = {'count': k, 'of': len(group), 'rate': round(k / len(group), 3), 'ci95': verifier_eval.wilson(k, len(group))}
        hot = [r for r in rows if r['case'] == 'throttled']
        out['abstained_hot_gpu'] = {'count': sum(r['retest'] for r in hot) if 'L1' in use else 0, 'of': len(hot)}
        out['only_by_chance'] = sum(not any(r['flags'][layer] for layer in use if layer != 'L6') and r['flags']['L6'] and 'L6' in use for r in rows)
        return out
    return {'provenance': 'modelled evidence, real checks, archived processor timings', 'seed': seed, 'trials_per_case': trials, 'source_sha256': sha(SOURCES['verifier']),
            'none': judge(()), 'all': judge(layers), 'single': {layer: judge((layer,)) for layer in layers}, 'without': {layer: judge([x for x in layers if x != layer]) for layer in layers},
            'cost': cost(), 'limits': ['One seed and one synthetic population. Rates describe these cases, not the real world.',
                                       'Layers read overlapping evidence, so their rates must not be multiplied.',
                                       'A hot but honest GPU used to be flagged: 114 of 200 in the archived run of 15 December. L1 now asks for a new measurement instead. '
                                       'That is an abstention, not a pass, and a cheater could report heat to get one.',
                                       'An adaptive wrong-model node that copies every reading is not caught by any layer here.']}


def cost(rtt_ms=40.0):
    """What each layer takes: GPU time, traffic and delay, from the sizes the code uses. Estimates, not measurements."""
    n = verification.challenge_size('rtx-4050-laptop', 6141)
    path = 32 * n.bit_length()
    reveal = verification.ROWS_CHECKED * (n * 8 + path)
    return [{'layer': 'L1', 'gpu_s': 10, 'bytes': 500, 'per': 'machine, at enrolment', 'delay_s': 10},
            {'layer': 'L2', 'gpu_s': round(verification.deadline_ms('rtx-4050-laptop', n, rtt_ms) / 1000, 3), 'bytes': reveal, 'per': 'challenge', 'delay_s': round(verification.deadline_ms('rtx-4050-laptop', n, rtt_ms) / 1000 + 4 * rtt_ms / 1000, 3)},
            {'layer': 'L3', 'gpu_s': 0, 'bytes': 120, 'per': 'second of telemetry', 'delay_s': 10}, {'layer': 'L4', 'gpu_s': 0, 'bytes': 0, 'per': 'uses the L3 readings', 'delay_s': 10},
            {'layer': 'L5', 'gpu_s': 0, 'bytes': 450, 'per': 'receipt, one every 5 s', 'delay_s': 5}, {'layer': 'L6', 'gpu_s': None, 'bytes': None, 'per': 'sampled job; repeats its whole GPU time', 'delay_s': None}]


# ---------------------------------------------------------------- appeal example

def appeal():
    """Two machines disagree about one result. Computed with the platform's comparison and reputation functions on fixed inputs.
    Reputation changes live in their own append-only list: a corrected appeal adds an opposite entry and edits nothing."""
    first = {'summary': [0.92, 0.41], 'digest': 'a' * 64, 'rows': 2, 'seed': 7}
    second = {'summary': [0.92, 0.47], 'digest': 'b' * 64, 'rows': 2, 'seed': 7}
    compared = verification.compare_results(first, second)
    start, book = (12.0, 1.0), []

    def entry(event, weight, passed, reason, reverses=None):
        alpha, beta = book[-1]['after'] if book else start
        sign = -1 if reverses else 1
        gain = (weight, 0) if passed else (0, 3 * weight)
        after = (alpha + sign * gain[0], beta + sign * gain[1])
        book.append({'entry': len(book) + 1, 'event': event, 'weight': weight, 'before': (alpha, beta), 'after': after, 'reverses': reverses, 'reason': reason,
                     'reputation': round(verification.reputation(*after), 4), 'next_check_rate': verification.sampling_rate(*after)})
    steps = [
        {'step': 'Both results are kept', 'detail': f'Machine A and machine B differ by {compared["abs_diff"]:.2f} on one of two values. Both signed records stay readable.'},
        {'step': 'The amount is frozen', 'detail': '0.20 credits for the disputed rows move to held. Neither machine is paid or blamed for them.'},
        {'step': 'A third machine is looked for', 'detail': 'The GTX 1650 is monitor-only and is never asked. No other machine is free, so there is no majority.'},
        {'step': 'A reviewer decides', 'detail': 'The reviewer finds that machine B used an older model file and upholds machine A. The frozen amount is released to its owner.'}]
    entry('Spot repeat wrongly counted against A', 3, False, 'recorded before the appeal in this example')
    entry('Appeal upheld: earlier entry reversed', 3, False, 'linked reversal of entry 1; entry 1 is unchanged', reverses=1)
    entry('Repeat agreed with A after the model file was fixed', 1, True, 'a fresh, separate check')
    return {'provenance': 'worked example with fixed inputs', 'comparison': compared, 'steps': steps, 'frozen_mc': 20_000, 'starting': start, 'reputation_ledger': book,
            'unknown_rule': 'A lost sensor or an unfinished repeat adds nothing to either count. Missing evidence is never a pass.'}
