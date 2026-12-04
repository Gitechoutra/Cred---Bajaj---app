"""Bills & Payments (bill_categories, billers, saved_billers, bill_payments)

Revision ID: f3b7d1e9a425
Revises: e6a2c4d8b310
Create Date: 2026-12-03 15:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'f3b7d1e9a425'
down_revision = 'e6a2c4d8b310'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'bill_categories',
        sa.Column('category_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('code', sa.String(length=30), nullable=False),
        sa.Column('group_code', sa.String(length=30), nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column('emoji', sa.String(length=16), nullable=True),
        sa.Column('flow', sa.String(length=10), nullable=False),
        sa.Column('sort_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('category_id'),
        sa.UniqueConstraint('code'),
    )
    with op.batch_alter_table('bill_categories') as t:
        t.create_index('ix_bill_categories_group_code', ['group_code'], unique=False)

    op.create_table(
        'billers',
        sa.Column('biller_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('code', sa.String(length=60), nullable=False),
        sa.Column('category_code', sa.String(length=30), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('state', sa.String(length=60), nullable=True),
        sa.Column('account_label', sa.String(length=80), nullable=True),
        sa.Column('account_pattern', sa.String(length=120), nullable=True),
        sa.Column('account_hint', sa.String(length=120), nullable=True),
        sa.Column('provider_biller_id', sa.String(length=80), nullable=True),
        sa.Column('sort_order', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('biller_id'),
        sa.UniqueConstraint('code'),
    )
    with op.batch_alter_table('billers') as t:
        t.create_index('ix_billers_category_code', ['category_code'], unique=False)
        t.create_index('ix_billers_state', ['state'], unique=False)

    op.create_table(
        'saved_billers',
        sa.Column('saved_biller_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('category_code', sa.String(length=30), nullable=False),
        sa.Column('biller_code', sa.String(length=60), nullable=True),
        sa.Column('biller_name', sa.String(length=120), nullable=True),
        sa.Column('nickname', sa.String(length=60), nullable=True),
        sa.Column('account_label', sa.String(length=120), nullable=False),
        sa.Column('details_encrypted', sa.Text(), nullable=False),
        sa.Column('account_hash', sa.String(length=64), nullable=False),
        sa.Column('is_favourite', sa.Boolean(), nullable=False),
        sa.Column('amount', sa.Numeric(14, 2), nullable=True),
        sa.Column('frequency', sa.String(length=12), nullable=True),
        sa.Column('next_due_date', sa.Date(), nullable=True),
        sa.Column('last_paid_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('saved_biller_id'),
        sa.UniqueConstraint('public_id'),
        sa.UniqueConstraint('user_id', 'category_code', 'account_hash', name='uq_saved_biller_account'),
    )
    with op.batch_alter_table('saved_billers') as t:
        t.create_index('ix_saved_billers_user_id', ['user_id'], unique=False)
        t.create_index('ix_saved_billers_next_due_date', ['next_due_date'], unique=False)

    op.create_table(
        'bill_payments',
        sa.Column('bill_payment_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('saved_biller_id', sa.Integer(), nullable=True),
        sa.Column('category_code', sa.String(length=30), nullable=False),
        sa.Column('biller_code', sa.String(length=60), nullable=True),
        sa.Column('biller_name', sa.String(length=120), nullable=True),
        sa.Column('account_label', sa.String(length=120), nullable=False),
        sa.Column('details_encrypted', sa.Text(), nullable=True),
        sa.Column('account_hash', sa.String(length=64), nullable=False),
        sa.Column('bill_ref', sa.String(length=80), nullable=True),
        sa.Column('plan_id', sa.String(length=80), nullable=True),
        sa.Column('plan_description', sa.String(length=255), nullable=True),
        sa.Column('amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('fee', sa.Numeric(14, 2), nullable=False),
        sa.Column('total', sa.Numeric(14, 2), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('provider', sa.String(length=30), nullable=False),
        sa.Column('provider_mode', sa.String(length=10), nullable=False),
        sa.Column('provider_order_id', sa.String(length=64), nullable=False),
        sa.Column('provider_payment_id', sa.String(length=64), nullable=True),
        sa.Column('payment_method', sa.String(length=30), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('failure_reason', sa.String(length=255), nullable=True),
        sa.Column('verified_via', sa.String(length=30), nullable=True),
        sa.Column('fulfilment_provider', sa.String(length=30), nullable=True),
        sa.Column('fulfilment_status', sa.String(length=20), nullable=False),
        sa.Column('fulfilment_ref', sa.String(length=80), nullable=True),
        sa.Column('fulfilment_message', sa.String(length=255), nullable=True),
        sa.Column('fulfilled_at', sa.DateTime(), nullable=True),
        sa.Column('refund_status', sa.String(length=20), nullable=False),
        sa.Column('refund_ref', sa.String(length=64), nullable=True),
        sa.Column('idempotency_key', sa.String(length=64), nullable=False),
        sa.Column('receipt_number', sa.String(length=40), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.Column('last_reconciled_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint('amount > 0', name='ck_bill_payment_amount_pos'),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.ForeignKeyConstraint(['saved_biller_id'], ['saved_billers.saved_biller_id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('bill_payment_id'),
        sa.UniqueConstraint('public_id'),
        sa.UniqueConstraint('provider_order_id'),
        sa.UniqueConstraint('provider_payment_id'),
        sa.UniqueConstraint('receipt_number'),
        sa.UniqueConstraint('user_id', 'idempotency_key', name='uq_bill_payment_idempotency'),
    )
    with op.batch_alter_table('bill_payments') as t:
        t.create_index('ix_bill_payments_user_id', ['user_id'], unique=False)
        t.create_index('ix_bill_payments_saved_biller_id', ['saved_biller_id'], unique=False)
        t.create_index('ix_bill_payments_category_code', ['category_code'], unique=False)
        t.create_index('ix_bill_payments_account_hash', ['account_hash'], unique=False)
        t.create_index('ix_bill_payments_status', ['status'], unique=False)
        t.create_index('ix_bill_payments_created_at', ['created_at'], unique=False)


def downgrade():
    op.drop_table('bill_payments')
    op.drop_table('saved_billers')
    op.drop_table('billers')
    op.drop_table('bill_categories')
