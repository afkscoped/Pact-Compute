"""Private input files with consent and expiry, and the validated output of each attempt."""
from alembic import op
import sqlalchemy as sa

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade():
    s = sa.String
    op.create_table('p_input_sets',
        sa.Column('id', s(32), primary_key=True),
        sa.Column('org_id', s(32), nullable=False),
        sa.Column('project_id', s(32), nullable=False),
        sa.Column('member_id', s(32), nullable=False),
        sa.Column('request_id', s(64)),
        sa.Column('state', s(10), nullable=False),
        sa.Column('task', s(16), nullable=False),
        sa.Column('manifest', sa.JSON(), nullable=False),
        sa.Column('digest', s(64), nullable=False),
        sa.Column('consent', sa.JSON()),
        sa.Column('batch_id', s(32)),
        sa.Column('created_at', sa.Float(), nullable=False),
        sa.Column('expires_at', sa.Float(), nullable=False),
        sa.UniqueConstraint('member_id', 'request_id', name='uq_input_request'))
    op.create_index('ix_p_input_sets_org_expiry', 'p_input_sets', ['org_id', 'state', 'expires_at'])
    op.create_table('p_input_files',
        sa.Column('set_id', s(32), sa.ForeignKey('p_input_sets.id'), primary_key=True),
        sa.Column('row', sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column('name', s(100), nullable=False),
        sa.Column('source_sha256', s(64), nullable=False),
        sa.Column('content', sa.LargeBinary()))
    op.create_table('p_file_outputs',
        sa.Column('workload_id', s(32), sa.ForeignKey('p_workloads.id'), primary_key=True),
        sa.Column('fence', sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column('sha256', s(64), nullable=False),
        sa.Column('content', sa.LargeBinary(), nullable=False),
        sa.Column('created_at', sa.Float(), nullable=False))


def downgrade():
    bind = op.get_bind()
    for table in ('p_file_outputs', 'p_input_files', 'p_input_sets'):
        if bind.execute(sa.text(f'SELECT 1 FROM {table} LIMIT 1')).first():
            raise RuntimeError(f'Export or delete the records in {table} before downgrade')
    for table in ('p_file_outputs', 'p_input_files', 'p_input_sets'):
        op.drop_table(table)
