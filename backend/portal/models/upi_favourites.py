"""UPI IDs a customer starred on the Scan & pay page, to pay again in one tap. Only the UPI ID and the
name the customer saw are kept; no payment details."""

import sqlalchemy as sa

from portal.database import Base
from .base import CrudMixin, new_public_id, utcnow


class UpiFavourites(CrudMixin, Base):
    __tablename__ = 'upi_favourites'
    __table_args__ = (sa.UniqueConstraint('user_id', 'payee_vpa', name='uq_upi_favourite'),)

    favourite_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    payee_vpa = sa.Column(sa.String(320), nullable=False)
    payee_name = sa.Column(sa.String(80), nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
