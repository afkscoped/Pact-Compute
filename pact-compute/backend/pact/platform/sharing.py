"""GPU sharing: what each device can really do, one physical parent per listing, and the sharing experiments T22 and T24 to T27.

A fraction here is a scheduling share. It is not a memory wall, it is not MIG, and several GPUs never become one larger GPU.
The experiments are simulations with fixed inputs; none of them runs work on a GPU or posts a credit.
"""
import csv
import io
import math
import random
from collections import Counter, defaultdict

from . import catalog
from .evidence import bootstrap

RESERVE_MIB = 1024
STALE_PERIODS = 3


# ---------------------------------------------------------------- one physical parent

def parent_of(row):
    """A hardware identity if the driver gave one. Simulated capacity never gets a physical parent."""
    if row.get('provenance') == 'simulated':
        return None
    value = str(row.get('uuid') or '').strip().casefold()
    return value or None


def duplicates(rows):
    groups = defaultdict(list)
    for r in rows:
        if parent_of(r):
            groups[parent_of(r)].append(r['id'])
    return [{'parent': k, 'ids': sorted(v)} for k, v in sorted(groups.items()) if len(v) > 1]


def capacity(rows):
    """Physical and simulated capacity, counted apart. Two listings of one card count once; a card without an identity is not counted as certain."""
    real = [r for r in rows if r.get('provenance') != 'simulated']
    known = {parent_of(r) for r in real} - {None}
    return {'physical_gpus': len(known), 'listings_without_identity': sum(parent_of(r) is None for r in real), 'simulated_gpus': len(rows) - len(real), 'duplicates': duplicates(rows)}


# ---------------------------------------------------------------- capability record

def capability(gpu, node, metrics=None):
    """What this device and agent can do, each with how we know. None means the driver or agent gave no evidence."""
    metrics, simulated = metrics or {}, node.provenance == 'simulated'
    monitor_only = '1650' in gpu.model and not node.labels.get('private_files')  # its owner can opt in on the machine
    mig = gpu.catalog_id in catalog.MIG
    free = metrics.get('mem_free_mib')

    def item(name, value, how):
        return {'name': name, 'value': value, 'known': value is not None, 'how': how}
    facts = [
        item('Hardware identity', bool(gpu.uuid) if not simulated else False, 'driver UUID' if gpu.uuid else 'none; simulated' if simulated else 'the agent sent no UUID'),
        item('Usable memory now (MiB)', None if free is None else max(0, round(free - RESERVE_MIB)), f'free memory in the last reading minus {RESERVE_MIB} MiB kept back'),
        item('Per-process counters', metrics.get('processes_supported'), 'agent report'), item('Throttle reasons', metrics.get('throttle_available'), 'agent report'),
        item('Fan speed', metrics.get('fan_available', None if metrics.get('fan_pct') is None else True), 'agent report; many laptops hide it'),
        item('Hardware partitions (MIG)', mig, 'model list; laptop and desktop GeForce cards have none'),
        item('Rows merged into one batch', bool(node.labels.get('guarded_embeddings')) and not monitor_only if not simulated else True, 'owner setting on the machine'),
        item('Private image jobs', bool(node.labels.get('private_files')) and not monitor_only if not simulated else False, 'owner setting on the machine')]
    modes = [{'mode': 'whole', 'allowed': not monitor_only, 'enforced_by': 'one lease per physical card', 'why': 'The owner allows monitoring only.' if monitor_only else 'The default: one job has the whole card.'},
             {'mode': 'fraction', 'allowed': simulated, 'enforced_by': 'the scheduler only; there is no memory wall between jobs', 'why': 'Simulated capacity.' if simulated else 'Switched off on physical cards: one job could use another job\'s memory.'},
             {'mode': 'mig', 'allowed': simulated and mig, 'enforced_by': 'hardware, on supported data-centre cards', 'why': 'Simulated layout of a supported model.' if simulated and mig else 'This model cannot be split in hardware.' if not mig else 'Needs the owner, an idle card and a check of the result.'}]
    return {'gpu_id': gpu.id, 'node_id': gpu.node_id, 'model': gpu.model, 'provenance': node.provenance, 'agent_version': node.agent_version, 'driver_version': node.driver_version, 'parent': parent_of({'uuid': gpu.uuid, 'provenance': node.provenance}),
            'facts': facts, 'modes': modes, 'requested_mode': gpu.sharing, 'observed_share': None,
            'note': 'The observed share is unknown: a device reading cannot be divided between jobs, so it is never shown as a measurement.'}


