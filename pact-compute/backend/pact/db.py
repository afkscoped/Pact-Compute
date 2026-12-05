import hashlib
import secrets
import ssl
import time
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, create_engine, event, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .config import DATABASE, DB_TLS, STATE


def uid() -> str:
    return secrets.token_hex(12)


class Base(DeclarativeBase):
    pass


class Organization(Base):
    __tablename__ = 'organizations'
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class Member(Base):
    __tablename__ = 'members'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password: Mapped[str] = mapped_column(String(180))
    role: Mapped[str] = mapped_column(String(20))


class Login(Base):
    __tablename__ = 'sessions'
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    member_id: Mapped[str] = mapped_column(ForeignKey('members.id'), index=True)
    expires: Mapped[float] = mapped_column(Float)
    org_id: Mapped[str | None] = mapped_column(ForeignKey('organizations.id'), nullable=True)


class Membership(Base):
    # Extra workspaces beyond a member's home org/role (members.org_id / members.role).
    __tablename__ = 'memberships'
    __table_args__ = (UniqueConstraint('member_id', 'org_id'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    member_id: Mapped[str] = mapped_column(ForeignKey('members.id'), index=True)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    role: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class IncidentRecord(Base):
    """Ownership and resolution of an incident. The incidents themselves are derived from runners, jobs and attempts;
    a row exists once someone claims or resolves one, or when an adjustment request is filed."""
    __tablename__ = 'incident_records'
    __table_args__ = (Index('ix_incident_records_org_status', 'org_id', 'status', 'created_at'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # derived or generated incident id
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)  # the organization whose queue holds it
    kind: Mapped[str] = mapped_column(String(30))
    subject_type: Mapped[str] = mapped_column(String(20))
    subject_id: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(12))  # claimed | resolved | open (adjustment requests start open)
    owner_id: Mapped[str | None] = mapped_column(ForeignKey('members.id'))
    resolution: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(String(20))
    resolved_by: Mapped[str | None] = mapped_column(ForeignKey('members.id'))
    resolved_at: Mapped[float | None] = mapped_column(Float)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class RateHit(Base):
    __tablename__ = 'rate_hits'
    __table_args__ = (Index('ix_rate_hits_bucket_until', 'bucket', 'until'),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bucket: Mapped[str] = mapped_column(String(160))
    until: Mapped[float] = mapped_column(Float)


class Invitation(Base):
    __tablename__ = 'invitations'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    role: Mapped[str] = mapped_column(String(20))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[str] = mapped_column(ForeignKey('members.id'))
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    expires_at: Mapped[float] = mapped_column(Float)
    accepted_by: Mapped[str | None] = mapped_column(ForeignKey('members.id'), nullable=True)
    accepted_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    revoked_at: Mapped[float | None] = mapped_column(Float, nullable=True)


class Policy(Base):
    __tablename__ = 'policies'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('policies.id'))
    title: Mapped[str] = mapped_column(String(120))
    source: Mapped[str] = mapped_column(Text)
    source_hash: Mapped[str] = mapped_column(String(64))
    rules: Mapped[list] = mapped_column(JSON)
    issues: Mapped[list] = mapped_column(JSON)
    method: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(24), default='draft')
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    approved_at: Mapped[float | None] = mapped_column(Float)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey('members.id'))
    rejected_at: Mapped[float | None] = mapped_column(Float)
    rejected_by: Mapped[str | None] = mapped_column(ForeignKey('members.id'))
    decision_note: Mapped[str | None] = mapped_column(Text)


class Runner(Base):
    __tablename__ = 'runners'
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    name: Mapped[str] = mapped_column(String(100))
    token_digest: Mapped[str] = mapped_column(String(64))
    device: Mapped[str] = mapped_column(String(200), default='Waiting for enrollment')
    vram_mib: Mapped[int] = mapped_column(Integer, default=0)
    ready: Mapped[bool] = mapped_column(Boolean, default=False)
    zone: Mapped[str | None] = mapped_column(String(30))
    rate_cents: Mapped[int] = mapped_column(Integer, default=250)
    last_seen: Mapped[float] = mapped_column(Float, default=0)
    dispatch_paused: Mapped[bool] = mapped_column(Boolean, default=False)


