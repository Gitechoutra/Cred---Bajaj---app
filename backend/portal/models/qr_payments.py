import sqlalchemy as sa

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class QrPaymentStatus:
    HANDED_OFF = 'HANDED_OFF'      # opened in the user's UPI app — the outcome is not known to this app


class QrPayments(CrudMixin, Base):
    """A UPI QR the user scanned and handed to their UPI app (Scanner). The app does
    not move UPI money, so it records the hand-off, never a payment result."""
    __tablename__ = 'qr_payments'

    qr_payment_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    payee_vpa = sa.Column(sa.String(320), nullable=False)
    payee_name = sa.Column(sa.String(80), nullable=True)
    merchant_code = sa.Column(sa.String(10), nullable=True)
    amount = sa.Column(sa.Numeric(12, 2), nullable=True)
    note = sa.Column(sa.String(80), nullable=True)
    status = sa.Column(sa.String(20), nullable=False, default=QrPaymentStatus.HANDED_OFF)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