def capabilities(db, org_id):
    from sqlalchemy import select

    from . import inventory
    from .models import Gpu, Node
    rows = db.execute(select(Gpu, Node).join(Node, Gpu.node_id == Node.id).where(Node.org_id == org_id, Node.lifecycle != 'retired').order_by(Node.provenance, Gpu.id)).all()
    listing = [{'id': g.id, 'uuid': g.uuid, 'provenance': n.provenance} for g, n in rows]
    return {'devices': [capability(g, n, inventory.gpu_view(g)['metrics']) for g, n in rows], 'capacity': capacity(listing)}


# ---------------------------------------------------------------- admission of a slice, with a way out (T27)

def admit(card, jobs, request, owner_max_share=1.0):
    """Check a share request against the card: exclusive leases, the owner's limit, share and memory. Both share and memory must fit.
    Returns the constraint that decides, its numbers and a change that passes the same check."""
    share, memory = sum(j['share'] for j in jobs), sum(j['memory_mib'] for j in jobs)
    usable = card['memory_mib'] - RESERVE_MIB
    checks = [('monitor_only', not card.get('monitor_only'), 'The owner allows monitoring only.', card.get('monitor_only', False), False),
              ('exclusive', not any(j['share'] >= 1 for j in jobs) and not (request['share'] >= 1 and jobs), 'A whole-card job shares with nobody.', len(jobs), 0),
              ('owner_limit', request['share'] <= owner_max_share or request['share'] >= 1 and not jobs and owner_max_share >= 1, 'The owner limits the share of one job.', request['share'], owner_max_share),
              ('share', share + request['share'] <= 1 + 1e-9, 'The shares would add up to more than one card.', round(share + request['share'], 3), 1),
              ('memory', memory + request['memory_mib'] <= usable, 'Together the jobs need more memory than the card can give.', memory + request['memory_mib'], usable)]
    failed = next(({'constraint': n, 'message': m, 'value': v, 'limit': limit} for n, ok, m, v, limit in checks if not ok), None)
    way_out = None
    if failed and failed['constraint'] != 'monitor_only':
        smaller = {**request, 'share': min(request['share'], owner_max_share, round(1 - share, 3)), 'memory_mib': min(request['memory_mib'], usable - memory)}
        if not any(j['share'] >= 1 for j in jobs) and smaller['share'] > 0 and smaller['memory_mib'] >= 512 and admit(card, jobs, smaller, owner_max_share)['allowed']:
            way_out = {'change': 'request', 'share': smaller['share'], 'memory_mib': smaller['memory_mib'], 'text': f'Ask for {smaller["share"]:g} of the card and at most {smaller["memory_mib"]} MiB.'}
        elif jobs:
            way_out = {'change': 'wait', 'text': 'Wait until the running jobs end. Then the same request fits.' if admit(card, [], request, owner_max_share)['allowed'] else 'Choose a card with more memory. This request does not fit even when the card is empty.'}
        else:
            way_out = {'change': 'card', 'text': 'Choose a card with more memory, or ask the owner to raise the limit.'}
    return {'allowed': failed is None, 'decided_by': failed, 'checked': [{'constraint': n, 'passed': ok, 'value': v, 'limit': limit} for n, ok, _, v, limit in checks], 'alternative': way_out}


