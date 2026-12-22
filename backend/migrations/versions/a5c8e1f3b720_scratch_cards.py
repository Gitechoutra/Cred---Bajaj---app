"""Scratch card campaigns and cards. Only adds two tables.

Revision ID: a5c8e1f3b720
Revises: e7b3c9d1a246
Create Date: 2026-12-22 18:30:00

"""
import sqlalchemy as sa
from alembic import op

revision = 'a5c8e1f3b720'
down_revision = 'e7b3c9d1a246'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'scratch_campaigns',
        sa.Column('campaign_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(32), nullable=False),
        sa.Column('title', sa.String(100), nullable=False),
        sa.Column('description', sa.String(400), nullable=True),
        sa.Column('fee_category', sa.String(20), nullable=False),
        sa.Column('min_amount', sa.Numeric(14, 2), nullable=True),
        sa.Column('min_points', sa.Integer(), nullable=False),
        sa.Column('max_points', sa.Integer(), nullable=False),
        sa.Column('win_percent', sa.SmallInteger(), nullable=False),
        sa.Column('points_budget', sa.Integer(), nullable=True),
        sa.Column('per_user_limit', sa.Integer(), nullable=True),
        sa.Column('card_valid_days', sa.SmallInteger(), nullable=False),
        sa.Column('starts_at', sa.DateTime(), nullable=False),
        sa.Column('ends_at', sa.DateTime(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['users.user_id']),
        sa.PrimaryKeyConstraint('campaign_id'),
        sa.UniqueConstraint('public_id'),
    )
    op.create_table(
        'scratch_cards',
        sa.Column('card_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(32), nullable=False),
        sa.Column('campaign_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('txn_ref', sa.String(40), nullable=False),
        sa.Column('points', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('scratched_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['campaign_id'], ['scratch_campaigns.campaign_id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('card_id'),
        sa.UniqueConstraint('public_id'),
        sa.UniqueConstraint('txn_ref'),
    )
    op.create_index('ix_scratch_cards_campaign_id', 'scratch_cards', ['campaign_id'])
    op.create_index('ix_scratch_cards_user_id', 'scratch_cards', ['user_id'])
    op.create_index('ix_scratch_cards_status', 'scratch_cards', ['status'])
    op.create_index('ix_scratch_cards_created_at', 'scratch_cards', ['created_at'])


def downgrade():
    op.drop_table('scratch_cards')
    op.drop_table('scratch_campaigns')
