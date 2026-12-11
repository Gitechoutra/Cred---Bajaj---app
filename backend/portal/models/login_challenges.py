import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class LoginChallengeStatus:
    PENDING = 'PENDING'            # a code was sent and can be entered
    SEND_FAILED = 'SEND_FAILED'    # the email could not be sent; a resend may succeed
    VERIFIED = 'VERIFIED'          # code accepted, session issued (single use)
    EXPIRED = 'EXPIRED'
    FAILED = 'FAILED'              # too many wrong codes; a resend issues a new code
    SUPERSEDED = 'SUPERSEDED'      # a newer verification for the same account replaced it


class LoginChallenges(CrudMixin, Base):
    """One sign-up email verification: the one-time code emailed to a new account's registered
    address (at registration, or again when an unverified account signs in). Verifying it marks
    the email verified. A sign-in from a new device uses the same kind of code (purpose DEVICE). The code is never stored, only
    an HMAC of it keyed with the server secret and this challenge's public_id, so it is useless
    outside this verification. A resend replaces the code in the same row (the previous code
    stops working)."""
    __tablename__ = 'login_challenges'

    challenge_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    email = sa.Column(sa.String(254), nullable=False)       # where the code was sent
    # SIGNUP: verifies a new account's email. DEVICE: signing in from a device not seen before.
    purpose = sa.Column(sa.String(12), nullable=False, default='SIGNUP', server_default='SIGNUP')
    otp_hash = sa.Column(sa.String(64), nullable=False)
    status = sa.Column(sa.String(20), nullable=False, default=LoginChallengeStatus.PENDING)
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    send_count = sa.Column(sa.Integer, nullable=False, default=1)
    expires_at = sa.Column(sa.DateTime, nullable=False)
    last_sent_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    verified_at = sa.Column(sa.DateTime, nullable=True)
    ip_address = sa.Column(sa.String(64), nullable=True)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)

    user = relationship('Users')
