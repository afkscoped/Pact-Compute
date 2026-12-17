"""GPU reputation and spot re-checks, explained with the platform's own functions.

Reputation is a Beta reputation (Jøsang & Ismail 2002): alpha counts weighted good evidence, beta weighted bad
evidence, and rep = alpha / (alpha + beta) is the expected chance the next result is honest. Spot checks follow the
Proof-of-Sampling idea (Zhang et al. 2024): check a random fraction p of the work, and make p depend on how much is
at stake and how much evidence there is, so a cheater expects to lose more than it gains while honest nodes are
rarely re-run. Here p = verification.sampling_rate(alpha, beta).

Nothing in this module changes reputation. `formula` fills in the numbers, `live` reads a GPU's recorded checks,
and `simulate` replays the same update and sampling rules on two simulated GPUs (one honest, one cheating) with seeded
dice, next to fixed-rate sampling that spends the same number of checks.
"""
import math
import random

from . import verification

NEW_GPU = (2.0, 1.0)  # models.Gpu defaults for a newly enrolled real GPU
CEILING = 0.5
# Weights the platform uses when it updates reputation (passed: alpha += w; failed: beta += 3 w).
EVIDENCE = [
    {'source': 'timed challenge (GEMM + Merkle)', 'passed': 'alpha + 1', 'failed': 'beta + 3', 'where': 'allocation._challenge_result'},
    {'source': 'spot re-execution on another node', 'passed': 'alpha + 1', 'failed': 'beta + 9', 'where': 'reexecution._reputation'},
    {'source': 'hardware passport mismatch', 'passed': '-', 'failed': 'beta + 6', 'where': 'allocation.apply_passport'},
]


def formula(alpha, beta, base=0.05, ceiling=CEILING):
    """rep and p with every intermediate number, equal to verification.reputation / sampling_rate."""
    n = alpha + beta
    rep = alpha / n
    distrust = (1 - rep) * 1.5
    novelty = 1.0 / math.sqrt(n)
    raw = distrust + novelty
    p = verification.sampling_rate(alpha, beta, base=base, ceiling=ceiling)
    binds = 'ceiling' if raw >= ceiling else 'floor' if raw <= base else 'formula'
    return {'alpha': round(alpha, 3), 'beta': round(beta, 3), 'evidence': round(n, 3), 'rep': round(rep, 4), 'distrust': round(distrust, 4),
            'novelty': round(novelty, 4), 'raw': round(raw, 4), 'base': base, 'ceiling': ceiling, 'p': p, 'binds': binds,
            'rep_text': f'rep = α / (α + β) = {alpha:g} / ({alpha:g} + {beta:g}) = {rep:.3f}',
            'p_text': (f'p = min({ceiling:g}, max({base:g}, (1 − rep) × 1.5 + 1/√(α + β))) = min({ceiling:g}, max({base:g}, '
                       f'{distrust:.3f} + {novelty:.3f})) = min({ceiling:g}, max({base:g}, {raw:.3f})) = {p:.3f}'),
            'binds_text': {'ceiling': f'The raw value {raw:.3f} is above the {ceiling:g} ceiling, so at most half the work is re-checked.',
                           'floor': f'The raw value {raw:.3f} is below the {base:g} floor, so even a trusted GPU keeps being spot-checked.',
                           'formula': f'Between the floor and the ceiling: {distrust:.3f} from doubt about its record plus {novelty:.3f} because '
                                      f'{n:g} units of evidence is still a short record.'}[binds]}


def caught_within(p, m, cheat_rate=1.0):
    """P(at least one check lands on a cheated job within m jobs) at a fixed check rate p: 1 - (1 - p c)^m."""
    return 1 - (1 - p * cheat_rate) ** m


