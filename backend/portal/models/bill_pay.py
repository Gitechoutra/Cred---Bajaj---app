"""Bills & Payments.

bill_categories / billers  master data, synced from portal/helpers/bill_catalogue.py by the seeder
saved_billers              a customer's saved bills (identifiers encrypted, shown masked)
bill_payments              every bill payment: collection through the gateway in `provider` (status) and payment of
                           the biller through the bill-payment provider (fulfilment_status)

A bill counts as PAID only when the gateway confirmed the collection server-to-server AND the
bill-payment provider confirmed the biller was paid. Neither is ever inferred from the browser.
"""

import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class PaymentStatus:
    """Collection status of a bill payment at its gateway (bill_payments.status)."""
    CREATED = 'CREATED'        # order created, user has not paid yet
    PENDING = 'PENDING'        # payment authorised / awaiting capture or confirmation
    SUCCESS = 'SUCCESS'        # captured — confirmed server-to-server with the gateway
    FAILED = 'FAILED'
    CANCELLED = 'CANCELLED'    # order abandoned with no payment attempt

    OPEN = [CREATED, PENDING]


class FulfilmentStatus:
    NOT_STARTED = 'NOT_STARTED'    # collection not confirmed yet
    PENDING = 'PENDING'            # sent to the biller, awaiting confirmation
    SUCCESS = 'SUCCESS'            # biller confirmed
    FAILED = 'FAILED'              # biller declined — the collected money is refunded


class RefundStatus:
    NONE = 'NONE'
    REQUESTED = 'REQUESTED'        # refund created at the gateway
    FAILED = 'FAILED'              # refund could not be created — support follows up
    PARTIAL = 'PARTIAL'            # part of the money returned
    REFUNDED = 'REFUNDED'          # all of the money returned


