import sqlalchemy as sa

from portal.database import Base
from .base import CrudMixin, utcnow


class OTPPurpose:
    LOGIN = 'LOGIN'          # registration and login share one mobile-OTP flow
    MOBILE_VERIFY = 'MOBILE_VERIFY'   # a signed-in user proves (or changes) their mobile number

    CHOICES = [LOGIN, MOBILE_VERIFY]


class OTPStatus:
    PENDING = 'PENDING'
    VERIFIED = 'VERIFIED'
    EXPIRED = 'EXPIRED'
    FAILED = 'FAILED'
    SUPERSEDED = 'SUPERSEDED'


class OTPVerifications(CrudMixin, Base):
    """OTPs are random per request, hashed at rest and single-use."""
    __tablename__ = 'otp_verifications'

    otp_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    mobile_number = sa.Column(sa.String(16), nullable=False, index=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True, index=True)   # MOBILE_VERIFY
    otp_hash = sa.Column(sa.String(255), nullable=False)
    purpose = sa.Column(sa.String(30), nullable=False, default=OTPPurpose.LOGIN)
    status = sa.Column(sa.String(20), nullable=False, default=OTPStatus.PENDING)
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    max_attempts = sa.Column(sa.Integer, nullable=False, default=5)
    expires_at = sa.Column(sa.DateTime, nullable=False)
    verified_at = sa.Column(sa.DateTime, nullable=True)
    ip_address = sa.Column(sa.String(64), nullable=True)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
