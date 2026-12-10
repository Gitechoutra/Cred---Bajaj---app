"""Platform: fee rules and benchmarks, ledger, refunds, webhook log, reconciliation, rewards, offers,
referrals, credit scores, in-app notifications, tracked loans (again), card details, money breakdown.

Only adds tables and columns; nothing existing is changed or removed. Refunds requested before this
migration get a row in `refunds` so they can be followed up in the Admin panel.

Revision ID: b6e1d4c8f027
Revises: a4d7e2b9c815
Create Date: 2026-12-10 10:00:00

"""
import secrets

import sqlalchemy as sa
from alembic import op

revision = 'b6e1d4c8f027'
down_revision = 'a4d7e2b9c815'
branch_labels = None
depends_on = None


def _backfill_refunds():
    conn = op.get_bind()
    rows = conn.execute(sa.text(
        "SELECT bill_payment_id, user_id, receipt_number, total, refund_status, refund_ref, updated_at "
        "FROM bill_payments WHERE refund_status IN ('REQUESTED', 'FAILED')")).mappings().all()
    for r in rows:
        conn.execute(sa.text(
            "INSERT INTO refunds (public_id, bill_payment_id, user_id, refund_id, amount, reason, status, provider_ref, "
            "created_at, updated_at) VALUES (:p, :b, :u, :r, :a, :w, :s, :f, :t, :t)"),
            {'p': secrets.token_hex(16), 'b': r['bill_payment_id'], 'u': r['user_id'],
             'r': f"RF{r['receipt_number']}"[:40], 'a': r['total'], 'w': 'Bill payment failed at the biller',
             's': 'PENDING' if r['refund_status'] == 'REQUESTED' else 'FAILED', 'f': r['refund_ref'],
             't': r['updated_at']})


