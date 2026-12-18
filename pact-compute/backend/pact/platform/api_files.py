"""HTTP routes for private input files. The person's routes need a web session; the machine's routes need its node token."""
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import session
from . import allocation, inputs, orgtree
from .api import READ_ALL, P, node_from, project_or_404, write_scope
from .models import InputSet, Node

router = APIRouter(prefix='/api/v2', tags=['private files'])


class Upload(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=1_400_000)


class CreateBody(BaseModel):
    project_id: str
    task: Literal['classify', 'embed'] = 'classify'
    hours: int = Field(default=inputs.RETENTION_H, ge=1, le=168)
    images: list[Upload] = Field(default_factory=list, max_length=inputs.MAX_FILES)  # empty = the built-in drawings
    request_id: str = Field(pattern=r'^[a-f0-9]{32}$')


class SubmitBody(BaseModel):
    machines: list[str] = Field(min_length=1, max_length=3)
    consent: bool
    replay_on: str | None = None
    cpu_reference: bool = False


def person(p):
    """Images are private to the uploader, so a long-lived API token is not enough to read them."""
    if p.via != 'session':
        raise HTTPException(403, 'Open private files in the web console.')


@router.post('/inputs/cpu')
def cpu_image(body: Upload, p: P):
    """One transient image on the API host, with no allocation, lease or charge."""
    from . import cpu_demo
    person(p)
    if not cpu_demo.SLOT.acquire(blocking=False):
        raise HTTPException(429, 'Another image is being explained. Try again shortly.')
    try:
        return cpu_demo.predict(inputs.decode_uploads([body])[0][1])
    except cpu_demo.Unavailable as error:
        raise HTTPException(503, str(error)) from error
    finally:
        cpu_demo.SLOT.release()


@router.get('/inputs/options')
def options(p: P, pool: str | None = None):
    """Machines with the reason each can or cannot take private files, the exact consent text, and the limits."""
    with session() as db:
        rows = inputs.machines(db, p.org_id, pool)
        if p.role not in READ_ALL:  # only machines in the pools of the caller's own projects
            pools = {orgtree.project_queue(db, project.id).pool for project in orgtree.my_projects(db, p)}
            rows = [m for m in rows if None in pools or m['pool'] in pools]
        return {'machines': rows, 'consent': inputs.CONSENT, 'tasks': inputs.TASKS, 'model': inputs.MODEL,
                'limits': {'files': inputs.MAX_FILES, 'bytes': inputs.MAX_BYTES, 'total_bytes': inputs.MAX_TOTAL, 'pixels': inputs.MAX_PIXELS, 'hours': [1, 168], 'default_hours': inputs.RETENTION_H}}


@router.get('/inputs')
def mine(p: P):
    person(p)
    with session() as db:
        return [inputs.view(s) for s in db.scalars(select(InputSet).where(InputSet.org_id == p.org_id, InputSet.member_id == p.id)
                                                   .order_by(InputSet.created_at.desc()).limit(50))]


@router.post('/inputs')
def create(body: CreateBody, p: P):
    write_scope(p, 'workloads:write')
    person(p)
    files = inputs.decode_uploads(body.images) if body.images else inputs.samples()
    with session(write=True) as db:
        project = project_or_404(db, p, body.project_id, member=True)
        return inputs.view(inputs.create(db, p, project, files, body.task, body.hours, body.request_id))


@router.get('/inputs/{set_id}')
def read(set_id: str, p: P):
    person(p)
    with session() as db:
        return inputs.result(db, p, set_id)


@router.get('/inputs/{set_id}/files/{row}')
def picture(set_id: str, row: int, p: P):
    """One uploaded image, to show beside its result. The uploader only; never cached."""
    person(p)
    with session() as db:
        content = inputs.picture(db, p, set_id, row)
    return Response(content, media_type='image/png', headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@router.get('/inputs/{set_id}/output')
def download(set_id: str, p: P):
    """The complete, ordered result as JSON with the manifest of every machine. Refused while rows are missing."""
    person(p)
    with session() as db:
        out = inputs.result(db, p, set_id)
    if not out['complete']:
        raise HTTPException(409, f'{out["covered"]} of {out["count"]} images are done. The download needs all of them.')
    return Response(inputs.canonical(out), media_type='application/json',
                    headers={'Content-Disposition': 'attachment; filename="pact-images.json"', 'Cache-Control': 'private, no-store'})


@router.post('/inputs/{set_id}/submit')
def submit(set_id: str, body: SubmitBody, p: P):
    write_scope(p, 'workloads:write')
    person(p)
    with session(write=True) as db:
        out = inputs.submit(db, p, set_id, body.machines, body.consent, body.replay_on, body.cpu_reference)
        return [allocation.workload_view(db, w) for w in out]


@router.post('/inputs/{set_id}/withdraw')
def withdraw(set_id: str, p: P, forget_output: bool = False):
    write_scope(p, 'workloads:write')
    person(p)
    with session(write=True) as db:
        return inputs.view(inputs.withdraw(db, p, set_id, forget_output))


# ---------------------------------------------------------------- the machine

Auth = Annotated[str | None, Header()]


@router.get('/agent/workloads/{workload_id}/inputs')
def agent_manifest(workload_id: str, fence: int = Query(0), authorization: Auth = None):
    node = node_from(authorization)
    with session() as db:
        return inputs.lease_manifest(db, db.get(Node, node), workload_id, fence)


@router.get('/agent/workloads/{workload_id}/inputs/{row}')
def agent_row(workload_id: str, row: int, fence: int = Query(0), authorization: Auth = None):
    node = node_from(authorization)
    with session() as db:
        return Response(inputs.lease_row(db, db.get(Node, node), workload_id, fence, row), media_type='image/png', headers={'Cache-Control': 'no-store'})


@router.post('/agent/workloads/{workload_id}/output')
async def agent_output(workload_id: str, request: Request, fence: int = Query(0), authorization: Auth = None, x_content_sha256: Auth = None):
    from starlette.concurrency import run_in_threadpool
    node = await run_in_threadpool(node_from, authorization)
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > inputs.MAX_OUTPUT:
            raise HTTPException(413, 'The output file is too large.')

    def store():
        with session(write=True) as db:
            return inputs.accept_output(db, db.get(Node, node), workload_id, fence, bytes(raw), x_content_sha256 or '').sha256
    return {'sha256': await run_in_threadpool(store)}
