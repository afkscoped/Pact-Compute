"""Database tables of the allocation platform (migration 0009; agreements and offers 0010).

All tables share pact.db.Base, so SQLite test databases get them from create_all and Alembic sees them.
Timestamps are Unix seconds (float), as in the rest of the project. Credit amounts are integer cents of a credit.
"""
import time

from sqlalchemy import JSON, BigInteger, LargeBinary, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, uid


# ---------------------------------------------------------------- identity

class UserProfile(Base):
    """Directory details an administrator needs about a person. Secrets are never stored here."""
    __tablename__ = 'p_user_profiles'
    member_id: Mapped[str] = mapped_column(ForeignKey('members.id'), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), default='')
    email: Mapped[str | None] = mapped_column(String(200), index=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    external_id: Mapped[str | None] = mapped_column(String(64))  # employee or student number
    department_id: Mapped[str | None] = mapped_column(ForeignKey('p_departments.id'))
    status: Mapped[str] = mapped_column(String(16), default='active')  # invited active suspended locked deactivated
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    created_by: Mapped[str | None] = mapped_column(String(32))
    password_changed_at: Mapped[float | None] = mapped_column(Float)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[float | None] = mapped_column(Float)
    last_login_at: Mapped[float | None] = mapped_column(Float)
    last_login_ip: Mapped[str | None] = mapped_column(String(64))
    last_user_agent: Mapped[str | None] = mapped_column(String(300))
    verified_person: Mapped[bool] = mapped_column(Boolean, default=False)


class MfaFactor(Base):
    __tablename__ = 'p_mfa_factors'
    member_id: Mapped[str] = mapped_column(ForeignKey('members.id'), primary_key=True)
    kind: Mapped[str] = mapped_column(String(12), default='totp')
    sealed_secret: Mapped[str] = mapped_column(String(300))  # AES-GCM sealed with the installation key
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    confirmed_at: Mapped[float | None] = mapped_column(Float)
    last_counter: Mapped[int] = mapped_column(Integer, default=0)  # replay protection
    recovery_codes: Mapped[list] = mapped_column(JSON, default=list)  # SHA-256 digests of unused codes


class ApiToken(Base):
    __tablename__ = 'p_api_tokens'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    member_id: Mapped[str] = mapped_column(ForeignKey('members.id'), index=True)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    name: Mapped[str] = mapped_column(String(80))
    prefix: Mapped[str] = mapped_column(String(16))
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    expires_at: Mapped[float | None] = mapped_column(Float)
    last_used_at: Mapped[float | None] = mapped_column(Float)
    last_used_ip: Mapped[str | None] = mapped_column(String(64))
    revoked_at: Mapped[float | None] = mapped_column(Float)


class SshKey(Base):
    __tablename__ = 'p_ssh_keys'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    member_id: Mapped[str] = mapped_column(ForeignKey('members.id'), index=True)
    name: Mapped[str] = mapped_column(String(80))
    public_key: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(String(80), unique=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class SessionMeta(Base):
    """Extra facts about a console session (the session row itself is pact.db.Login)."""
    __tablename__ = 'p_session_meta'
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    member_id: Mapped[str] = mapped_column(ForeignKey('members.id'), index=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    last_seen: Mapped[float] = mapped_column(Float, default=time.time)
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    mfa_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    revoked_at: Mapped[float | None] = mapped_column(Float)


class AuthEvent(Base):
    __tablename__ = 'p_auth_events'
    __table_args__ = (Index('ix_p_auth_events_member_at', 'member_id', 'at'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    member_id: Mapped[str | None] = mapped_column(String(32))
    username: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(32))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    at: Mapped[float] = mapped_column(Float, default=time.time, index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class AuditEntry(Base):
    """Append-only, hash-chained administrative log. Each entry hashes the previous one."""
    __tablename__ = 'p_audit'
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    actor_id: Mapped[str | None] = mapped_column(String(32))
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(60))
    target_type: Mapped[str] = mapped_column(String(30))
    target_id: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[float] = mapped_column(Float, default=time.time)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64), unique=True)


# ---------------------------------------------------------------- organisation tree and queues

class Department(Base):
    __tablename__ = 'p_departments'
    __table_args__ = (UniqueConstraint('org_id', 'slug'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    slug: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    admin_member_id: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class Project(Base):
    __tablename__ = 'p_projects'
    __table_args__ = (UniqueConstraint('org_id', 'slug'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    department_id: Mapped[str] = mapped_column(ForeignKey('p_departments.id'), index=True)
    slug: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    lead_member_id: Mapped[str | None] = mapped_column(String(32))
    trusted: Mapped[bool] = mapped_column(Boolean, default=False)  # may use MPS and custom images
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class ProjectMember(Base):
    __tablename__ = 'p_project_members'
    __table_args__ = (UniqueConstraint('project_id', 'member_id'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey('p_projects.id'), index=True)
    member_id: Mapped[str] = mapped_column(ForeignKey('members.id'), index=True)
    role: Mapped[str] = mapped_column(String(16), default='member')  # lead member viewer
    added_at: Mapped[float] = mapped_column(Float, default=time.time)


class Queue(Base):
    """Mirror of a KAI Scheduler Queue. Departments are parent queues; projects and grants are leaf queues.
    GPU amounts are in GPU units (a 3g.40gb MIG slice of a 7-slot GPU counts 3/7, a 0.5 fraction counts 0.5).
    quota -1 means unlimited, limit -1 means uncapped (KAI semantics)."""
    __tablename__ = 'p_queues'
    __table_args__ = (UniqueConstraint('org_id', 'name'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    name: Mapped[str] = mapped_column(String(63))  # DNS-1123 label, also the Kubernetes Queue name
    kind: Mapped[str] = mapped_column(String(12))  # department project grant
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('p_queues.id'))
    department_id: Mapped[str | None] = mapped_column(String(32), index=True)
    project_id: Mapped[str | None] = mapped_column(String(32), index=True)
    grant_id: Mapped[str | None] = mapped_column(String(32))
    pool: Mapped[str | None] = mapped_column(String(40))  # node pool the quota applies to (None = all)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    gpu_quota: Mapped[float] = mapped_column(Float, default=0)
    gpu_limit: Mapped[float] = mapped_column(Float, default=-1)
    over_quota_weight: Mapped[float] = mapped_column(Float, default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    synced_at: Mapped[float | None] = mapped_column(Float)
    sync_error: Mapped[str | None] = mapped_column(String(300))


class Grant(Base):
    """A time-bound allocation an administrator gives to a user or project."""
    __tablename__ = 'p_grants'
    __table_args__ = (Index('ix_p_grants_window', 'org_id', 'starts_at', 'ends_at'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('p_projects.id'), index=True)
    member_id: Mapped[str | None] = mapped_column(ForeignKey('members.id'), index=True)
    pool: Mapped[str | None] = mapped_column(String(40))
    profile: Mapped[str] = mapped_column(String(24))  # whole, mig-3g.40gb, fraction-0.5
    count: Mapped[int] = mapped_column(Integer, default=1)
    gpu_units: Mapped[float] = mapped_column(Float)
    starts_at: Mapped[float] = mapped_column(Float)
    ends_at: Mapped[float] = mapped_column(Float)
    preemptible: Mapped[bool] = mapped_column(Boolean, default=False)
    budget_cents: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default='scheduled')  # requested scheduled active expired revoked
    reason: Mapped[str] = mapped_column(String(300), default='')
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    extensions: Mapped[int] = mapped_column(Integer, default=0)
    warned: Mapped[bool] = mapped_column(Boolean, default=False)


# ---------------------------------------------------------------- inventory

class NodePool(Base):
    __tablename__ = 'p_node_pools'
    __table_args__ = (UniqueConstraint('org_id', 'name'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    name: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(300), default='')
    provenance: Mapped[str] = mapped_column(String(10), default='real')


class Node(Base):
    __tablename__ = 'p_nodes'
    id: Mapped[str] = mapped_column(String(63), primary_key=True)  # also the Kubernetes node name
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'), index=True)
    owner_member_id: Mapped[str | None] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10))  # native bridge simulated
    provenance: Mapped[str] = mapped_column(String(10))  # real simulated
    lifecycle: Mapped[str] = mapped_column(String(16), default='requested')
    pool: Mapped[str] = mapped_column(String(40), index=True)
    site: Mapped[str] = mapped_column(String(40), default='campus')
    os: Mapped[str | None] = mapped_column(String(80))
    driver_version: Mapped[str | None] = mapped_column(String(32))
    cuda_version: Mapped[str | None] = mapped_column(String(16))
    cpu_cores: Mapped[int] = mapped_column(Integer, default=0)
    ram_gb: Mapped[float] = mapped_column(Float, default=0)
    labels: Mapped[dict] = mapped_column(JSON, default=dict)
    owner_limits: Mapped[dict] = mapped_column(JSON, default=dict)  # max_temp_c, max_power_w, windows
    token_digest: Mapped[str | None] = mapped_column(String(64))
    public_key: Mapped[str | None] = mapped_column(Text)  # Ed25519 PEM of the agent
    agent_version: Mapped[str | None] = mapped_column(String(32))
    last_seen: Mapped[float] = mapped_column(Float, default=0)
    clock_offset_s: Mapped[float] = mapped_column(Float, default=0)
    rtt_ms: Mapped[float | None] = mapped_column(Float)
    reclaimed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class Gpu(Base):
    __tablename__ = 'p_gpus'
    __table_args__ = (UniqueConstraint('node_id', 'index'),)
    id: Mapped[str] = mapped_column(String(80), primary_key=True)  # node:index
    node_id: Mapped[str] = mapped_column(ForeignKey('p_nodes.id'), index=True)
    index: Mapped[int] = mapped_column(Integer)
    uuid: Mapped[str | None] = mapped_column(String(80))
    model: Mapped[str] = mapped_column(String(80))
    catalog_id: Mapped[str | None] = mapped_column(String(40))
    vram_mib: Mapped[int] = mapped_column(Integer, default=0)
    compute_capability: Mapped[str | None] = mapped_column(String(8))
    sharing: Mapped[str] = mapped_column(String(12), default='whole')  # whole mig fraction timeslice mps
    mig_layout: Mapped[list] = mapped_column(JSON, default=list)  # profile names when sharing == mig
    health: Mapped[str] = mapped_column(String(12), default='ok')
    passport: Mapped[dict] = mapped_column(JSON, default=dict)
    perf_factor: Mapped[float] = mapped_column(Float, default=1.0)
    rep_alpha: Mapped[float] = mapped_column(Float, default=2.0)
    rep_beta: Mapped[float] = mapped_column(Float, default=1.0)
    last_metrics: Mapped[dict] = mapped_column(JSON, default=dict)


class TelemetrySample(Base):
    """10-second GPU telemetry aggregates. Raw 1 Hz samples stay in memory (live stream) only."""
    __tablename__ = 'p_telemetry'
    __table_args__ = (Index('ix_p_telemetry_gpu_at', 'gpu_id', 'at'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    gpu_id: Mapped[str] = mapped_column(String(80))
    node_id: Mapped[str] = mapped_column(String(63), index=True)
    workload_id: Mapped[str | None] = mapped_column(String(32), index=True)
    at: Mapped[float] = mapped_column(Float)
    metrics: Mapped[dict] = mapped_column(JSON)


# ---------------------------------------------------------------- workloads

class Workload(Base):
    __tablename__ = 'p_workloads'
    __table_args__ = (Index('ix_p_workloads_org_status', 'org_id', 'status'), Index('ix_p_workloads_project', 'project_id', 'created_at'))
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(ForeignKey('organizations.id'))
    project_id: Mapped[str] = mapped_column(ForeignKey('p_projects.id'))
    member_id: Mapped[str] = mapped_column(ForeignKey('members.id'), index=True)
    queue_id: Mapped[str] = mapped_column(ForeignKey('p_queues.id'))
    grant_id: Mapped[str | None] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(63))
    template: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(12))  # train batch interactive inference distributed
    priority_class: Mapped[str] = mapped_column(String(16))
    preemptible: Mapped[bool] = mapped_column(Boolean, default=True)
    spec: Mapped[dict] = mapped_column(JSON)  # profile, count, replicas, max_seconds, params, pool, image
    status: Mapped[str] = mapped_column(String(14), default='pending')
    pending_reason: Mapped[dict | None] = mapped_column(JSON)
    placement: Mapped[list] = mapped_column(JSON, default=list)  # [{gpu_id, node_id, profile, units}]
    provenance: Mapped[str] = mapped_column(String(10), default='real')
    backend: Mapped[str] = mapped_column(String(12), default='embedded')  # embedded kubernetes
    fence: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    admitted_at: Mapped[float | None] = mapped_column(Float)
    started_at: Mapped[float | None] = mapped_column(Float)
    finished_at: Mapped[float | None] = mapped_column(Float)
    deadline_at: Mapped[float | None] = mapped_column(Float)
    hold_cents: Mapped[int] = mapped_column(Integer, default=0)
    charged_cents: Mapped[int] = mapped_column(Integer, default=0)
    over_quota: Mapped[bool] = mapped_column(Boolean, default=False)
    disputed_cents: Mapped[int] = mapped_column(Integer, default=0)
    metered_until: Mapped[float | None] = mapped_column(Float)
    progress: Mapped[dict] = mapped_column(JSON, default=dict)
    last_checkpoint: Mapped[dict | None] = mapped_column(JSON)
    verification: Mapped[dict] = mapped_column(JSON, default=dict)
    message: Mapped[str] = mapped_column(String(400), default='')


class WorkloadEvent(Base):
    __tablename__ = 'p_workload_events'
    __table_args__ = (Index('ix_p_workload_events_wl_at', 'workload_id', 'at'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workload_id: Mapped[str] = mapped_column(String(32))
    at: Mapped[float] = mapped_column(Float, default=time.time)
    kind: Mapped[str] = mapped_column(String(30))
    message: Mapped[str] = mapped_column(String(500))
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class MeterInterval(Base):
    __tablename__ = 'p_meter_intervals'
    __table_args__ = (UniqueConstraint('workload_id', 'start'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workload_id: Mapped[str] = mapped_column(String(32), index=True)
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    project_id: Mapped[str] = mapped_column(String(32), index=True)
    member_id: Mapped[str] = mapped_column(String(32), index=True)
    start: Mapped[float] = mapped_column(Float)
    end: Mapped[float] = mapped_column(Float)
    gpu_units: Mapped[float] = mapped_column(Float)
    rate_cents_hour: Mapped[float] = mapped_column(Float)
    cost_millicents: Mapped[int] = mapped_column(Integer)  # 1/1000 of a cent: a 10 s interval costs well under a cent
    status: Mapped[str] = mapped_column(String(12))  # verified unverified suspect failed refunded (after a waived L6 dispute)
    charged: Mapped[bool] = mapped_column(Boolean, default=False)
    energy_j: Mapped[float] = mapped_column(Float, default=0)
    active_fraction: Mapped[float] = mapped_column(Float, default=0)


class Budget(Base):
    __tablename__ = 'p_budgets'
    __table_args__ = (UniqueConstraint('org_id', 'scope_type', 'scope_id'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    scope_type: Mapped[str] = mapped_column(String(10))  # project member
    scope_id: Mapped[str] = mapped_column(String(32))
    period: Mapped[str] = mapped_column(String(10), default='month')  # week month total
    limit_cents: Mapped[int] = mapped_column(Integer)
    burn_limit_cents_hour: Mapped[int | None] = mapped_column(Integer)
    max_concurrent_units: Mapped[float | None] = mapped_column(Float)
    soft_thresholds: Mapped[list] = mapped_column(JSON, default=lambda: [0.5, 0.8, 1.0])  # 100 % always alerts too
    hard_action: Mapped[str] = mapped_column(String(10), default='suspend')  # suspend block
    overdraft_cents: Mapped[int] = mapped_column(Integer, default=0)
    notified: Mapped[list] = mapped_column(JSON, default=list)


class Setting(Base):
    __tablename__ = 'p_settings'
    __table_args__ = (UniqueConstraint('org_id', 'key'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32))
    key: Mapped[str] = mapped_column(String(60))
    value: Mapped[dict] = mapped_column(JSON)


# ---------------------------------------------------------------- monitoring (Sentinel)

class Check(Base):
    __tablename__ = 'p_checks'
    __table_args__ = (UniqueConstraint('host', 'service'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    host: Mapped[str] = mapped_column(String(63), index=True)  # node id
    service: Mapped[str] = mapped_column(String(80))  # e.g. gpu0/gpu_temp or agent_heartbeat
    state: Mapped[str] = mapped_column(String(10), default='PENDING')
    state_type: Mapped[str] = mapped_column(String(4), default='HARD')
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    check_interval: Mapped[float] = mapped_column(Float, default=60)
    retry_interval: Mapped[float] = mapped_column(Float, default=15)
    last_check: Mapped[float | None] = mapped_column(Float)
    next_check: Mapped[float | None] = mapped_column(Float)
    last_state_change: Mapped[float | None] = mapped_column(Float)
    last_hard_change: Mapped[float | None] = mapped_column(Float)
    output: Mapped[str] = mapped_column(String(400), default='')
    perfdata: Mapped[str] = mapped_column(String(400), default='')
    history: Mapped[list] = mapped_column(JSON, default=list)
    flapping: Mapped[bool] = mapped_column(Boolean, default=False)
    percent_change: Mapped[float] = mapped_column(Float, default=0)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    ack_by: Mapped[str | None] = mapped_column(String(64))
    ack_comment: Mapped[str | None] = mapped_column(String(300))


class Alert(Base):
    __tablename__ = 'p_alerts'
    __table_args__ = (Index('ix_p_alerts_org_at', 'org_id', 'at'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32))
    check_id: Mapped[str] = mapped_column(String(32), index=True)
    host: Mapped[str] = mapped_column(String(63))
    service: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))  # PROBLEM RECOVERY FLAPPINGSTART FLAPPINGSTOP ACKNOWLEDGEMENT
    state: Mapped[str] = mapped_column(String(10))
    message: Mapped[str] = mapped_column(String(400))
    at: Mapped[float] = mapped_column(Float, default=time.time)
    suppressed: Mapped[str | None] = mapped_column(String(40))  # downtime flapping unreachable


class Downtime(Base):
    __tablename__ = 'p_downtimes'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    host: Mapped[str] = mapped_column(String(63), index=True)
    starts_at: Mapped[float] = mapped_column(Float)
    ends_at: Mapped[float] = mapped_column(Float)
    author: Mapped[str] = mapped_column(String(64))
    comment: Mapped[str] = mapped_column(String(300))


# ---------------------------------------------------------------- verification

class Challenge(Base):
    __tablename__ = 'p_challenges'
    __table_args__ = (Index('ix_p_challenges_node_at', 'node_id', 'issued_at'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    node_id: Mapped[str] = mapped_column(String(63))
    gpu_id: Mapped[str] = mapped_column(String(80))
    workload_id: Mapped[str | None] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(16), default='gemm-merkle')
    seed: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    deadline_ms: Mapped[float] = mapped_column(Float)
    issued_at: Mapped[float] = mapped_column(Float, default=time.time)
    commitment: Mapped[str | None] = mapped_column(String(64))
    committed_at: Mapped[float | None] = mapped_column(Float)
    rows: Mapped[list] = mapped_column(JSON, default=list)  # rows revealed after commitment
    status: Mapped[str] = mapped_column(String(12), default='issued')  # issued committed passed failed expired
    detail: Mapped[str] = mapped_column(String(300), default='')


class Receipt(Base):
    __tablename__ = 'p_receipts'
    __table_args__ = (UniqueConstraint('workload_id', 'seq'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workload_id: Mapped[str] = mapped_column(String(32), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    at: Mapped[float] = mapped_column(Float)
    payload: Mapped[dict] = mapped_column(JSON)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))
    signature: Mapped[str | None] = mapped_column(String(200))


class Dispute(Base):
    __tablename__ = 'p_disputes'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    workload_id: Mapped[str] = mapped_column(String(32), index=True)
    node_id: Mapped[str | None] = mapped_column(String(63))
    cents: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default='open')  # open charged waived
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    resolved_by: Mapped[str | None] = mapped_column(String(64))
    resolved_at: Mapped[float | None] = mapped_column(Float)


# ---------------------------------------------------------------- policy shield

class PlatformRule(Base):
    __tablename__ = 'p_rules'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(Text)
    pattern: Mapped[str] = mapped_column(String(30))
    params: Mapped[dict] = mapped_column(JSON)
    ltlf: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default='draft')  # draft active disabled
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    blocked_count: Mapped[int] = mapped_column(Integer, default=0)


# ---------------------------------------------------------------- contract-grounded agreements (migration 0010)

class Offer(Base):
    """A producer's (GPU owner's) standing offer: GPUs of one pool, a price per GPU-hour and an availability window.
    `prices` keeps every price the producer has set, so the integrity lab can learn the producer's pricing automaton."""
    __tablename__ = 'p_offers'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    producer_member_id: Mapped[str] = mapped_column(String(32), index=True)
    pool: Mapped[str] = mapped_column(String(40))
    profile: Mapped[str] = mapped_column(String(24), default='whole')
    max_count: Mapped[int] = mapped_column(Integer, default=1)
    rate_cents_hour: Mapped[int] = mapped_column(Integer)  # per GPU unit-hour
    available_from: Mapped[float] = mapped_column(Float)
    available_until: Mapped[float] = mapped_column(Float)
    terms: Mapped[str] = mapped_column(String(400), default='')
    status: Mapped[str] = mapped_column(String(10), default='open')  # open withdrawn
    prices: Mapped[list] = mapped_column(JSON, default=list)  # [{at, rate_cents_hour}]
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class Agreement(Base):
    """A consumer project's plain-English service agreement against an offer, compiled clause by clause. The state
    follows the agreement protocol automaton (pact.platform.agreements.TRANSITIONS); `trace` is its event log."""
    __tablename__ = 'p_agreements'
    __table_args__ = (Index('ix_p_agreements_org_state', 'org_id', 'state'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32))
    offer_id: Mapped[str] = mapped_column(String(32), index=True)
    project_id: Mapped[str] = mapped_column(String(32), index=True)
    consumer_member_id: Mapped[str] = mapped_column(String(32))
    producer_member_id: Mapped[str] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(Text)
    clauses: Mapped[list] = mapped_column(JSON)
    terms: Mapped[dict] = mapped_column(JSON)
    terms_digest: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(12), default='compiled')
    grant_id: Mapped[str | None] = mapped_column(String(32), index=True)
    trace: Mapped[list] = mapped_column(JSON, default=list)
    findings: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class ShadowEntry(Base):
    """Append-only sandbox entries. Never included in project wallet balances."""
    __tablename__ = 'p_shadow_entries'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32))
    project_id: Mapped[str] = mapped_column(String(32))
    workload_id: Mapped[str] = mapped_column(ForeignKey('p_workloads.id'))
    actor_id: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    refunded: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON)
    digest: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint('workload_id', 'refunded', name='uq_shadow_prefix'),)


class EmbeddingShard(Base):
    __tablename__ = 'p_embedding_shards'
    workload_id: Mapped[str] = mapped_column(ForeignKey('p_workloads.id'), primary_key=True)
    fence: Mapped[int] = mapped_column(Integer, primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)


# ---------------------------------------------------------------- useful-work contracts (migration 0013)

class WorkContract(Base):
    """A signed per-unit tariff. Sandbox contracts never touch a wallet; see pact.platform.work_ledger."""
    __tablename__ = 'p_work_contracts'
    __table_args__ = (UniqueConstraint('org_id', 'request_id', name='uq_work_request'), Index('ix_p_work_contracts_org', 'org_id', 'created_at'))
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32))
    project_id: Mapped[str] = mapped_column(String(32), index=True)
    namespace: Mapped[str] = mapped_column(String(10))  # sandbox canary
    workload_id: Mapped[str | None] = mapped_column(String(32), index=True)
    agreement_id: Mapped[str | None] = mapped_column(String(32))
    buyer_member_id: Mapped[str] = mapped_column(String(32))
    producer_member_id: Mapped[str] = mapped_column(String(32), index=True)
    tariff: Mapped[dict] = mapped_column(JSON)
    tariff_digest: Mapped[str] = mapped_column(String(64))
    provenance: Mapped[str] = mapped_column(String(12))  # real simulated replay fixture
    request_id: Mapped[str | None] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(12))  # proposed active closed disputed cancelled
    outcome: Mapped[str | None] = mapped_column(String(12))
    signatures: Mapped[list] = mapped_column(JSON)
    attempts: Mapped[list] = mapped_column(JSON)
    trace: Mapped[list] = mapped_column(JSON)
    hold: Mapped[dict | None] = mapped_column(JSON)
    settlement: Mapped[dict | None] = mapped_column(JSON)
    settled_units: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    closed_at: Mapped[float | None] = mapped_column(Float)


class WorkEvidence(Base):
    __tablename__ = 'p_work_evidence'
    __table_args__ = (UniqueConstraint('contract_id', 'fence', 'seq', name='uq_work_evidence'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32))
    project_id: Mapped[str] = mapped_column(String(32))
    contract_id: Mapped[str] = mapped_column(ForeignKey('p_work_contracts.id'))
    workload_id: Mapped[str | None] = mapped_column(String(32))
    fence: Mapped[int] = mapped_column(Integer)
    seq: Mapped[int] = mapped_column(Integer)
    node: Mapped[str | None] = mapped_column(String(32))  # pseudonym, stable within one contract
    tariff_digest: Mapped[str] = mapped_column(String(64))
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    body: Mapped[dict] = mapped_column(JSON)
    body_digest: Mapped[str] = mapped_column(String(64))
    disposition: Mapped[str] = mapped_column(String(10))  # accepted deferred rejected
    reason: Mapped[str] = mapped_column(String(24))
    accepted_units: Mapped[int] = mapped_column(Integer, default=0)
    review: Mapped[dict | None] = mapped_column(JSON)
    at: Mapped[float] = mapped_column(Float, default=time.time)


class WorkUnit(Base):
    """One economic unit, payable once across every attempt of a contract."""
    __tablename__ = 'p_work_units'
    contract_id: Mapped[str] = mapped_column(ForeignKey('p_work_contracts.id'), primary_key=True)
    unit: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    evidence_id: Mapped[str] = mapped_column(ForeignKey('p_work_evidence.id'))
    state: Mapped[str] = mapped_column(String(10))  # accepted disputed refunded


class WorkPosting(Base):
    """Append-only, hash-chained journal per organisation and namespace. Transactions sum to zero."""
    __tablename__ = 'p_work_postings'
    __table_args__ = (UniqueConstraint('org_id', 'namespace', 'seq', name='uq_work_posting_seq'),
                      Index('ix_p_work_postings_account', 'org_id', 'namespace', 'account'))
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    seq: Mapped[int] = mapped_column(Integer)
    tx: Mapped[str] = mapped_column(String(32))
    org_id: Mapped[str] = mapped_column(String(32))
    namespace: Mapped[str] = mapped_column(String(10))
    contract_id: Mapped[str | None] = mapped_column(String(32), index=True)
    account: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(12))
    amount_mc: Mapped[int] = mapped_column(BigInteger)
    held_mc: Mapped[int] = mapped_column(BigInteger)
    key: Mapped[str] = mapped_column(String(160), unique=True)
    links: Mapped[dict | None] = mapped_column(JSON)
    actor_id: Mapped[str | None] = mapped_column(String(32))
    at: Mapped[float] = mapped_column(Float)
    prev: Mapped[str | None] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))


class BoardWindow(Base):
    """Board energy of one metered window on a card that other work may share. `energy_j` is the whole board's reading,
    so overlapping windows describe the same joules; metering.board_energy counts them once."""
    __tablename__ = 'p_board_windows'
    __table_args__ = (Index('ix_p_board_windows_org', 'org_id', 'start'),)
    workload_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    gpu_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    start: Mapped[float] = mapped_column(Float, primary_key=True)
    end: Mapped[float] = mapped_column(Float)
    org_id: Mapped[str] = mapped_column(String(32))
    project_id: Mapped[str] = mapped_column(String(32))
    member_id: Mapped[str] = mapped_column(String(32))
    energy_j: Mapped[float] = mapped_column(Float)


class InputSet(Base):
    """Images one person uploaded for one job: a digest-bound manifest, consent for named machines, and an expiry."""
    __tablename__ = 'p_input_sets'
    __table_args__ = (UniqueConstraint('member_id', 'request_id', name='uq_input_request'), Index('ix_p_input_sets_org_expiry', 'org_id', 'state', 'expires_at'))
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    org_id: Mapped[str] = mapped_column(String(32))
    project_id: Mapped[str] = mapped_column(String(32))
    member_id: Mapped[str] = mapped_column(String(32))
    request_id: Mapped[str | None] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(10))  # ready withdrawn expired
    task: Mapped[str] = mapped_column(String(16))
    manifest: Mapped[dict] = mapped_column(JSON)
    digest: Mapped[str] = mapped_column(String(64))
    consent: Mapped[dict | None] = mapped_column(JSON)
    batch_id: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[float] = mapped_column(Float)
    expires_at: Mapped[float] = mapped_column(Float)


class InputFile(Base):
    __tablename__ = 'p_input_files'
    set_id: Mapped[str] = mapped_column(ForeignKey('p_input_sets.id'), primary_key=True)
    row: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(100))
    source_sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes | None] = mapped_column(LargeBinary)  # None once expired or withdrawn


class FileOutput(Base):
    """The validated output file of one attempt."""
    __tablename__ = 'p_file_outputs'
    workload_id: Mapped[str] = mapped_column(ForeignKey('p_workloads.id'), primary_key=True)
    fence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[float] = mapped_column(Float)