def rollback():
    """Return a shared simulated card to whole mode: stop new slices, let the old ones end, reconcile, then give one job the full card."""
    card = {'memory_mib': 81920}
    jobs = [{'id': 'a', 'share': .5, 'memory_mib': 20000, 'left_s': 40}, {'id': 'b', 'share': .25, 'memory_mib': 8000, 'left_s': 90}]
    whole = {'share': 1.0, 'memory_mib': 70000}
    log = [{'t': 0, 'event': 'The owner asks for whole mode. New slices are refused from now on.', 'running': ['a', 'b'], 'whole_job_fits': admit(card, jobs, whole)['allowed']}]
    for t in (40, 90):
        jobs = [j for j in jobs if j['left_s'] > t]
        log.append({'t': t, 'event': 'A slice ended and its hold was released.', 'running': [j['id'] for j in jobs], 'whole_job_fits': admit(card, jobs, whole)['allowed']})
    log.append({'t': 91, 'event': 'No booking is left, so the card changes to whole mode.', 'running': [], 'whole_job_fits': True, 'free_memory_mib': card['memory_mib'] - RESERVE_MIB})
    return log


# ---------------------------------------------------------------- T22: ways to share one card

ROW_MS, SWITCH_MS = 100, 5


def _demand(seed, jobs=24):
    rng, t, out = random.Random(f'sharing:{seed}'), 0.0, []
    for i in range(jobs):
        t += rng.expovariate(1 / 2600)
        out.append({'id': f'j{i}', 'at': t, 'rows': rng.choice((5, 10, 20, 40)), 'weight': 2 if i % 4 == 0 else 1})
    return out


def _share(jobs, width, weighted=False):
    """Run rows on one card with at most `width` jobs in turn. Service is at row boundaries: total speed never rises, only its order changes."""
    now, waiting, active, done, trace, switches, last = 0.0, sorted(jobs, key=lambda j: j['at']), [], {}, [], 0, None
    waiting = [dict(j, left=j['rows'], used=0.0) for j in waiting]
    while waiting or active:
        while waiting and waiting[0]['at'] <= now and len(active) < width:
            j = waiting.pop(0)
            j['first'] = now
            j['used'] = min([a['used'] for a in active], default=0.0)  # a newcomer cannot claim service from before it arrived
            active.append(j)
        if not active:
            now = waiting[0]['at']
            continue
        j = min(active, key=lambda a: (a['used'], a['id']))
        if last is not None and last != j['id']:
            now += SWITCH_MS
            switches += 1
        trace.append((now, now + ROW_MS, j['id']))
        now, last = now + ROW_MS, j['id']
        j['left'] -= 1
        j['used'] += ROW_MS / (j['weight'] if weighted else 1)
        if not j['left']:
            done[j['id']] = (j['at'], j['first'], now)
            active.remove(j)
    overlap = any(b[0] < a[1] - 1e-9 for a, b in zip(trace, trace[1:]))
    waits = sorted(f - a for a, f, _ in done.values())
    ends = sorted(e - a for a, _, e in done.values())
    return {'finished': len(done), 'mean_wait_s': round(sum(waits) / len(waits) / 1000, 3), 'longest_wait_s': round(waits[-1] / 1000, 3), 'p95_time_to_result_s': round(ends[math.ceil(len(ends) * .95) - 1] / 1000, 3),
            'mean_time_to_result_s': round(sum(ends) / len(ends) / 1000, 3), 'rows': len(trace), 'switch_s': switches * SWITCH_MS / 1000, 'makespan_s': round(now / 1000, 3), 'overlap': overlap}


def modes(seeds=20):
    setups = {'one whole card': (1, False), 'two halves': (2, False), 'four quarters': (4, False), 'four, weighted 2 to 1': (4, True)}
    runs = [{name: _share(_demand(seed), *setup) for name, setup in setups.items()} for seed in range(seeds)]
    out = []
    for name in setups:
        got = [r[name] for r in runs]
        change = [r[name]['mean_time_to_result_s'] - r['one whole card']['mean_time_to_result_s'] for r in runs]
        out.append({'mode': name, 'finished': sum(g['finished'] for g in got), 'rows': sum(g['rows'] for g in got), 'mean_wait_s': round(sum(g['mean_wait_s'] for g in got) / seeds, 2), 'longest_wait_s': max(g['longest_wait_s'] for g in got),
                    'mean_time_to_result_s': round(sum(g['mean_time_to_result_s'] for g in got) / seeds, 2), 'change_s': round(sum(change) / seeds, 2), 'change_ci95': bootstrap(change) if any(change) else [0, 0],
                    'switch_s': round(sum(g['switch_s'] for g in got) / seeds, 2), 'overlaps': sum(g['overlap'] for g in got)})
    return {'provenance': 'simulated', 'test': 'T22', 'seeds': seeds, 'jobs_per_seed': 24, 'modes': out, 'assumed': f'{ROW_MS} ms per row and {SWITCH_MS} ms to switch. Real cards need a measurement.',
            'lesson': 'Sharing lets a job start sooner. It does not make the card faster, and switching costs time.'}


