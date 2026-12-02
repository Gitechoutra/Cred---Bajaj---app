import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class PasswordResetStatus:
    PENDING = 'PENDING'            # a code was sent and can be entered
    SEND_FAILED = 'SEND_FAILED'    # the email could not be sent; a resend may succeed
    USED = 'USED'                  # the code was accepted and the password changed (single use)
    EXPIRED = 'EXPIRED'
    FAILED = 'FAILED'              # too many wrong codes; a resend issues a new code
    SUPERSEDED = 'SUPERSEDED'      # a newer reset for the same account replaced it


class PasswordResets(CrudMixin, Base):
    """One "forgot password" request: a one-time code emailed to the account's registered address.
    Only an HMAC of the code (keyed with the server secret and this row's public_id) is stored."""
    __tablename__ = 'password_resets'

    reset_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    email = sa.Column(sa.String(254), nullable=False)       # where the code was sent
    otp_hash = sa.Column(sa.String(64), nullable=False)
    status = sa.Column(sa.String(20), nullable=False, default=PasswordResetStatus.PENDING)
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    send_count = sa.Column(sa.Integer, nullable=False, default=1)
    expires_at = sa.Column(sa.DateTime, nullable=False)
    last_sent_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    used_at = sa.Column(sa.DateTime, nullable=True)
    ip_address = sa.Column(sa.String(64), nullable=True)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)

    user = relationship('Users')
