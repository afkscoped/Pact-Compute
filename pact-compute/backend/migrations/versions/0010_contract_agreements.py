"""contract-grounded agreements

Additive only: p_offers (producers' GPU offers with their price history) and p_agreements (consumer projects'
compiled service agreements with their protocol trace). No existing table is altered; downgrade drops only these two.

Revision ID: 0010
Revises: 0009
"""
from alembic import op
import sqlalchemy as sa


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('p_offers',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('producer_member_id', sa.String(length=32), nullable=False),
    sa.Column('pool', sa.String(length=40), nullable=False),
    sa.Column('profile', sa.String(length=24), nullable=False),
    sa.Column('max_count', sa.Integer(), nullable=False),
    sa.Column('rate_cents_hour', sa.Integer(), nullable=False),
    sa.Column('available_from', sa.Float(), nullable=False),
    sa.Column('available_until', sa.Float(), nullable=False),
    sa.Column('terms', sa.String(length=400), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('prices', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_p_offers_org_id'), 'p_offers', ['org_id'], unique=False)
    op.create_index(op.f('ix_p_offers_producer_member_id'), 'p_offers', ['producer_member_id'], unique=False)
    op.create_table('p_agreements',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('org_id', sa.String(length=32), nullable=False),
    sa.Column('offer_id', sa.String(length=32), nullable=False),
    sa.Column('project_id', sa.String(length=32), nullable=False),
    sa.Column('consumer_member_id', sa.String(length=32), nullable=False),
    sa.Column('producer_member_id', sa.String(length=32), nullable=False),
    sa.Column('source', sa.Text(), nullable=False),
    sa.Column('clauses', sa.JSON(), nullable=False),
    sa.Column('terms', sa.JSON(), nullable=False),
    sa.Column('terms_digest', sa.String(length=64), nullable=False),
    sa.Column('state', sa.String(length=12), nullable=False),
    sa.Column('grant_id', sa.String(length=32), nullable=True),
    sa.Column('trace', sa.JSON(), nullable=False),
    sa.Column('findings', sa.JSON(), nullable=True),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_p_agreements_grant_id'), 'p_agreements', ['grant_id'], unique=False)
    op.create_index(op.f('ix_p_agreements_offer_id'), 'p_agreements', ['offer_id'], unique=False)
    op.create_index('ix_p_agreements_org_state', 'p_agreements', ['org_id', 'state'], unique=False)
    op.create_index(op.f('ix_p_agreements_producer_member_id'), 'p_agreements', ['producer_member_id'], unique=False)
    op.create_index(op.f('ix_p_agreements_project_id'), 'p_agreements', ['project_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_p_agreements_project_id'), table_name='p_agreements')
    op.drop_index(op.f('ix_p_agreements_producer_member_id'), table_name='p_agreements')
    op.drop_index('ix_p_agreements_org_state', table_name='p_agreements')
    op.drop_index(op.f('ix_p_agreements_offer_id'), table_name='p_agreements')
    op.drop_index(op.f('ix_p_agreements_grant_id'), table_name='p_agreements')
    op.drop_table('p_agreements')
    op.drop_index(op.f('ix_p_offers_producer_member_id'), table_name='p_offers')
    op.drop_index(op.f('ix_p_offers_org_id'), table_name='p_offers')
    op.drop_table('p_offers')
