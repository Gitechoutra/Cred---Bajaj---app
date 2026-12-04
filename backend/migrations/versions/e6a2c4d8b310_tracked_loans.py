"""Self-tracked loans and EMIs (tracked_loans, tracked_loan_payments)

Revision ID: e6a2c4d8b310
Revises: d4b8f1c2e905
Create Date: 2026-12-03 10:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'e6a2c4d8b310'
down_revision = 'd4b8f1c2e905'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'tracked_loans',
        sa.Column('tracked_loan_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('category', sa.String(length=10), nullable=False),
        sa.Column('product_key', sa.String(length=30), nullable=False),
        sa.Column('lender_name', sa.String(length=80), nullable=False),
        sa.Column('nickname', sa.String(length=60), nullable=True),
        sa.Column('account_last4', sa.String(length=4), nullable=True),
        sa.Column('principal', sa.Numeric(14, 2), nullable=False),
        sa.Column('annual_rate', sa.Numeric(5, 2), nullable=False),
        sa.Column('tenure_months', sa.Integer(), nullable=False),
        sa.Column('first_emi_date', sa.Date(), nullable=False),
        sa.Column('emi_amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('emi_is_custom', sa.Boolean(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('closed_on', sa.Date(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('principal > 0', name='ck_tracked_loan_principal_pos'),
        sa.CheckConstraint('tenure_months > 0', name='ck_tracked_loan_tenure_pos'),
        sa.CheckConstraint('annual_rate >= 0', name='ck_tracked_loan_rate_nonneg'),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('tracked_loan_id'),
        sa.UniqueConstraint('public_id'),
    )
    with op.batch_alter_table('tracked_loans') as t:
        t.create_index('ix_tracked_loans_user_id', ['user_id'], unique=False)
        t.create_index('ix_tracked_loans_status', ['status'], unique=False)

    op.create_table(
        'tracked_loan_payments',
        sa.Column('tracked_payment_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('tracked_loan_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('paid_on', sa.Date(), nullable=False),
        sa.Column('note', sa.String(length=120), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('amount > 0', name='ck_tracked_payment_amount_pos'),
        sa.ForeignKeyConstraint(['tracked_loan_id'], ['tracked_loans.tracked_loan_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('tracked_payment_id'),
        sa.UniqueConstraint('public_id'),
    )
    with op.batch_alter_table('tracked_loan_payments') as t:
        t.create_index('ix_tracked_loan_payments_tracked_loan_id', ['tracked_loan_id'], unique=False)
        t.create_index('ix_tracked_loan_payments_user_id', ['user_id'], unique=False)


def downgrade():
    op.drop_table('tracked_loan_payments')
    op.drop_table('tracked_loans')
