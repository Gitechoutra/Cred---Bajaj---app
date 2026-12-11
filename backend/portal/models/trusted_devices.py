import sqlalchemy as sa

from portal.database import Base
from .base import CrudMixin, utcnow


class TrustedDevices(CrudMixin, Base):
    """A browser this customer has confirmed with an emailed code. The browser keeps a random token in an
    httpOnly cookie; only its SHA-256 is stored. Signing in from any other device needs a new code."""
    __tablename__ = 'trusted_devices'
    __table_args__ = (sa.UniqueConstraint('user_id', 'token_hash', name='uq_trusted_device'),)

    trusted_device_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False)
    token_hash = sa.Column(sa.String(64), nullable=False)
    user_agent = sa.Column(sa.String(255), nullable=True)
    last_used_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    expires_at = sa.Column(sa.DateTime, nullable=False)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow)
