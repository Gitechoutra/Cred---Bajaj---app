import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class CardLinkStatus:
    OTP_SENT = 'OTP_SENT'
    VERIFIED = 'VERIFIED'
    FAILED = 'FAILED'
    EXPIRED = 'EXPIRED'
    SUPERSEDED = 'SUPERSEDED'


class CardLinkAttempts(CrudMixin, Base):
    """One card-linking OTP. The code is random, hashed at rest and single-use."""
    __tablename__ = 'card_link_attempts'

    attempt_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    provider_id = sa.Column(sa.Integer, sa.ForeignKey('card_providers.provider_id'), nullable=False)

    last4 = sa.Column(sa.String(4), nullable=False)
    identifiers = sa.Column(sa.JSON, nullable=True)
    otp_hash = sa.Column(sa.String(255), nullable=False)
    status = sa.Column(sa.String(20), nullable=False, default=CardLinkStatus.OTP_SENT, index=True)
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    max_attempts = sa.Column(sa.Integer, nullable=False, default=5)
    expires_at = sa.Column(sa.DateTime, nullable=False)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)

    provider = relationship('CardProviders')
