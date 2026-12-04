"""Credit card to own bank account transfers (bank_accounts, card_transfers)

New tables only; no existing table or row is changed.

Revision ID: b5e1c7d3f902
Revises: a9c4e2f7b1d6
Create Date: 2026-12-04 12:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'b5e1c7d3f902'
down_revision = 'a9c4e2f7b1d6'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'bank_accounts',
        sa.Column('bank_account_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('holder_name', sa.String(length=100), nullable=True),
        sa.Column('name_at_bank', sa.String(length=100), nullable=True),
        sa.Column('account_number_encrypted', sa.Text(), nullable=True),
        sa.Column('account_hash', sa.String(length=64), nullable=False),
        sa.Column('last4', sa.String(length=4), nullable=False),
        sa.Column('ifsc', sa.String(length=11), nullable=False),
        sa.Column('bank_name', sa.String(length=100), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('provider', sa.String(length=30), nullable=False),
        sa.Column('verification_ref', sa.String(length=80), nullable=True),
        sa.Column('failure_reason', sa.String(length=255), nullable=True),
        sa.Column('verified_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('bank_account_id'),
        sa.UniqueConstraint('public_id'),
        sa.UniqueConstraint('user_id', 'account_hash', name='uq_bank_account_user_hash'),
    )
    with op.batch_alter_table('bank_accounts') as t:
        t.create_index('ix_bank_accounts_user_id', ['user_id'], unique=False)
        t.create_index('ix_bank_accounts_status', ['status'], unique=False)

    op.create_table(
        'card_transfers',
        sa.Column('transfer_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('card_id', sa.Integer(), nullable=False),
        sa.Column('bank_account_id', sa.Integer(), nullable=False),
        sa.Column('saved_biller_id', sa.Integer(), nullable=True),
        sa.Column('bill_name', sa.String(length=120), nullable=True),
        sa.Column('bill_category', sa.String(length=30), nullable=True),
        sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('fee', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('total', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('provider', sa.String(length=30), nullable=False),
        sa.Column('provider_mode', sa.String(length=10), nullable=False),
        sa.Column('txn_ref', sa.String(length=40), nullable=False),
        sa.Column('provider_ref', sa.String(length=80), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('failure_reason', sa.String(length=255), nullable=True),
        sa.Column('bank_ref', sa.String(length=80), nullable=True),
        sa.Column('charged_card_last4', sa.String(length=4), nullable=True),
        sa.Column('verified_via', sa.String(length=30), nullable=True),
        sa.Column('idempotency_key', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.Column('last_reconciled_at', sa.DateTime(), nullable=True),
        sa.CheckConstraint('amount > 0', name='ck_card_transfer_amount_pos'),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.ForeignKeyConstraint(['card_id'], ['linked_cards.card_id']),
        sa.ForeignKeyConstraint(['bank_account_id'], ['bank_accounts.bank_account_id']),
        sa.ForeignKeyConstraint(['saved_biller_id'], ['saved_billers.saved_biller_id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('transfer_id'),
        sa.UniqueConstraint('public_id'),
        sa.UniqueConstraint('txn_ref'),
        sa.UniqueConstraint('provider_ref'),
        sa.UniqueConstraint('user_id', 'idempotency_key', name='uq_card_transfer_idempotency'),
    )
    with op.batch_alter_table('card_transfers') as t:
        t.create_index('ix_card_transfers_user_id', ['user_id'], unique=False)
        t.create_index('ix_card_transfers_card_id', ['card_id'], unique=False)
        t.create_index('ix_card_transfers_bank_account_id', ['bank_account_id'], unique=False)
        t.create_index('ix_card_transfers_saved_biller_id', ['saved_biller_id'], unique=False)
        t.create_index('ix_card_transfers_status', ['status'], unique=False)
        t.create_index('ix_card_transfers_created_at', ['created_at'], unique=False)


def downgrade():
    op.drop_table('card_transfers')
    op.drop_table('bank_accounts')
