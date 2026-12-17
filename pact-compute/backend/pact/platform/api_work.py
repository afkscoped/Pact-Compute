"""HTTP routes for useful-work contracts (see work_ledger). Every mutation runs in one serialised transaction."""
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, or_, select

from ..db import Member, session
from . import metering, orgtree, work_ledger as ledger
from .api import READ_ALL, P, _verification_report, need, project_or_404, workload_or_404, write_scope
from .models import Node, WorkContract, Workload

router = APIRouter(prefix='/api/v2/work', tags=['work contracts'])
REGISTER = Path(__file__).with_name('field_register.json')


class Terms(BaseModel):
    unit: str = 'row'
    price_mc: int = Field(default=10_000, ge=0)
    maximum: int = Field(default=120, ge=1)
    provider_bps: int = Field(default=8000, ge=0, le=10_000)
    fee_mc: int = Field(default=0, ge=0)
    partial: bool = True
    refund_days: int = Field(default=7, ge=0, le=90)
    note: str = Field(default='', max_length=400)


class ProposeBody(BaseModel):
    project_id: str
    workload_id: str | None = None
    producer_member_id: str | None = None  # defaults to the owner of the machine that ran the workload
    agreement_id: str | None = None
    namespace: str = 'sandbox'
    request_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    terms: Terms = Field(default_factory=Terms)


class SignBody(BaseModel):
    party: str
    digest: str = Field(min_length=64, max_length=64)


class UnitsBody(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0, le=100_000)  # exclusive
    reason: str = Field(default='', max_length=400)


class DecisionBody(BaseModel):
    accept: bool
    note: str = Field(min_length=1, max_length=400)


class FundBody(BaseModel):
    project_id: str
    credits: int = Field(ge=1, le=100_000)
    request_id: str = Field(pattern=r'^[a-f0-9]{32}$')


class ApprovalBody(BaseModel):
    role: str


def _visible(db, p, c):
    if p.role in READ_ALL or p.id in (c.buyer_member_id, c.producer_member_id) or p.role == 'reviewer':
        return True
    return orgtree.membership(db, p.id, c.project_id) is not None


def _contract(db, p, contract_id):
    c = ledger.get(db, p.org_id, contract_id, lock=False)
    if not _visible(db, p, c):
        raise HTTPException(404, 'Work contract not found.')
    return c


def _scoped(db, p, c, detail=False):
    """A reviewer needs the evidence and the amounts, not the identity of the parties."""
    out = ledger.view(db, c, detail)
    out['you_are'] = [k for k, v in (('buyer', c.buyer_member_id), ('provider', c.producer_member_id)) if v == p.id]
    if p.role == 'reviewer' and not out['you_are']:
        out['buyer_member_id'] = out['producer_member_id'] = None
    return out


@router.get('/contracts')
def contracts(p: P, workload: str | None = None, limit: int = Query(100, ge=1, le=500)):
    with session() as db:
        stmt = select(WorkContract).where(WorkContract.org_id == p.org_id).order_by(desc(WorkContract.created_at))
        if workload:
            stmt = stmt.where(WorkContract.workload_id == workload_or_404(db, p, workload).id)
        if p.role not in READ_ALL and p.role != 'reviewer':
            mine = [pr.id for pr in orgtree.my_projects(db, p)]
            stmt = stmt.where(or_(WorkContract.project_id.in_(mine or ['-']), WorkContract.producer_member_id == p.id, WorkContract.buyer_member_id == p.id))
        return [_scoped(db, p, c) for c in db.scalars(stmt.limit(limit))]


@router.get('/contracts/{contract_id}')
def contract(contract_id: str, p: P):
    with session() as db:
        return _scoped(db, p, _contract(db, p, contract_id), detail=True)


@router.post('/contracts')
def propose(body: ProposeBody, p: P):
    write_scope(p, 'workloads:write')
    with session(write=True) as db:
        project = project_or_404(db, p, body.project_id, member=True)
        w = workload_or_404(db, p, body.workload_id) if body.workload_id else None
        producer = body.producer_member_id
        if not producer and w and w.placement:
            node = db.get(Node, w.placement[0]['node_id'])
            producer = node and node.owner_member_id
        if not producer:
            raise HTTPException(422, 'Name the provider. This job has no machine owner on record.')
        c = ledger.propose(db, p, project, producer, ledger.tariff(**body.terms.model_dump()), body.namespace, w, body.agreement_id, body.request_id)
        if not _visible(db, p, c):
            raise HTTPException(404, 'Work contract not found.')
        return _scoped(db, p, c, detail=True)


@router.post('/contracts/{contract_id}/sign')
def sign(contract_id: str, body: SignBody, p: P):
    write_scope(p, 'workloads:write')
    with session(write=True) as db:
        _contract(db, p, contract_id)
        return _scoped(db, p, ledger.sign(db, p, contract_id, body.party, body.digest), detail=True)


@router.post('/contracts/{contract_id}/settle')
def settle(contract_id: str, p: P):
    """Read the bound job's signed evidence, then close when nothing waits for review. Repeating it changes nothing."""
    write_scope(p, 'workloads:write')
    with session(write=True) as db:
        c = _contract(db, p, contract_id)
        w = db.get(Workload, c.workload_id) if c.workload_id else None
        if w is None:
            raise HTTPException(409, 'This contract has no job to settle from.')
        if w.status not in ledger.FINAL:
            raise HTTPException(409, 'The job has not finished.')
        if c.state == 'active':
            ledger.ingest(db, c, _verification_report(db, w))
            if not ledger.waiting(db, c):
                ledger.close(db, p.org_id, c.id, p.id, {'succeeded': 'completed', 'cancelled': 'cancelled'}.get(w.status, 'failed'))
        return _scoped(db, p, c, detail=True)


