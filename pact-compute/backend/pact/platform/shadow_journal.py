"""Experimental work journal. Call mutations only inside a serialized session(write=True)."""
import hashlib
import json
import time

from sqlalchemy import select

from ..db import uid
from .models import ShadowEntry
from .work_tariff import Tariff


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def seal(row):
    return digest([row.id, row.org_id, row.project_id, row.workload_id, row.actor_id,
                   row.created_at, row.refunded, row.payload])


def split(rows):
    amount = rows * 10000
    producer = amount * 8000 // 10000
    return dict(project=-amount, producer=producer, platform=amount-producer)


def entries(db, w):
    return list(db.scalars(select(ShadowEntry).where(ShadowEntry.workload_id == w.id,
        ShadowEntry.org_id == w.org_id, ShadowEntry.project_id == w.project_id).order_by(ShadowEntry.refunded)))


def reconcile(rows):
    if not rows:
        return None
    base = rows[0].payload
    count, maximum = base['accepted'], base['maximum']
    valid = (rows[0].refunded == 0 and 0 < count <= maximum <= 100000
             and Tariff(maximum, 10000).digest == base['tariff'])
    balance = split(0)
    previous = None
    transactions = []
    for row in rows:
        data = row.payload
        valid &= (seal(row) == row.digest and data['previous'] == previous
                  and data['close_id'] == rows[0].id and 0 <= row.refunded <= count
                  and row.workload_id == rows[0].workload_id and row.org_id == rows[0].org_id
                  and row.project_id == rows[0].project_id)
        for key in balance:
            balance[key] += data['delta'][key]
        valid &= balance == split(count-row.refunded)
        transactions.append(dict(id=row.id, at=row.created_at, refunded=row.refunded, **data))
        previous = row.digest
    return dict(posted=False, reconciled=valid, source=base['source'], accepted=count,
                held_mc=maximum*10000, released_mc=(maximum-count)*10000,
                refunded=rows[-1].refunded, net_mc=-balance['project'], transactions=transactions)


def change(db, w, actor, quote, target=0):
    rows = entries(db, w)
    current = reconcile(rows)
    if current and not current['reconciled']:
        raise ValueError('Journal divergence. Review the original records.')
    tx = uid()
    if not rows:
        if target or not quote:
            raise ValueError('Close a qualifying batch before refunding it.')
        maximum, count = quote['maximum'], quote['accepted']
        payload = dict(**quote, previous=None, close_id=tx, delta=split(count))
    else:
        if target <= current['refunded']:
            return current
        if target > current['accepted']:
            raise ValueError('Refund exceeds accepted rows.')
        before = split(current['accepted']-current['refunded'])
        after = split(current['accepted']-target)
        payload = dict(previous=rows[-1].digest, close_id=rows[0].id,
                       delta={k: after[k]-before[k] for k in before})
    row = ShadowEntry(id=tx, org_id=w.org_id, project_id=w.project_id, workload_id=w.id,
                      created_at=time.time(), actor_id=actor, refunded=target, payload=payload)
    row.digest = seal(row)
    result = reconcile([*rows, row])
    if not result['reconciled']:
        raise ValueError('Journal reconciliation failed.')
    db.add(row)
    db.flush()
    return result


def quote(w, report):
    if w.kind == 'verification' or w.status != 'succeeded' or w.template != 'embeddings':
        return None
    maximum = w.spec.get('params', {}).get('images')
    if type(maximum) is not int or not 0 < maximum <= 100000:
        return None
    if w.provenance == 'simulated':
        # Explicit classroom scenario. Neither a GPU measurement nor a production unit.
        return dict(source='simulated exercise', maximum=maximum, accepted=maximum,
                    tariff=Tariff(maximum, 10000).digest, evidence=digest(w.spec))
    shadow = report['shadow']
    if (w.provenance != 'real' or report['verdict'] != 'verified' or shadow['status'] != 'candidate'
            or shadow['accepted'] != maximum or w.disputed_cents):
        return None
    return dict(source='physical shadow estimate', maximum=maximum, accepted=maximum,
                tariff=shadow['tariff'], evidence=digest([w.fence, w.spec, w.verification, report['intervals']]))
