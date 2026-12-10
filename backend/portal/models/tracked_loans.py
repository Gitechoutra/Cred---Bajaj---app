"""Loans and EMIs the customer tracks themselves (no lender integration needed).

The customer enters the loan's terms once (amount, interest rate, tenure, first EMI
date); every figure shown afterwards — EMI, amortisation schedule, outstanding
principal, next due date, overdue EMIs — is computed on the server from those terms
plus the repayments recorded here (portal/helpers/emi.py). Money is never moved for a
tracked loan: the customer pays the lender directly and records the payment."""

import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class TrackedLoanCategory:
    LOAN = 'LOAN'      # personal / home / car … loan
    EMI = 'EMI'        # purchase on EMI (phone, laptop, appliance …)

    CHOICES = [LOAN, EMI]


class TrackedLoanStatus:
    ACTIVE = 'ACTIVE'
    CLOSED = 'CLOSED'  # fully repaid or foreclosed


class TrackedPaymentKind:
    EMI = 'EMI'                  # one scheduled instalment
    PREPAYMENT = 'PREPAYMENT'    # extra principal (part-prepayment / foreclosure)

    CHOICES = [EMI, PREPAYMENT]


class TrackedLoans(CrudMixin, Base):
    __tablename__ = 'tracked_loans'
    __table_args__ = (
        sa.CheckConstraint('principal > 0', name='ck_tracked_loan_principal_pos'),
        sa.CheckConstraint('tenure_months > 0', name='ck_tracked_loan_tenure_pos'),
        sa.CheckConstraint('annual_rate >= 0', name='ck_tracked_loan_rate_nonneg'),
    )

    tracked_loan_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)

    category = sa.Column(sa.String(10), nullable=False, default=TrackedLoanCategory.LOAN)
    product_key = sa.Column(sa.String(30), nullable=False)
    lender_name = sa.Column(sa.String(80), nullable=False)
    nickname = sa.Column(sa.String(60), nullable=True)
    account_last4 = sa.Column(sa.String(4), nullable=True)

    principal = sa.Column(sa.Numeric(14, 2), nullable=False)
    annual_rate = sa.Column(sa.Numeric(5, 2), nullable=False)          # % per year, reducing balance
    tenure_months = sa.Column(sa.Integer, nullable=False)
    first_emi_date = sa.Column(sa.Date, nullable=False)
    emi_amount = sa.Column(sa.Numeric(14, 2), nullable=False)          # computed, or the lender's figure
    emi_is_custom = sa.Column(sa.Boolean, nullable=False, default=False)
    details_json = sa.Column(sa.Text, nullable=True)                    # the loan type's own fields (JSON)

    status = sa.Column(sa.String(10), nullable=False, default=TrackedLoanStatus.ACTIVE, index=True)
    closed_on = sa.Column(sa.Date, nullable=True)

    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    payments = relationship('TrackedLoanPayments', back_populates='loan', cascade='all, delete-orphan',
                            order_by='TrackedLoanPayments.tracked_payment_id')


class TrackedLoanPayments(CrudMixin, Base):
    __tablename__ = 'tracked_loan_payments'
    __table_args__ = (sa.CheckConstraint('amount > 0', name='ck_tracked_payment_amount_pos'),)

    tracked_payment_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    tracked_loan_id = sa.Column(sa.Integer, sa.ForeignKey('tracked_loans.tracked_loan_id', ondelete='CASCADE'),
                                nullable=False, index=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)

    kind = sa.Column(sa.String(12), nullable=False, default=TrackedPaymentKind.EMI)
    amount = sa.Column(sa.Numeric(14, 2), nullable=False)
    paid_on = sa.Column(sa.Date, nullable=False)
    note = sa.Column(sa.String(120), nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)

    loan = relationship('TrackedLoans', back_populates='payments')
