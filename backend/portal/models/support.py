"""Customer support tickets and their conversation."""

import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMBLOB
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class TicketStatus:
    """Lifecycle: Open → Assigned → In Progress → Waiting for Customer → Escalated → Resolved → Closed."""
    OPEN = 'OPEN'                                  # new, nobody owns it yet
    ASSIGNED = 'ASSIGNED'                          # given to an agent who has not accepted it yet
    IN_PROGRESS = 'IN_PROGRESS'                    # an agent is working on it
    WAITING_ON_CUSTOMER = 'WAITING_ON_CUSTOMER'    # support replied, the customer's turn
    ESCALATED = 'ESCALATED'                        # with senior support / Admin
    RESOLVED = 'RESOLVED'
    CLOSED = 'CLOSED'

    CHOICES = [OPEN, ASSIGNED, IN_PROGRESS, WAITING_ON_CUSTOMER, ESCALATED, RESOLVED, CLOSED]
    ACTIVE = [OPEN, ASSIGNED, IN_PROGRESS, WAITING_ON_CUSTOMER, ESCALATED]
    SUPPORT_TURN = [OPEN, ASSIGNED, IN_PROGRESS, ESCALATED]       # the customer is waiting for us


class TicketPriority:
    LOW, MEDIUM, HIGH, CRITICAL = 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'
    CHOICES = [LOW, MEDIUM, HIGH, CRITICAL]
    RANK = {CRITICAL: 4, HIGH: 3, MEDIUM: 2, LOW: 1}


class TicketSource:
    CUSTOMER = 'CUSTOMER'                  # raised in the app (Help & support)
    COMPLAINT = 'COMPLAINT'                # a customer complaint
    PAYMENT_FAILURE = 'PAYMENT_FAILURE'    # opened automatically for a payment that failed after money was taken
    STAFF = 'STAFF'                        # logged by an agent (phone / email)
    CHOICES = [CUSTOMER, COMPLAINT, PAYMENT_FAILURE, STAFF]


class TicketCategory:
    CHOICES = ['PAYMENT', 'REFUND', 'BILL', 'CARD', 'ACCOUNT', 'LOGIN', 'REWARDS', 'COMPLAINT', 'OTHER']


class SupportTickets(CrudMixin, Base):
    __tablename__ = 'support_tickets'

    ticket_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    reference = sa.Column(sa.String(16), unique=True, nullable=False)        # shown to customers: KR-XXXXXX
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    subject = sa.Column(sa.String(120), nullable=False)
    category = sa.Column(sa.String(20), nullable=False, default='OTHER')
    status = sa.Column(sa.String(24), nullable=False, default=TicketStatus.OPEN, index=True)
    priority = sa.Column(sa.String(10), nullable=False, default=TicketPriority.MEDIUM)   # LOW | MEDIUM | HIGH | CRITICAL
    payment_ref = sa.Column(sa.String(40), nullable=True)                    # transaction / receipt id
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    last_message_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    closed_at = sa.Column(sa.DateTime, nullable=True)
    assigned_to = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True, index=True)   # a staff account
    assigned_at = sa.Column(sa.DateTime, nullable=True)
    accepted_at = sa.Column(sa.DateTime, nullable=True)                      # the assignee took it on
    source = sa.Column(sa.String(20), nullable=False, default=TicketSource.CUSTOMER, server_default=TicketSource.CUSTOMER)
    created_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)   # staff who logged it
    # SLA (deadlines come from sla_rules for the ticket's priority)
    response_due_at = sa.Column(sa.DateTime, nullable=True, index=True)
    resolution_due_at = sa.Column(sa.DateTime, nullable=True, index=True)
    first_response_at = sa.Column(sa.DateTime, nullable=True)
    resolved_at = sa.Column(sa.DateTime, nullable=True)
    response_breached = sa.Column(sa.Boolean, nullable=False, default=False, server_default=sa.false())
    resolution_breached = sa.Column(sa.Boolean, nullable=False, default=False, server_default=sa.false())
    escalated_at = sa.Column(sa.DateTime, nullable=True)
    escalation_level = sa.Column(sa.String(10), nullable=True)               # SENIOR | ADMIN while escalated
    unassigned_alerted_at = sa.Column(sa.DateTime, nullable=True)            # "nobody picked this up" alert sent

    user = relationship('Users', foreign_keys=[user_id])
    assignee = relationship('Users', foreign_keys=[assigned_to])
    creator = relationship('Users', foreign_keys=[created_by])
    messages = relationship('TicketMessages', back_populates='ticket', cascade='all, delete-orphan',
                            order_by='TicketMessages.message_id')
    events = relationship('TicketEvents', back_populates='ticket', cascade='all, delete-orphan',
                          order_by='TicketEvents.event_id')
    escalations = relationship('TicketEscalations', back_populates='ticket', cascade='all, delete-orphan',
                               order_by='TicketEscalations.escalation_id')
    attachments = relationship('TicketAttachments', back_populates='ticket', cascade='all, delete-orphan',
                               order_by='TicketAttachments.attachment_id')
    notifications = relationship('StaffNotifications', cascade='all, delete-orphan')


