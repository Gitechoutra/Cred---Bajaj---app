"""Support desk: ticket lifecycle, priorities, SLA, internal notes, attachments, history, escalations,
agent profiles, staff notifications and payment investigations.

Existing tickets keep their data: priority NORMAL becomes MEDIUM, and active tickets get SLA deadlines
from the default rules (measured from when they were raised).

Revision ID: a4d7e2b9c815
Revises: f9c3a7e1b462
Create Date: 2026-12-09 14:00:00

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = 'a4d7e2b9c815'
down_revision = 'f9c3a7e1b462'
branch_labels = None
depends_on = None

# Same defaults as portal/helpers/desk.py DEFAULT_SLA (minutes): first response, resolution.
DEFAULT_SLA = {'CRITICAL': (15, 240), 'HIGH': (60, 1440), 'MEDIUM': (240, 4320), 'LOW': (480, 7200)}


def upgrade():
    with op.batch_alter_table('support_tickets') as t:
        t.add_column(sa.Column('accepted_at', sa.DateTime(), nullable=True))
        t.add_column(sa.Column('source', sa.String(20), nullable=False, server_default='CUSTOMER'))
        t.add_column(sa.Column('created_by', sa.Integer(), nullable=True))
        t.add_column(sa.Column('response_due_at', sa.DateTime(), nullable=True))
        t.add_column(sa.Column('resolution_due_at', sa.DateTime(), nullable=True))
        t.add_column(sa.Column('first_response_at', sa.DateTime(), nullable=True))
        t.add_column(sa.Column('resolved_at', sa.DateTime(), nullable=True))
        t.add_column(sa.Column('response_breached', sa.Boolean(), nullable=False, server_default=sa.false()))
        t.add_column(sa.Column('resolution_breached', sa.Boolean(), nullable=False, server_default=sa.false()))
        t.add_column(sa.Column('escalated_at', sa.DateTime(), nullable=True))
        t.add_column(sa.Column('escalation_level', sa.String(10), nullable=True))
        t.add_column(sa.Column('unassigned_alerted_at', sa.DateTime(), nullable=True))
        t.create_index('ix_support_tickets_response_due_at', ['response_due_at'], unique=False)
        t.create_index('ix_support_tickets_resolution_due_at', ['resolution_due_at'], unique=False)
        t.create_foreign_key('fk_support_tickets_created_by', 'users', ['created_by'], ['user_id'])
    with op.batch_alter_table('ticket_messages') as t:
        t.add_column(sa.Column('is_internal', sa.Boolean(), nullable=False, server_default=sa.false()))

    op.create_table(
        'ticket_attachments',
        sa.Column('attachment_id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('public_id', sa.String(32), nullable=False, unique=True),
        sa.Column('ticket_id', sa.Integer(), sa.ForeignKey('support_tickets.ticket_id', ondelete='CASCADE'), nullable=False),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('ticket_messages.message_id', ondelete='CASCADE'), nullable=True),
        sa.Column('uploaded_by', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
        sa.Column('filename', sa.String(120), nullable=False),
        sa.Column('content_type', sa.String(80), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('data', sa.LargeBinary().with_variant(mysql.MEDIUMBLOB(), 'mysql'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_ticket_attachments_ticket_id', 'ticket_attachments', ['ticket_id'])
    op.create_index('ix_ticket_attachments_message_id', 'ticket_attachments', ['message_id'])

    op.create_table(
        'ticket_events',
        sa.Column('event_id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('ticket_id', sa.Integer(), sa.ForeignKey('support_tickets.ticket_id', ondelete='CASCADE'), nullable=False),
        sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
        sa.Column('kind', sa.String(40), nullable=False),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_ticket_events_ticket_id', 'ticket_events', ['ticket_id'])
    op.create_index('ix_ticket_events_kind', 'ticket_events', ['kind'])
    op.create_index('ix_ticket_events_created_at', 'ticket_events', ['created_at'])

    op.create_table(
        'ticket_escalations',
        sa.Column('escalation_id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('public_id', sa.String(32), nullable=False, unique=True),
        sa.Column('ticket_id', sa.Integer(), sa.ForeignKey('support_tickets.ticket_id', ondelete='CASCADE'), nullable=False),
        sa.Column('level', sa.String(10), nullable=False),
        sa.Column('reason', sa.String(40), nullable=False),
        sa.Column('details', sa.Text(), nullable=False),
        sa.Column('automatic', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('raised_by', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
        sa.Column('raised_at', sa.DateTime(), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('handled_by', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
        sa.Column('resolution', sa.Text(), nullable=True),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_ticket_escalations_ticket_id', 'ticket_escalations', ['ticket_id'])
    op.create_index('ix_ticket_escalations_status', 'ticket_escalations', ['status'])

    op.create_table(
        'sla_rules',
        sa.Column('priority', sa.String(10), primary_key=True),
        sa.Column('first_response_minutes', sa.Integer(), nullable=False),
        sa.Column('resolution_minutes', sa.Integer(), nullable=False),
        sa.Column('updated_by', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )

    op.create_table(
        'staff_profiles',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.user_id', ondelete='CASCADE'), primary_key=True),
        sa.Column('level', sa.String(10), nullable=False),
        sa.Column('available', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('max_active_tickets', sa.Integer(), nullable=False, server_default='15'),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )

    op.create_table(
        'staff_notifications',
        sa.Column('notification_id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('public_id', sa.String(32), nullable=False, unique=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('title', sa.String(160), nullable=False),
        sa.Column('body', sa.String(500), nullable=True),
        sa.Column('ticket_id', sa.Integer(), sa.ForeignKey('support_tickets.ticket_id', ondelete='CASCADE'), nullable=True),
        sa.Column('link', sa.String(200), nullable=True),
        sa.Column('read_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_staff_notifications_user_read', 'staff_notifications', ['user_id', 'read_at'])
    op.create_index('ix_staff_notifications_ticket_id', 'staff_notifications', ['ticket_id'])
    op.create_index('ix_staff_notifications_created_at', 'staff_notifications', ['created_at'])

    op.create_table(
        'payment_cases',
        sa.Column('case_id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('public_id', sa.String(32), nullable=False, unique=True),
        sa.Column('payment_kind', sa.String(10), nullable=False),
        sa.Column('payment_id', sa.String(32), nullable=False),
        sa.Column('txn_ref', sa.String(40), nullable=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('resolution', sa.Text(), nullable=True),
        sa.Column('ticket_id', sa.Integer(), sa.ForeignKey('support_tickets.ticket_id', ondelete='SET NULL'), nullable=True),
        sa.Column('opened_by', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
        sa.Column('resolved_by', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('payment_kind', 'payment_id', name='uq_payment_cases_payment'),
    )
    op.create_index('ix_payment_cases_txn_ref', 'payment_cases', ['txn_ref'])
    op.create_index('ix_payment_cases_user_id', 'payment_cases', ['user_id'])
    op.create_index('ix_payment_cases_status', 'payment_cases', ['status'])

    op.create_table(
        'payment_case_notes',
        sa.Column('note_id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('case_id', sa.Integer(), sa.ForeignKey('payment_cases.case_id', ondelete='CASCADE'), nullable=False),
        sa.Column('author_id', sa.Integer(), sa.ForeignKey('users.user_id'), nullable=True),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('status', sa.String(16), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_payment_case_notes_case_id', 'payment_case_notes', ['case_id'])

    # Data: old priorities and SLA deadlines for tickets that are still active.
    op.execute("UPDATE support_tickets SET priority = 'MEDIUM' WHERE priority NOT IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')")
    conn = op.get_bind()
    tickets = sa.table('support_tickets', sa.column('ticket_id', sa.Integer), sa.column('priority', sa.String),
                       sa.column('created_at', sa.DateTime), sa.column('status', sa.String),
                       sa.column('response_due_at', sa.DateTime), sa.column('resolution_due_at', sa.DateTime))
    from datetime import timedelta
    rows = conn.execute(sa.select(tickets.c.ticket_id, tickets.c.priority, tickets.c.created_at)
                        .where(tickets.c.status.in_(['OPEN', 'IN_PROGRESS', 'WAITING_ON_CUSTOMER']))).fetchall()
    for tid, prio, created in rows:
        first, total = DEFAULT_SLA.get(prio, DEFAULT_SLA['MEDIUM'])
        conn.execute(tickets.update().where(tickets.c.ticket_id == tid).values(
            response_due_at=created + timedelta(minutes=first), resolution_due_at=created + timedelta(minutes=total)))


def downgrade():
    for table in ('payment_case_notes', 'payment_cases', 'staff_notifications', 'staff_profiles', 'sla_rules',
                  'ticket_escalations', 'ticket_events', 'ticket_attachments'):
        op.drop_table(table)
    # Statuses / priorities the old code doesn't know.
    op.execute("UPDATE support_tickets SET status = 'IN_PROGRESS' WHERE status IN ('ASSIGNED', 'ESCALATED')")
    op.execute("UPDATE support_tickets SET priority = 'NORMAL' WHERE priority IN ('LOW', 'MEDIUM')")
    op.execute("UPDATE support_tickets SET priority = 'HIGH' WHERE priority = 'CRITICAL'")
    op.execute("UPDATE support_tickets SET category = 'OTHER' WHERE category = 'COMPLAINT'")
    # The old code shows every message to the customer: internal notes must not survive the downgrade.
    op.execute("DELETE FROM ticket_messages WHERE is_internal = 1")
    with op.batch_alter_table('ticket_messages') as t:
        t.drop_column('is_internal')
    with op.batch_alter_table('support_tickets') as t:
        t.drop_constraint('fk_support_tickets_created_by', type_='foreignkey')
        t.drop_index('ix_support_tickets_resolution_due_at')
        t.drop_index('ix_support_tickets_response_due_at')
        for col in ('unassigned_alerted_at', 'escalation_level', 'escalated_at', 'resolution_breached', 'response_breached',
                    'resolved_at', 'first_response_at', 'resolution_due_at', 'response_due_at', 'created_by', 'source',
                    'accepted_at'):
            t.drop_column(col)