@router.post('/contracts/{contract_id}/evidence/{evidence_id}/review')
def review(contract_id: str, evidence_id: str, body: DecisionBody, p: P):
    need(p, 'admin', 'operator', 'reviewer')
    with session(write=True) as db:
        ledger.review(db, p, contract_id, evidence_id, body.accept, body.note)
        return _scoped(db, p, ledger.get(db, p.org_id, contract_id), detail=True)


@router.post('/contracts/{contract_id}/refund')
def refund(contract_id: str, body: UnitsBody, p: P):
    write_scope(p, 'workloads:write')
    with session(write=True) as db:
        c = _contract(db, p, contract_id)
        if p.id != c.producer_member_id and p.role not in ('admin', 'operator', 'reviewer'):
            raise HTTPException(403, 'The provider or a reviewer grants a refund. Open a dispute to ask for one.')
        return _scoped(db, p, ledger.refund(db, p, contract_id, range(body.start, body.end), body.reason), detail=True)


@router.post('/contracts/{contract_id}/dispute')
def dispute(contract_id: str, body: UnitsBody, p: P):
    write_scope(p, 'workloads:write')
    with session(write=True) as db:
        _contract(db, p, contract_id)
        return _scoped(db, p, ledger.dispute(db, p, contract_id, range(body.start, body.end), body.reason), detail=True)


@router.post('/contracts/{contract_id}/resolve')
def resolve(contract_id: str, body: DecisionBody, p: P):
    """accept=true upholds the dispute and refunds the buyer; false dismisses it."""
    need(p, 'admin', 'operator', 'reviewer')
    with session(write=True) as db:
        return _scoped(db, p, ledger.resolve(db, p, contract_id, body.accept, body.note), detail=True)


@router.post('/contracts/{contract_id}/cancel')
def cancel(contract_id: str, p: P):
    write_scope(p, 'workloads:write')
    with session(write=True) as db:
        c = _contract(db, p, contract_id)
        if p.id not in (c.buyer_member_id, c.producer_member_id) and p.role != 'admin':
            raise HTTPException(403, 'Only a party to the contract or an administrator can cancel it.')
        return _scoped(db, p, ledger.cancel(db, p, contract_id), detail=True)


@router.post('/sandbox/fund')
def fund(body: FundBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        project = project_or_404(db, p, body.project_id)
        ledger.fund(db, p, project.id, body.credits * ledger.CREDIT, body.request_id)
        return ledger.balance(db, p.org_id, f'project:{project.id}')


@router.get('/sandbox')
def sandbox(p: P):
    """Balances of the caller's projects in the sandbox ledger, and whether the whole journal reconciles."""
    with session() as db:
        projects = orgtree.my_projects(db, p)
        check = ledger.reconcile(db, p.org_id)
        if p.role not in READ_ALL:
            check = {k: check[k] for k in ('ok', 'namespace', 'checked_at')}
        out = {'projects': [{'id': pr.id, 'name': pr.name, **ledger.balance(db, p.org_id, f'project:{pr.id}')} for pr in projects], 'reconcile': check,
               'states': [{'from': a, 'step': e, 'to': b} for (a, e), b in ledger.STATES.items()], 'units': ledger.UNITS, 'reasons': ledger.REASONS}
        mine = ledger.balance(db, p.org_id, f'producer:{p.id}')
        return {**out, 'earnings': mine if any(mine.values()) else None}


@router.get('/compare')
def compare(p: P):
    """Old and new billing rules on the archived 21-job field register, plus the grouping experiment (T02)."""
    register = json.loads(REGISTER.read_text(encoding='utf-8'))
    return {'register': {k: v for k, v in register.items() if k != 'jobs'}, 'jobs': register['jobs'], 'bills': ledger.compare(register['jobs']),
            'grouping': ledger.grouping()}


@router.get('/gate/{project_id}')
def gate(project_id: str, p: P):
    need(p, *READ_ALL)
    with session() as db:
        return ledger.readiness(db, p.org_id, project_or_404(db, p, project_id).id)


@router.post('/gate/approve')
def approve(body: ApprovalBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        return ledger.approve(db, p, body.role)


@router.post('/recover')
def recover(p: P):
    """Settle contracts whose job ended while the server was down. Safe to run at any time."""
    need(p, 'admin', 'operator')
    with session(write=True) as db:
        return {'closed': ledger.recover(db, p.org_id, _verification_report)}


@router.get('/energy')
def energy(p: P, since: float = 0):
    """One physical board total per GPU: windows that overlap on a shared card are counted once."""
    need(p, *READ_ALL)
    with session() as db:
        return metering.board_energy(db, p.org_id, since)


@router.get('/providers')
def providers(p: P):
    """People who own machines here, for choosing the other side of a sandbox contract."""
    with session() as db:
        ids = set(db.scalars(select(Node.owner_member_id).where(Node.org_id == p.org_id, Node.owner_member_id.is_not(None))))
        return [{'id': m.id, 'username': m.username} for m in db.scalars(select(Member).where(Member.org_id == p.org_id).order_by(Member.username))
                if m.id in ids or m.role == 'producer']
