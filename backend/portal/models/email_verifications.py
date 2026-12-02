import sqlalchemy as sa

from portal.database import Base
from .base import CrudMixin, utcnow


class EmailVerificationStatus:
    PENDING = 'PENDING'
    VERIFIED = 'VERIFIED'
    EXPIRED = 'EXPIRED'
    FAILED = 'FAILED'
    SUPERSEDED = 'SUPERSEDED'


class EmailVerifications(CrudMixin, Base):
    """Email OTPs: random per request, hashed at rest and single-use."""
    __tablename__ = 'email_verifications'

    verification_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    email = sa.Column(sa.String(254), nullable=False)
    otp_hash = sa.Column(sa.String(255), nullable=False)
    status = sa.Column(sa.String(20), nullable=False, default=EmailVerificationStatus.PENDING)
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    max_attempts = sa.Column(sa.Integer, nullable=False, default=5)
    expires_at = sa.Column(sa.DateTime, nullable=False)
    verified_at = sa.Column(sa.DateTime, nullable=True)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
