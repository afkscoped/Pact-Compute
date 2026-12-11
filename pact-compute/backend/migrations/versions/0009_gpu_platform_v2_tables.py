"""gpu platform v2 tables

Additive only: 28 new p_* tables for the admin-operated GPU platform (backend/pact/platform). No existing table is
altered, so the research and campus data are untouched; downgrade drops only the p_* tables.

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('p_alerts',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('check_id', sa.String(length=32), nullable=False),
    sa.Column('host', sa.String(length=63), nullable=False),
    sa.Column('service', sa.String(length=80), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('state', sa.String(length=10), nullable=False),
    sa.Column('message', sa.String(length=400), nullable=False),
    sa.Column('at', sa.Float(), nullable=False),
    sa.Column('suppressed', sa.String(length=40), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_p_alerts_check_id'), 'p_alerts', ['check_id'], unique=False)
    op.create_index('ix_p_alerts_org_at', 'p_alerts', ['org_id', 'at'], unique=False)
    op.create_table('p_audit',
    sa.Column('seq', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('actor_id', sa.String(length=32), nullable=True),
    sa.Column('actor', sa.String(length=64), nullable=False),
    sa.Column('action', sa.String(length=60), nullable=False),
    sa.Column('target_type', sa.String(length=30), nullable=False),
    sa.Column('target_id', sa.String(length=64), nullable=False),
    sa.Column('details', sa.JSON(), nullable=False),
    sa.Column('at', sa.Float(), nullable=False),
    sa.Column('prev_hash', sa.String(length=64), nullable=False),
    sa.Column('hash', sa.String(length=64), nullable=False),
    sa.PrimaryKeyConstraint('seq'),
    sa.UniqueConstraint('hash')
    )
    op.create_index(op.f('ix_p_audit_org_id'), 'p_audit', ['org_id'], unique=False)
    op.create_table('p_auth_events',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('member_id', sa.String(length=32), nullable=True),
    sa.Column('username', sa.String(length=64), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.Column('user_agent', sa.String(length=300), nullable=True),
    sa.Column('at', sa.Float(), nullable=False),
    sa.Column('details', sa.JSON(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_p_auth_events_at'), 'p_auth_events', ['at'], unique=False)
    op.create_index('ix_p_auth_events_member_at', 'p_auth_events', ['member_id', 'at'], unique=False)
    op.create_table('p_budgets',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('scope_type', sa.String(length=10), nullable=False),
    sa.Column('scope_id', sa.String(length=32), nullable=False),
    sa.Column('period', sa.String(length=10), nullable=False),
    sa.Column('limit_cents', sa.Integer(), nullable=False),
    sa.Column('burn_limit_cents_hour', sa.Integer(), nullable=True),
    sa.Column('max_concurrent_units', sa.Float(), nullable=True),
    sa.Column('soft_thresholds', sa.JSON(), nullable=False),
    sa.Column('hard_action', sa.String(length=10), nullable=False),
    sa.Column('overdraft_cents', sa.Integer(), nullable=False),
    sa.Column('notified', sa.JSON(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('org_id', 'scope_type', 'scope_id')
    )
    op.create_index(op.f('ix_p_budgets_org_id'), 'p_budgets', ['org_id'], unique=False)
    op.create_table('p_challenges',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('node_id', sa.String(length=63), nullable=False),
    sa.Column('gpu_id', sa.String(length=80), nullable=False),
    sa.Column('workload_id', sa.String(length=32), nullable=True),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('seed', sa.String(length=64), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('deadline_ms', sa.Float(), nullable=False),
    sa.Column('issued_at', sa.Float(), nullable=False),
    sa.Column('commitment', sa.String(length=64), nullable=True),
    sa.Column('committed_at', sa.Float(), nullable=True),
    sa.Column('rows', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('detail', sa.String(length=300), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_p_challenges_node_at', 'p_challenges', ['node_id', 'issued_at'], unique=False)
    op.create_table('p_checks',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('host', sa.String(length=63), nullable=False),
    sa.Column('service', sa.String(length=80), nullable=False),
    sa.Column('state', sa.String(length=10), nullable=False),
    sa.Column('state_type', sa.String(length=4), nullable=False),
    sa.Column('attempt', sa.Integer(), nullable=False),
    sa.Column('max_attempts', sa.Integer(), nullable=False),
    sa.Column('check_interval', sa.Float(), nullable=False),
    sa.Column('retry_interval', sa.Float(), nullable=False),
    sa.Column('last_check', sa.Float(), nullable=True),
    sa.Column('next_check', sa.Float(), nullable=True),
    sa.Column('last_state_change', sa.Float(), nullable=True),
    sa.Column('last_hard_change', sa.Float(), nullable=True),
    sa.Column('output', sa.String(length=400), nullable=False),
    sa.Column('perfdata', sa.String(length=400), nullable=False),
    sa.Column('history', sa.JSON(), nullable=False),
    sa.Column('flapping', sa.Boolean(), nullable=False),
    sa.Column('percent_change', sa.Float(), nullable=False),
    sa.Column('acknowledged', sa.Boolean(), nullable=False),
    sa.Column('ack_by', sa.String(length=64), nullable=True),
    sa.Column('ack_comment', sa.String(length=300), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('host', 'service')
    )
    op.create_index(op.f('ix_p_checks_host'), 'p_checks', ['host'], unique=False)
    op.create_index(op.f('ix_p_checks_org_id'), 'p_checks', ['org_id'], unique=False)
    op.create_table('p_disputes',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('workload_id', sa.String(length=32), nullable=False),
    sa.Column('node_id', sa.String(length=63), nullable=True),
    sa.Column('cents', sa.Integer(), nullable=False),
    sa.Column('reason', sa.String(length=300), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.Column('resolved_by', sa.String(length=64), nullable=True),
    sa.Column('resolved_at', sa.Float(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_p_disputes_org_id'), 'p_disputes', ['org_id'], unique=False)
    op.create_index(op.f('ix_p_disputes_workload_id'), 'p_disputes', ['workload_id'], unique=False)
    op.create_table('p_downtimes',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('host', sa.String(length=63), nullable=False),
    sa.Column('starts_at', sa.Float(), nullable=False),
    sa.Column('ends_at', sa.Float(), nullable=False),
    sa.Column('author', sa.String(length=64), nullable=False),
    sa.Column('comment', sa.String(length=300), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_p_downtimes_host'), 'p_downtimes', ['host'], unique=False)
    op.create_index(op.f('ix_p_downtimes_org_id'), 'p_downtimes', ['org_id'], unique=False)
    op.create_table('p_meter_intervals',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workload_id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('project_id', sa.String(length=32), nullable=False),
    sa.Column('member_id', sa.String(length=32), nullable=False),
    sa.Column('start', sa.Float(), nullable=False),
    sa.Column('end', sa.Float(), nullable=False),
    sa.Column('gpu_units', sa.Float(), nullable=False),
    sa.Column('rate_cents_hour', sa.Float(), nullable=False),
    sa.Column('cost_millicents', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('charged', sa.Boolean(), nullable=False),
    sa.Column('energy_j', sa.Float(), nullable=False),
    sa.Column('active_fraction', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workload_id', 'start')
    )
    op.create_index(op.f('ix_p_meter_intervals_member_id'), 'p_meter_intervals', ['member_id'], unique=False)
    op.create_index(op.f('ix_p_meter_intervals_org_id'), 'p_meter_intervals', ['org_id'], unique=False)
    op.create_index(op.f('ix_p_meter_intervals_project_id'), 'p_meter_intervals', ['project_id'], unique=False)
    op.create_index(op.f('ix_p_meter_intervals_workload_id'), 'p_meter_intervals', ['workload_id'], unique=False)
    op.create_table('p_receipts',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workload_id', sa.String(length=32), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('at', sa.Float(), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('prev_hash', sa.String(length=64), nullable=False),
    sa.Column('hash', sa.String(length=64), nullable=False),
    sa.Column('signature', sa.String(length=200), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workload_id', 'seq')
    )
    op.create_index(op.f('ix_p_receipts_workload_id'), 'p_receipts', ['workload_id'], unique=False)
    op.create_table('p_rules',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('source', sa.Text(), nullable=False),
    sa.Column('pattern', sa.String(length=30), nullable=False),
    sa.Column('params', sa.JSON(), nullable=False),
    sa.Column('ltlf', sa.String(length=300), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('created_by', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.Column('blocked_count', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_p_rules_org_id'), 'p_rules', ['org_id'], unique=False)
    op.create_table('p_settings',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('key', sa.String(length=60), nullable=False),
    sa.Column('value', sa.JSON(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('org_id', 'key')
    )
    op.create_table('p_telemetry',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('gpu_id', sa.String(length=80), nullable=False),
    sa.Column('node_id', sa.String(length=63), nullable=False),
    sa.Column('workload_id', sa.String(length=32), nullable=True),
    sa.Column('at', sa.Float(), nullable=False),
    sa.Column('metrics', sa.JSON(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_p_telemetry_gpu_at', 'p_telemetry', ['gpu_id', 'at'], unique=False)
    op.create_index(op.f('ix_p_telemetry_node_id'), 'p_telemetry', ['node_id'], unique=False)
    op.create_index(op.f('ix_p_telemetry_workload_id'), 'p_telemetry', ['workload_id'], unique=False)
    op.create_table('p_workload_events',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workload_id', sa.String(length=32), nullable=False),
    sa.Column('at', sa.Float(), nullable=False),
    sa.Column('kind', sa.String(length=30), nullable=False),
    sa.Column('message', sa.String(length=500), nullable=False),
    sa.Column('details', sa.JSON(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_p_workload_events_wl_at', 'p_workload_events', ['workload_id', 'at'], unique=False)
    op.create_table('p_departments',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('slug', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('admin_member_id', sa.String(length=32), nullable=True),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('org_id', 'slug')
    )
    op.create_index(op.f('ix_p_departments_org_id'), 'p_departments', ['org_id'], unique=False)
    op.create_table('p_node_pools',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=40), nullable=False),
    sa.Column('description', sa.String(length=300), nullable=False),
    sa.Column('provenance', sa.String(length=10), nullable=False),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('org_id', 'name')
    )
    op.create_index(op.f('ix_p_node_pools_org_id'), 'p_node_pools', ['org_id'], unique=False)
    op.create_table('p_nodes',
    sa.Column('id', sa.String(length=63), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('owner_member_id', sa.String(length=32), nullable=True),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('provenance', sa.String(length=10), nullable=False),
    sa.Column('lifecycle', sa.String(length=16), nullable=False),
    sa.Column('pool', sa.String(length=40), nullable=False),
    sa.Column('site', sa.String(length=40), nullable=False),
    sa.Column('os', sa.String(length=80), nullable=True),
    sa.Column('driver_version', sa.String(length=32), nullable=True),
    sa.Column('cuda_version', sa.String(length=16), nullable=True),
    sa.Column('cpu_cores', sa.Integer(), nullable=False),
    sa.Column('ram_gb', sa.Float(), nullable=False),
    sa.Column('labels', sa.JSON(), nullable=False),
    sa.Column('owner_limits', sa.JSON(), nullable=False),
    sa.Column('token_digest', sa.String(length=64), nullable=True),
    sa.Column('public_key', sa.Text(), nullable=True),
    sa.Column('agent_version', sa.String(length=32), nullable=True),
    sa.Column('last_seen', sa.Float(), nullable=False),
    sa.Column('clock_offset_s', sa.Float(), nullable=False),
    sa.Column('rtt_ms', sa.Float(), nullable=True),
    sa.Column('reclaimed', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_p_nodes_org_id'), 'p_nodes', ['org_id'], unique=False)
    op.create_index(op.f('ix_p_nodes_pool'), 'p_nodes', ['pool'], unique=False)
    op.create_table('p_queues',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=63), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('parent_id', sa.String(length=32), nullable=True),
    sa.Column('department_id', sa.String(length=32), nullable=True),
    sa.Column('project_id', sa.String(length=32), nullable=True),
    sa.Column('grant_id', sa.String(length=32), nullable=True),
    sa.Column('pool', sa.String(length=40), nullable=True),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('gpu_quota', sa.Float(), nullable=False),
    sa.Column('gpu_limit', sa.Float(), nullable=False),
    sa.Column('over_quota_weight', sa.Float(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('synced_at', sa.Float(), nullable=True),
    sa.Column('sync_error', sa.String(length=300), nullable=True),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['parent_id'], ['p_queues.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('org_id', 'name')
    )
    op.create_index(op.f('ix_p_queues_department_id'), 'p_queues', ['department_id'], unique=False)
    op.create_index(op.f('ix_p_queues_org_id'), 'p_queues', ['org_id'], unique=False)
    op.create_index(op.f('ix_p_queues_project_id'), 'p_queues', ['project_id'], unique=False)
    op.create_table('p_api_tokens',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('member_id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('prefix', sa.String(length=16), nullable=False),
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('scopes', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.Column('expires_at', sa.Float(), nullable=True),
    sa.Column('last_used_at', sa.Float(), nullable=True),
    sa.Column('last_used_ip', sa.String(length=64), nullable=True),
    sa.Column('revoked_at', sa.Float(), nullable=True),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], ),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('digest')
    )
    op.create_index(op.f('ix_p_api_tokens_member_id'), 'p_api_tokens', ['member_id'], unique=False)
    op.create_index(op.f('ix_p_api_tokens_org_id'), 'p_api_tokens', ['org_id'], unique=False)
    op.create_table('p_gpus',
    sa.Column('id', sa.String(length=80), nullable=False),
    sa.Column('node_id', sa.String(length=63), nullable=False),
    sa.Column('index', sa.Integer(), nullable=False),
    sa.Column('uuid', sa.String(length=80), nullable=True),
    sa.Column('model', sa.String(length=80), nullable=False),
    sa.Column('catalog_id', sa.String(length=40), nullable=True),
    sa.Column('vram_mib', sa.Integer(), nullable=False),
    sa.Column('compute_capability', sa.String(length=8), nullable=True),
    sa.Column('sharing', sa.String(length=12), nullable=False),
    sa.Column('mig_layout', sa.JSON(), nullable=False),
    sa.Column('health', sa.String(length=12), nullable=False),
    sa.Column('passport', sa.JSON(), nullable=False),
    sa.Column('perf_factor', sa.Float(), nullable=False),
    sa.Column('rep_alpha', sa.Float(), nullable=False),
    sa.Column('rep_beta', sa.Float(), nullable=False),
    sa.Column('last_metrics', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['node_id'], ['p_nodes.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('node_id', 'index')
    )
    op.create_index(op.f('ix_p_gpus_node_id'), 'p_gpus', ['node_id'], unique=False)
    op.create_table('p_mfa_factors',
    sa.Column('member_id', sa.String(length=32), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('sealed_secret', sa.String(length=300), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.Column('confirmed_at', sa.Float(), nullable=True),
    sa.Column('last_counter', sa.Integer(), nullable=False),
    sa.Column('recovery_codes', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], ),
    sa.PrimaryKeyConstraint('member_id')
    )
    op.create_table('p_projects',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('department_id', sa.String(length=32), nullable=False),
    sa.Column('slug', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('lead_member_id', sa.String(length=32), nullable=True),
    sa.Column('trusted', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['department_id'], ['p_departments.id'], ),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('org_id', 'slug')
    )
    op.create_index(op.f('ix_p_projects_department_id'), 'p_projects', ['department_id'], unique=False)
    op.create_index(op.f('ix_p_projects_org_id'), 'p_projects', ['org_id'], unique=False)
    op.create_table('p_session_meta',
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('member_id', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.Column('last_seen', sa.Float(), nullable=False),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.Column('user_agent', sa.String(length=300), nullable=True),
    sa.Column('mfa_passed', sa.Boolean(), nullable=False),
    sa.Column('revoked_at', sa.Float(), nullable=True),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], ),
    sa.PrimaryKeyConstraint('digest')
    )
    op.create_index(op.f('ix_p_session_meta_member_id'), 'p_session_meta', ['member_id'], unique=False)
    op.create_table('p_ssh_keys',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('member_id', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('public_key', sa.Text(), nullable=False),
    sa.Column('fingerprint', sa.String(length=80), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('fingerprint')
    )
    op.create_index(op.f('ix_p_ssh_keys_member_id'), 'p_ssh_keys', ['member_id'], unique=False)
    op.create_table('p_user_profiles',
    sa.Column('member_id', sa.String(length=32), nullable=False),
    sa.Column('full_name', sa.String(length=120), nullable=False),
    sa.Column('email', sa.String(length=200), nullable=True),
    sa.Column('email_verified', sa.Boolean(), nullable=False),
    sa.Column('phone', sa.String(length=40), nullable=True),
    sa.Column('external_id', sa.String(length=64), nullable=True),
    sa.Column('department_id', sa.String(length=32), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.Column('created_by', sa.String(length=32), nullable=True),
    sa.Column('password_changed_at', sa.Float(), nullable=True),
    sa.Column('failed_logins', sa.Integer(), nullable=False),
    sa.Column('locked_until', sa.Float(), nullable=True),
    sa.Column('last_login_at', sa.Float(), nullable=True),
    sa.Column('last_login_ip', sa.String(length=64), nullable=True),
    sa.Column('last_user_agent', sa.String(length=300), nullable=True),
    sa.Column('verified_person', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['department_id'], ['p_departments.id'], ),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], ),
    sa.PrimaryKeyConstraint('member_id')
    )
    op.create_index(op.f('ix_p_user_profiles_email'), 'p_user_profiles', ['email'], unique=False)
    op.create_table('p_grants',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('project_id', sa.String(length=32), nullable=False),
    sa.Column('member_id', sa.String(length=32), nullable=True),
    sa.Column('pool', sa.String(length=40), nullable=True),
    sa.Column('profile', sa.String(length=24), nullable=False),
    sa.Column('count', sa.Integer(), nullable=False),
    sa.Column('gpu_units', sa.Float(), nullable=False),
    sa.Column('starts_at', sa.Float(), nullable=False),
    sa.Column('ends_at', sa.Float(), nullable=False),
    sa.Column('preemptible', sa.Boolean(), nullable=False),
    sa.Column('budget_cents', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('reason', sa.String(length=300), nullable=False),
    sa.Column('created_by', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.Column('extensions', sa.Integer(), nullable=False),
    sa.Column('warned', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], ),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['project_id'], ['p_projects.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_p_grants_member_id'), 'p_grants', ['member_id'], unique=False)
    op.create_index(op.f('ix_p_grants_org_id'), 'p_grants', ['org_id'], unique=False)
    op.create_index(op.f('ix_p_grants_project_id'), 'p_grants', ['project_id'], unique=False)
    op.create_index('ix_p_grants_window', 'p_grants', ['org_id', 'starts_at', 'ends_at'], unique=False)
    op.create_table('p_project_members',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('project_id', sa.String(length=32), nullable=False),
    sa.Column('member_id', sa.String(length=32), nullable=False),
    sa.Column('role', sa.String(length=16), nullable=False),
    sa.Column('added_at', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], ),
    sa.ForeignKeyConstraint(['project_id'], ['p_projects.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'member_id')
    )
    op.create_index(op.f('ix_p_project_members_member_id'), 'p_project_members', ['member_id'], unique=False)
    op.create_index(op.f('ix_p_project_members_project_id'), 'p_project_members', ['project_id'], unique=False)
    op.create_table('p_workloads',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('project_id', sa.String(length=32), nullable=False),
    sa.Column('member_id', sa.String(length=32), nullable=False),
    sa.Column('queue_id', sa.String(length=32), nullable=False),
    sa.Column('grant_id', sa.String(length=32), nullable=True),
    sa.Column('name', sa.String(length=63), nullable=False),
    sa.Column('template', sa.String(length=40), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('priority_class', sa.String(length=16), nullable=False),
    sa.Column('preemptible', sa.Boolean(), nullable=False),
    sa.Column('spec', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=14), nullable=False),
    sa.Column('pending_reason', sa.JSON(), nullable=True),
    sa.Column('placement', sa.JSON(), nullable=False),
    sa.Column('provenance', sa.String(length=10), nullable=False),
    sa.Column('backend', sa.String(length=12), nullable=False),
    sa.Column('fence', sa.Integer(), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.Column('admitted_at', sa.Float(), nullable=True),
    sa.Column('started_at', sa.Float(), nullable=True),
    sa.Column('finished_at', sa.Float(), nullable=True),
    sa.Column('deadline_at', sa.Float(), nullable=True),
    sa.Column('hold_cents', sa.Integer(), nullable=False),
    sa.Column('charged_cents', sa.Integer(), nullable=False),
    sa.Column('over_quota', sa.Boolean(), nullable=False),
    sa.Column('disputed_cents', sa.Integer(), nullable=False),
    sa.Column('metered_until', sa.Float(), nullable=True),
    sa.Column('progress', sa.JSON(), nullable=False),
    sa.Column('last_checkpoint', sa.JSON(), nullable=True),
    sa.Column('verification', sa.JSON(), nullable=False),
    sa.Column('message', sa.String(length=400), nullable=False),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], ),
    sa.ForeignKeyConstraint(['org_id'], ['organizations.id'], ),
    sa.ForeignKeyConstraint(['project_id'], ['p_projects.id'], ),
    sa.ForeignKeyConstraint(['queue_id'], ['p_queues.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_p_workloads_member_id'), 'p_workloads', ['member_id'], unique=False)
    op.create_index('ix_p_workloads_org_status', 'p_workloads', ['org_id', 'status'], unique=False)
    op.create_index('ix_p_workloads_project', 'p_workloads', ['project_id', 'created_at'], unique=False)


def downgrade():
    op.drop_index('ix_p_workloads_project', table_name='p_workloads')
    op.drop_index('ix_p_workloads_org_status', table_name='p_workloads')
    op.drop_index(op.f('ix_p_workloads_member_id'), table_name='p_workloads')
    op.drop_table('p_workloads')
    op.drop_index(op.f('ix_p_project_members_project_id'), table_name='p_project_members')
    op.drop_index(op.f('ix_p_project_members_member_id'), table_name='p_project_members')
    op.drop_table('p_project_members')
    op.drop_index('ix_p_grants_window', table_name='p_grants')
    op.drop_index(op.f('ix_p_grants_project_id'), table_name='p_grants')
    op.drop_index(op.f('ix_p_grants_org_id'), table_name='p_grants')
    op.drop_index(op.f('ix_p_grants_member_id'), table_name='p_grants')
    op.drop_table('p_grants')
    op.drop_index(op.f('ix_p_user_profiles_email'), table_name='p_user_profiles')
    op.drop_table('p_user_profiles')
    op.drop_index(op.f('ix_p_ssh_keys_member_id'), table_name='p_ssh_keys')
    op.drop_table('p_ssh_keys')
    op.drop_index(op.f('ix_p_session_meta_member_id'), table_name='p_session_meta')
    op.drop_table('p_session_meta')
    op.drop_index(op.f('ix_p_projects_org_id'), table_name='p_projects')
    op.drop_index(op.f('ix_p_projects_department_id'), table_name='p_projects')
    op.drop_table('p_projects')
    op.drop_table('p_mfa_factors')
    op.drop_index(op.f('ix_p_gpus_node_id'), table_name='p_gpus')
    op.drop_table('p_gpus')
    op.drop_index(op.f('ix_p_api_tokens_org_id'), table_name='p_api_tokens')
    op.drop_index(op.f('ix_p_api_tokens_member_id'), table_name='p_api_tokens')
    op.drop_table('p_api_tokens')
    op.drop_index(op.f('ix_p_queues_project_id'), table_name='p_queues')
    op.drop_index(op.f('ix_p_queues_org_id'), table_name='p_queues')
    op.drop_index(op.f('ix_p_queues_department_id'), table_name='p_queues')
    op.drop_table('p_queues')
    op.drop_index(op.f('ix_p_nodes_pool'), table_name='p_nodes')
    op.drop_index(op.f('ix_p_nodes_org_id'), table_name='p_nodes')
    op.drop_table('p_nodes')
    op.drop_index(op.f('ix_p_node_pools_org_id'), table_name='p_node_pools')
    op.drop_table('p_node_pools')
    op.drop_index(op.f('ix_p_departments_org_id'), table_name='p_departments')
    op.drop_table('p_departments')
    op.drop_index('ix_p_workload_events_wl_at', table_name='p_workload_events')
    op.drop_table('p_workload_events')
    op.drop_index(op.f('ix_p_telemetry_workload_id'), table_name='p_telemetry')
    op.drop_index(op.f('ix_p_telemetry_node_id'), table_name='p_telemetry')
    op.drop_index('ix_p_telemetry_gpu_at', table_name='p_telemetry')
    op.drop_table('p_telemetry')
    op.drop_table('p_settings')
    op.drop_index(op.f('ix_p_rules_org_id'), table_name='p_rules')
    op.drop_table('p_rules')
    op.drop_index(op.f('ix_p_receipts_workload_id'), table_name='p_receipts')
    op.drop_table('p_receipts')
    op.drop_index(op.f('ix_p_meter_intervals_workload_id'), table_name='p_meter_intervals')
    op.drop_index(op.f('ix_p_meter_intervals_project_id'), table_name='p_meter_intervals')
    op.drop_index(op.f('ix_p_meter_intervals_org_id'), table_name='p_meter_intervals')
    op.drop_index(op.f('ix_p_meter_intervals_member_id'), table_name='p_meter_intervals')
    op.drop_table('p_meter_intervals')
    op.drop_index(op.f('ix_p_downtimes_org_id'), table_name='p_downtimes')
    op.drop_index(op.f('ix_p_downtimes_host'), table_name='p_downtimes')
    op.drop_table('p_downtimes')
    op.drop_index(op.f('ix_p_disputes_workload_id'), table_name='p_disputes')
    op.drop_index(op.f('ix_p_disputes_org_id'), table_name='p_disputes')
    op.drop_table('p_disputes')
    op.drop_index(op.f('ix_p_checks_org_id'), table_name='p_checks')
    op.drop_index(op.f('ix_p_checks_host'), table_name='p_checks')
    op.drop_table('p_checks')
    op.drop_index('ix_p_challenges_node_at', table_name='p_challenges')
    op.drop_table('p_challenges')
    op.drop_index(op.f('ix_p_budgets_org_id'), table_name='p_budgets')
    op.drop_table('p_budgets')
    op.drop_index('ix_p_auth_events_member_at', table_name='p_auth_events')
    op.drop_index(op.f('ix_p_auth_events_at'), table_name='p_auth_events')
    op.drop_table('p_auth_events')
    op.drop_index(op.f('ix_p_audit_org_id'), table_name='p_audit')
    op.drop_table('p_audit')
    op.drop_index('ix_p_alerts_org_at', table_name='p_alerts')
    op.drop_index(op.f('ix_p_alerts_check_id'), table_name='p_alerts')
    op.drop_table('p_alerts')
