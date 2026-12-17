"""Add the experimental work journal without changing any wallet or historical charge."""
from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('p_shadow_entries',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('org_id', sa.String(32), nullable=False),
        sa.Column('project_id', sa.String(32), nullable=False),
        sa.Column('workload_id', sa.String(32), sa.ForeignKey('p_workloads.id'), nullable=False),
        sa.Column('actor_id', sa.String(32), nullable=False),
        sa.Column('created_at', sa.Float(), nullable=False),
        sa.Column('refunded', sa.Integer(), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('digest', sa.String(64), nullable=False),
        sa.UniqueConstraint('workload_id', 'refunded', name='uq_shadow_prefix'))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM p_shadow_entries LIMIT 1')).first():
        raise RuntimeError('Preserve existing shadow evidence before downgrade')
    op.drop_table('p_shadow_entries')
