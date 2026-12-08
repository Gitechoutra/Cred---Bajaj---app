"""Remove Loans & EMIs: drop the linked-loan, loan-payment and self-tracked loan tables and users.remind_loans.

The "Loan EMI" bill category (Bills & Payments) is not affected: it never used these tables.
Support tickets filed under the retired LOAN category move to OTHER, and reminder log rows for
loans are deleted. The downgrade recreates the tables empty: their data cannot be brought back.

Revision ID: d1f6a8c3e297
Revises: a7e3d9c1b582
Create Date: 2026-12-08 13:00:00

"""
import sqlalchemy as sa
from alembic import op

revision = 'd1f6a8c3e297'
down_revision = 'a7e3d9c1b582'
branch_labels = None
depends_on = None

# Children before parents (foreign keys).
LOAN_TABLES = ('tracked_loan_payments', 'tracked_loans', 'loan_payments', 'loan_link_attempts',
               'loan_accounts', 'loan_providers')


def upgrade():
    conn = op.get_bind()
    existing = set(sa.inspect(conn).get_table_names())
    conn.execute(sa.text("UPDATE support_tickets SET category = 'OTHER' WHERE category = 'LOAN'"))
    conn.execute(sa.text("DELETE FROM reminder_logs WHERE item_type IN ('LOAN', 'TRACKED_LOAN')"))
    for name in LOAN_TABLES:
        if name in existing:
            op.drop_table(name)
    with op.batch_alter_table('users') as t:
        t.drop_column('remind_loans')


