"""Customer support tickets and their conversation."""

import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class TicketStatus:
    OPEN = 'OPEN'                                  # waiting for support
    IN_PROGRESS = 'IN_PROGRESS'
    WAITING_ON_CUSTOMER = 'WAITING_ON_CUSTOMER'    # support replied
    RESOLVED = 'RESOLVED'
    CLOSED = 'CLOSED'

    CHOICES = [OPEN, IN_PROGRESS, WAITING_ON_CUSTOMER, RESOLVED, CLOSED]
    ACTIVE = [OPEN, IN_PROGRESS, WAITING_ON_CUSTOMER]


class TicketCategory:
    CHOICES = ['PAYMENT', 'BILL', 'CARD', 'LOAN', 'ACCOUNT', 'OTHER']


class SupportTickets(CrudMixin, Base):
    __tablename__ = 'support_tickets'

    ticket_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    reference = sa.Column(sa.String(16), unique=True, nullable=False)        # shown to customers: KR-XXXXXX
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    subject = sa.Column(sa.String(120), nullable=False)
    category = sa.Column(sa.String(20), nullable=False, default='OTHER')
    status = sa.Column(sa.String(24), nullable=False, default=TicketStatus.OPEN, index=True)
    priority = sa.Column(sa.String(10), nullable=False, default='NORMAL')    # NORMAL | HIGH
    payment_ref = sa.Column(sa.String(40), nullable=True)                    # transaction / receipt id
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    last_message_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    closed_at = sa.Column(sa.DateTime, nullable=True)

    user = relationship('Users')
    messages = relationship('TicketMessages', back_populates='ticket', cascade='all, delete-orphan',
                            order_by='TicketMessages.message_id')


class TicketMessages(CrudMixin, Base):
    __tablename__ = 'ticket_messages'

    message_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    ticket_id = sa.Column(sa.Integer, sa.ForeignKey('support_tickets.ticket_id', ondelete='CASCADE'), nullable=False, index=True)
    author_user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    author_role = sa.Column(sa.String(10), nullable=False)                    # USER | SUPPORT | ADMIN
    body = sa.Column(sa.Text, nullable=False)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)

    ticket = relationship('SupportTickets', back_populates='messages')
    author = relationship('Users')
