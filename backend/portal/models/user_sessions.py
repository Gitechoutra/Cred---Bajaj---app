import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class SessionStatus:
    ACTIVE = 'ACTIVE'
    REVOKED = 'REVOKED'
    EXPIRED = 'EXPIRED'


class UserSessions(CrudMixin, Base):
    """One row per signed-in device. The refresh token itself is never stored —
    only its SHA-256, so a database leak cannot be replayed as a login."""
    __tablename__ = 'user_sessions'

    session_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)

    refresh_token_hash = sa.Column(sa.String(64), unique=True, nullable=False)
    # Previous token after rotation — presenting it again signals theft.
    previous_refresh_hash = sa.Column(sa.String(64), nullable=True, index=True)

    status = sa.Column(sa.String(20), nullable=False, default=SessionStatus.ACTIVE)
    revoked_reason = sa.Column(sa.String(50), nullable=True)

    last_active_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    expires_at = sa.Column(sa.DateTime, nullable=False)

    # Pending WebAuthn challenge for this device (single-use, short-lived).
    webauthn_challenge = sa.Column(sa.String(128), nullable=True)
    webauthn_challenge_expires = sa.Column(sa.DateTime, nullable=True)

    ip_address = sa.Column(sa.String(64), nullable=True)
    user_agent = sa.Column(sa.String(255), nullable=True)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow)

    user = relationship('Users', back_populates='sessions')
