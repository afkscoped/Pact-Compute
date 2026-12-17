"""Queue tree with each queue's fair share, worked out step by step (KAI Scheduler's proportion method).

For every parent (the organisation, then each department) the GPUs it has are divided among its children in rounds:
  1. deserved: each child first gets its guaranteed quota, but never more than it asks for (allocated + pending);
     a quota of -1 means "no fixed guarantee", so the child is entitled to all it asks for. If the guarantees add up to
     more than the parent has, they are scaled down in proportion.
  2. over-quota: whatever is left is split among children that still want more, in proportion to their over-quota
     weight, each capped at its hard limit and at what it asks for. A child that is capped gives its unused offer back
     and the next round splits that again.
The result is each leaf queue's fair share. It is computed here to explain the scheduler; the embedded scheduler
does not enforce it directly. It orders over-quota requests by (allocated - quota) / weight, which moves allocations
towards this weighted split, and it reclaims only from queues above their guaranteed quota (scheduler.py).
"""
from .scheduler import EPS, usage

ROUNDS = 12


def _r(x):
    return round(x + 0.0, 3)


def divide(children, capacity):
    """children: [{'name', 'quota', 'limit', 'weight', 'demand'}]. Returns ({name: share}, steps) where steps narrate
    the arithmetic with the numbers used."""
    share, steps = {}, []
    cap = {}
    deserved = {}
    for c in children:
        ceiling = c['demand'] if c['limit'] < 0 else min(c['demand'], c['limit'])
        cap[c['name']] = max(0.0, ceiling)
        guaranteed = c['demand'] if c['quota'] < 0 else min(c['quota'], c['demand'])
        deserved[c['name']] = max(0.0, min(guaranteed, cap[c['name']]))
    total = sum(deserved.values())
    scale = 1.0 if total <= capacity + EPS else (capacity / total if total > 0 else 0.0)
    for c in children:
        share[c['name']] = deserved[c['name']] * scale
    steps.append({'step': 'deserved', 'capacity': _r(capacity), 'total_deserved': _r(total), 'scale': _r(scale),
                  'lines': [{'queue': c['name'], 'quota': c['quota'], 'demand': _r(c['demand']), 'deserved': _r(deserved[c['name']]),
                             'gets': _r(share[c['name']])} for c in children],
                  'text': (f'Guarantees first: {" + ".join(f"{_r(deserved[c["name"]]):g}" for c in children) or "0"} = {_r(total):g} GPU '
                           f'of {_r(capacity):g} available' + ('.' if scale >= 1 else f'; that is more than there is, so each is scaled by {_r(scale):g}.'))})
    remaining = capacity - sum(share.values())
    for n in range(1, ROUNDS + 1):
        if remaining <= EPS:
            break
        wanting = [c for c in children if share[c['name']] < cap[c['name']] - EPS and c['weight'] > 0]
        if not wanting:
            steps.append({'step': 'idle', 'remaining': _r(remaining),
                          'text': f'{_r(remaining):g} GPU stay idle: no queue here asks for more (or every one is at its limit).'})
            break
        weight = sum(c['weight'] for c in wanting)
        lines, given = [], 0.0
        for c in wanting:
            offer = remaining * c['weight'] / weight
            room = cap[c['name']] - share[c['name']]
            take = min(offer, room)
            share[c['name']] += take
            given += take
            lines.append({'queue': c['name'], 'weight': c['weight'], 'offer': _r(offer), 'room': _r(room), 'takes': _r(take),
                          'capped': take < offer - EPS})
        steps.append({'step': f'round {n}', 'remaining': _r(remaining), 'total_weight': _r(weight), 'lines': lines,
                      'text': f'Round {n}: {_r(remaining):g} spare GPU split by weight among '
                              + ', '.join(f'{line["queue"]} ({_r(remaining):g} × {line["weight"]:g}/{_r(weight):g} = {line["offer"]:g}'
                                          + (f', takes only {line["takes"]:g} it can use)' if line['capped'] else ')') for line in lines) + '.'})
        remaining -= given
        if given <= EPS:
            break
    return {k: _r(v) for k, v in share.items()}, steps


def tree(queues, gpus, running, pending):
    """queues: [QueueState]; gpus: [GpuState]; running: [Running]; pending: [Request]. Returns the organisation node
    with nested departments and projects, each with quota, weight, limit, allocated, borrowed, pending, demand,
    deserved, fair share and the steps that divided the parent's GPUs."""
    used = usage(queues, running)
    waiting = {q.name: 0.0 for q in queues}
    by_name = {q.name: q for q in queues}
    for req in pending:
        try:
            units = req.units
        except ValueError:
            continue
        name = req.queue
        seen = set()
        while name in by_name and name not in seen:
            seen.add(name)
            waiting[name] += units
            name = by_name[name].parent
    children = {}
    for q in queues:
        children.setdefault(q.parent if q.parent in by_name else None, []).append(q)
    capacity = float(sum(1 for g in gpus if g.schedulable))

    def node(q):
        quota, alloc = q.quota, used.get(q.name, 0.0)
        return {'name': q.name, 'kind': 'project' if q.leaf else 'department', 'quota': q.quota, 'limit': q.limit, 'weight': q.weight,
                'priority': q.priority, 'allocated': _r(alloc), 'borrowed': _r(max(0.0, alloc - quota)) if quota >= 0 else 0.0,
                'pending': _r(waiting.get(q.name, 0.0)), 'demand': _r(alloc + waiting.get(q.name, 0.0)), 'children': []}

    def build(parent_name, available):
        kids = sorted(children.get(parent_name, []), key=lambda q: q.name)
        if not kids:
            return [], []
        nodes = [node(q) for q in kids]
        shares, steps = divide([{'name': n['name'], 'quota': n['quota'], 'limit': n['limit'], 'weight': n['weight'], 'demand': n['demand']}
                                for n in nodes], available)
        deserved = {line['queue']: line['gets'] for line in steps[0]['lines']} if steps else {}
        for n in nodes:
            n['deserved'] = deserved.get(n['name'], 0.0)
            n['fair_share'] = shares.get(n['name'], 0.0)
            n['children'], n['steps'] = build(n['name'], n['fair_share'])
        return nodes, steps

    top, steps = build(None, capacity)
    return {'name': 'organisation', 'kind': 'organisation', 'capacity': capacity, 'allocated': _r(sum(r.units for r in running)),
            'pending': _r(sum(waiting.get(q.name, 0.0) for q in queues if q.leaf)), 'children': top, 'steps': steps}