def upgrade():
    op.create_table('webhook_events',
    sa.Column('webhook_event_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('provider', sa.String(length=30), nullable=False),
    sa.Column('event_key', sa.String(length=64), nullable=False),
    sa.Column('event_type', sa.String(length=60), nullable=True),
    sa.Column('order_ref', sa.String(length=64), nullable=True),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('deliveries', sa.Integer(), nullable=False),
    sa.Column('received_at', sa.DateTime(), nullable=False),
    sa.Column('processed_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('webhook_event_id'),
    sa.UniqueConstraint('event_key')
    )
    with op.batch_alter_table('webhook_events') as batch_op:
        batch_op.create_index('ix_webhook_events_order_ref', ['order_ref'], unique=False)
        batch_op.create_index('ix_webhook_events_received_at', ['received_at'], unique=False)

    op.create_table('app_notifications',
    sa.Column('notification_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('title', sa.String(length=120), nullable=False),
    sa.Column('body', sa.String(length=400), nullable=True),
    sa.Column('path', sa.String(length=160), nullable=True),
    sa.Column('ref_key', sa.String(length=80), nullable=False),
    sa.Column('read_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('notification_id'),
    sa.UniqueConstraint('public_id'),
    sa.UniqueConstraint('user_id', 'ref_key', name='uq_app_notification')
    )
    with op.batch_alter_table('app_notifications') as batch_op:
        batch_op.create_index('ix_app_notifications_created_at', ['created_at'], unique=False)
        batch_op.create_index('ix_app_notifications_user_id', ['user_id'], unique=False)

    op.create_table('broadcasts',
    sa.Column('broadcast_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('title', sa.String(length=120), nullable=False),
    sa.Column('body', sa.String(length=400), nullable=False),
    sa.Column('path', sa.String(length=160), nullable=True),
    sa.Column('audience', sa.String(length=12), nullable=False),
    sa.Column('recipients', sa.Integer(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('broadcast_id'),
    sa.UniqueConstraint('public_id')
    )
    op.create_table('credit_scores',
    sa.Column('score_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('score', sa.Integer(), nullable=False),
    sa.Column('bureau', sa.String(length=20), nullable=False),
    sa.Column('checked_on', sa.Date(), nullable=False),
    sa.Column('source', sa.String(length=10), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('score_id'),
    sa.UniqueConstraint('public_id')
    )
    with op.batch_alter_table('credit_scores') as batch_op:
        batch_op.create_index('ix_credit_scores_user_id', ['user_id'], unique=False)

    op.create_table('fee_benchmarks',
    sa.Column('benchmark_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('fee_category', sa.String(length=20), nullable=False),
    sa.Column('competitor', sa.String(length=60), nullable=False),
    sa.Column('percent', sa.Numeric(6, scale=3), nullable=False),
    sa.Column('flat', sa.Numeric(10, scale=2), nullable=False),
    sa.Column('source', sa.String(length=255), nullable=False),
    sa.Column('verified_on', sa.Date(), nullable=False),
    sa.Column('note', sa.String(length=255), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('benchmark_id'),
    sa.UniqueConstraint('public_id')
    )
    with op.batch_alter_table('fee_benchmarks') as batch_op:
        batch_op.create_index('ix_fee_benchmarks_fee_category', ['fee_category'], unique=False)

    op.create_table('fee_rules',
    sa.Column('fee_rule_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('fee_category', sa.String(length=20), nullable=False),
    sa.Column('bill_category', sa.String(length=30), nullable=True),
    sa.Column('payment_method', sa.String(length=20), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('percent', sa.Numeric(6, scale=3), nullable=False),
    sa.Column('flat', sa.Numeric(10, scale=2), nullable=False),
    sa.Column('slabs', sa.JSON(), nullable=True),
    sa.Column('min_fee', sa.Numeric(10, scale=2), nullable=True),
    sa.Column('max_fee', sa.Numeric(10, scale=2), nullable=True),
    sa.Column('exempt_upto', sa.Numeric(14, scale=2), nullable=True),
    sa.Column('tax_percent', sa.Numeric(5, scale=2), nullable=False),
    sa.Column('provider_percent', sa.Numeric(6, scale=3), nullable=False),
    sa.Column('effective_from', sa.DateTime(), nullable=False),
    sa.Column('effective_to', sa.DateTime(), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('override_reason', sa.String(length=255), nullable=True),
    sa.Column('replaced_by', sa.Integer(), nullable=True),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('fee_rule_id'),
    sa.UniqueConstraint('public_id')
    )
    with op.batch_alter_table('fee_rules') as batch_op:
        batch_op.create_index('ix_fee_rules_effective_from', ['effective_from'], unique=False)
        batch_op.create_index('ix_fee_rules_fee_category', ['fee_category'], unique=False)

    op.create_table('ledger_entries',
    sa.Column('entry_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('txn_ref', sa.String(length=40), nullable=False),
    sa.Column('event', sa.String(length=48), nullable=False),
    sa.Column('account', sa.String(length=30), nullable=False),
    sa.Column('direction', sa.String(length=6), nullable=False),
    sa.Column('amount', sa.Numeric(14, scale=2), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint('amount > 0', name='ck_ledger_amount_pos'),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('entry_id'),
    sa.UniqueConstraint('txn_ref', 'event', 'account', 'direction', name='uq_ledger_entry')
    )
    with op.batch_alter_table('ledger_entries') as batch_op:
        batch_op.create_index('ix_ledger_entries_account', ['account'], unique=False)
        batch_op.create_index('ix_ledger_entries_created_at', ['created_at'], unique=False)
        batch_op.create_index('ix_ledger_entries_txn_ref', ['txn_ref'], unique=False)
        batch_op.create_index('ix_ledger_entries_user_id', ['user_id'], unique=False)

    op.create_table('offers',
    sa.Column('offer_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('title', sa.String(length=100), nullable=False),
    sa.Column('description', sa.String(length=400), nullable=True),
    sa.Column('merchant', sa.String(length=80), nullable=True),
    sa.Column('terms', sa.Text(), nullable=True),
    sa.Column('url', sa.String(length=300), nullable=True),
    sa.Column('kind', sa.String(length=14), nullable=False),
    sa.Column('code', sa.String(length=20), nullable=True),
    sa.Column('value', sa.Numeric(10, scale=2), nullable=False),
    sa.Column('max_discount', sa.Numeric(10, scale=2), nullable=True),
    sa.Column('min_amount', sa.Numeric(14, scale=2), nullable=True),
    sa.Column('fee_category', sa.String(length=20), nullable=False),
    sa.Column('audience', sa.String(length=10), nullable=False),
    sa.Column('starts_at', sa.DateTime(), nullable=False),
    sa.Column('ends_at', sa.DateTime(), nullable=True),
    sa.Column('total_limit', sa.Integer(), nullable=True),
    sa.Column('per_user_limit', sa.Integer(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('offer_id'),
    sa.UniqueConstraint('code'),
    sa.UniqueConstraint('public_id')
    )
    op.create_table('platform_settings',
    sa.Column('key', sa.String(length=40), nullable=False),
    sa.Column('value', sa.JSON(), nullable=False),
    sa.Column('updated_by', sa.Integer(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['updated_by'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('key')
    )
    op.create_table('reconciliation_runs',
    sa.Column('run_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('started_by', sa.Integer(), nullable=True),
    sa.Column('started_at', sa.DateTime(), nullable=False),
    sa.Column('finished_at', sa.DateTime(), nullable=True),
    sa.Column('checked', sa.Integer(), nullable=False),
    sa.Column('updated', sa.Integer(), nullable=False),
    sa.Column('errors', sa.Integer(), nullable=False),
    sa.Column('mismatches', sa.JSON(), nullable=True),
    sa.ForeignKeyConstraint(['started_by'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('run_id'),
    sa.UniqueConstraint('public_id')
    )
    with op.batch_alter_table('reconciliation_runs') as batch_op:
        batch_op.create_index('ix_reconciliation_runs_started_at', ['started_at'], unique=False)

    op.create_table('referral_codes',
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=12), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('user_id'),
    sa.UniqueConstraint('code')
    )
    op.create_table('referrals',
    sa.Column('referral_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('referrer_id', sa.Integer(), nullable=False),
    sa.Column('referee_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('rewarded_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['referee_id'], ['users.user_id'], ),
    sa.ForeignKeyConstraint(['referrer_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('referral_id'),
    sa.UniqueConstraint('referee_id')
    )
    with op.batch_alter_table('referrals') as batch_op:
        batch_op.create_index('ix_referrals_referrer_id', ['referrer_id'], unique=False)

    op.create_table('reward_ledger',
    sa.Column('reward_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('points', sa.Integer(), nullable=False),
    sa.Column('ref_key', sa.String(length=80), nullable=False),
    sa.Column('description', sa.String(length=160), nullable=False),
    sa.Column('txn_ref', sa.String(length=40), nullable=True),
    sa.Column('expires_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('reward_id'),
    sa.UniqueConstraint('public_id'),
    sa.UniqueConstraint('ref_key')
    )
    with op.batch_alter_table('reward_ledger') as batch_op:
        batch_op.create_index('ix_reward_ledger_created_at', ['created_at'], unique=False)
        batch_op.create_index('ix_reward_ledger_txn_ref', ['txn_ref'], unique=False)
        batch_op.create_index('ix_reward_ledger_user_id', ['user_id'], unique=False)

    op.create_table('tracked_loans',
    sa.Column('tracked_loan_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('category', sa.String(length=10), nullable=False),
    sa.Column('product_key', sa.String(length=30), nullable=False),
    sa.Column('lender_name', sa.String(length=80), nullable=False),
    sa.Column('nickname', sa.String(length=60), nullable=True),
    sa.Column('account_last4', sa.String(length=4), nullable=True),
    sa.Column('principal', sa.Numeric(14, scale=2), nullable=False),
    sa.Column('annual_rate', sa.Numeric(5, scale=2), nullable=False),
    sa.Column('tenure_months', sa.Integer(), nullable=False),
    sa.Column('first_emi_date', sa.Date(), nullable=False),
    sa.Column('emi_amount', sa.Numeric(14, scale=2), nullable=False),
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
    with op.batch_alter_table('tracked_loans') as batch_op:
        batch_op.create_index('ix_tracked_loans_status', ['status'], unique=False)
        batch_op.create_index('ix_tracked_loans_user_id', ['user_id'], unique=False)

    op.create_table('offer_redemptions',
    sa.Column('redemption_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('offer_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('txn_ref', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('discount', sa.Numeric(10, scale=2), nullable=False),
    sa.Column('points', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['offer_id'], ['offers.offer_id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('redemption_id'),
    sa.UniqueConstraint('txn_ref')
    )
    with op.batch_alter_table('offer_redemptions') as batch_op:
        batch_op.create_index('ix_offer_redemptions_offer_id', ['offer_id'], unique=False)
        batch_op.create_index('ix_offer_redemptions_user_id', ['user_id'], unique=False)

    op.create_table('tracked_loan_payments',
    sa.Column('tracked_payment_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('tracked_loan_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('amount', sa.Numeric(14, scale=2), nullable=False),
    sa.Column('paid_on', sa.Date(), nullable=False),
    sa.Column('note', sa.String(length=120), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint('amount > 0', name='ck_tracked_payment_amount_pos'),
    sa.ForeignKeyConstraint(['tracked_loan_id'], ['tracked_loans.tracked_loan_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('tracked_payment_id'),
    sa.UniqueConstraint('public_id')
    )
    with op.batch_alter_table('tracked_loan_payments') as batch_op:
        batch_op.create_index('ix_tracked_loan_payments_tracked_loan_id', ['tracked_loan_id'], unique=False)
        batch_op.create_index('ix_tracked_loan_payments_user_id', ['user_id'], unique=False)

    op.create_table('refunds',
    sa.Column('refund_pk', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('public_id', sa.String(length=32), nullable=False),
    sa.Column('bill_payment_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('refund_id', sa.String(length=40), nullable=False),
    sa.Column('amount', sa.Numeric(14, scale=2), nullable=False),
    sa.Column('reason', sa.String(length=255), nullable=True),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('provider_ref', sa.String(length=64), nullable=True),
    sa.Column('error', sa.String(length=255), nullable=True),
    sa.Column('initiated_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.Column('completed_at', sa.DateTime(), nullable=True),
    sa.CheckConstraint('amount > 0', name='ck_refund_amount_pos'),
    sa.ForeignKeyConstraint(['bill_payment_id'], ['bill_payments.bill_payment_id'], ),
    sa.ForeignKeyConstraint(['initiated_by'], ['users.user_id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], ),
    sa.PrimaryKeyConstraint('refund_pk'),
    sa.UniqueConstraint('public_id'),
    sa.UniqueConstraint('refund_id')
    )
    with op.batch_alter_table('refunds') as batch_op:
        batch_op.create_index('ix_refunds_bill_payment_id', ['bill_payment_id'], unique=False)
        batch_op.create_index('ix_refunds_status', ['status'], unique=False)
        batch_op.create_index('ix_refunds_user_id', ['user_id'], unique=False)

    with op.batch_alter_table('bill_payments') as batch_op:
        batch_op.add_column(sa.Column('tax', sa.Numeric(14, scale=2), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('provider_charge', sa.Numeric(14, scale=2), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('discount', sa.Numeric(14, scale=2), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('fee_snapshot', sa.JSON(), nullable=True))

    with op.batch_alter_table('card_transfers') as batch_op:
        batch_op.add_column(sa.Column('tax', sa.Numeric(14, scale=2), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('provider_charge', sa.Numeric(14, scale=2), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('discount', sa.Numeric(14, scale=2), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('fee_snapshot', sa.JSON(), nullable=True))

    with op.batch_alter_table('linked_cards') as batch_op:
        batch_op.add_column(sa.Column('nickname', sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column('network', sa.String(length=12), nullable=True))
        batch_op.add_column(sa.Column('holder_name', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('expiry_month', sa.SmallInteger(), nullable=True))
        batch_op.add_column(sa.Column('expiry_year', sa.SmallInteger(), nullable=True))
        batch_op.add_column(sa.Column('credit_limit', sa.Numeric(14, scale=2), nullable=True))
        batch_op.add_column(sa.Column('statement_day', sa.SmallInteger(), nullable=True))
        batch_op.add_column(sa.Column('due_day', sa.SmallInteger(), nullable=True))

    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('remind_loans', sa.Boolean(), server_default=sa.true(), nullable=False))

    _backfill_refunds()


def downgrade():
    with op.batch_alter_table('users') as t:
        t.drop_column('remind_loans')
    with op.batch_alter_table('linked_cards') as t:
        t.drop_column('nickname')
        t.drop_column('network')
        t.drop_column('holder_name')
        t.drop_column('expiry_month')
        t.drop_column('expiry_year')
        t.drop_column('credit_limit')
        t.drop_column('statement_day')
        t.drop_column('due_day')
    with op.batch_alter_table('card_transfers') as t:
        t.drop_column('tax')
        t.drop_column('provider_charge')
        t.drop_column('discount')
        t.drop_column('fee_snapshot')
    with op.batch_alter_table('bill_payments') as t:
        t.drop_column('tax')
        t.drop_column('provider_charge')
        t.drop_column('discount')
        t.drop_column('fee_snapshot')
    for name in ('refunds', 'tracked_loan_payments', 'offer_redemptions', 'tracked_loans', 'reward_ledger', 'referrals', 'referral_codes', 'reconciliation_runs', 'platform_settings', 'offers', 'ledger_entries', 'fee_rules', 'fee_benchmarks', 'credit_scores', 'broadcasts', 'app_notifications', 'webhook_events'):
        op.drop_table(name)
