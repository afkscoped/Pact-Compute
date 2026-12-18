"""HTTP API v2 for the GPU allocation platform: /api/v2/...

Authentication: the console's session cookie, or `Authorization: Bearer pact_<prefix>_<secret>` (personal API token
with scopes, used by the `pact` CLI). Node agents authenticate with `Authorization: Bearer node_<secret>` on
/api/v2/agent/*. Roles: admin (everything), operator (fleet, monitoring, nodes), auditor (read everything),
consumer/researcher/submitter (their projects), producer (their nodes and earnings). Project leads manage their
project's members and request grants.
"""
import asyncio
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select

from ..config import COOKIE_SECURE, SESSION_SECONDS
from ..db import LedgerEntry, Member, session
from ..security import COOKIE
from . import (agreements, allocation, audit_chain, builder, catalog, cyclelog, fairshare, feed, identity, inventory, kai_demo, logs,
               metering, monitoring, orgtree, reputation_explain, settings, shield, verification, why)
from .identity import AuthError, Principal
from .models import (Agreement, Budget, Challenge, Department, Dispute, Gpu, Grant, MeterInterval, Node, Offer, PlatformRule, Project, Receipt,
                     TelemetrySample, Workload)
from .workloads import TEMPLATES, catalogue as template_catalogue

router = APIRouter(prefix='/api/v2', tags=['platform'])
ERRORS = (AuthError, orgtree.OrgError, allocation.AllocationError, inventory.InventoryError, metering.BudgetError, builder.BuildError)
READ_ALL = ('admin', 'operator', 'auditor')


def error_response(_request, error):
    body = {'detail': getattr(error, 'message', str(error)), 'code': getattr(error, 'code', None)}
    details = getattr(error, 'details', None)
    if details:
        body['details'] = details
    return JSONResponse(body, status_code=getattr(error, 'status', 400))


def install(app):
    for kind in ERRORS:
        app.add_exception_handler(kind, error_response)
    app.add_exception_handler(shield.RuleError, lambda _r, e: JSONResponse({'detail': str(e), 'code': 'rule'}, status_code=400))
    from . import api_files, api_lab, api_work, inputs, work_ledger
    app.add_exception_handler(work_ledger.LedgerError, error_response)
    app.add_exception_handler(inputs.InputError, error_response)
    app.include_router(router)
    app.include_router(api_work.router)
    app.include_router(api_files.router)
    app.include_router(api_lab.router)


# ---------------------------------------------------------------- authentication

def _bearer(authorization):
    if authorization and authorization.lower().startswith('bearer '):
        return authorization[7:].strip()
    return None


def principal(request: Request, authorization: Annotated[str | None, Header()] = None,
              raw: Annotated[str | None, Cookie(alias=COOKIE)] = None) -> Principal:
    token = _bearer(authorization)
    with session(write=True) as db:
        p = identity.token_principal(db, token, request.client.host if request.client else None) if token and token.startswith('pact_') else None
        if p is None and raw:
            p = identity.session_principal(db, raw)
    if p is None:
        raise HTTPException(401, 'Sign in, or pass an API token: Authorization: Bearer pact_...')
    return p


P = Annotated[Principal, Depends(principal)]


def need(p: Principal, *roles, scope=None):
    if roles and p.role not in roles:
        raise HTTPException(403, f'This needs one of these roles: {", ".join(roles)}.')
    if scope and not p.can(scope):
        raise HTTPException(403, f'This API token lacks the "{scope}" scope.')


def write_scope(p, scope):
    """For routes where project membership decides (jobs, grant requests, project members)."""
    if p.role == 'auditor':
        raise HTTPException(403, 'Auditor accounts are read-only, also in projects they belong to.')
    if not p.can(scope):
        raise HTTPException(403, f'This API token lacks the "{scope}" scope.')


def project_or_404(db, p, project_id, manage=False, member=False):
    project = db.get(Project, project_id) or db.scalar(select(Project).where(Project.org_id == p.org_id, Project.slug == project_id))
    if not project or project.org_id != p.org_id:
        raise HTTPException(404, 'Project not found.')
    if manage and not orgtree.can_manage_project(db, p, project):
        raise HTTPException(403, 'Only the project lead, department admin or an administrator can do this.')
    if member and p.role not in READ_ALL and orgtree.membership(db, p.id, project.id) is None:
        raise HTTPException(403, 'You are not a member of this project.')
    return project


def workload_or_404(db, p, workload_id):
    w = db.get(Workload, workload_id)
    if not w or w.org_id != p.org_id:
        raise HTTPException(404, 'Workload not found.')
    if p.role not in READ_ALL and w.member_id != p.id and orgtree.membership(db, p.id, w.project_id) is None:
        raise HTTPException(404, 'Workload not found.')
    return w


def set_cookie(response, token):
    response.set_cookie(COOKIE, token, httponly=True, samesite='strict', secure=COOKIE_SECURE, max_age=SESSION_SECONDS)


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)
    code: str | None = Field(default=None, max_length=20)


@router.post('/auth/login')
def login(body: LoginBody, request: Request, response: Response):
    failure = None
    with session(write=True) as db:
        try:
            token, member = identity.login(db, body.username, body.password, body.code, request.client.host if request.client else None,
                                           request.headers.get('user-agent'))
            me = identity.user_summary(db, member)
        except AuthError as error:
            failure = error  # commit the failure counter and auth event, then report
    if failure:
        raise failure
    set_cookie(response, token)
    return me