# ---------------------------------------------------------------- T24: physical progress and the predicted line

def hybrid():
    """A worker stops mid-batch. The prediction keeps going; accepted rows stand still until a real worker reports again."""
    rate, real, predicted, rows = 4, 0, 0, []
    for t in range(0, 31):
        alive = t < 10 or t >= 18
        if t:
            predicted = min(100, predicted + rate)
            real = min(100, real + rate) if alive else real
        rows.append({'t': t, 'worker': 'A' if t < 10 else None if t < 18 else 'B', 'predicted_rows': predicted, 'accepted_rows': real, 'predicted': True if not alive else None,
                     'earned_mc': real * 1000, 'checks': real})
    lost = [r for r in rows if r['worker'] is None]
    return {'provenance': 'simulated fixture', 'test': 'T24', 'rows': rows, 'frozen_at': lost[0]['accepted_rows'], 'predicted_during_outage': lost[-1]['predicted_rows'] - lost[0]['predicted_rows'],
            'passed': len({r['accepted_rows'] for r in lost}) == 1 and all(r['earned_mc'] == r['accepted_rows'] * 1000 for r in rows),
            'rule': 'Payouts, reputation and check coverage read accepted rows only. The predicted line is never an input to them.'}


# ---------------------------------------------------------------- T25: a stream that loses, repeats and reorders events

