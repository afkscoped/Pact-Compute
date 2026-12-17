"""Bounded public synthetic group outputs by workload and attempt."""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('p_embedding_shards',
        sa.Column('workload_id', sa.String(32), sa.ForeignKey('p_workloads.id'), primary_key=True),
        sa.Column('fence', sa.Integer(), primary_key=True),
        sa.Column('content', sa.LargeBinary(), nullable=False))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM p_embedding_shards LIMIT 1')).first():
        raise RuntimeError('Preserve existing shard outputs before downgrade')
    op.drop_table('p_embedding_shards')
