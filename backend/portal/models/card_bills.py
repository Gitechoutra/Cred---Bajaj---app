"""Credit-card bills (statements) for linked cards.

A bill is entered by the customer from their statement (source MANUAL) or filled from a BBPS
bill fetch (source BBPS). At most one OPEN bill per card; payments made elsewhere, or a
credit-card bill paid through Bills & Payments, reduce what is left. Paid bills stay as history."""

import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class CardBillStatus:
    OPEN = 'OPEN'
    PAID = 'PAID'


class CardBills(CrudMixin, Base):
    __tablename__ = 'card_bills'
    __table_args__ = (
        sa.CheckConstraint('total_due >= 0', name='ck_card_bill_total_nonneg'),
        sa.CheckConstraint('minimum_due >= 0', name='ck_card_bill_min_nonneg'),
    )

    card_bill_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    linked_card_id = sa.Column(sa.Integer, sa.ForeignKey('linked_cards.card_id'), nullable=False, index=True)
    statement_date = sa.Column(sa.Date, nullable=True)
    due_date = sa.Column(sa.Date, nullable=False, index=True)
    total_due = sa.Column(sa.Numeric(14, 2), nullable=False)
    minimum_due = sa.Column(sa.Numeric(14, 2), nullable=False, default=0)
    paid_amount = sa.Column(sa.Numeric(14, 2), nullable=False, default=0)
    status = sa.Column(sa.String(10), nullable=False, default=CardBillStatus.OPEN, index=True)
    source = sa.Column(sa.String(10), nullable=False, default='MANUAL')          # MANUAL | BBPS
    paid_at = sa.Column(sa.DateTime, nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    card = relationship('LinkedCards')
