"""Credit wallet routes: my wallet, the workspace view, and operator top-ups (numbers only, no real money)."""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import credits
from .access import User, require
from .db import session
from .resilience import retry_db

router = APIRouter(prefix='/api/v1/credits', tags=['credits'])


class GrantInput(BaseModel):
    credits: float = Field(gt=0, le=10_000)
    member_ids: list[str] | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=200)


@router.get('/wallet')
@retry_db
def my_wallet(member: User):
    with session(write=True) as db:
        return credits.my_wallet(db, member)


@router.get('/workspace')
def workspace(member: User):
    require(member, 'admin', 'operator', 'producer')
    with session() as db:
        return credits.workspace(db, member)


@router.post('/grants', status_code=201)
@retry_db
def grant(data: GrantInput, member: User):
    require(member, 'admin', 'operator')
    with session(write=True) as db:
        return credits.grant(db, member, int(round(data.credits * 100)), data.member_ids, data.note)
