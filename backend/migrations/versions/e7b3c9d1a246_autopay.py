"""Autopay rules and their cycles. Only adds two tables.

Revision ID: e7b3c9d1a246
Revises: d4a8e2f6b913
Create Date: 2026-12-22 17:00:00

"""
import sqlalchemy as sa
from alembic import op

revision = 'e7b3c9d1a246'
down_revision = 'd4a8e2f6b913'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'autopay_rules',
        sa.Column('autopay_rule_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('target_type', sa.String(12), nullable=False),
        sa.Column('card_id', sa.Integer(), nullable=True),
        sa.Column('saved_biller_id', sa.Integer(), nullable=True),
        sa.Column('amount_rule', sa.String(10), nullable=False),
        sa.Column('fixed_amount', sa.Numeric(14, 2), nullable=True),
        sa.Column('max_amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('days_before', sa.SmallInteger(), nullable=False),
        sa.Column('status', sa.String(10), nullable=False),
        sa.Column('paused_until', sa.Date(), nullable=True),
        sa.Column('mandate_status', sa.String(16), nullable=False),
        sa.Column('mandate_ref', sa.String(64), nullable=True),
        sa.Column('last_run_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('cancelled_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.ForeignKeyConstraint(['card_id'], ['linked_cards.card_id']),
        sa.ForeignKeyConstraint(['saved_biller_id'], ['saved_billers.saved_biller_id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('autopay_rule_id'),
        sa.UniqueConstraint('public_id'),
    )
    op.create_index('ix_autopay_rules_user_id', 'autopay_rules', ['user_id'])
    op.create_index('ix_autopay_rules_card_id', 'autopay_rules', ['card_id'])
    op.create_index('ix_autopay_rules_saved_biller_id', 'autopay_rules', ['saved_biller_id'])
    op.create_index('ix_autopay_rules_status', 'autopay_rules', ['status'])
    op.create_table(
        'autopay_runs',
        sa.Column('autopay_run_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('autopay_rule_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('due_date', sa.Date(), nullable=False),
        sa.Column('amount', sa.Numeric(14, 2), nullable=True),
        sa.Column('status', sa.String(14), nullable=False),
        sa.Column('message', sa.String(255), nullable=True),
        sa.Column('bill_payment_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['autopay_rule_id'], ['autopay_rules.autopay_rule_id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.ForeignKeyConstraint(['bill_payment_id'], ['bill_payments.bill_payment_id']),
        sa.PrimaryKeyConstraint('autopay_run_id'),
        sa.UniqueConstraint('autopay_rule_id', 'due_date', name='uq_autopay_run_cycle'),
    )
    op.create_index('ix_autopay_runs_autopay_rule_id', 'autopay_runs', ['autopay_rule_id'])
    op.create_index('ix_autopay_runs_user_id', 'autopay_runs', ['user_id'])
    op.create_index('ix_autopay_runs_created_at', 'autopay_runs', ['created_at'])


def downgrade():
    op.drop_table('autopay_runs')
    op.drop_table('autopay_rules')
