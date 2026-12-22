"""Autopay: a customer's standing instruction to pay a card bill (or a saved bill) before it is due.

autopay_rules  one per card or saved bill (at most one that is not cancelled): what to pay, the most it may be,
               how many days before the due date, and whether it is active, paused or cancelled. Cancelled rules
               are kept as history.
autopay_runs   one per rule and due date, so a cycle is handled once even if the job runs many times. Records what
               happened: paid automatically, a payment the customer still has to approve, nothing due, over the limit.

Money is taken automatically only through a gateway mandate (UPI Autopay / e-mandate). Until the gateway has turned
recurring payments on for Kredo, a run never charges: it tells the customer what is due and opens the payment for them.
"""

import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, new_public_id, utcnow


class AutopayStatus:
    ACTIVE, PAUSED, CANCELLED = 'ACTIVE', 'PAUSED', 'CANCELLED'


class AutopayRun:
    CHARGED = 'CHARGED'                  # collected through the mandate (not possible yet)
    ACTION_NEEDED = 'ACTION_NEEDED'      # the customer was asked to approve the payment
    NOTHING_DUE = 'NOTHING_DUE'
    OVER_LIMIT = 'OVER_LIMIT'            # more than the customer's autopay limit: not paid, customer told
    ALREADY_PAID = 'ALREADY_PAID'


class AutopayRules(CrudMixin, Base):
    __tablename__ = 'autopay_rules'

    autopay_rule_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    target_type = sa.Column(sa.String(12), nullable=False)                 # CARD | SAVED_BILL
    card_id = sa.Column(sa.Integer, sa.ForeignKey('linked_cards.card_id'), nullable=True, index=True)
    saved_biller_id = sa.Column(sa.Integer, sa.ForeignKey('saved_billers.saved_biller_id', ondelete='SET NULL'),
                                nullable=True, index=True)
    amount_rule = sa.Column(sa.String(10), nullable=False)                 # TOTAL | MINIMUM | FIXED
    fixed_amount = sa.Column(sa.Numeric(14, 2), nullable=True)
    max_amount = sa.Column(sa.Numeric(14, 2), nullable=False)              # never more than this in one cycle
    days_before = sa.Column(sa.SmallInteger, nullable=False, default=2)    # pay this many days before the due date
    status = sa.Column(sa.String(10), nullable=False, default=AutopayStatus.ACTIVE, index=True)
    paused_until = sa.Column(sa.Date, nullable=True)                       # paused: resumes by itself after this
    mandate_status = sa.Column(sa.String(16), nullable=False, default='NOT_AVAILABLE')   # NOT_AVAILABLE | ACTIVE …
    mandate_ref = sa.Column(sa.String(64), nullable=True)                  # the gateway's token / mandate id
    last_run_at = sa.Column(sa.DateTime, nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    cancelled_at = sa.Column(sa.DateTime, nullable=True)

    card = relationship('LinkedCards')
    saved_biller = relationship('SavedBillers')


class AutopayRuns(CrudMixin, Base):
    __tablename__ = 'autopay_runs'
    __table_args__ = (sa.UniqueConstraint('autopay_rule_id', 'due_date', name='uq_autopay_run_cycle'),)

    autopay_run_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    autopay_rule_id = sa.Column(sa.Integer, sa.ForeignKey('autopay_rules.autopay_rule_id'), nullable=False, index=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    due_date = sa.Column(sa.Date, nullable=False)
    amount = sa.Column(sa.Numeric(14, 2), nullable=True)
    status = sa.Column(sa.String(14), nullable=False)                      # see AutopayRun
    message = sa.Column(sa.String(255), nullable=True)
    bill_payment_id = sa.Column(sa.Integer, sa.ForeignKey('bill_payments.bill_payment_id'), nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
