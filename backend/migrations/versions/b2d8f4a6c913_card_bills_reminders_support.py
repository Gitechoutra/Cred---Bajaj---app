"""Card bills, due-date reminders and support tickets

Revision ID: b2d8f4a6c913
Revises: a9c4e2f7b1d6
Create Date: 2026-12-04 15:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'b2d8f4a6c913'
down_revision = 'a9c4e2f7b1d6'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'card_bills',
        sa.Column('card_bill_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('linked_card_id', sa.Integer(), nullable=False),
        sa.Column('statement_date', sa.Date(), nullable=True),
        sa.Column('due_date', sa.Date(), nullable=False),
        sa.Column('total_due', sa.Numeric(14, 2), nullable=False),
        sa.Column('minimum_due', sa.Numeric(14, 2), nullable=False),
        sa.Column('paid_amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('source', sa.String(length=10), nullable=False),
        sa.Column('paid_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint('total_due >= 0', name='ck_card_bill_total_nonneg'),
        sa.CheckConstraint('minimum_due >= 0', name='ck_card_bill_min_nonneg'),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.ForeignKeyConstraint(['linked_card_id'], ['linked_cards.card_id']),
        sa.PrimaryKeyConstraint('card_bill_id'),
        sa.UniqueConstraint('public_id'),
    )
    with op.batch_alter_table('card_bills') as t:
        t.create_index('ix_card_bills_user_id', ['user_id'], unique=False)
        t.create_index('ix_card_bills_linked_card_id', ['linked_card_id'], unique=False)
        t.create_index('ix_card_bills_due_date', ['due_date'], unique=False)
        t.create_index('ix_card_bills_status', ['status'], unique=False)

    op.create_table(
        'reminder_logs',
        sa.Column('reminder_log_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('item_type', sa.String(length=20), nullable=False),
        sa.Column('item_ref', sa.String(length=40), nullable=False),
        sa.Column('due_date', sa.Date(), nullable=False),
        sa.Column('milestone', sa.String(length=10), nullable=False),
        sa.Column('channel', sa.String(length=10), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('reminder_log_id'),
        sa.UniqueConstraint('user_id', 'item_type', 'item_ref', 'due_date', 'milestone', 'channel', name='uq_reminder_once'),
    )
    with op.batch_alter_table('reminder_logs') as t:
        t.create_index('ix_reminder_logs_user_id', ['user_id'], unique=False)
        t.create_index('ix_reminder_logs_created_at', ['created_at'], unique=False)

    op.create_table(
        'support_tickets',
        sa.Column('ticket_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('reference', sa.String(length=16), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('subject', sa.String(length=120), nullable=False),
        sa.Column('category', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=24), nullable=False),
        sa.Column('priority', sa.String(length=10), nullable=False),
        sa.Column('payment_ref', sa.String(length=40), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('last_message_at', sa.DateTime(), nullable=False),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('ticket_id'),
        sa.UniqueConstraint('public_id'),
        sa.UniqueConstraint('reference'),
    )
    with op.batch_alter_table('support_tickets') as t:
        t.create_index('ix_support_tickets_user_id', ['user_id'], unique=False)
        t.create_index('ix_support_tickets_status', ['status'], unique=False)
        t.create_index('ix_support_tickets_created_at', ['created_at'], unique=False)

    op.create_table(
        'ticket_messages',
        sa.Column('message_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('ticket_id', sa.Integer(), nullable=False),
        sa.Column('author_user_id', sa.Integer(), nullable=True),
        sa.Column('author_role', sa.String(length=10), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['ticket_id'], ['support_tickets.ticket_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['author_user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('message_id'),
        sa.UniqueConstraint('public_id'),
    )
    with op.batch_alter_table('ticket_messages') as t:
        t.create_index('ix_ticket_messages_ticket_id', ['ticket_id'], unique=False)

    with op.batch_alter_table('users') as t:
        for name in ('reminders_enabled', 'remind_cards', 'remind_bills', 'remind_loans'):
            t.add_column(sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    with op.batch_alter_table('users') as t:
        for name in ('remind_loans', 'remind_bills', 'remind_cards', 'reminders_enabled'):
            t.drop_column(name)
    op.drop_table('ticket_messages')
    op.drop_table('support_tickets')
    op.drop_table('reminder_logs')
    op.drop_table('card_bills')