class TicketMessages(CrudMixin, Base):
    __tablename__ = 'ticket_messages'

    message_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    ticket_id = sa.Column(sa.Integer, sa.ForeignKey('support_tickets.ticket_id', ondelete='CASCADE'), nullable=False, index=True)
    author_user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    author_role = sa.Column(sa.String(10), nullable=False)                    # USER | SUPPORT | ADMIN | SYSTEM
    body = sa.Column(sa.Text, nullable=False)
    is_internal = sa.Column(sa.Boolean, nullable=False, default=False, server_default=sa.false())   # staff-only note
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)

    ticket = relationship('SupportTickets', back_populates='messages')
    author = relationship('Users')
    attachments = relationship('TicketAttachments', back_populates='message', order_by='TicketAttachments.attachment_id')


class TicketAttachments(Base):
    """A file attached to a reply or internal note (stored in the database, max 5 MB, safe types only)."""
    __tablename__ = 'ticket_attachments'

    attachment_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    ticket_id = sa.Column(sa.Integer, sa.ForeignKey('support_tickets.ticket_id', ondelete='CASCADE'), nullable=False, index=True)
    message_id = sa.Column(sa.Integer, sa.ForeignKey('ticket_messages.message_id', ondelete='CASCADE'), nullable=True, index=True)
    uploaded_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    filename = sa.Column(sa.String(120), nullable=False)
    content_type = sa.Column(sa.String(80), nullable=False)
    size = sa.Column(sa.Integer, nullable=False)
    data = sa.Column(sa.LargeBinary().with_variant(MEDIUMBLOB(), 'mysql'), nullable=False)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)

    ticket = relationship('SupportTickets', back_populates='attachments')
    message = relationship('TicketMessages', back_populates='attachments')


class TicketEvents(Base):
    """Ticket history: every assignment, status / priority change, reply, note, escalation and SLA breach."""
    __tablename__ = 'ticket_events'

    event_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    ticket_id = sa.Column(sa.Integer, sa.ForeignKey('support_tickets.ticket_id', ondelete='CASCADE'), nullable=False, index=True)
    actor_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)      # None = system
    kind = sa.Column(sa.String(40), nullable=False, index=True)
    details = sa.Column(sa.JSON, nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)

    ticket = relationship('SupportTickets', back_populates='events')
    actor = relationship('Users')