class BillCategories(CrudMixin, Base):
    __tablename__ = 'bill_categories'

    category_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    code = sa.Column(sa.String(30), unique=True, nullable=False)
    group_code = sa.Column(sa.String(30), nullable=False, index=True)
    name = sa.Column(sa.String(60), nullable=False)
    emoji = sa.Column(sa.String(16), nullable=True)
    flow = sa.Column(sa.String(10), nullable=False)          # PLANS | FETCH | AMOUNT
    sort_order = sa.Column(sa.Integer, nullable=False, default=100)
    is_active = sa.Column(sa.Boolean, nullable=False, default=True)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class Billers(CrudMixin, Base):
    __tablename__ = 'billers'

    biller_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    code = sa.Column(sa.String(60), unique=True, nullable=False)          # CATEGORY:CODE
    category_code = sa.Column(sa.String(30), nullable=False, index=True)
    name = sa.Column(sa.String(120), nullable=False)
    state = sa.Column(sa.String(60), nullable=True, index=True)          # electricity boards
    account_label = sa.Column(sa.String(80), nullable=True)
    account_pattern = sa.Column(sa.String(120), nullable=True)
    account_hint = sa.Column(sa.String(120), nullable=True)
    provider_biller_id = sa.Column(sa.String(80), nullable=True)          # id at the bill-payment provider
    sort_order = sa.Column(sa.Integer, nullable=False, default=100)
    is_active = sa.Column(sa.Boolean, nullable=False, default=True)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class SavedBillers(CrudMixin, Base):
    __tablename__ = 'saved_billers'
    __table_args__ = (sa.UniqueConstraint('user_id', 'category_code', 'account_hash', name='uq_saved_biller_account'),)

    saved_biller_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    category_code = sa.Column(sa.String(30), nullable=False)
    biller_code = sa.Column(sa.String(60), nullable=True)
    biller_name = sa.Column(sa.String(120), nullable=True)
    nickname = sa.Column(sa.String(60), nullable=True)
    account_label = sa.Column(sa.String(120), nullable=False)             # masked, for display
    details_encrypted = sa.Column(sa.Text, nullable=False)                 # the form fields (JSON, encrypted)
    account_hash = sa.Column(sa.String(64), nullable=False)
    is_favourite = sa.Column(sa.Boolean, nullable=False, default=False)
    amount = sa.Column(sa.Numeric(14, 2), nullable=True)                  # usual amount (rent, subscription)
    frequency = sa.Column(sa.String(12), nullable=True)                   # MONTHLY … for reminders
    next_due_date = sa.Column(sa.Date, nullable=True, index=True)
    last_paid_at = sa.Column(sa.DateTime, nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class BillPayments(CrudMixin, Base):
    __tablename__ = 'bill_payments'
    __table_args__ = (
        sa.UniqueConstraint('user_id', 'idempotency_key', name='uq_bill_payment_idempotency'),
        sa.CheckConstraint('amount > 0', name='ck_bill_payment_amount_pos'),
    )

    bill_payment_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    saved_biller_id = sa.Column(sa.Integer, sa.ForeignKey('saved_billers.saved_biller_id', ondelete='SET NULL'),
                                nullable=True, index=True)

    category_code = sa.Column(sa.String(30), nullable=False, index=True)
    biller_code = sa.Column(sa.String(60), nullable=True)
    biller_name = sa.Column(sa.String(120), nullable=True)
    account_label = sa.Column(sa.String(120), nullable=False)
    details_encrypted = sa.Column(sa.Text, nullable=True)                 # erased with the account
    account_hash = sa.Column(sa.String(64), nullable=False, index=True)
    bill_ref = sa.Column(sa.String(80), nullable=True)                     # provider's fetched-bill reference
    plan_id = sa.Column(sa.String(80), nullable=True)
    plan_description = sa.Column(sa.String(255), nullable=True)

    amount = sa.Column(sa.Numeric(14, 2), nullable=False)
    fee = sa.Column(sa.Numeric(14, 2), nullable=False, default=0)
    total = sa.Column(sa.Numeric(14, 2), nullable=False)
    currency = sa.Column(sa.String(3), nullable=False, default='INR')
    # Money breakdown (helpers/fees.py): total = amount + fee + provider_charge + tax − discount.
    tax = sa.Column(sa.Numeric(14, 2), nullable=False, default=0, server_default='0')
    provider_charge = sa.Column(sa.Numeric(14, 2), nullable=False, default=0, server_default='0')
    discount = sa.Column(sa.Numeric(14, 2), nullable=False, default=0, server_default='0')
    fee_snapshot = sa.Column(sa.JSON, nullable=True)                      # the rule this was priced with

    provider = sa.Column(sa.String(30), nullable=False, default='CASHFREE')    # CASHFREE | RAZORPAY
    provider_mode = sa.Column(sa.String(10), nullable=False, default='test')
    # Unique per payment, except that the bills of one basket share their gateway order and payment.
    provider_order_id = sa.Column(sa.String(64), nullable=False, index=True)
    provider_payment_id = sa.Column(sa.String(64), nullable=True, index=True)
    # Several bills paid in one payment: the basket's reference and what the gateway charged for all of them.
    basket_ref = sa.Column(sa.String(40), nullable=True, index=True)
    charged_total = sa.Column(sa.Numeric(14, 2), nullable=True)
    payment_method = sa.Column(sa.String(30), nullable=True)
    # The linked credit card the customer chose to pay with, and the last 4 digits of the card the gateway
    # reports was actually charged. The biller is paid only when they match; otherwise the money is refunded.
    card_id = sa.Column(sa.Integer, sa.ForeignKey('linked_cards.card_id'), nullable=True, index=True)
    # CARD (a linked credit card) | BANK (UPI, net banking or debit card); NULL on older payments = CARD.
    pay_from = sa.Column(sa.String(8), nullable=True)
    card_last4_used = sa.Column(sa.String(4), nullable=True)
    status = sa.Column(sa.String(20), nullable=False, default='CREATED', index=True)    # see PaymentStatus
    failure_reason = sa.Column(sa.String(255), nullable=True)
    verified_via = sa.Column(sa.String(30), nullable=True)

    fulfilment_provider = sa.Column(sa.String(30), nullable=True)
    fulfilment_status = sa.Column(sa.String(20), nullable=False, default=FulfilmentStatus.NOT_STARTED)
    fulfilment_ref = sa.Column(sa.String(80), nullable=True)
    fulfilment_message = sa.Column(sa.String(255), nullable=True)
    fulfilled_at = sa.Column(sa.DateTime, nullable=True)
    refund_status = sa.Column(sa.String(20), nullable=False, default=RefundStatus.NONE)
    refund_ref = sa.Column(sa.String(64), nullable=True)

    idempotency_key = sa.Column(sa.String(64), nullable=False)
    receipt_number = sa.Column(sa.String(40), unique=True, nullable=False)            # = transaction ID
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    completed_at = sa.Column(sa.DateTime, nullable=True)
    last_reconciled_at = sa.Column(sa.DateTime, nullable=True)

    saved_biller = relationship('SavedBillers')
    card = relationship('LinkedCards')