def reduce_stream(events, now, period=1.0):
    """Rebuild one series from delivered events. Repeats are dropped, gaps stay gaps, and old data is never shown as live."""
    seen, repeated, late, last = {}, 0, 0, -1
    for e in events:
        if e['seq'] in seen:
            repeated += 1
            continue
        late += e['seq'] < last
        last = max(last, e['seq'])
        seen[e['seq']] = e
    rows = [seen[k] for k in sorted(seen)]
    missing = sorted(set(range(rows[0]['seq'], rows[-1]['seq'] + 1)) - set(seen)) if rows else []
    age = now - rows[-1]['received_at'] if rows else None
    return {'rows': rows, 'repeated': repeated, 'late': late, 'missing': missing, 'age_s': None if age is None else round(age, 3), 'state': 'no data' if not rows else 'stale' if age > STALE_PERIODS * period else 'live',
            'clock_offset_s': round(sorted(r['received_at'] - r['source_at'] for r in rows)[len(rows) // 2], 3) if rows else None}


def stream_csv(reduced):
    """A missing sample is an empty row marked `gap`, so nobody can read an outage as measured data."""
    out = io.StringIO(newline='')
    w = csv.writer(out, lineterminator='\n')
    w.writerow(['seq', 'source_at', 'received_at', 'completed_rows', 'status'])
    rows = {r['seq']: r for r in reduced['rows']}
    for seq in sorted([*rows, *reduced['missing']]):
        r = rows.get(seq)
        w.writerow([seq, r['source_at'], r['received_at'], r['completed'], 'measured'] if r else [seq, '', '', '', 'gap'])
    return out.getvalue()


def stream_fixture(seed=3, count=40):
    """The server log, then what a browser got: a disconnect, repeats after reconnecting, swapped order and a source clock that runs 1.5 s behind."""
    rng = random.Random(f'stream:{seed}')
    log = [{'seq': i, 'source_at': 1000 + i - 1.5, 'received_at': 1000 + i + .2, 'completed': i * 3, 'project': 'a' if i % 5 else 'b'} for i in range(count)]
    delivered = [e for e in log if e['seq'] not in (7, 8) and not 20 <= e['seq'] < 24]
    delivered[3], delivered[4] = delivered[4], delivered[3]
    delivered += rng.sample(delivered, 4)
    before = reduce_stream(delivered, 1000 + count)
    after = reduce_stream(delivered + [e for e in log if e['seq'] in before['missing']], 1000 + count)
    return {'provenance': 'simulated fixture', 'test': 'T25', 'sent': len(log), 'before': {k: v for k, v in before.items() if k != 'rows'}, 'after_resume': {k: v for k, v in after.items() if k != 'rows'},
            'csv': stream_csv(before), 'matches_server': [e['seq'] for e in after['rows']] == [e['seq'] for e in log] and after['rows'][-1]['completed'] == log[-1]['completed'],
            'stale_after_silence': reduce_stream(delivered, 1000 + count + 10)['state'], 'visible_to_project_a': sum(e['project'] == 'a' for e in log),
            'live_route': 'The live feed sends only a change notice with a number. The page then loads fresh data it is allowed to see, so a lost notice cannot show wrong values.'}


# ---------------------------------------------------------------- T26: one physical interval, two jobs and a simulated run

def shared_bill(board_j=600, interval_s=10, rate_mc_per_s=100):
    """Whole units per job with largest remainders. The card's energy is one number and is not split, because nobody measured the split."""
    jobs = [{'id': 'a', 'rows': 61, 'hold_mc': 1500}, {'id': 'b', 'rows': 38, 'hold_mc': 1500}]
    total, pot = sum(j['rows'] for j in jobs), interval_s * rate_mc_per_s
    exact = [pot * j['rows'] / total for j in jobs]
    cost = [math.floor(x) for x in exact]
    for i in sorted(range(len(jobs)), key=lambda i: (-(exact[i] - cost[i]), jobs[i]['id']))[:pot - sum(cost)]:
        cost[i] += 1
    lines = [{'job': j['id'], 'provenance': 'physical', 'rows': j['rows'], 'cost_mc': c, 'released_mc': j['hold_mc'] - c, 'energy_j': None} for j, c in zip(jobs, cost)]
    lines.append({'job': 'twin of a', 'provenance': 'simulated', 'rows': jobs[0]['rows'], 'cost_mc': 0, 'released_mc': 0, 'energy_j': None})
    again = {(line['job'], 'interval-1'): line for line in [*lines, *lines]}  # the same interval delivered twice after a retry
    return {'provenance': 'simulated fixture', 'test': 'T26', 'interval_s': interval_s, 'board_energy_j': board_j, 'lines': lines, 'charged_mc': sum(cost), 'pot_mc': pot, 'after_retry_mc': sum(line['cost_mc'] for line in again.values()),
            'passed': sum(cost) == pot == sum(line['cost_mc'] for line in again.values()) and lines[-1]['cost_mc'] == 0,
            'energy_note': 'One card, one energy total. The share of each job is unknown and stays blank.'}


def lab():
    """Everything above on fixed inputs, for the sharing page."""
    card = {'memory_mib': 6144}
    running = [{'id': 'a', 'share': .5, 'memory_mib': 3000}]
    cases = [('Half a card, small memory', {'share': .5, 'memory_mib': 1500}), ('Half a card, too much memory', {'share': .5, 'memory_mib': 3000}), ('Three quarters', {'share': .75, 'memory_mib': 1000}), ('A whole card', {'share': 1.0, 'memory_mib': 4000})]
    return {'modes': modes(), 'hybrid': hybrid(), 'stream': stream_fixture(), 'bill': shared_bill(), 'rollback': {'test': 'T27', 'steps': rollback()},
            'admission': {'test': 'T27', 'card': card, 'reserve_mib': RESERVE_MIB, 'running': running, 'cases': [{'name': n, 'request': r, **admit(card, running, r)} for n, r in cases]},
            'limits': ['Physical cards run one job at a time here. Sharing is simulated.', 'A share is a place in the queue, not protected memory.', 'Several GPUs process separate rows. Their memory is never joined.'],
            'outcomes': dict(Counter('passed' if x else 'failed' for x in (hybrid()['passed'], stream_fixture()['matches_server'], shared_bill()['passed'])))}
