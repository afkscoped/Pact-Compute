"""Useful-work contracts, evidence, units and their own journal. No wallet, charge or meter row is changed."""
from alembic import op
import sqlalchemy as sa

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None

TABLES = ('p_board_windows', 'p_work_postings', 'p_work_units', 'p_work_evidence', 'p_work_contracts')


def upgrade():
    s = sa.String
    op.create_table('p_work_contracts',
        sa.Column('id', s(32), primary_key=True),
        sa.Column('org_id', s(32), nullable=False),
        sa.Column('project_id', s(32), nullable=False),
        sa.Column('namespace', s(10), nullable=False),
        sa.Column('workload_id', s(32)),
        sa.Column('agreement_id', s(32)),
        sa.Column('buyer_member_id', s(32), nullable=False),
        sa.Column('producer_member_id', s(32), nullable=False),
        sa.Column('tariff', sa.JSON(), nullable=False),
        sa.Column('tariff_digest', s(64), nullable=False),
        sa.Column('provenance', s(12), nullable=False),
        sa.Column('request_id', s(64)),
        sa.Column('state', s(12), nullable=False),
        sa.Column('outcome', s(12)),
        sa.Column('signatures', sa.JSON(), nullable=False),
        sa.Column('attempts', sa.JSON(), nullable=False),
        sa.Column('trace', sa.JSON(), nullable=False),
        sa.Column('hold', sa.JSON()),
        sa.Column('settlement', sa.JSON()),
        sa.Column('settled_units', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.Float(), nullable=False),
        sa.Column('closed_at', sa.Float()),
        sa.UniqueConstraint('org_id', 'request_id', name='uq_work_request'))
    op.create_index('ix_p_work_contracts_org', 'p_work_contracts', ['org_id', 'created_at'])
    for column in ('project_id', 'workload_id', 'producer_member_id'):
        op.create_index(f'ix_p_work_contracts_{column}', 'p_work_contracts', [column])
    op.create_table('p_work_evidence',
        sa.Column('id', s(32), primary_key=True),
        sa.Column('org_id', s(32), nullable=False),
        sa.Column('project_id', s(32), nullable=False),
        sa.Column('contract_id', s(32), sa.ForeignKey('p_work_contracts.id'), nullable=False),
        sa.Column('workload_id', s(32)),
        sa.Column('fence', sa.Integer(), nullable=False),
        sa.Column('seq', sa.Integer(), nullable=False),
        sa.Column('node', s(32)),
        sa.Column('tariff_digest', s(64), nullable=False),
        sa.Column('start', sa.Integer(), nullable=False),
        sa.Column('end', sa.Integer(), nullable=False),
        sa.Column('body', sa.JSON(), nullable=False),
        sa.Column('body_digest', s(64), nullable=False),
        sa.Column('disposition', s(10), nullable=False),
        sa.Column('reason', s(24), nullable=False),
        sa.Column('accepted_units', sa.Integer(), nullable=False),
        sa.Column('review', sa.JSON()),
        sa.Column('at', sa.Float(), nullable=False),
        sa.UniqueConstraint('contract_id', 'fence', 'seq', name='uq_work_evidence'))
    op.create_table('p_work_units',
        sa.Column('contract_id', s(32), sa.ForeignKey('p_work_contracts.id'), primary_key=True),
        sa.Column('unit', sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column('evidence_id', s(32), sa.ForeignKey('p_work_evidence.id'), nullable=False),
        sa.Column('state', s(10), nullable=False))
    op.create_table('p_work_postings',
        sa.Column('id', s(32), primary_key=True),
        sa.Column('seq', sa.Integer(), nullable=False),
        sa.Column('tx', s(32), nullable=False),
        sa.Column('org_id', s(32), nullable=False),
        sa.Column('namespace', s(10), nullable=False),
        sa.Column('contract_id', s(32)),
        sa.Column('account', s(60), nullable=False),
        sa.Column('kind', s(12), nullable=False),
        sa.Column('amount_mc', sa.BigInteger(), nullable=False),
        sa.Column('held_mc', sa.BigInteger(), nullable=False),
        sa.Column('key', s(160), nullable=False, unique=True),
        sa.Column('links', sa.JSON()),
        sa.Column('actor_id', s(32)),
        sa.Column('at', sa.Float(), nullable=False),
        sa.Column('prev', s(64)),
        sa.Column('digest', s(64), nullable=False),
        sa.UniqueConstraint('org_id', 'namespace', 'seq', name='uq_work_posting_seq'))
    op.create_index('ix_p_work_postings_account', 'p_work_postings', ['org_id', 'namespace', 'account'])
    op.create_index('ix_p_work_postings_contract_id', 'p_work_postings', ['contract_id'])
    op.create_table('p_board_windows',
        sa.Column('workload_id', s(32), primary_key=True),
        sa.Column('gpu_id', s(64), primary_key=True),
        sa.Column('start', sa.Float(), primary_key=True),
        sa.Column('end', sa.Float(), nullable=False),
        sa.Column('org_id', s(32), nullable=False),
        sa.Column('project_id', s(32), nullable=False),
        sa.Column('member_id', s(32), nullable=False),
        sa.Column('energy_j', sa.Float(), nullable=False))
    op.create_index('ix_p_board_windows_org', 'p_board_windows', ['org_id', 'start'])


def downgrade():
    bind = op.get_bind()
    for table in TABLES:
        if bind.execute(sa.text(f'SELECT 1 FROM {table} LIMIT 1')).first():
            raise RuntimeError(f'Preserve the records in {table} before downgrade')
    for table in TABLES:
        op.drop_table(table)
