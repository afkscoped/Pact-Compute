"""Read-only routes for the explanation and study pages: rule traces, layer evidence and the studies behind the research questions."""
import time

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import session
from . import export, layers, policy_trace, sharing, studies
from .api import READ_ALL, P, _verification_report, need, workload_or_404
from .models import Gpu

router = APIRouter(prefix='/api/v2/lab', tags=['lab'])


class TraceBody(BaseModel):
    source: str = Field(min_length=1, max_length=2000)
    action: dict | None = None


@router.post('/rules/trace')
def rule_trace(body: TraceBody, _p: P):
    """Nothing is stored and no organisation data is read: the caller supplies both the text and the action."""
    return policy_trace.explain(body.source, body.action)


@router.get('/rules/scenarios')
def rule_scenarios(_p: P):
    return policy_trace.scenarios()


@router.get('/rules/runtime')
def rule_runtime(p: P, days: float = Query(7, gt=0, le=90)):
    need(p, *READ_ALL)
    with session() as db:
        return policy_trace.runtime(db, p.org_id, time.time() - days * 86400)


@router.get('/layers/study')
def layer_study(_p: P):
    return {**layers.ablation(), 'appeal': layers.appeal()}


@router.get('/layers/{workload_id}')
def layer_cards(workload_id: str, p: P):
    with session() as db:
        w = workload_or_404(db, p, workload_id)
        report = _verification_report(db, w)
        end = w.finished_at or time.time()
        gpu_ids = [x['gpu_id'] for x in w.placement]
        measured = [at for g in db.scalars(select(Gpu).where(Gpu.id.in_(gpu_ids or ['-']))) if (at := (g.passport or {}).get('received_at'))]
        ran = end - w.started_at if w.started_at else 0
        return {'workload_id': w.id, 'name': w.name, 'status': w.status,
                **layers.cards(report, end, min(measured) if measured else None, max(1, ran) * len(gpu_ids) if ran else None)}


STUDIES = {'schedules': studies.schedules, 'energy': studies.energy_example, 'rules': studies.rule_cost, 'pricing': studies.pricing, 'markets': studies.markets, 'fairness': studies.fairness, 'swapped': studies.swapped,
           'decoder': studies.decoder, 'access': studies.access, 'institutions': studies.institutions, 'misuse': studies.misuse, 'questions': lambda: {'questions': studies.questions()}, 'sharing': sharing.lab}


@router.get('/studies/{name}')
def study(name: str, _p: P):
    """Fixed inputs and seeds, no organisation data. The same answer on every computer."""
    if name not in STUDIES:
        raise HTTPException(404, 'No such study.')
    return STUDIES[name]()


@router.get('/capabilities')
def device_capabilities(p: P):
    need(p, *READ_ALL)
    with session() as db:
        return sharing.capabilities(db, p.org_id)


@router.get('/access')
def live_access(p: P, days: float = Query(90, gt=0, le=366)):
    need(p, *READ_ALL)
    with session() as db:
        return studies.live_access(db, p.org_id, time.time() - days * 86400)


@router.get('/workloads/{workload_id}/export.csv')
def workload_export(workload_id: str, p: P):
    """Meter windows of one job with names replaced by stable pseudonyms. A window without a reading stays empty."""
    with session() as db:
        w = workload_or_404(db, p, workload_id)
        return PlainTextResponse(export.workload_csv(db, w), media_type='text/csv', headers={'Content-Disposition': f'attachment; filename="job-{w.id[:8]}.csv"', 'Cache-Control': 'private, no-store'})