class TicketEscalations(Base):
    __tablename__ = 'ticket_escalations'

    escalation_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    ticket_id = sa.Column(sa.Integer, sa.ForeignKey('support_tickets.ticket_id', ondelete='CASCADE'), nullable=False, index=True)
    level = sa.Column(sa.String(10), nullable=False)                 # SENIOR | ADMIN
    reason = sa.Column(sa.String(40), nullable=False)                # see helpers/desk.py ESCALATION_REASONS
    details = sa.Column(sa.Text, nullable=False)
    automatic = sa.Column(sa.Boolean, nullable=False, default=False, server_default=sa.false())   # raised by the system
    raised_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    raised_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    status = sa.Column(sa.String(12), nullable=False, default='OPEN', index=True)   # OPEN | RESOLVED
    handled_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    resolution = sa.Column(sa.Text, nullable=True)
    resolved_at = sa.Column(sa.DateTime, nullable=True)

    ticket = relationship('SupportTickets', back_populates='escalations')
    raiser = relationship('Users', foreign_keys=[raised_by])
    handler = relationship('Users', foreign_keys=[handled_by])


class SlaRules(Base):
    """Response and resolution deadlines per priority (Admin-configurable; defaults in helpers/desk.py)."""
    __tablename__ = 'sla_rules'

    priority = sa.Column(sa.String(10), primary_key=True)
    first_response_minutes = sa.Column(sa.Integer, nullable=False)
    resolution_minutes = sa.Column(sa.Integer, nullable=False)
    updated_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class StaffProfiles(Base):
    """Support-desk settings for a staff account: level (AGENT / SENIOR), availability and capacity."""
    __tablename__ = 'staff_profiles'

    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id', ondelete='CASCADE'), primary_key=True)
    level = sa.Column(sa.String(10), nullable=False, default='AGENT')
    available = sa.Column(sa.Boolean, nullable=False, default=True, server_default=sa.true())
    max_active_tickets = sa.Column(sa.Integer, nullable=False, default=15, server_default='15')
    created_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class StaffNotifications(Base):
    __tablename__ = 'staff_notifications'
    __table_args__ = (sa.Index('ix_staff_notifications_user_read', 'user_id', 'read_at'),)

    notification_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False)   # recipient
    kind = sa.Column(sa.String(30), nullable=False)
    title = sa.Column(sa.String(160), nullable=False)
    body = sa.Column(sa.String(500), nullable=True)
    ticket_id = sa.Column(sa.Integer, sa.ForeignKey('support_tickets.ticket_id', ondelete='CASCADE'), nullable=True, index=True)
    link = sa.Column(sa.String(200), nullable=True)
    read_at = sa.Column(sa.DateTime, nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)


class PaymentCases(Base):
    """A support investigation into one payment (failed / pending / disputed) and how it was resolved."""
    __tablename__ = 'payment_cases'
    __table_args__ = (sa.UniqueConstraint('payment_kind', 'payment_id', name='uq_payment_cases_payment'),)

    case_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    payment_kind = sa.Column(sa.String(10), nullable=False)          # BILL | TRANSFER
    payment_id = sa.Column(sa.String(32), nullable=False)            # the payment's public id
    txn_ref = sa.Column(sa.String(40), nullable=True, index=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    status = sa.Column(sa.String(16), nullable=False, default='INVESTIGATING', index=True)   # INVESTIGATING | ESCALATED | RESOLVED
    resolution = sa.Column(sa.Text, nullable=True)
    ticket_id = sa.Column(sa.Integer, sa.ForeignKey('support_tickets.ticket_id', ondelete='SET NULL'), nullable=True)
    opened_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    resolved_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    resolved_at = sa.Column(sa.DateTime, nullable=True)

    notes = relationship('PaymentCaseNotes', back_populates='case', cascade='all, delete-orphan',
                         order_by='PaymentCaseNotes.note_id')
    ticket = relationship('SupportTickets')


class PaymentCaseNotes(Base):
    __tablename__ = 'payment_case_notes'

    note_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    case_id = sa.Column(sa.Integer, sa.ForeignKey('payment_cases.case_id', ondelete='CASCADE'), nullable=False, index=True)
    author_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    body = sa.Column(sa.Text, nullable=False)
    status = sa.Column(sa.String(16), nullable=True)                 # the case status this note set
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)

    case = relationship('PaymentCases', back_populates='notes')
    author = relationship('Users')