@router.post('/auth/logout')
def logout(response: Response, raw: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    if raw:
        with session(write=True) as db:
            identity.logout(db, raw)
    response.delete_cookie(COOKIE)
    return {'status': 'signed_out'}


@router.get('/me')
def me(p: P):
    with session() as db:
        member = db.get(Member, p.id)
        projects = [{'id': pr.id, 'slug': pr.slug, 'name': pr.name, 'role': orgtree.membership(db, p.id, pr.id)} for pr in orgtree.my_projects(db, p)]
        nodes = [inventory.node_view(db, n) for n in db.scalars(select(Node).where(Node.owner_member_id == p.id))]
        return {**identity.user_summary(db, member), 'via': p.via, 'scopes': list(p.scopes) or ['*'], 'mfa_session': p.mfa,
                'projects': projects, 'nodes': nodes}


class PasswordBody(BaseModel):
    current: str = Field(min_length=1, max_length=200)
    new: str = Field(min_length=12, max_length=200)


@router.post('/me/password')
def change_password(body: PasswordBody, p: P):
    with session(write=True) as db:
        identity.change_password(db, p, body.current, body.new)
    return {'status': 'changed'}


class CodeBody(BaseModel):
    code: str = Field(min_length=6, max_length=20)


@router.post('/me/mfa/begin')
def mfa_begin(p: P):
    with session(write=True) as db:
        return identity.mfa_begin(db, db.get(Member, p.id))


@router.post('/me/mfa/confirm')
def mfa_confirm(body: CodeBody, p: P):
    with session(write=True) as db:
        return identity.mfa_confirm(db, db.get(Member, p.id), body.code)


class TokenBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    scopes: list[str] = Field(default_factory=lambda: ['read'])
    days: int | None = Field(default=90, ge=1, le=366)


@router.get('/me/tokens')
def my_tokens(p: P):
    with session() as db:
        return identity.user_detail(db, p.org_id, p.id)['tokens']


@router.post('/me/tokens')
def new_token(body: TokenBody, p: P):
    if p.via == 'token':
        raise HTTPException(403, 'Create API tokens from a signed-in browser session.')
    with session(write=True) as db:
        return identity.create_token(db, p, body.name, body.scopes, body.days)


@router.delete('/me/tokens/{token_id}')
def drop_token(token_id: str, p: P):
    with session(write=True) as db:
        identity.revoke_token(db, p, token_id, p.id)
    return {'status': 'revoked'}


class SshBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    public_key: str = Field(min_length=20, max_length=4000)


@router.post('/me/ssh-keys')
def add_key(body: SshBody, p: P):
    with session(write=True) as db:
        return identity.add_ssh_key(db, p, body.name, body.public_key)


# ---------------------------------------------------------------- users (administration)

class UserBody(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    role: str = 'consumer'
    full_name: str = Field(default='', max_length=120)
    email: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    external_id: str | None = Field(default=None, max_length=80)
    department_id: str | None = None
    project_ids: list[str] = Field(default_factory=list)


@router.get('/users')
def users(p: P, q: str | None = None, status: str | None = None):
    need(p, 'admin', 'auditor', 'operator')
    with session() as db:
        return identity.directory(db, p.org_id, q, status)


@router.post('/users')
def create_user(body: UserBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        member, temporary = identity.create_user(db, p, body.username, body.role, body.full_name, body.email, body.department_id,
                                                 body.project_ids, external_id=body.external_id, phone=body.phone)
        return {**identity.user_summary(db, member), 'temporary_password': temporary}


class CsvBody(BaseModel):
    csv: str = Field(min_length=10, max_length=500_000)


@router.post('/users/import')
def import_users(body: CsvBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        return identity.import_csv(db, p, body.csv)


@router.get('/users/{member_id}')
def user_detail(member_id: str, p: P):
    if p.id != member_id:
        need(p, 'admin', 'auditor')
    with session() as db:
        return identity.user_detail(db, p.org_id, member_id)


class StatusBody(BaseModel):
    status: Literal['active', 'suspended', 'deactivated']
    reason: str = Field(default='', max_length=300)


@router.post('/users/{member_id}/status')
def user_status(member_id: str, body: StatusBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        identity.set_status(db, p, member_id, body.status, body.reason)
        return identity.user_summary(db, db.get(Member, member_id))


class RoleBody(BaseModel):
    role: str


@router.post('/users/{member_id}/role')
def user_role(member_id: str, body: RoleBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        identity.set_role(db, p, member_id, body.role)
        return identity.user_summary(db, db.get(Member, member_id))


@router.post('/users/{member_id}/reset-password')
def user_reset_password(member_id: str, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        return {'temporary_password': identity.reset_password(db, p, member_id)}


@router.post('/users/{member_id}/mfa-reset')
def user_mfa_reset(member_id: str, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        identity.mfa_reset(db, p, member_id)
    return {'status': 'reset'}


@router.post('/users/{member_id}/revoke-sessions')
def user_revoke_sessions(member_id: str, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        target = db.get(Member, member_id)
        if not target or target.org_id != p.org_id:
            raise HTTPException(404, 'User not found.')
        count = identity.revoke_sessions(db, member_id)
        audit_chain.append(db, p.org_id, p, 'user.revoke_sessions', 'member', member_id, count=count)
    return {'revoked': count}


@router.delete('/users/{member_id}/tokens/{token_id}')
def user_revoke_token(member_id: str, token_id: str, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        identity.revoke_token(db, p, token_id, member_id)
        audit_chain.append(db, p.org_id, p, 'user.revoke_token', 'member', member_id, token_id=token_id)
    return {'status': 'revoked'}


# ---------------------------------------------------------------- organisation tree and quotas

def _usage(db, org_id):
    queues, _, running, _, _ = allocation.build_state(db, org_id, time.time())
    from .scheduler import usage
    return usage(queues, running)


@router.get('/org')
def org_tree(p: P):
    with session() as db:
        tree = orgtree.tree(db, p.org_id, _usage(db, p.org_id))
        if p.role not in READ_ALL:
            mine = {pr.id for pr in orgtree.my_projects(db, p)}
            for dept in tree:
                dept['projects'] = [pr for pr in dept['projects'] if pr['id'] in mine]
            tree = [d for d in tree if d['projects']]
        return tree


class DepartmentBody(BaseModel):
    slug: str
    name: str = Field(min_length=1, max_length=120)
    quota: float = -1
    limit: float = -1
    admin_member_id: str | None = None


@router.post('/departments')
def create_department(body: DepartmentBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        d = orgtree.create_department(db, p, body.slug, body.name, body.quota, body.limit, body.admin_member_id)
        return {'id': d.id, 'slug': d.slug}


class QuotaBody(BaseModel):
    quota: float | None = None
    limit: float | None = None
    weight: float | None = Field(default=None, ge=0, le=100)
    priority: int | None = Field(default=None, ge=0, le=1000)
    pool: str | None = None


@router.patch('/departments/{department_id}/quota')
def department_quota(department_id: str, body: QuotaBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        return orgtree.queue_view(orgtree.set_department_quota(db, p, department_id, body.quota if body.quota is not None else -1,
                                                               body.limit if body.limit is not None else -1))


class ProjectBody(BaseModel):
    department_id: str
    slug: str
    name: str = Field(min_length=1, max_length=120)
    quota: float = 0
    limit: float = -1
    weight: float = 1
    priority: int = 0
    lead_member_id: str | None = None
    pool: str | None = None
    trusted: bool = False


@router.post('/projects')
def create_project(body: ProjectBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        pr = orgtree.create_project(db, p, body.department_id, body.slug, body.name, body.quota, body.limit, body.weight, body.priority,
                                    body.lead_member_id, body.pool, body.trusted)
        return {'id': pr.id, 'slug': pr.slug}


@router.get('/projects')
def projects(p: P):
    with session() as db:
        usage = _usage(db, p.org_id)
        out = []
        for pr in orgtree.my_projects(db, p):
            proj = metering.projection(db, p.org_id, pr.id)
            out.append({'id': pr.id, 'slug': pr.slug, 'name': pr.name, 'role': orgtree.membership(db, p.id, pr.id),
                        'queue': orgtree.queue_view(orgtree.project_queue(db, pr.id), usage), 'credits': proj})
        return out


@router.patch('/projects/{project_id}/quota')
def project_quota(project_id: str, body: QuotaBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        project = project_or_404(db, p, project_id)
        return orgtree.queue_view(orgtree.set_quota(db, p, project.id, body.quota, body.limit, body.weight, body.priority, body.pool))


class MemberBody(BaseModel):
    username: str
    role: Literal['lead', 'member', 'viewer'] = 'member'


@router.post('/projects/{project_id}/members')
def add_project_member(project_id: str, body: MemberBody, p: P):
    write_scope(p, 'allocations:write')
    with session(write=True) as db:
        project = project_or_404(db, p, project_id, manage=True)
        member = db.scalar(select(Member).where(Member.username == body.username, Member.org_id == p.org_id))
        if not member:
            raise HTTPException(404, 'User not found.')
        if body.role == 'lead' and p.role != 'admin':
            raise HTTPException(403, 'Only administrators appoint project leads.')
        orgtree.add_member(db, p, project.id, member.id, body.role)
    return {'status': 'added'}


@router.delete('/projects/{project_id}/members/{member_id}')
def remove_project_member(project_id: str, member_id: str, p: P):
    write_scope(p, 'allocations:write')
    with session(write=True) as db:
        project = project_or_404(db, p, project_id, manage=True)
        orgtree.remove_member(db, p, project.id, member_id)
    return {'status': 'removed'}


# ---------------------------------------------------------------- grants (time-bound allocations)

class GrantBody(BaseModel):
    project_id: str
    pool: str
    profile: str = 'whole'
    count: int = Field(default=1, ge=1, le=64)
    starts_at: float | None = None
    hours: float = Field(gt=0, le=24 * 180)
    member: str | None = None
    preemptible: bool = False
    budget_cents: int | None = Field(default=None, ge=0)
    reason: str = Field(default='', max_length=300)


@router.get('/grants')
def grants(p: P, status: str | None = None):
    with session() as db:
        stmt = select(Grant).where(Grant.org_id == p.org_id).order_by(desc(Grant.starts_at))
        if status:
            stmt = stmt.where(Grant.status == status)
        rows = list(db.scalars(stmt.limit(500)))
        if p.role not in READ_ALL:
            mine = {pr.id for pr in orgtree.my_projects(db, p)}
            rows = [g for g in rows if g.project_id in mine]
        return [allocation.grant_view(db, g) for g in rows]


def _grant_args(db, p, body):
    project = project_or_404(db, p, body.project_id)
    member_id = None
    if body.member:
        member = db.scalar(select(Member).where(Member.username == body.member, Member.org_id == p.org_id))
        if not member:
            raise HTTPException(404, 'User not found.')
        member_id = member.id
    starts = body.starts_at or time.time()
    return project, member_id, starts, starts + body.hours * 3600


@router.post('/grants')
def create_grant(body: GrantBody, p: P):
    need(p, 'admin', scope='allocations:write')
    with session(write=True) as db:
        project, member_id, starts, ends = _grant_args(db, p, body)
        g = allocation.create_grant(db, p, project.id, body.pool, body.profile, body.count, starts, ends, member_id, body.preemptible,
                                    body.budget_cents, body.reason)
        return allocation.grant_view(db, g)


@router.post('/grants/request')
def request_grant(body: GrantBody, p: P):
    write_scope(p, 'allocations:write')
    with session(write=True) as db:
        project, member_id, starts, ends = _grant_args(db, p, body)
        if orgtree.membership(db, p.id, project.id) is None and p.role != 'admin':
            raise HTTPException(403, 'You can only request GPUs for your own projects.')
        g = allocation.create_grant(db, p, project.id, body.pool, body.profile, body.count, starts, ends, member_id or p.id, body.preemptible,
                                    body.budget_cents, body.reason, status='requested')
        return allocation.grant_view(db, g)


@router.post('/grants/{grant_id}/approve')
def approve_grant(grant_id: str, p: P):
    need(p, 'admin', scope='allocations:write')
    with session(write=True) as db:
        return allocation.grant_view(db, allocation.approve_grant(db, p, grant_id))


class ExtendBody(BaseModel):
    hours: float = Field(gt=0, le=24 * 30)


@router.post('/grants/{grant_id}/extend')
def extend_grant(grant_id: str, body: ExtendBody, p: P):
    need(p, 'admin', scope='allocations:write')
    with session(write=True) as db:
        return allocation.grant_view(db, allocation.extend_grant(db, p, grant_id, body.hours * 3600))


class ReasonBody(BaseModel):
    reason: str = Field(default='', max_length=300)


@router.post('/grants/{grant_id}/revoke')
def revoke_grant(grant_id: str, body: ReasonBody, p: P):
    need(p, 'admin', scope='allocations:write')
    with session(write=True) as db:
        return allocation.grant_view(db, allocation.revoke_grant(db, p, grant_id, body.reason))


# ---------------------------------------------------------------- workloads

@router.get('/templates')
def templates(_p: P):
    return template_catalogue()


class WorkloadBody(BaseModel):
    verify_on: str | None = Field(default=None, min_length=1, max_length=128)
    node_id: str | None = Field(default=None, min_length=1, max_length=128)
    project_id: str
    template: str
    name: str | None = Field(default=None, max_length=63)
    profile: str = 'whole'
    count: int = Field(default=1, ge=1, le=64)
    pool: str | None = None
    grant_id: str | None = None
    max_hours: float | None = Field(default=None, gt=0, le=24 * 14)
    params: dict = Field(default_factory=dict)
    kind: str | None = None
    preemptible: bool | None = None
    finish_within_hours: float | None = Field(default=None, gt=0, le=72)  # carbon-aware: may wait for a cleaner grid within this


class BatchBody(BaseModel):
    project_id: str
    pool: str = Field(min_length=1, max_length=40)
    mode: Literal['simulated', 'real'] = 'simulated'
    profile: Literal['whole', 'fraction-0.5'] = 'whole'
    workers: int = Field(default=2, ge=1, le=5)
    rows: int = Field(default=16, ge=1, le=128)
    request_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    digest: str | None = None


@router.post('/batch/preview')
def batch_preview(body: BatchBody, p: P):
    from .groups import distribute
    with session() as db:
        return distribute(db, p, project_or_404(db, p, body.project_id), body)


@router.post('/batch/submit')
def batch_submit(body: BatchBody, p: P):
    from .groups import distribute
    write_scope(p, 'workloads:write')
    with session(write=True) as db:
        project = project_or_404(db, p, body.project_id)
        db.scalar(select(Project).where(Project.id == project.id).with_for_update())
        return distribute(db, p, project, body, commit=True)


@router.post('/workloads')
def submit_workload(body: WorkloadBody, p: P):
    write_scope(p, 'workloads:write')
    with session(write=True) as db:
        project = project_or_404(db, p, body.project_id)
        w = allocation.submit(db, p, project.id, body.template, body.name, body.profile, body.count, body.pool, body.grant_id,
                              body.max_hours * 3600 if body.max_hours else None, body.params, body.kind, body.preemptible,
                              node_id=body.node_id, verify_on=body.verify_on,
                              finish_within_s=body.finish_within_hours * 3600 if body.finish_within_hours else None)
        return allocation.workload_view(db, w)


@router.post('/workloads/estimate')
def estimate_workload(body: WorkloadBody, p: P):
    """The request wizard's live quote: maximum hold, hourly rate, project credits left and a wait outlook. Writes nothing."""
    with session() as db:
        project = project_or_404(db, p, body.project_id)
        return allocation.estimate(db, p, project.id, body.template, body.profile, body.count, body.pool,
                                   body.max_hours * 3600 if body.max_hours else None, node_id=body.node_id, params=body.params)


@router.get('/workloads')
def list_workloads(p: P, status: str | None = None, project: str | None = None, mine: bool = False, limit: int = Query(200, le=1000)):
    with session() as db:
        stmt = select(Workload).where(Workload.org_id == p.org_id).order_by(desc(Workload.created_at))
        if status == 'active':
            stmt = stmt.where(Workload.status.in_(allocation.ACTIVE + ('pending', 'suspended')))
        elif status:
            stmt = stmt.where(Workload.status == status)
        if project:
            stmt = stmt.where(Workload.project_id == project_or_404(db, p, project).id)
        if mine:
            stmt = stmt.where(Workload.member_id == p.id)
        rows = list(db.scalars(stmt.limit(limit)))
        if p.role not in READ_ALL:
            allowed = {pr.id for pr in orgtree.my_projects(db, p)}
            rows = [w for w in rows if w.project_id in allowed or w.member_id == p.id]
        return [allocation.workload_view(db, w) for w in rows]


@router.get('/workloads/{workload_id}')
def get_workload(workload_id: str, p: P):
    with session() as db:
        return allocation.workload_view(db, workload_or_404(db, p, workload_id), detail=True)


@router.post('/workloads/{workload_id}/cancel')
def cancel_workload(workload_id: str, p: P):
    write_scope(p, 'workloads:write')
    with session(write=True) as db:
        workload_or_404(db, p, workload_id)
        return allocation.workload_view(db, allocation.cancel(db, p, workload_id))


@router.post('/workloads/{workload_id}/resume')
def resume_workload(workload_id: str, p: P):
    write_scope(p, 'workloads:write')
    with session(write=True) as db:
        workload_or_404(db, p, workload_id)
        return allocation.workload_view(db, allocation.resume(db, p, workload_id))


@router.get('/workloads/{workload_id}/logs')
def workload_logs(workload_id: str, p: P, lines: int = Query(200, le=2000)):
    with session() as db:
        workload_or_404(db, p, workload_id)
    return {'lines': logs.tail(workload_id, lines)}


@router.get('/workloads/{workload_id}/metrics')
def workload_metrics(workload_id: str, p: P, since: float = 0):
    with session() as db:
        w = workload_or_404(db, p, workload_id)
        series = {}
        for place in w.placement:
            # The ring buffer belongs to the device. Never borrow another job's time range.
            live = []
            if w.started_at is not None:
                begin = max(w.started_at, since or (time.time() - 600))
                end = w.finished_at if w.finished_at is not None else time.time()
                live = [{**m, 'at': t} for t, m in inventory.HUB.series(place['gpu_id'], begin) if t < end]
            series[place['gpu_id']] = live
        stored = [{'at': s.at, 'gpu_id': s.gpu_id, **s.metrics} for s in inventory.workload_samples(db, w.id, since)]
        intervals = [{'start': m.start, 'end': m.end, 'status': m.status, 'charged': m.charged, 'cost_millicents': m.cost_millicents,
                      'energy_j': m.energy_j, 'active_fraction': m.active_fraction}
                     for m in db.scalars(select(MeterInterval).where(MeterInterval.workload_id == w.id).order_by(MeterInterval.start))]
        return {'live': series, 'history': stored[-2000:], 'intervals': intervals[-2000:], 'progress': w.progress}


@router.get('/workloads/{workload_id}/verify')
def verify_workload(workload_id: str, p: P):
    """Everything an outside party needs to check that this workload's GPU time was real work: the receipt chain,
    challenges on its GPUs, telemetry consistency and fingerprint, interval statuses, and what was charged."""
    with session() as db:
        w = workload_or_404(db, p, workload_id)
        from . import shadow_journal as journal
        report = _verification_report(db, w)
        report['work_journal'] = journal.reconcile(journal.entries(db, w))
        report['work_quote'] = journal.quote(w, report)
        return report


@router.post('/workloads/{workload_id}/shadow')
def settle_shadow(workload_id: str, p: P, refund_through: int = Query(0, ge=0, le=100000)):
    from . import shadow_journal as journal
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        w = workload_or_404(db, p, workload_id)
        try:
            quote = None if refund_through else journal.quote(w, _verification_report(db, w))
            return journal.change(db, w, p.id, quote, refund_through)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc


def _verification_report(db, w):
    receipts = [{'seq': r.seq, 'payload': r.payload, 'prev_hash': r.prev_hash, 'hash': r.hash, 'signature': r.signature}
                for r in db.scalars(select(Receipt).where(Receipt.workload_id == w.id).order_by(Receipt.seq))]
    node_keys = {n.id: n.public_key for n in db.scalars(select(Node).where(Node.id.in_([pl['node_id'] for pl in w.placement] or ['-'])))}
    key = next(iter(node_keys.values()), None) if len(node_keys) == 1 else None
    chain = verification.verify_receipts(receipts, key, workload_id=w.id) if receipts else {'ok': None, 'detail': 'No progress receipts.'}
    if receipts and not key and chain.get('ok'):
        chain['ok'] = None
    gpu_ids = [pl['gpu_id'] for pl in w.placement]
    challenges = [{'id': c.id, 'gpu_id': c.gpu_id, 'status': c.status, 'size': c.size, 'deadline_ms': c.deadline_ms, 'issued_at': c.issued_at,
                   'detail': c.detail} for c in db.scalars(select(Challenge).where(
                      (Challenge.workload_id == w.id) | (Challenge.gpu_id.in_(gpu_ids or ['-']) & (Challenge.issued_at >= (w.admitted_at or w.created_at) - 60)
                                                         & (Challenge.issued_at <= (w.finished_at or time.time())))).order_by(Challenge.issued_at))]
    by_gpu = {}
    for s in inventory.workload_samples(db, w.id):
        by_gpu.setdefault(s.gpu_id, []).append({'at': s.at, **s.metrics})
    if not by_gpu and w.started_at:  # nothing persisted yet (or simulated telemetry, which is never stored): live buffer
        end = w.finished_at or time.time()
        for gid in gpu_ids:
            live = [{**m, 'at': at} for at, m in inventory.HUB.series(gid, w.started_at) if at <= end]
            if live:
                by_gpu[gid] = live
    specs = {gid: catalog.gpus().get(g.catalog_id) for gid in gpu_ids if (g := db.get(Gpu, gid))}
    processes = verification.process_check({gid: by_gpu.get(gid, []) for gid in gpu_ids}, w.id, w.fence, w.started_at, w.finished_at)
    physics = verification.physics_multi({gid: (rows, specs.get(gid)) for gid, rows in by_gpu.items()}, processes) \
        or {'status': 'unknown', 'findings': ['No telemetry yet.']}
    first = next(iter(by_gpu), None)
    fp = verification.fingerprint(by_gpu[first], w.kind, specs.get(first)) if first else {'status': 'unknown'}
    fingerprint_shared = processes['gpus'].get(first, {}).get('shared_gpu', False)
    statuses = dict(db.execute(select(MeterInterval.status, func.count()).where(MeterInterval.workload_id == w.id).group_by(MeterInterval.status)).all())
    verdict = 'verified'
    if chain.get('ok') is False or any(c['status'] == 'failed' for c in challenges):
        verdict = 'failed'
    elif processes['status'] == 'absent' or statuses.get('suspect') or physics['status'] == 'suspect' or (not fingerprint_shared and fp.get('status') == 'suspect'):
        verdict = 'suspect'
    elif w.provenance == 'simulated':
        verdict = 'simulated'  # twin capacity: modelled telemetry, nothing to prove
    elif not by_gpu or chain.get('ok') is not True:
        verdict = 'unverified'
    from .work_tariff import shadow
    return {'shadow': shadow(w, chain, statuses), 'workload': allocation.workload_view(db, w), 'verdict': verdict, 'provenance': w.provenance, 'node_public_keys': node_keys,
            'receipts': {'count': len(receipts), **chain, 'last': receipts[-1]['payload'] if receipts else None},
            'statement': metering.statement(db, w),
            'sample_count': sum(len(rows) for rows in by_gpu.values()),
            'challenges': challenges, 'physics': physics, 'fingerprint': fp, 'process': processes, 'intervals': statuses,
            'reexecution': w.verification.get('reexecution', {'status': 'not_sampled'}),
            'charged_cents': w.charged_cents, 'disputed_cents': w.disputed_cents,
            'gpus': [{'id': g.id, 'model': g.model, 'reputation': round(verification.reputation(g.rep_alpha, g.rep_beta), 3),
                      'passport': g.passport.get('check')} for g in (db.get(Gpu, i) for i in gpu_ids) if g]}


@router.get('/workloads/{workload_id}/batch-output')
def batch_output(workload_id: str, p: P):
    import hashlib
    from .shard_files import assemble
    with session() as db:
        w = workload_or_404(db, p, workload_id)
        if p.via != 'session' or (p.id != w.member_id and p.role != 'admin'):
            raise HTTPException(404, 'Workload not found.')
        try:
            output = assemble(db, w)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return Response(output, media_type='application/octet-stream', headers={
            'Content-Disposition': 'attachment; filename="embeddings.npy"',
            'Cache-Control': 'private, no-store', 'X-Content-SHA256': hashlib.sha256(output).hexdigest()})


@router.get('/workloads/{workload_id}/receipts')
def workload_receipts(workload_id: str, p: P):
    with session() as db:
        w = workload_or_404(db, p, workload_id)
        return [{'seq': r.seq, 'at': r.at, 'payload': r.payload, 'prev_hash': r.prev_hash, 'hash': r.hash, 'signature': r.signature}
                for r in db.scalars(select(Receipt).where(Receipt.workload_id == w.id).order_by(Receipt.seq))]


# ---------------------------------------------------------------- fleet, nodes, GPUs, slicing

@router.get('/catalog')
def gpu_catalog(_p: P):
    return {'gpus': list(catalog.gpus().values()), 'reference': catalog.REFERENCE_GPU,
            'mig': {gid: {name: {'compute': prof.compute, 'memory': prof.memory, 'units': round(prof.units, 4), 'max_count': prof.max_count,
                              'starts': list(prof.starts)} for name, prof in table.items()} for gid, table in catalog.MIG.items()}}


@router.get('/fleet')
def fleet(p: P):
    with session() as db:
        nodes = inventory.fleet(db, p.org_id)
        if p.role not in READ_ALL:
            for n in nodes:
                n['labels'] = {}
                n['owner_member_id'] = None
        running = {}
        for w in db.scalars(select(Workload).where(Workload.org_id == p.org_id, Workload.status.in_(allocation.ACTIVE))):
            for pl in w.placement:
                running.setdefault(pl['gpu_id'], []).append({'id': w.id, 'name': w.name, 'units': pl.get('units', 1), 'profile': pl.get('profile'),
                                                             'status': w.status})
        for n in nodes:
            for g in n['gpus']:
                g['workloads'] = running.get(g['id'], [])
        total = sum(len(n['gpus']) for n in nodes)
        used = sum(sum(x['units'] for x in g['workloads']) for n in nodes for g in n['gpus'])
        return {'nodes': nodes, 'summary': {'nodes': len(nodes), 'gpus': total, 'allocated_units': round(used, 3),
                                            'online': sum(1 for n in nodes if n['state'] == 'ready'),
                                            'real_gpus': sum(len(n['gpus']) for n in nodes if n['provenance'] == 'real'),
                                            'simulated_gpus': sum(len(n['gpus']) for n in nodes if n['provenance'] == 'simulated')}}


@router.get('/nodes/{node_id}')
def node_detail(node_id: str, p: P):
    with session() as db:
        node = db.get(Node, node_id)
        if not node or node.org_id != p.org_id or (p.role not in READ_ALL and node.owner_member_id != p.id):
            raise HTTPException(404, 'Node not found.')
        view = inventory.node_view(db, node)
        view['checks'] = [monitoring.check_view(c) for c in db.scalars(select(monitoring.Check).where(monitoring.Check.host == node.id))]
        view['workloads'] = [allocation.workload_view(db, w) for w in inventory.running_on(db, node.id)]
        view['earned_cents'] = int(db.scalar(select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.kind == 'payout', LedgerEntry.key.like(f'ppayout:%:{node.id}'))))
        return view


class EnrollmentBody(BaseModel):
    node_id: str = Field(min_length=3, max_length=63)
    name: str = Field(min_length=1, max_length=120)
    pool: str = Field(default='campus', min_length=1, max_length=40)
    owner: str | None = None
    site: str = Field(default='campus', max_length=40)
    max_temp_c: float | None = Field(default=None, ge=50, le=95)
    max_power_w: float | None = Field(default=None, ge=10, le=1000)


@router.post('/nodes/enrollments')
def create_enrollment(body: EnrollmentBody, p: P):
    need(p, 'admin', 'operator', scope='admin')
    with session(write=True) as db:
        owner_id = None
        if body.owner:
            owner = db.scalar(select(Member).where(Member.username == body.owner, Member.org_id == p.org_id))
            if not owner:
                raise HTTPException(404, 'Owner not found.')
            owner_id = owner.id
        limits = {k: v for k, v in {'max_temp_c': body.max_temp_c, 'max_power_w': body.max_power_w}.items() if v}
        node, token = inventory.create_enrollment(db, p, body.node_id, body.name, body.pool, owner_id, body.site, 'bridge', limits)
        return {'node_id': node.id, 'enrollment_token': token,
                'command': f'python -m pact.platform.agent enroll --server <server-url> --token {token}'}


class SimulatedBody(BaseModel):
    node_id: str = Field(min_length=3, max_length=63)
    pool: str = Field(default='twin', max_length=40)
    gpu: str = 'a100-80-pcie'
    count: int = Field(default=8, ge=1, le=16)
    sharing: Literal['whole', 'fraction', 'mig'] = 'whole'
    site: str = 'twin'


@router.post('/nodes/simulated')
def create_simulated(body: SimulatedBody, p: P):
    need(p, 'admin', 'operator', scope='admin')
    with session(write=True) as db:
        node = inventory.create_simulated_node(db, p, body.node_id, body.pool, body.gpu, body.count, body.site, body.sharing)
        return inventory.node_view(db, node)


@router.post('/nodes/{node_id}/challenge')
def challenge_node(node_id: str, p: P, gpu_index: int = 0):
    """On-demand proof-of-GPU challenge, answered by the node agent within its deadline (see `pact verify node`)."""
    need(p, 'admin', 'operator', 'auditor')
    with session(write=True) as db:
        node = db.get(Node, node_id)
        gpu = db.get(Gpu, f'{node_id}:{gpu_index}')
        if not node or node.org_id != p.org_id or not gpu:
            raise HTTPException(404, 'Node or GPU not found.')
        if node.kind == 'simulated':
            raise HTTPException(400, 'Simulated nodes cannot answer hardware challenges.')
        running = allocation._running_on_gpu(db, gpu.id)
        ch = allocation.issue_challenge(db, gpu, node, running.id if running else None)
        audit_chain.append(db, p.org_id, p, 'challenge.issue', 'gpu', gpu.id, challenge=ch.id)
        return {'id': ch.id, 'size': ch.size, 'deadline_ms': ch.deadline_ms, 'status': ch.status}


@router.get('/challenges/{challenge_id}')
def challenge_status(challenge_id: str, p: P):
    with session() as db:
        ch = db.get(Challenge, challenge_id)
        node = db.get(Node, ch.node_id) if ch else None
        if not ch or node.org_id != p.org_id:
            raise HTTPException(404, 'Challenge not found.')
        return {'id': ch.id, 'gpu_id': ch.gpu_id, 'status': ch.status, 'size': ch.size, 'deadline_ms': ch.deadline_ms, 'issued_at': ch.issued_at,
                'committed_at': ch.committed_at, 'rows': ch.rows, 'detail': ch.detail}


class LifecycleBody(BaseModel):
    target: Literal['ready', 'draining', 'maintenance', 'retired', 'burn-in']
    reason: str = Field(default='', max_length=300)


@router.post('/nodes/{node_id}/lifecycle')
def node_lifecycle(node_id: str, body: LifecycleBody, p: P):
    need(p, 'admin', 'operator', scope='admin')
    with session(write=True) as db:
        if body.target == 'draining':
            for w in inventory.running_on(db, node_id):
                allocation.stop(db, w, 'pending', f'Node {node_id} is being drained by {p.username}: {body.reason}'.strip(': '))
        return inventory.node_view(db, inventory.transition(db, p, node_id, body.target, body.reason))


class SharingBody(BaseModel):
    mode: Literal['whole', 'fraction', 'mig', 'timeslice']
    mig_layout: list[str] | None = None


@router.post('/gpus/{gpu_id}/sharing')
def gpu_sharing(gpu_id: str, body: SharingBody, p: P):
    need(p, 'admin', 'operator', scope='admin')
    with session(write=True) as db:
        return inventory.gpu_view(inventory.set_sharing(db, p, gpu_id, body.mode, body.mig_layout))


@router.get('/gpus/{gpu_id}/metrics')
def gpu_metrics(gpu_id: str, p: P, since: float = 0, stored: bool = False):
    with session() as db:
        gpu = db.get(Gpu, gpu_id)
        node = db.get(Node, gpu.node_id) if gpu else None
        if not gpu or node.org_id != p.org_id:
            raise HTTPException(404, 'GPU not found.')
        if stored:
            return inventory.history(db, gpu_id, since or time.time() - 86400)
    return [{'at': t, **m} for t, m in inventory.HUB.series(gpu_id, since or time.time() - 600)]


@router.get('/metrics', include_in_schema=False)
def prometheus(p: P):
    """Prometheus text exposition with DCGM-compatible metric names, so Grafana dashboards built for dcgm-exporter work."""
    need(p, *READ_ALL)
    from fastapi.responses import PlainTextResponse

    def value(v):  # text-format label escaping: backslash, double quote and newline
        return str(v).replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')
    families = {name: [] for name in inventory.DCGM.values()}  # each family's samples together, after its HELP and TYPE
    with session() as db:
        for node in db.scalars(select(Node).where(Node.org_id == p.org_id)):
            for gpu in db.scalars(select(Gpu).where(Gpu.node_id == node.id)):
                latest = inventory.HUB.latest(gpu.id)
                metrics = latest[1] if latest else gpu.last_metrics or {}
                labels = ','.join(f'{k}="{value(v)}"' for k, v in (('gpu', gpu.index), ('UUID', gpu.uuid or gpu.id), ('Hostname', node.id),
                                                                    ('modelName', gpu.model), ('provenance', node.provenance)))
                for key, name in inventory.DCGM.items():
                    if metrics.get(key) is not None:
                        families[name].append(f'{name}{{{labels}}} {metrics[key]}')
    lines = []
    for name, samples in families.items():
        if samples:
            kind, text = inventory.DCGM_HELP[name]
            lines += [f'# HELP {name} {text}', f'# TYPE {name} {kind}', *samples]
    return PlainTextResponse('\n'.join(lines) + '\n')


# ---------------------------------------------------------------- node agent protocol

def node_from(authorization):
    token = _bearer(authorization)
    if not token or not token.startswith('node_'):
        raise HTTPException(401, 'Node token required.')
    with session() as db:
        node = inventory.node_for_token(db, token)
        if not node:
            raise HTTPException(401, 'Unknown or retired node.')
        return node.id


class EnrollBody(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    inventory: dict
    public_key: str | None = Field(default=None, max_length=2000)
    agent_version: str | None = Field(default=None, max_length=32)


@router.post('/agent/enroll')
def agent_enroll(body: EnrollBody):
    with session(write=True) as db:
        node, token = inventory.enroll(db, body.token, body.inventory, body.public_key, body.agent_version)
        return {'node_id': node.id, 'node_token': token, 'pool': node.pool, 'heartbeat_seconds': 2}


class SyncBody(BaseModel):
    clock: float | None = None
    rtt_ms: float | None = None
    inventory: dict | None = None
    passport: list[dict] | None = None
    telemetry: list[dict] = Field(default_factory=list, max_length=600)
    checks: list[dict] = Field(default_factory=list, max_length=50)
    workloads: list[dict] = Field(default_factory=list, max_length=64)
    reclaimed: bool | None = None


@router.post('/agent/sync')
def agent_sync(body: SyncBody, authorization: Annotated[str | None, Header()] = None):
    node_id = node_from(authorization)
    payload = body.model_dump(exclude_none=True)
    with session(write=True) as db:
        return allocation.agent_sync(db, db.get(Node, node_id), payload)


class CommitBody(BaseModel):
    root: str = Field(min_length=64, max_length=64, pattern='^[0-9a-f]{64}$')


@router.post('/agent/challenges/{challenge_id}/commit')
def challenge_commit(challenge_id: str, body: CommitBody, authorization: Annotated[str | None, Header()] = None):
    node_id = node_from(authorization)
    with session(write=True) as db:
        return allocation.challenge_commit(db, db.get(Node, node_id), challenge_id, body.root)


class RevealBody(BaseModel):
    reveals: list[dict] = Field(max_length=64)


@router.post('/agent/challenges/{challenge_id}/reveal')
def challenge_reveal(challenge_id: str, body: RevealBody, authorization: Annotated[str | None, Header()] = None):
    node_id = node_from(authorization)
    with session() as db:
        ch = db.get(Challenge, challenge_id)
        if not ch or ch.node_id != node_id or ch.status != 'committed':
            raise HTTPException(404, 'No committed challenge with that id.')
        seed, size, root, rows = ch.seed, ch.size, ch.commitment, list(ch.rows)
    ok, detail = allocation.challenge_reveal_check(seed, size, root, rows, body.reveals)  # CPU work outside the write lock
    with session(write=True) as db:
        ch = allocation.challenge_finish(db, challenge_id, ok, detail)
        return {'status': ch.status, 'detail': ch.detail}


# ---------------------------------------------------------------- monitoring

@router.get('/why')
def explain_page(p: P, topic: Literal['fleet', 'workloads', 'workload', 'quotas', 'usage', 'health', 'people', 'mine'],
                 ref: str | None = Query(None, max_length=64)):
    """Plain-English, evidence-listed explanation of what a console page shows and why (rule-based, see platform/why.py)."""
    with session() as db:
        return why.explain(db, p, topic, ref)


@router.get('/monitoring')
def monitoring_overview(p: P):
    need(p, *READ_ALL)
    with session() as db:
        return monitoring.overview(db, p.org_id)


class AckBody(BaseModel):
    comment: str = Field(min_length=3, max_length=300)


@router.post('/monitoring/checks/{check_id}/ack')
def acknowledge(check_id: str, body: AckBody, p: P):
    need(p, 'admin', 'operator')
    with session(write=True) as db:
        row = monitoring.acknowledge(db, p, check_id, body.comment)
        if not row:
            raise HTTPException(404, 'No problem with that id to acknowledge.')
        return monitoring.check_view(row)


class DowntimeBody(BaseModel):
    host: str
    hours: float = Field(gt=0, le=24 * 14)
    starts_at: float | None = None
    comment: str = Field(min_length=3, max_length=300)


@router.post('/monitoring/downtime')
def downtime(body: DowntimeBody, p: P):
    need(p, 'admin', 'operator')
    with session(write=True) as db:
        node = db.get(Node, body.host)
        if not node or node.org_id != p.org_id:
            raise HTTPException(404, 'No node with that name.')
        start = body.starts_at or time.time()
        row = monitoring.schedule_downtime(db, p, body.host, start, start + body.hours * 3600, body.comment)
        return {'id': row.id, 'host': row.host, 'starts_at': row.starts_at, 'ends_at': row.ends_at}


# ---------------------------------------------------------------- credits, budgets, usage, disputes

@router.get('/credits/projects/{project_id}')
def project_credits(project_id: str, p: P):
    with session() as db:
        project = project_or_404(db, p, project_id, member=True)
        account = metering.project_wallet(db, p.org_id, project.id)
        entries = [{'at': e.created_at, 'kind': e.kind, 'amount': e.amount, 'held_delta': e.held_delta, 'note': e.note, 'ref_id': e.ref_id}
                   for e in db.scalars(select(LedgerEntry).where(LedgerEntry.wallet_id == account.id).order_by(desc(LedgerEntry.created_at)).limit(200))]
        budgets = [budget_view(b) for b in db.scalars(select(Budget).where(Budget.scope_type == 'project', Budget.scope_id == project.id))]
        return {'project': project.slug, **metering.projection(db, p.org_id, project.id), 'ledger': entries, 'budgets': budgets}


class FundBody(BaseModel):
    credits: float = Field(gt=-100000, le=100000)
    note: str = Field(default='', max_length=200)


@router.post('/credits/projects/{project_id}/fund')
def fund_project(project_id: str, body: FundBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        project = project_or_404(db, p, project_id)
        metering.fund_project(db, p, project.id, int(round(body.credits * 100)), body.note or None)
        return metering.projection(db, p.org_id, project.id)


def budget_view(b):
    return {'id': b.id, 'scope_type': b.scope_type, 'scope_id': b.scope_id, 'period': b.period, 'limit_cents': b.limit_cents,
            'burn_limit_cents_hour': b.burn_limit_cents_hour, 'max_concurrent_units': b.max_concurrent_units,
            'soft_thresholds': b.soft_thresholds, 'hard_action': b.hard_action, 'overdraft_cents': b.overdraft_cents}


class BudgetBody(BaseModel):
    scope_type: Literal['project', 'member']
    scope: str
    period: Literal['week', 'month', 'total'] = 'month'
    limit_credits: float = Field(ge=0, le=10_000_000)
    burn_limit_credits_hour: float | None = Field(default=None, ge=0)
    max_concurrent_gpus: float | None = Field(default=None, ge=0, le=1000)
    soft_thresholds: list[float] = Field(default_factory=lambda: list(metering.DEFAULT_THRESHOLDS))
    hard_action: Literal['suspend', 'block'] = 'suspend'
    overdraft_credits: float = Field(default=0, ge=0)


@router.get('/budgets')
def budgets(p: P):
    need(p, *READ_ALL)
    with session() as db:
        out = []
        for b in db.scalars(select(Budget).where(Budget.org_id == p.org_id)):
            out.append({**budget_view(b), **metering.budget_status(db, b)})
        return out


@router.post('/budgets')
def create_budget(body: BudgetBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        if body.scope_type == 'project':
            scope_id = project_or_404(db, p, body.scope).id
        else:
            member = db.scalar(select(Member).where(Member.username == body.scope, Member.org_id == p.org_id))
            if not member:
                raise HTTPException(404, 'User not found.')
            scope_id = member.id
        existing = db.scalar(select(Budget).where(Budget.org_id == p.org_id, Budget.scope_type == body.scope_type, Budget.scope_id == scope_id,
                                                  Budget.period == body.period))
        row = existing or Budget(org_id=p.org_id, scope_type=body.scope_type, scope_id=scope_id, period=body.period, limit_cents=0)
        row.limit_cents = int(body.limit_credits * 100)
        row.burn_limit_cents_hour = int(body.burn_limit_credits_hour * 100) if body.burn_limit_credits_hour is not None else None
        row.max_concurrent_units = body.max_concurrent_gpus
        row.soft_thresholds = sorted(t for t in body.soft_thresholds if 0 < t <= 1.5)
        row.hard_action, row.overdraft_cents = body.hard_action, int(body.overdraft_credits * 100)
        if not existing:
            db.add(row)
        db.flush()
        audit_chain.append(db, p.org_id, p, 'budget.set', body.scope_type, scope_id, **body.model_dump())
        return budget_view(row)


@router.delete('/budgets/{budget_id}')
def delete_budget(budget_id: str, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        row = db.get(Budget, budget_id)
        if not row or row.org_id != p.org_id:
            raise HTTPException(404, 'Budget not found.')
        db.delete(row)
        audit_chain.append(db, p.org_id, p, 'budget.delete', row.scope_type, row.scope_id)
    return {'status': 'deleted'}


@router.get('/usage')
def usage_report(p: P, days: float = Query(30, gt=0, le=366), group: Literal['project', 'member'] = 'project'):
    need(p, *READ_ALL)
    with session() as db:
        rows = metering.usage_report(db, p.org_id, time.time() - days * 86400, group)
        names = {pr.id: pr.slug for pr in db.scalars(select(Project).where(Project.org_id == p.org_id))} if group == 'project' else \
            {m.id: m.username for m in db.scalars(select(Member).where(Member.org_id == p.org_id))}
        for r in rows:
            r['name'] = names.get(r[group], r[group])
        return rows


@router.get('/disputes')
def disputes(p: P, status: str = 'open'):
    need(p, *READ_ALL)
    with session() as db:
        return [{'id': d.id, 'workload_id': d.workload_id, 'node_id': d.node_id, 'cents': d.cents, 'reason': d.reason, 'status': d.status,
                 'created_at': d.created_at, 'resolved_by': d.resolved_by}
                for d in db.scalars(select(Dispute).where(Dispute.org_id == p.org_id, Dispute.status == status).order_by(desc(Dispute.created_at)))]


class DisputeBody(BaseModel):
    decision: Literal['charge', 'waive']


@router.post('/disputes/{dispute_id}')
def resolve_dispute(dispute_id: str, body: DisputeBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        d = metering.resolve_dispute(db, p, dispute_id, body.decision)
        return {'id': d.id, 'status': d.status}


@router.get('/credits/reconcile')
def reconcile(p: P):
    need(p, 'admin', 'auditor')
    with session() as db:
        return metering.reconcile(db, p.org_id)


# ---------------------------------------------------------------- policy shield rules

def rule_view(r):
    return {'id': r.id, 'source': r.source, 'pattern': r.pattern, 'params': r.params, 'ltlf': r.ltlf, 'status': r.status,
            'created_by': r.created_by, 'created_at': r.created_at, 'blocked_count': r.blocked_count}


@router.get('/rules')
def rules(p: P):
    with session() as db:
        return {'rules': [rule_view(r) for r in db.scalars(select(PlatformRule).where(PlatformRule.org_id == p.org_id).order_by(PlatformRule.created_at))],
                'patterns': shield.catalogue()}


class RuleBody(BaseModel):
    source: str = Field(min_length=5, max_length=400)
    activate: bool = False


@router.post('/rules')
def create_rule(body: RuleBody, p: P):
    need(p, 'admin', scope='admin')
    rule = shield.compile_rule(body.source)
    with session(write=True) as db:
        row = PlatformRule(org_id=p.org_id, source=body.source, pattern=rule.pattern, params=rule.params, ltlf=rule.ltlf,
                           status='active' if body.activate else 'draft', created_by=p.username)
        db.add(row)
        db.flush()
        audit_chain.append(db, p.org_id, p, 'rule.create', 'rule', row.id, source=body.source, ltlf=rule.ltlf, status=row.status)
        return rule_view(row)


class RuleStatusBody(BaseModel):
    status: Literal['draft', 'active', 'disabled']


@router.post('/rules/{rule_id}/status')
def rule_status(rule_id: str, body: RuleStatusBody, p: P):
    need(p, 'admin', scope='admin')
    with session(write=True) as db:
        row = db.get(PlatformRule, rule_id)
        if not row or row.org_id != p.org_id:
            raise HTTPException(404, 'Rule not found.')
        row.status = body.status
        audit_chain.append(db, p.org_id, p, f'rule.{body.status}', 'rule', row.id)
        return rule_view(row)


class RuleCheckBody(BaseModel):
    action: dict


@router.post('/rules/check')
def rule_check(body: RuleCheckBody, p: P):
    """Dry run: would the active rules allow this admit/place action? Returns the counterexample if not."""
    with session() as db:
        return {'violation': shield.check(allocation.active_rules(db, p.org_id), body.action)}


class RuleExplainBody(BaseModel):
    sources: list[str] = Field(min_length=1, max_length=12)


@router.post('/rules/explain')
def rule_explain(body: RuleExplainBody, _p: P):
    """Read-only: each sentence -> matched pattern, LTLf formula and DFA, or the reason it is rejected (never guessed)."""
    from ..campus import dfa
    out = []
    for source in body.sources:
        source = source.strip()[:400]
        try:
            rule = shield.compile_rule(source)
        except shield.RuleError as error:
            out.append({'source': source, 'ok': False, 'error': str(error)})
            continue
        automaton = dfa.shield(rule.pattern, rule.params)
        out.append({'source': source, 'ok': True, 'pattern': rule.pattern, 'label': shield.PATTERNS[rule.pattern]['label'],
                    'params': rule.params, 'text': rule.text, 'ltlf_rule': rule.ltlf,
                    'automaton': dfa.public(automaton) if automaton else None, 'no_dfa': dfa.NO_DFA.get(rule.pattern)})
    return {'results': out}


# ---------------------------------------------------------------- scheduler internals, explained (KAI semantics)

SCHED_READ = ('admin', 'operator', 'auditor', 'researcher')


@router.get('/scheduler/queues')
def scheduler_queues(p: P):
    """Queue tree with quota, weight, limit, allocated, borrowed, pending and each queue's computed fair share."""
    need(p, *SCHED_READ)
    with session() as db:
        queues, gpus, running, pending, nodes = allocation.build_state(db, p.org_id, time.time())
        cfg = settings.get(db, p.org_id, 'cluster')
        kinds = {}
        for g in gpus:
            node = nodes.get(g.node_id)
            kinds[node.provenance if node else 'unknown'] = kinds.get(node.provenance if node else 'unknown', 0) + 1
        return {'tree': fairshare.tree(queues, gpus, running, pending), 'gpus_by_provenance': kinds,
                'strategy': cfg['strategy'], 'min_runtime_s': cfg['min_runtime_s'], 'backend': cfg['backend']}


@router.get('/scheduler/cycles')
def scheduler_cycles(p: P, limit: int = Query(30, ge=1, le=80)):
    """The embedded scheduler's recent cycles with every action and its reason (in memory; see cyclelog.py)."""
    need(p, *SCHED_READ)
    return {'cycles': cyclelog.recent(p.org_id, limit), 'kept': cyclelog.CAPACITY}


@router.get('/scheduler/demo')
def scheduler_demo(_p: P):
    """Preloaded borrow-then-reclaim scenario: three cycles of the real scheduler on 4 simulated GPUs. No data read."""
    return kai_demo.run()


# ---------------------------------------------------------------- GPU reputation and spot re-checks, explained

@router.get('/reputation')
def reputation_list(p: P):
    need(p, *SCHED_READ)
    with session() as db:
        base = settings.get(db, p.org_id, 'verification')['reexecution_base_rate']
        nodes = {n.id: n for n in db.scalars(select(Node).where(Node.org_id == p.org_id))}
        rows = []
        for g in db.scalars(select(Gpu).where(Gpu.node_id.in_(list(nodes)))) if nodes else []:
            f = reputation_explain.formula(g.rep_alpha, g.rep_beta, base)
            rows.append({'gpu': g.id, 'model': g.model, 'node': g.node_id, 'provenance': nodes[g.node_id].provenance, 'health': g.health,
                         'alpha': f['alpha'], 'beta': f['beta'], 'rep': f['rep'], 'p': f['p']})
        rows.sort(key=lambda r: (r['provenance'] != 'real', r['gpu']))
        return {'gpus': rows, 'base': base}


_SIMULATED = {}


@router.get('/reputation/simulated')
def reputation_simulated(_p: P):
    """Seeded honest vs cheating simulated GPU, with the platform's own update and sampling rules. No data read."""
    if 'default' not in _SIMULATED:
        _SIMULATED['default'] = reputation_explain.simulate()
    return _SIMULATED['default']


@router.get('/reputation/{gpu_id}')
def reputation_detail(gpu_id: str, p: P):
    need(p, *SCHED_READ)
    with session() as db:
        gpu = db.get(Gpu, gpu_id)
        node = db.get(Node, gpu.node_id) if gpu else None
        if not gpu or not node or node.org_id != p.org_id:
            raise HTTPException(404, 'GPU not found.')
        base = settings.get(db, p.org_id, 'verification')['reexecution_base_rate']
        return reputation_explain.live(db, gpu, node, base)


# ---------------------------------------------------------------- contract-grounded agreements (producers offer, projects agree)

class OfferBody(BaseModel):
    pool: str = Field(min_length=1, max_length=40)
    profile: str = Field(default='whole', max_length=24)
    max_count: int = Field(default=1, ge=1, le=64)
    rate_credits_hour: float = Field(gt=0, le=100_000)
    hours: float = Field(gt=0, le=24 * 180)
    starts_at: float | None = None
    terms: str = Field(default='', max_length=400)


@router.get('/offers')
def offers(p: P, status: str | None = None):
    with session() as db:
        stmt = select(Offer).where(Offer.org_id == p.org_id).order_by(desc(Offer.created_at))
        if status:
            stmt = stmt.where(Offer.status == status)
        return [agreements.offer_view(db, o) for o in db.scalars(stmt.limit(500))]


@router.post('/offers')
def publish_offer(body: OfferBody, p: P):
    need(p, 'admin', 'producer', scope='allocations:write')
    with session(write=True) as db:
        offer = agreements.create_offer(db, p, body.pool, body.profile, body.max_count, round(body.rate_credits_hour * 100), body.hours,
                                        body.starts_at, body.terms)
        return agreements.offer_view(db, offer)


class PriceBody(BaseModel):
    rate_credits_hour: float = Field(gt=0, le=100_000)


@router.post('/offers/{offer_id}/price')
def reprice_offer(offer_id: str, body: PriceBody, p: P):
    need(p, 'admin', 'producer', scope='allocations:write')
    with session(write=True) as db:
        return agreements.offer_view(db, agreements.reprice(db, p, offer_id, round(body.rate_credits_hour * 100)))


@router.post('/offers/{offer_id}/withdraw')
def withdraw_offer(offer_id: str, p: P):
    need(p, 'admin', 'producer', scope='allocations:write')
    with session(write=True) as db:
        return agreements.offer_view(db, agreements.withdraw(db, p, offer_id))


@router.get('/offers/pricing-audit')
def pricing_audit(p: P, days: float = Query(30, gt=0, le=365)):
    """Each producer's learned pricing automaton per pool, with the undercut-response test of the Phase-1 auditor."""
    need(p, *READ_ALL)
    with session() as db:
        return {'producers': agreements.pricing_audit(db, p.org_id, time.time() - days * 86400)}


class AgreementBody(BaseModel):
    offer_id: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=5, max_length=4000)
    hours: float = Field(gt=0, le=24 * 180)
    starts_at: float | None = None
    count: int = Field(default=1, ge=1, le=64)  # used when the text has no GPU-count clause
    project_id: str | None = Field(default=None, max_length=80)  # checks a project's own overlapping agreements


class ProposeBody(AgreementBody):
    project_id: str = Field(min_length=1, max_length=80)


@router.post('/agreements/compile')
def compile_agreement(body: AgreementBody, p: P):
    """Dry run: the compiled clauses with their source spans, the sentences that did not compile, and the checks
    against the offer. Nothing is written."""
    with session() as db:
        return agreements.preview(db, p, body.offer_id, body.text, body.hours, body.starts_at, body.count, project_id=body.project_id)


@router.get('/agreements')
def list_agreements(p: P, state: str | None = None):
    with session(write=True) as db:
        stmt = select(Agreement).where(Agreement.org_id == p.org_id).order_by(desc(Agreement.created_at))
        if state:
            stmt = stmt.where(Agreement.state == state)
        rows = list(db.scalars(stmt.limit(500)))
        if p.role not in READ_ALL:
            mine = {pr.id for pr in orgtree.my_projects(db, p)}
            rows = [a for a in rows if a.project_id in mine or p.id in (a.producer_member_id, a.consumer_member_id)]
        return [agreements.agreement_view(db, agreements.refresh(db, a)) for a in rows]


@router.post('/agreements')
def propose_agreement(body: ProposeBody, p: P):
    write_scope(p, 'allocations:write')
    with session(write=True) as db:
        project = project_or_404(db, p, body.project_id)
        a = agreements.propose(db, p, body.offer_id, project.id, body.text, body.hours, body.starts_at, body.count)
        return agreements.agreement_view(db, a, detail=True)


@router.get('/agreements/{agreement_id}')
def agreement_detail(agreement_id: str, p: P):
    with session(write=True) as db:
        a = agreements.refresh(db, agreements.agreement_or_404(db, p, agreement_id))
        return agreements.agreement_view(db, a, detail=True)


@router.get('/agreements/{agreement_id}/audit')
def agreement_audit(agreement_id: str, p: P):
    """Clause-level compliance of what ran on the agreement's grant, explained in the agreement's own sentences."""
    with session(write=True) as db:
        a = agreements.refresh(db, agreements.agreement_or_404(db, p, agreement_id))
        return a.findings if a.state in agreements.FINAL and a.findings else agreements.audit(db, a)


@router.post('/agreements/{agreement_id}/accept')
def accept_agreement(agreement_id: str, p: P):
    need(p, 'admin', 'producer', scope='allocations:write')
    with session(write=True) as db:
        return agreements.agreement_view(db, agreements.accept(db, p, agreement_id), detail=True)


@router.post('/agreements/{agreement_id}/decline')
def decline_agreement(agreement_id: str, body: ReasonBody, p: P):
    need(p, 'admin', 'producer', scope='allocations:write')
    with session(write=True) as db:
        return agreements.agreement_view(db, agreements.decline(db, p, agreement_id, body.reason), detail=True)


@router.post('/agreements/{agreement_id}/cancel')
def cancel_agreement(agreement_id: str, body: ReasonBody, p: P):
    write_scope(p, 'allocations:write')
    with session(write=True) as db:
        return agreements.agreement_view(db, agreements.cancel(db, p, agreement_id, body.reason), detail=True)


# ---------------------------------------------------------------- audit, settings, controller

@router.get('/audit')
def audit(p: P, limit: int = Query(200, le=2000), target_type: str | None = None, target_id: str | None = None):
    need(p, 'admin', 'auditor')
    with session() as db:
        return audit_chain.recent(db, p.org_id, limit, target_type, target_id)


@router.get('/audit/verify')
def audit_verify(p: P):
    need(p, 'admin', 'auditor')
    with session() as db:
        return audit_chain.verify(db)


@router.get('/settings')
def get_settings(p: P):
    need(p, *READ_ALL)
    with session() as db:
        return {key: settings.get(db, p.org_id, key) for key in settings.DEFAULTS}


@router.put('/settings/{key}')
def put_settings(key: str, body: dict, p: P):
    need(p, 'admin', scope='admin')
    if key not in settings.DEFAULTS:
        raise HTTPException(404, 'Unknown settings group.')
    if key == 'work_billing' and 'approvals' in body:
        raise HTTPException(400, 'Approvals are recorded one person at a time under Billing, not through settings.')
    with session(write=True) as db:
        return settings.put(db, p, key, body)


@router.post('/controller/tick')
def controller_tick(p: P):
    need(p, 'admin', 'operator')
    from . import controller
    return controller.run_once(p.org_id)


@router.get('/controller/status')
def controller_status(p: P):
    need(p, *READ_ALL)
    from . import controller
    with session() as db:
        pending = db.scalar(select(func.count()).select_from(Workload).where(Workload.org_id == p.org_id, Workload.status == 'pending'))
        active = db.scalar(select(func.count()).select_from(Workload).where(Workload.org_id == p.org_id, Workload.status.in_(allocation.ACTIVE)))
        cluster = settings.get(db, p.org_id, 'cluster')
    return {**controller.STATUS, 'pending': pending, 'active': active, 'backend': cluster['backend'], 'strategy': cluster['strategy']}


@router.get('/departments')
def departments(p: P):
    with session() as db:
        return [{'id': d.id, 'slug': d.slug, 'name': d.name} for d in db.scalars(select(Department).where(Department.org_id == p.org_id))]


@router.get('/telemetry/{gpu_id}/stored')
def stored_telemetry(gpu_id: str, p: P, hours: float = Query(24, gt=0, le=24 * 31)):
    need(p, *READ_ALL)
    with session() as db:
        gpu = db.get(Gpu, gpu_id)
        node = db.get(Node, gpu.node_id) if gpu else None
        if not node or node.org_id != p.org_id:
            raise HTTPException(404, 'GPU not found.')
        rows = db.scalars(select(TelemetrySample).where(TelemetrySample.gpu_id == gpu_id, TelemetrySample.at >= time.time() - hours * 3600)
                          .order_by(TelemetrySample.at))
        return [{'at': r.at, 'workload_id': r.workload_id, **r.metrics} for r in rows]


# ---------------------------------------------------------------- Kubernetes (KAI Scheduler) integration

@router.post('/k8s/admission/{key}', include_in_schema=False)
def k8s_admission(key: str, review: dict):
    """Validating admission webhook called by the Kubernetes API server (TLS terminated by the ingress/service). The API
    server cannot send our bearer tokens, so the webhook URL carries a secret path segment (PACT_K8S_WEBHOOK_KEY);
    without it configured the endpoint does not exist."""
    import hmac
    import os
    expected = os.getenv('PACT_K8S_WEBHOOK_KEY') or ''
    if len(expected) < 24 or not hmac.compare_digest(key.encode(), expected.encode()):
        raise HTTPException(404, 'Not found.')
    from .k8s import backend as kube_backend
    with session(write=True) as db:
        return kube_backend.admission(db, review)


@router.get('/k8s/manifests')
def k8s_manifests(p: P, server_url: str | None = None):
    """Everything to apply on a cluster for the current organisation, as YAML: priority classes, namespaces, network
    policies, quotas, the KAI queue tree, KWOK nodes for simulated pools, fake-gpu-operator values and the webhook."""
    need(p, 'admin', 'operator')
    from fastapi.responses import PlainTextResponse
    from .k8s import backend as kube_backend
    from .k8s import manifests as m
    with session() as db:
        cfg = settings.get(db, p.org_id, 'cluster')
        docs = kube_backend.queue_docs(db, p.org_id, cfg.get('namespace_prefix') or 'pact-', active_only=True)
        pools = {}
        for n in db.scalars(select(Node).where(Node.org_id == p.org_id, Node.kind == 'simulated')):
            gpus = list(db.scalars(select(Gpu).where(Gpu.node_id == n.id).order_by(Gpu.index)))
            docs.append(m.kwok_node(n, gpus))
            if gpus:
                pools[m.shape_pool(gpus)] = (gpus[0].catalog_id, len(gpus))
        if server_url:
            docs.append(m.admission_webhook(server_url))
        text = m.to_yaml(docs)
        if pools:
            import yaml
            text += '\n# fake-gpu-operator values (helm upgrade -i gpu-operator ... -f values.yaml):\n# ' + \
                yaml.safe_dump(m.fake_gpu_operator_values(pools), sort_keys=False).replace('\n', '\n# ')
    return PlainTextResponse(text, media_type='application/yaml')


@router.get('/k8s/fake-gpu-values')
def k8s_fake_gpu_values(p: P):
    """Helm values for run-ai/fake-gpu-operator matching the simulated nodes the platform will create as KWOK nodes:
    one operator pool per node shape. Re-run `helm upgrade` with these after adding a node of a new shape."""
    need(p, 'admin', 'operator')
    import yaml
    from fastapi.responses import PlainTextResponse
    from .k8s import manifests as m
    with session() as db:
        shapes = {'pact-a100-80-pcie-x8': ('a100-80-pcie', 8)}  # a default so a fresh cluster has one GPU shape
        for n in db.scalars(select(Node).where(Node.org_id == p.org_id, Node.kind == 'simulated')):
            gpus = list(db.scalars(select(Gpu).where(Gpu.node_id == n.id).order_by(Gpu.index)))
            if gpus:
                shapes[m.shape_pool(gpus)] = (gpus[0].catalog_id, len(gpus))
    return PlainTextResponse(yaml.safe_dump(m.fake_gpu_operator_values(shapes), sort_keys=False), media_type='application/yaml')


class LayoutItem(BaseModel):
    gpu_id: str = Field(min_length=1, max_length=80)
    mode: Literal['whole', 'fraction', 'mig']
    mig_layout: list[str] | None = Field(default=None, max_length=7)


class QuotaItem(BaseModel):
    project_id: str
    quota: float = Field(ge=-1, le=100_000, allow_inf_nan=False)
    limit: float = Field(ge=-1, le=100_000, allow_inf_nan=False)
    weight: float = Field(ge=0, le=100, allow_inf_nan=False)


class BuildBody(BaseModel):
    node_ids: list[str] = Field(min_length=1, max_length=500)
    pool: str = Field(min_length=1, max_length=40)
    kubernetes: bool | None = None  # None leaves it as it is
    gpus: list[LayoutItem] = Field(default_factory=list, max_length=4000)
    quotas: list[QuotaItem] = Field(default_factory=list, max_length=500)
    dry_run: bool = True
    preview: str | None = Field(default=None, max_length=64)


@router.post('/cluster/build')
def cluster_build(body: BuildBody, p: P):
    """Cluster builder: nodes -> pool -> GPU layout -> project quotas, all or nothing. `dry_run` returns the changes,
    warnings and Kubernetes YAML and saves nothing; applying needs the `preview` value of that answer."""
    need(p, 'admin', 'operator', scope='admin')
    if not body.dry_run and not body.preview:
        raise HTTPException(400, 'Preview the changes first: applying needs the preview value.')
    plan = body.model_dump(exclude={'dry_run', 'preview'})
    with session(write=True) as db:
        result = builder.build(db, p, plan, None if body.dry_run else body.preview)
        if body.dry_run:
            db.rollback()
        return {**result, 'applied': not body.dry_run}


@router.get('/k8s/status')
def k8s_status(p: P):
    need(p, *READ_ALL)
    from .k8s import backend as kube_backend
    from .k8s.kube import KubeError
    with session() as db:
        cfg = settings.get(db, p.org_id, 'cluster')
        client = kube_backend.client_for(db, p.org_id)
        synced = kube_backend.sync_view(db, p.org_id)
    mode = 'kubernetes' if cfg['backend'] == 'kubernetes' else 'hybrid' if cfg.get('kubernetes_pools') else 'embedded'
    out = {**kube_backend.STATUS, **synced, 'backend': cfg['backend'], 'mode': mode, 'kubernetes_pools': cfg.get('kubernetes_pools') or [],
           'kubectl': client.available()}
    if client.available():
        try:
            out['server_version'] = client.version().get('serverVersion', {}).get('gitVersion')
        except KubeError as error:
            out['cluster_error'] = str(error)[:200]
    return out


# ---------------------------------------------------------------- Digital twin (what-if simulation)

class TwinIn(BaseModel):
    base: dict = Field(default_factory=dict)
    variants: list[dict] = Field(default_factory=list)
    fleet: bool = False  # simulate on the organisation's current inventory instead of a trace sample


@router.post('/twin/runs', status_code=202)
def twin_start(body: TwinIn, p: P):
    need(p, 'admin', 'operator', scope='admin')
    from .twin import service as twin
    fleet = None
    with session(write=True) as db:
        if body.fleet:
            fleet = twin.fleet_from_db(db, p.org_id)
            if not fleet:
                raise HTTPException(409, 'The fleet has no ready GPUs with a known model to simulate.')
        try:
            doc = twin.start(p.org_id, p.username, body.base, body.variants, fleet)
        except twin.TwinError as error:
            raise HTTPException(400, str(error))
        audit_chain.append(db, p.org_id, p, 'twin.run', 'twin', doc['id'], base=doc['base'], variants=doc['variants'], fleet=body.fleet)
    return doc


TWIN_READ = READ_ALL + ('researcher',)  # researchers study scheduling policy in the twin and its 3D replay


@router.get('/twin/runs')
def twin_list(p: P):
    need(p, *TWIN_READ)
    from .twin import service as twin
    return twin.listing(p.org_id)


@router.get('/twin/runs/{run_id}')
def twin_get(run_id: str, p: P):
    need(p, *TWIN_READ)
    from .twin import service as twin
    try:
        doc = twin.get(p.org_id, run_id)
    except twin.TwinError as error:
        raise HTTPException(400, str(error))
    if not doc:
        raise HTTPException(404, 'No such twin run.')
    return doc


@router.get('/twin/runs/{run_id}/timeline')
def twin_timeline(run_id: str, p: P, result: int = Query(0, ge=0, le=6)):
    """Every arrival, start, finish, preemption and GPU outage of one result, for the 3D replay (simulated)."""
    need(p, *TWIN_READ)
    from .twin import service as twin
    try:
        data = twin.timeline(p.org_id, run_id, result)
    except twin.TwinError as error:
        raise HTTPException(400, str(error))
    if not data:
        raise HTTPException(404, 'No replay for this result: the run is unknown, still running, or older than replay recording.')
    return data


@router.get('/twin/defaults')
def twin_defaults(p: P):
    need(p, *TWIN_READ)
    from dataclasses import asdict

    from .twin import engine, service as twin
    return {'config': asdict(engine.TwinConfig()), 'limits': twin.LIMITS,
            'traces': {'openb': 'Alibaba GPU-sharing trace (ATC 2023), replayed in creation order on a node sample',
                       'synthetic': 'Poisson arrivals with a diurnal cycle and heavy-tailed durations (illustrative)'}}


# ---------------------------------------------------------------- Live feed (Server-Sent Events)

@router.get('/stream')
async def live_stream(request: Request, authorization: Annotated[str | None, Header()] = None,
                      raw: Annotated[str | None, Cookie(alias=COOKIE)] = None, last_event_id: Annotated[str | None, Header()] = None):
    """Notices of workload events, alerts and metering lines the caller may see, plus a telemetry tick every few seconds.
    Read-only: the session or token is checked without a write and re-checked on every poll (see platform/feed.py)."""
    bearer = _bearer(authorization)

    def start():
        with session() as db:
            p = feed.authenticate(db, raw, bearer)
            newest = db.scalar(select(func.max(feed.Event.seq))) or 0
        return p, newest
    p, newest = await run_in_threadpool(start)
    if p is None:
        raise HTTPException(401, 'Sign in, or pass an API token: Authorization: Bearer pact_...')
    slot = feed.acquire(p.id)
    if slot is None:
        raise HTTPException(429, f'At most {feed.MAX_STREAMS} live streams per person. Close another tab and try again.')
    cursor = min(int(last_event_id), newest) if last_event_id and last_event_id.isdecimal() and len(last_event_id) < 18 else newest

    def read(cursor, gaps):
        with session() as db:
            return feed.poll(db, p, cursor, gaps, raw, bearer)

    async def stream():
        position, gaps, last_tick = cursor, {}, 0.0
        try:
            yield 'retry: 3000\nevent: ready\ndata: {}\n\n'
            stop = time.monotonic() + feed.WINDOW
            while time.monotonic() < stop and not await request.is_disconnected():
                allowed, position, notices, more = await run_in_threadpool(read, position, gaps)
                if not allowed:
                    yield 'event: end\ndata: {"reason": "signed_out"}\n\n'
                    return
                for line in notices:
                    yield line
                now = time.monotonic()
                if now - last_tick >= feed.TELEMETRY_EVERY:
                    last_tick = now
                    yield f'event: telemetry\ndata: {{"at": {time.time():.3f}}}\n\n'
                elif not notices:
                    yield ': keepalive\n\n'
                if not more:  # draining a backlog (reconnect after a burst) does not wait between full pages
                    await asyncio.sleep(feed.PAUSE)
        finally:
            feed.release(p.id, slot)

    return StreamingResponse(stream(), media_type='text/event-stream', headers={'X-Accel-Buffering': 'no', 'Cache-Control': 'no-store'})


# ---------------------------------------------------------------- Grid carbon

@router.get('/carbon')
def grid_carbon(_p: P):
    """GB grid carbon intensity now and for the next 24 h (public NESO data), labelled live, cached or recorded.
    No database session: a slow fetch must not hold one (the feed itself caps fetches and retries)."""
    from .. import carbon
    return carbon.gb_feed()


def _carbon_args(factor, pue):
    if factor not in ('gb', 'india'):
        raise HTTPException(400, 'factor must be gb or india.')
    if pue is not None and not 1.0 <= pue <= 3.0:
        raise HTTPException(400, 'PUE must be between 1.0 and 3.0.')


@router.get('/carbon/footprint')
def carbon_footprint(p: P, factor: str = 'gb', pue: float | None = None, limit: int = Query(60, le=300)):
    """The carbon estimation chain for the fleet: grid intensity timeline (24 h back, 24 h ahead) with job placements,
    each visible job's emissions and its "if run immediately" counterfactual, fleet totals and a preloaded what-if for a
    deferrable job. Scoped like the workload list."""
    from . import carbon_aware
    _carbon_args(factor, pue)
    with session() as db:
        rows = list(db.scalars(select(Workload).where(Workload.org_id == p.org_id).order_by(desc(Workload.created_at)).limit(limit)))
        if p.role not in READ_ALL:
            allowed = {pr.id for pr in orgtree.my_projects(db, p)}
            rows = [w for w in rows if w.project_id in allowed or w.member_id == p.id]
        return carbon_aware.fleet(db, rows, factor, pue)


@router.get('/carbon/receipts/{workload_id}')
def carbon_receipt(workload_id: str, p: P, factor: str = 'gb', pue: float | None = None):
    """One job's carbon receipt: energy x PUE x grid intensity per metered interval, the counterfactual and the
    deferral decision."""
    from . import carbon_aware
    _carbon_args(factor, pue)
    with session() as db:
        w = workload_or_404(db, p, workload_id)
        intervals = list(db.scalars(select(MeterInterval).where(MeterInterval.workload_id == w.id)))
        series, _, _ = carbon_aware.gb_series()
        return carbon_aware.receipt(intervals, w, factor, pue, series)


class CarbonPlanBody(BaseModel):
    template: str = 'resnet50-train'
    count: int = Field(default=1, ge=1, le=64)
    runtime_hours: float = Field(default=1.5, gt=0, le=72)
    finish_within_hours: float | None = Field(default=12.0, gt=0, le=72)
    factor: str = 'gb'
    pue: float | None = None


@router.post('/carbon/plan')
def carbon_plan(body: CarbonPlanBody, _p: P):
    """What-if: the deferral decision a job would get if submitted now. Writes nothing."""
    from . import carbon_aware
    _carbon_args(body.factor, body.pue)
    if body.template not in TEMPLATES:
        raise HTTPException(400, f'Unknown template {body.template}.')
    return carbon_aware.what_if(body.template, body.count, body.runtime_hours, body.finish_within_hours, body.factor, body.pue)


@router.get('/calibration')
def calibration_report(_p: P):
    """Why the simulated numbers are what they are: every fitted parameter with its source, the validation errors
    (fit on one GPU, predict the other) and the refitted fingerprint centroids. Same for every tenant."""
    from . import calibration
    cal = calibration.load()
    if not cal:
        raise HTTPException(404, 'No calibration.json: run scripts/fit_calibration.py.')
    return {**cal, 'tag': calibration.tag()}


# ---------------------------------------------------------------- Results registry

@router.get('/results/replay')
def replay_results(_p: P):
    from . import evidence
    return evidence.archive_series()


@router.get('/results/registry')
def results_registry(_p: P):
    """Every headline result with its source file, SHA-256, command, provenance and interval (pact.platform.evidence).
    Research results from committed files, the same for every tenant; no database session."""
    from . import evidence
    from .work_tariff import example
    from .slice_study import study
    result = {**evidence.registry(), 'tariff_example': example()}
    try:
        result['slicing'] = study()
    except (ValueError, OSError, KeyError, StopIteration):
        result['missing'] = [*result['missing'], {'source': 'slicing', 'reason': 'OpenB inputs missing or invalid'}]
    return result


# ---------------------------------------------------------------- Integrity scan

@router.get('/integrity')
def integrity_scan(p: P, days: float = Query(7.0, ge=0.1, le=90), only: str | None = None):
    """Cross-interval abuse detectors (hoarding, self-dealing, credit rings, separation of duties, challenge gaming, sybil GPUs)."""
    need(p, 'admin', 'auditor')
    from . import integrity
    with session() as db:
        return integrity.scan(db, p.org_id, days=days, only=set(only.split(',')) if only else None)


# ---------------------------------------------------------------- Live collusion watch (Lab)

class WatchBody(BaseModel):
    cast: Literal['collusive_pair', 'q_learning_pair', 'competitive'] = 'collusive_pair'
    seed: int = Field(default=1, ge=0, le=10_000)
    demand: Literal['synthetic', 'trace'] = 'synthetic'
    shield: bool = False


class WatchStep(BaseModel):
    hours: int = Field(default=1, ge=1, le=24)
    after: int = Field(default=0, ge=0, le=10_000)


class WatchControl(BaseModel):
    shield: bool | None = None
    producer: int | None = Field(default=None, ge=0, le=2)
    strategy: Literal['punisher', 'q_learning', 'competitive', 'follower', 'scarcity', 'fixed_premium'] | None = None
    after: int = Field(default=0, ge=0, le=10_000)


def _watch_view(p, key, entry, after):
    """Open an Integrity finding for any new alert (one audit entry each), then return the watch's state."""
    watch = entry['watch']
    if any(not a.get('finding') for a in watch.alerts):
        from . import collusion
        with session(write=True) as db:
            collusion.open_findings(db, p, key, watch)
    return {'id': key, **watch.view(after)}


@router.post('/collusion/watch')
def collusion_start(body: WatchBody, p: P):
    """Start a seeded market with the online collusion detector (simulated producers; see campus/live.py)."""
    from . import collusion
    try:
        key, watch = collusion.start(p, body.cast, body.seed, body.demand, body.shield)
    except (OSError, ValueError, KeyError) as failure:  # trace demand needs the verified Alibaba file
        raise HTTPException(503, f'Could not start the market: {failure}') from failure
    return {'id': key, **watch.view()}


def _watch_or_404(p, watch_id):
    from . import collusion
    try:
        return collusion.get(p, watch_id)
    except collusion.NotFound:
        raise HTTPException(404, 'Watch not found. It may have expired; start a new one.')


@router.post('/collusion/watch/{watch_id}/step')
def collusion_step(watch_id: str, body: WatchStep, p: P):
    entry = _watch_or_404(p, watch_id)
    with entry['lock']:
        entry['watch'].step(body.hours)
        return _watch_view(p, watch_id, entry, body.after)


@router.post('/collusion/watch/{watch_id}/control')
def collusion_control(watch_id: str, body: WatchControl, p: P):
    entry = _watch_or_404(p, watch_id)
    with entry['lock']:
        watch = entry['watch']
        if body.shield is not None and body.shield != watch.shield:
            watch.set_shield(body.shield)
        if body.producer is not None and body.strategy:
            if body.producer >= len(watch.kinds):
                raise HTTPException(422, 'No such producer.')
            watch.set_agent(body.producer, body.strategy)
        return _watch_view(p, watch_id, entry, body.after)


@router.get('/collusion/offers')
def collusion_offers(p: P, days: float = Query(30, gt=0, le=365)):
    """The real producers' offer prices per pool, oldest first, with the passive price-signalling audit."""
    need(p, *READ_ALL)
    from . import collusion
    with session() as db:
        return {'pools': collusion.offer_stream(db, p.org_id, time.time() - days * 86400)}


# ---------------------------------------------------------------- web command console (admins)

CONSOLE_REFUSED = {'login': 'You are already signed in here.', 'logout': 'Sign out with the name chip at the top right.',
                   'top': 'top refreshes forever; use fleet here, or run top in a terminal.',
                   'monitor': 'monitor runs until stopped; use fleet or jobs here.'}


class ConsoleBody(BaseModel):
    line: str = Field(min_length=1, max_length=500)


@router.post('/console')
def console_run(body: ConsoleBody, request: Request, p: P):
    """Run one `pact` command for a signed-in administrator and return its output. The command runs as a separate
    process with a 15-minute token of the administrator's own (revoked afterwards) against this server only: no shell,
    no --server, no login or follow modes. Each command line is recorded in the audit chain; the output is not."""
    import os
    import shlex
    import subprocess
    import sys
    import tempfile
    need(p, 'admin')
    if p.via != 'session':
        raise HTTPException(403, 'The command console is for the web console only; API tokens use the pact command line.')
    try:
        argv = shlex.split(body.line.strip())
    except ValueError as error:
        raise HTTPException(400, f'Could not read the command: {error}.')
    if argv and argv[0] == 'pact':
        argv = argv[1:]
    if not argv:
        return {'line': body.line, 'exit_code': 0, 'output': 'Type a command, for example: fleet'}
    if argv[0] in CONSOLE_REFUSED:
        raise HTTPException(400, CONSOLE_REFUSED[argv[0]])
    if any(a == '--server' or a.startswith('--server=') for a in argv):
        raise HTTPException(400, 'The console always talks to this server; --server is not allowed here.')
    if argv[0] == 'logs' and any(a in ('-f', '--follow') for a in argv):
        raise HTTPException(400, 'Following a log never ends; run logs without -f here, or open the job page for the live log.')
    with session(write=True) as db:
        made = identity.create_token(db, p, 'web-console', ['read', 'workloads:write', 'allocations:write', 'admin'], days=15 / 1440)
        audit_chain.append(db, p.org_id, p, 'console.run', 'console', made['id'], command=' '.join(argv)[:500])
    server = str(request.base_url).rstrip('/')
    try:
        with tempfile.TemporaryDirectory(prefix='pact-console-') as home:
            env = {k: v for k, v in os.environ.items() if not k.startswith('PACT_TOKEN')}
            env.update(PACT_CLI_HOME=home, PACT_SERVER=server, PACT_TOKEN=made['token'], PYTHONIOENCODING='utf-8', COLUMNS='160')
            env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(__import__('pathlib').Path(__file__).resolve().parents[2]), env.get('PYTHONPATH')]))
            try:
                run = subprocess.run([sys.executable, '-m', 'pact.platform.cli', *argv], env=env, capture_output=True, text=True,
                                     encoding='utf-8', errors='replace', timeout=90, stdin=subprocess.DEVNULL)
                code, output = run.returncode, (run.stdout + run.stderr)
            except subprocess.TimeoutExpired as error:
                code, output = 124, ((error.stdout or '') if isinstance(error.stdout, str) else '') + '\nStopped after 90 seconds.'
    finally:
        with session(write=True) as db:
            identity.revoke_token(db, p, made['id'])
    return {'line': 'pact ' + ' '.join(argv), 'exit_code': code, 'output': output[-200_000:]}
