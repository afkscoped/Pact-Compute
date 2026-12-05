"""campus credit wallets and ledger

Additive only: two new tables.

Revision ID: 0008
Revises: 0007
"""
from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('wallets',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('org_id', sa.String(length=32), nullable=False),
        sa.Column('member_id', sa.String(length=32), nullable=True),
        sa.Column('owner_key', sa.String(length=80), nullable=False),
        sa.Column('balance', sa.Integer(), nullable=False),
        sa.Column('held', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(['org_id'], ['organizations.id']),
        sa.ForeignKeyConstraint(['member_id'], ['members.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_key'))
    op.create_index('ix_wallets_org_id', 'wallets', ['org_id'])
    op.create_index('ix_wallets_member_id', 'wallets', ['member_id'])
    op.create_table('ledger_entries',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('wallet_id', sa.String(length=32), nullable=False),
        sa.Column('org_id', sa.String(length=32), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('amount', sa.Integer(), nullable=False),
        sa.Column('held_delta', sa.Integer(), nullable=False),
        sa.Column('balance_after', sa.Integer(), nullable=False),
        sa.Column('ref_type', sa.String(length=20), nullable=True),
        sa.Column('ref_id', sa.String(length=40), nullable=True),
        sa.Column('key', sa.String(length=120), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('actor_id', sa.String(length=32), nullable=True),
        sa.Column('created_at', sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(['wallet_id'], ['wallets.id']),
        sa.ForeignKeyConstraint(['org_id'], ['organizations.id']),
        sa.ForeignKeyConstraint(['actor_id'], ['members.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('key'))
    op.create_index('ix_ledger_entries_org_id', 'ledger_entries', ['org_id'])
    op.create_index('ix_ledger_wallet_created', 'ledger_entries', ['wallet_id', 'created_at'])


def downgrade():
    op.drop_index('ix_ledger_wallet_created', table_name='ledger_entries')
    op.drop_index('ix_ledger_entries_org_id', table_name='ledger_entries')
    op.drop_table('ledger_entries')
    op.drop_index('ix_wallets_member_id', table_name='wallets')
    op.drop_index('ix_wallets_org_id', table_name='wallets')
    op.drop_table('wallets')