def _run(cheat_rate, jobs, dice_seed, cheat_seed, base, fixed=None):
    alpha, beta = NEW_GPU
    dice, cheats = random.Random(dice_seed), random.Random(cheat_seed)
    rows, caught_at, checks = [], None, 0
    for job in range(1, jobs + 1):
        before = (alpha, beta)
        p = fixed if fixed is not None else verification.sampling_rate(alpha, beta, base=base)
        roll = dice.random()
        cheated = cheats.random() < cheat_rate
        sampled = roll < p  # the same test reexecution.completed makes: not sampled when roll >= probability
        if sampled:
            checks += 1
            passed = not cheated
            alpha, beta = verification.update_reputation(alpha, beta, passed, 1 if passed else 3)  # re-execution weights
            if not passed and caught_at is None:
                caught_at = job
        result = ('caught' if cheated else 'passed') if sampled else ('cheated, not checked' if cheated else 'not checked')
        rows.append({'job': job, 'alpha_before': before[0], 'beta_before': before[1], 'rep_before': round(verification.reputation(*before), 4),
                     'p': round(p, 4), 'roll': round(roll, 4), 'sampled': sampled, 'cheated': cheated, 'result': result,
                     'alpha': alpha, 'beta': beta, 'rep': round(verification.reputation(alpha, beta), 4)})
    return rows, caught_at, checks


def simulate(jobs=120, cheat_rate=0.3, seed=7, base=0.05, trials=1000):
    """Two simulated GPUs share the same dice: one honest, one that cheats on `cheat_rate` of its jobs. Then a
    seeded Monte Carlo over `trials` cheaters compares adaptive sampling with fixed-rate sampling that spends the
    same number of checks on an honest GPU."""
    honest, _, honest_checks = _run(0.0, jobs, seed, seed + 1, base)
    cheater, caught_at, cheater_checks = _run(cheat_rate, jobs, seed, seed + 1, base)
    budget = honest_checks / jobs  # checks per job adaptive sampling spends on an honest GPU
    adaptive_hits = [0] * (jobs + 1)
    fixed_hits = [0] * (jobs + 1)
    adaptive_cost = 0
    for t in range(trials):
        _, at, _ = _run(cheat_rate, jobs, 10_000 + t, 20_000 + t, base)
        _, at_fixed, _ = _run(cheat_rate, jobs, 10_000 + t, 20_000 + t, base, fixed=budget)
        if at:
            adaptive_hits[at] += 1
        if at_fixed:
            fixed_hits[at_fixed] += 1
        _, _, spent = _run(0.0, jobs, 30_000 + t, 40_000 + t, base)
        adaptive_cost += spent
    curve, a_cum, f_cum = [], 0, 0
    for m in range(1, jobs + 1):
        a_cum += adaptive_hits[m]
        f_cum += fixed_hits[m]
        curve.append({'m': m, 'adaptive': round(a_cum / trials, 4), 'fixed_same_budget': round(f_cum / trials, 4),
                      'fixed_same_budget_formula': round(caught_within(budget, m, cheat_rate), 4),
                      'fixed_base': round(caught_within(base, m, cheat_rate), 4)})
    return {'provenance': 'simulated', 'jobs': jobs, 'cheat_rate': cheat_rate, 'seed': seed, 'base': base, 'trials': trials,
            'start': {'alpha': NEW_GPU[0], 'beta': NEW_GPU[1]},
            'gpus': [{'id': 'sim-honest', 'label': 'Simulated honest GPU', 'cheat_rate': 0.0, 'rows': honest, 'checks': honest_checks,
                      'caught_at': None, 'final': formula(honest[-1]['alpha'], honest[-1]['beta'], base)},
                     {'id': 'sim-cheater', 'label': f'Simulated cheating GPU (cheats on {cheat_rate:.0%} of jobs)', 'cheat_rate': cheat_rate,
                      'rows': cheater, 'checks': cheater_checks, 'caught_at': caught_at, 'final': formula(cheater[-1]['alpha'], cheater[-1]['beta'], base)}],
            'comparison': {'budget_per_job': round(budget, 4), 'honest_checks_mean': round(adaptive_cost / trials, 2), 'curve': curve,
                           'text': (f'Adaptive sampling spent {honest_checks} checks on the honest GPU in {jobs} jobs ({budget:.1%} of jobs). '
                                    f'Within its first 10 jobs a new GPU that cheats on {cheat_rate:.0%} of jobs is caught '
                                    f'{curve[9]["adaptive"]:.0%} of the time with adaptive sampling, {curve[9]["fixed_same_budget"]:.0%} with fixed-rate '
                                    f'sampling at that same {budget:.1%}, and {curve[9]["fixed_base"]:.0%} with the plain {base:.0%} floor '
                                    f'({trials} seeded trials).'),
                           'weakness': (f'Adaptive sampling is weakest against a GPU that first builds a clean record: after {jobs} honest jobs '
                                        f'this one is checked with p = {honest[-1]["p"]:.3f} per job, so if it then started cheating on '
                                        f'{cheat_rate:.0%} of jobs it would be caught within 10 jobs with probability '
                                        f'{caught_within(honest[-1]["p"], 10, cheat_rate):.0%}. The {base:.0%} floor keeps that above zero, '
                                        'and one failed check costs 3 units of evidence (β + 3), which pushes p straight back up.')}}


