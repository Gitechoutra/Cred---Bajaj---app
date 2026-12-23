"""Kredo Coins store redemptions. Only adds one table.

Revision ID: b6d2f8a4c913
Revises: a5c8e1f3b720
Create Date: 2026-12-23 16:00:00

"""
import sqlalchemy as sa
from alembic import op

revision = 'b6d2f8a4c913'
down_revision = 'a5c8e1f3b720'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'coin_redemptions',
        sa.Column('redemption_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('item_key', sa.String(20), nullable=False),
        sa.Column('coins', sa.Integer(), nullable=False),
        sa.Column('offer_id', sa.Integer(), nullable=False),
        sa.Column('request_id', sa.String(40), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.ForeignKeyConstraint(['offer_id'], ['offers.offer_id']),
        sa.PrimaryKeyConstraint('redemption_id'),
        sa.UniqueConstraint('public_id'),
        sa.UniqueConstraint('offer_id'),
        sa.UniqueConstraint('user_id', 'request_id', name='uq_coin_redemption_request'),
    )
    op.create_index('ix_coin_redemptions_user_id', 'coin_redemptions', ['user_id'])
    op.create_index('ix_coin_redemptions_created_at', 'coin_redemptions', ['created_at'])


def downgrade():
    op.drop_index('ix_coin_redemptions_created_at', table_name='coin_redemptions')
    op.drop_index('ix_coin_redemptions_user_id', table_name='coin_redemptions')
    op.drop_table('coin_redemptions')