def downgrade():
    with op.batch_alter_table('users') as t:
        t.add_column(sa.Column('remind_loans', sa.Boolean(), nullable=False, server_default=sa.true()))

    op.create_table('loan_providers',
    sa.Column('provider_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('display_name', sa.String(length=100), nullable=False),
    sa.Column('adapter', sa.String(length=30), nullable=True),
    sa.Column('verification_method', sa.String(length=20), nullable=False),
    sa.Column('logo_url', sa.String(length=255), nullable=True),
    sa.Column('brand_color', sa.String(length=7), nullable=True),
    sa.Column('required_identifiers', sa.JSON(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('sort_order', sa.SmallInteger(), nullable=False),
    sa.Column('created_on', sa.DateTime(), nullable=False),
    sa.Column('updated_on', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('provider_id'),
    sa.UniqueConstraint('code')
    )

    op.create_table('loan_accounts',
    sa.Column('loan_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('provider_id', sa.Integer(), nullable=False),
    sa.Column('account_ref_hash', sa.String(length=64), nullable=False),
    sa.Column('account_ref_encrypted', sa.Text(), nullable=False),
    sa.Column('account_last4', sa.String(length=4), nullable=False),
    sa.Column('customer_ref_encrypted', sa.Text(), nullable=True),
    sa.Column('provider_reference', sa.String(length=128), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('product_name', sa.String(length=80), nullable=True),
    sa.Column('loan_status', sa.String(length=30), nullable=True),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('sanctioned_amount', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('outstanding_balance', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('emi_amount', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('next_due_date', sa.Date(), nullable=True),
    sa.Column('data_as_of', sa.DateTime(), nullable=True),
    sa.Column('verified_at', sa.DateTime(), nullable=True),
    sa.Column('created_on', sa.DateTime(), nullable=False),
    sa.Column('updated_on', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['provider_id'], ['loan_providers.provider_id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('loan_id'),
    sa.UniqueConstraint('public_id'),
    sa.UniqueConstraint('user_id', 'provider_id', 'account_ref_hash', name='uq_loan_user_account')
    )
    op.create_index('ix_loan_accounts_account_ref_hash', 'loan_accounts', ['account_ref_hash'], unique=False)
    op.create_index('ix_loan_accounts_provider_id', 'loan_accounts', ['provider_id'], unique=False)
    op.create_index('ix_loan_accounts_status', 'loan_accounts', ['status'], unique=False)
    op.create_index('ix_loan_accounts_user_id', 'loan_accounts', ['user_id'], unique=False)

    op.create_table('loan_link_attempts',
    sa.Column('attempt_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('provider_id', sa.Integer(), nullable=False),
    sa.Column('account_ref_hash', sa.String(length=64), nullable=False),
    sa.Column('account_ref_encrypted', sa.Text(), nullable=False),
    sa.Column('account_last4', sa.String(length=4), nullable=False),
    sa.Column('customer_ref_encrypted', sa.Text(), nullable=True),
    sa.Column('otp_hash', sa.String(length=255), nullable=True),
    sa.Column('provider_session_ref', sa.String(length=128), nullable=True),
    sa.Column('provider_state_encrypted', sa.Text(), nullable=True),
    sa.Column('challenge_destination', sa.String(length=40), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('max_attempts', sa.Integer(), nullable=False),
    sa.Column('failure_code', sa.String(length=40), nullable=True),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('created_on', sa.DateTime(), nullable=False),
    sa.Column('updated_on', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['provider_id'], ['loan_providers.provider_id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('attempt_id'),
    sa.UniqueConstraint('public_id')
    )
    op.create_index('ix_loan_link_attempts_account_ref_hash', 'loan_link_attempts', ['account_ref_hash'], unique=False)
    op.create_index('ix_loan_link_attempts_created_on', 'loan_link_attempts', ['created_on'], unique=False)
    op.create_index('ix_loan_link_attempts_status', 'loan_link_attempts', ['status'], unique=False)
    op.create_index('ix_loan_link_attempts_user_id', 'loan_link_attempts', ['user_id'], unique=False)

    op.create_table('loan_payments',
    sa.Column('payment_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('loan_id', sa.Integer(), nullable=False),
    sa.Column('linked_card_id', sa.Integer(), nullable=True),
    sa.Column('payment_type', sa.String(length=20), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('fee', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('total', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('provider', sa.String(length=30), nullable=False),
    sa.Column('provider_mode', sa.String(length=10), nullable=False),
    sa.Column('provider_order_id', sa.String(length=64), nullable=False),
    sa.Column('provider_payment_id', sa.String(length=64), nullable=True),
    sa.Column('payment_method', sa.String(length=30), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('settlement_status', sa.String(length=20), nullable=False),
    sa.Column('verified_via', sa.String(length=30), nullable=True),
    sa.Column('failure_reason', sa.String(length=255), nullable=True),
    sa.Column('idempotency_key', sa.String(length=64), nullable=False),
    sa.Column('receipt_number', sa.String(length=40), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.Column('completed_at', sa.DateTime(), nullable=True),
    sa.Column('last_reconciled_at', sa.DateTime(), nullable=True),
    sa.CheckConstraint('amount > 0', name='ck_loan_payment_amount_pos'),
    sa.ForeignKeyConstraint(['linked_card_id'], ['linked_cards.card_id'], ),
    sa.ForeignKeyConstraint(['loan_id'], ['loan_accounts.loan_id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('payment_id'),
    sa.UniqueConstraint('provider_order_id'),
    sa.UniqueConstraint('provider_payment_id'),
    sa.UniqueConstraint('public_id'),
    sa.UniqueConstraint('receipt_number'),
    sa.UniqueConstraint('user_id', 'idempotency_key', name='uq_loan_payment_idempotency')
    )
    op.create_index('ix_loan_payments_linked_card_id', 'loan_payments', ['linked_card_id'], unique=False)
    op.create_index('ix_loan_payments_loan_id', 'loan_payments', ['loan_id'], unique=False)
    op.create_index('ix_loan_payments_status', 'loan_payments', ['status'], unique=False)
    op.create_index('ix_loan_payments_user_id', 'loan_payments', ['user_id'], unique=False)

    op.create_table('tracked_loans',
    sa.Column('tracked_loan_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('category', sa.String(length=10), nullable=False),
    sa.Column('product_key', sa.String(length=30), nullable=False),
    sa.Column('lender_name', sa.String(length=80), nullable=False),
    sa.Column('nickname', sa.String(length=60), nullable=True),
    sa.Column('account_last4', sa.String(length=4), nullable=True),
    sa.Column('principal', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('annual_rate', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('tenure_months', sa.Integer(), nullable=False),
    sa.Column('first_emi_date', sa.Date(), nullable=False),
    sa.Column('emi_amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('emi_is_custom', sa.Boolean(), nullable=False),
    sa.Column('details_json', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('closed_on', sa.Date(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint('annual_rate >= 0', name='ck_tracked_loan_rate_nonneg'),
    sa.CheckConstraint('principal > 0', name='ck_tracked_loan_principal_pos'),
    sa.CheckConstraint('tenure_months > 0', name='ck_tracked_loan_tenure_pos'),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('tracked_loan_id'),
    sa.UniqueConstraint('public_id')
    )
    op.create_index('ix_tracked_loans_status', 'tracked_loans', ['status'], unique=False)
    op.create_index('ix_tracked_loans_user_id', 'tracked_loans', ['user_id'], unique=False)

    op.create_table('tracked_loan_payments',
    sa.Column('tracked_payment_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('tracked_loan_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('paid_on', sa.Date(), nullable=False),
    sa.Column('note', sa.String(length=120), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint('amount > 0', name='ck_tracked_payment_amount_pos'),
    sa.ForeignKeyConstraint(['tracked_loan_id'], ['tracked_loans.tracked_loan_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('tracked_payment_id'),
    sa.UniqueConstraint('public_id')
    )
    op.create_index('ix_tracked_loan_payments_tracked_loan_id', 'tracked_loan_payments', ['tracked_loan_id'], unique=False)
    op.create_index('ix_tracked_loan_payments_user_id', 'tracked_loan_payments', ['user_id'], unique=False)