class Job(Base):
    __tablename__ = 'jobs'
    __table_args__ = (UniqueConstraint('org_id', 'request_key'), Index('ix_jobs_runner_status', 'runner_id', 'status'), Index('ix_jobs_org_created', 'org_id', 'created_at', 'id'))
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey('policies.id'))
    submitted_by: Mapped[str] = mapped_column(ForeignKey('members.id'))
    runner_id: Mapped[str | None] = mapped_column(ForeignKey('runners.id'))
    request_key: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(24))
    spec: Mapped[dict] = mapped_column(JSON)
    decision: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    start_after: Mapped[float | None] = mapped_column(Float)
    deadline_at: Mapped[float | None] = mapped_column(Float)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)


class Attempt(Base):
    __tablename__ = 'attempts'
    __table_args__ = (UniqueConstraint('job_id', 'ordinal'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    job_id: Mapped[str] = mapped_column(ForeignKey('jobs.id'), index=True)
    runner_id: Mapped[str] = mapped_column(ForeignKey('runners.id'), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    fence: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    lease_until: Mapped[float] = mapped_column(Float)
    started_at: Mapped[float | None] = mapped_column(Float)
    finished_at: Mapped[float | None] = mapped_column(Float)
    result: Mapped[dict | None] = mapped_column(JSON)


class CapacityOffer(Base):
    __tablename__ = 'capacity_offers'
    __table_args__ = (Index('ix_offers_org_start', 'org_id', 'starts_at', 'id'), Index('ix_offers_status_ends', 'status', 'ends_at'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    runner_id: Mapped[str] = mapped_column(ForeignKey('runners.id'), index=True)
    title: Mapped[str] = mapped_column(String(120))
    starts_at: Mapped[float] = mapped_column(Float)
    ends_at: Mapped[float] = mapped_column(Float)
    rate_cents: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default='published')
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class MarketQuote(Base):
    __tablename__ = 'market_quotes'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey('capacity_offers.id'))
    consumer_id: Mapped[str] = mapped_column(ForeignKey('members.id'))
    offer_version: Mapped[int] = mapped_column(Integer)
    policy_id: Mapped[str] = mapped_column(ForeignKey('policies.id'))
    spec: Mapped[dict] = mapped_column(JSON)
    selection: Mapped[dict] = mapped_column(JSON)
    issued_at: Mapped[float] = mapped_column(Float)
    expires_at: Mapped[float] = mapped_column(Float)


class MarketBooking(Base):
    __tablename__ = 'market_bookings'
    __table_args__ = (Index('ix_bookings_consumer_accepted', 'consumer_org_id', 'accepted_at', 'id'), Index('ix_bookings_producer_accepted', 'producer_org_id', 'accepted_at', 'id'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    quote_id: Mapped[str] = mapped_column(ForeignKey('market_quotes.id'), unique=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey('capacity_offers.id'))
    consumer_org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    producer_org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey('jobs.id'), unique=True)
    accepted_at: Mapped[float] = mapped_column(Float)


class Wallet(Base):
    """Campus credits (centi-credits, numbers only). member_id NULL = the workspace treasury."""
    __tablename__ = 'wallets'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    member_id: Mapped[str | None] = mapped_column(ForeignKey('members.id'), nullable=True, index=True)
    owner_key: Mapped[str] = mapped_column(String(80), unique=True)
    balance: Mapped[int] = mapped_column(Integer, default=0)
    held: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class LedgerEntry(Base):
    __tablename__ = 'ledger_entries'
    __table_args__ = (Index('ix_ledger_wallet_created', 'wallet_id', 'created_at'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    wallet_id: Mapped[str] = mapped_column(ForeignKey('wallets.id'))
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    amount: Mapped[int] = mapped_column(Integer)
    held_delta: Mapped[int] = mapped_column(Integer, default=0)
    balance_after: Mapped[int] = mapped_column(Integer)
    ref_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ref_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    key: Mapped[str] = mapped_column(String(120), unique=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey('members.id'), nullable=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class Artifact(Base):
    __tablename__ = 'artifacts'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey('jobs.id'), index=True)
    filename: Mapped[str] = mapped_column(String(140))
    kind: Mapped[str] = mapped_column(String(30))
    digest: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class ResearchRun(Base):
    __tablename__ = 'research_runs'
    __table_args__ = (Index('ix_research_runs_org_created', 'org_id', 'created_at', 'id'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey('members.id'))
    config: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20))
    progress: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    finished_at: Mapped[float | None] = mapped_column(Float)
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    worker: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(Text)
    artifact_id: Mapped[str | None] = mapped_column(ForeignKey('artifacts.id'))


class Event(Base):
    __tablename__ = 'events'
    __table_args__ = (Index('ix_events_entity', 'org_id', 'entity_type', 'entity_id', 'seq'), Index('ix_events_type_seq', 'entity_type', 'seq'))
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(60))
    details: Mapped[dict] = mapped_column(JSON)
    at: Mapped[float] = mapped_column(Float, default=time.time)


class FindingReview(Base):
    __tablename__ = 'finding_reviews'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    member_id: Mapped[str] = mapped_column(ForeignKey('members.id'))
    entity_type: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[str] = mapped_column(String(32), index=True)
    finding_id: Mapped[str] = mapped_column(String(80))
    disposition: Mapped[str] = mapped_column(String(30))
    note: Mapped[str] = mapped_column(Text)
    at: Mapped[float] = mapped_column(Float, default=time.time)


sqlite = DATABASE.startswith('sqlite')
connect_args = {'timeout': 15} if sqlite else {}
if DATABASE.startswith('postgresql+pg8000:') and DB_TLS:
    connect_args['ssl_context'] = ssl.create_default_context()
engine = create_engine(DATABASE, pool_pre_ping=True, connect_args=connect_args)

if sqlite:
    @event.listens_for(engine, 'connect')
    def configure_sqlite(connection, _):
        cursor = connection.cursor()
        cursor.execute('PRAGMA foreign_keys=ON')
        cursor.execute('PRAGMA journal_mode=WAL')
        cursor.close()


@contextmanager
def session(write: bool = False):
    with Session(engine, expire_on_commit=False) as db:
        if write and sqlite:
            db.execute(text('BEGIN IMMEDIATE'))
        elif write and engine.dialect.name == 'postgresql':
            # Event sequences are allocated before commit. Serialize writers
            # BEFORE taking any application locks or assigning event IDs so a
            # later ID cannot commit first, regardless of transaction duration.
            # The two-int advisory namespace is separate from rate-limit locks.
            # This intentionally trades write throughput for correctness in the
            # current small private installation; reads remain concurrent.
            db.execute(text('SELECT pg_advisory_xact_lock(1346454356, 1)'))
        yield db
        if write:
            db.commit()


def scoped(db: Session, model, org_id: str, object_id: str, lock: bool = False):
    stmt = select(model).where(model.id == object_id, model.org_id == org_id)
    return db.scalar(stmt.with_for_update() if lock else stmt)


def record(db: Session, org: str, entity: str, entity_id: str, kind: str, **details):
    db.add(Event(org_id=org, entity_type=entity, entity_id=entity_id, kind=kind, details=details))


def sha(data: bytes | str) -> str:
    return hashlib.sha256(data.encode('utf-8') if isinstance(data, str) else data).hexdigest()


def artifact_path(digest: str) -> Path:
    # Local backend only; prefer pact.storage.store() which also supports S3 and verifies hashes.
    return STATE / 'artifacts' / digest


def save_artifact(db: Session, org: str, data: bytes, filename: str, kind: str, job_id: str | None = None):
    from .storage import store
    digest = sha(data)
    store().put(digest, data)  # content-addressed and idempotent; local disk by default, S3-compatible optional
    artifact = Artifact(org_id=org, filename=filename, kind=kind, digest=digest, size=len(data), job_id=job_id)
    db.add(artifact)
    db.flush()
    return artifact