def live(db, gpu, node, base, limit=60):
    """A GPU's current numbers and its recorded checks, newest first. The alpha/beta history is reconstructed backwards
    from the current values by undoing each dated challenge (+1 alpha if passed, +3 beta if failed); passport and
    re-execution updates are shown but not dated precisely enough to undo, so the reconstructed start may differ."""
    from sqlalchemy import select
    from .models import Challenge, Workload
    challenges = list(db.scalars(select(Challenge).where(Challenge.gpu_id == gpu.id).order_by(Challenge.issued_at.desc()).limit(limit)))
    checks = []
    alpha, beta = gpu.rep_alpha, gpu.rep_beta
    history = [{'at': None, 'alpha': round(alpha, 3), 'beta': round(beta, 3), 'rep': round(verification.reputation(alpha, beta), 4), 'event': 'now'}]
    for ch in challenges:
        if ch.status not in ('passed', 'failed'):
            checks.append({'kind': 'challenge', 'at': ch.issued_at, 'status': ch.status, 'detail': ch.detail, 'effect': 'none yet'})
            continue
        effect = 'α + 1' if ch.status == 'passed' else 'β + 3'
        checks.append({'kind': 'challenge', 'at': ch.issued_at, 'status': ch.status, 'detail': ch.detail, 'effect': effect,
                       'roll': None, 'why_checked': 'interval: challenge every challenge_every_s × (1 − p), so a lower p means fewer challenges'})
        if ch.status == 'passed':
            alpha -= 1
        else:
            beta -= 3
        history.append({'at': ch.issued_at, 'alpha': round(alpha, 3), 'beta': round(beta, 3),
                        'rep': round(verification.reputation(alpha, beta), 4) if alpha > 0 and beta > 0 else None, 'event': f'before {ch.status} challenge'})
    rows = db.scalars(select(Workload).where(Workload.org_id == node.org_id, Workload.status.in_(('succeeded', 'failed', 'cancelled')))
                      .order_by(Workload.finished_at.desc()).limit(400))
    for w in rows:
        if not any(p.get('gpu_id') == gpu.id for p in (w.placement or [])):
            continue
        rx = (w.verification or {}).get('reexecution')
        if not rx:
            continue
        probability = rx.get('probability')
        roll = random.Random(w.id).random() if probability is not None else None  # reexecution.completed's own dice
        status = rx.get('status')
        checks.append({'kind': 're-execution', 'at': w.finished_at, 'workload': w.id, 'name': w.name, 'status': status, 'p': probability,
                       'roll': round(roll, 4) if roll is not None else None, 'sampled': roll is not None and roll < probability,
                       'effect': {'identical': 'α + 1', 'equivalent': 'α + 1', 'mismatch': 'dispute, third node decides'}.get(status, 'none'),
                       'detail': rx.get('reason') or rx.get('detail') or ''})
    checks.sort(key=lambda c: -(c['at'] or 0))
    return {'gpu': gpu.id, 'model': gpu.model, 'node': node.id, 'provenance': node.provenance, 'health': gpu.health,
            'formula': formula(gpu.rep_alpha, gpu.rep_beta, base), 'checks': checks, 'history': list(reversed(history)),
            'history_note': 'Reconstructed backwards from the current α and β by undoing each dated challenge. Passport and re-execution '
                            'updates are not undone, so the oldest point may not equal the enrolment value.'}
