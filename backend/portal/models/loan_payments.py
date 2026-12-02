import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class PaymentStatus:
    CREATED = 'CREATED'        # order created, user has not paid yet
    PENDING = 'PENDING'        # payment authorised / awaiting capture or confirmation
    SUCCESS = 'SUCCESS'        # captured — confirmed server-to-server with Cashfree
    FAILED = 'FAILED'
    CANCELLED = 'CANCELLED'    # order abandoned with no payment attempt

    OPEN = [CREATED, PENDING]


class PaymentType:
    EMI = 'EMI'
    PART_PAYMENT = 'PART_PAYMENT'

    CHOICES = [EMI, PART_PAYMENT]


class SettlementStatus:
    """Whether the money reached the lender. Separate from collection — a captured
    payment is not yet a repaid EMI."""
    NOT_STARTED = 'NOT_STARTED'
    NOT_CONFIGURED = 'NOT_CONFIGURED'     # no settlement partner — lender not credited (test mode only)
    PENDING = 'PENDING'
    SETTLED = 'SETTLED'
    FAILED = 'FAILED'


class LoanPayments(CrudMixin, Base):
    __tablename__ = 'loan_payments'
    __table_args__ = (
        sa.UniqueConstraint('user_id', 'idempotency_key', name='uq_loan_payment_idempotency'),
        sa.CheckConstraint('amount > 0', name='ck_loan_payment_amount_pos'),
    )

    payment_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    loan_id = sa.Column(sa.Integer, sa.ForeignKey('loan_accounts.loan_id'), nullable=False, index=True)
    linked_card_id = sa.Column(sa.Integer, sa.ForeignKey('linked_cards.card_id'), nullable=True, index=True)

    payment_type = sa.Column(sa.String(20), nullable=False, default=PaymentType.EMI)
    amount = sa.Column(sa.Numeric(14, 2), nullable=False)             # credited towards the loan
    fee = sa.Column(sa.Numeric(14, 2), nullable=False, default=0)     # convenience fee
    total = sa.Column(sa.Numeric(14, 2), nullable=False)              # amount + fee = charged
    currency = sa.Column(sa.String(3), nullable=False, default='INR')

    provider = sa.Column(sa.String(30), nullable=False, default='CASHFREE')
    provider_mode = sa.Column(sa.String(10), nullable=False, default='test')   # test | live
    provider_order_id = sa.Column(sa.String(64), unique=True, nullable=False)
    provider_payment_id = sa.Column(sa.String(64), unique=True, nullable=True)
    payment_method = sa.Column(sa.String(30), nullable=True)

    status = sa.Column(sa.String(20), nullable=False, default=PaymentStatus.CREATED, index=True)
    settlement_status = sa.Column(sa.String(20), nullable=False, default=SettlementStatus.NOT_STARTED)
    verified_via = sa.Column(sa.String(30), nullable=True)            # API_FETCH | WEBHOOK | RECONCILE
    failure_reason = sa.Column(sa.String(255), nullable=True)

    idempotency_key = sa.Column(sa.String(64), nullable=False)
    receipt_number = sa.Column(sa.String(40), unique=True, nullable=False)

    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    completed_at = sa.Column(sa.DateTime, nullable=True)
    last_reconciled_at = sa.Column(sa.DateTime, nullable=True)

    loan = relationship('LoanAccounts')
    card = relationship('LinkedCards')
