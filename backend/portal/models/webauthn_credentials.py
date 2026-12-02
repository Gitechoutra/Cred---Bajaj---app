import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow


class WebAuthnCredentials(CrudMixin, Base):
    """Device biometric (fingerprint / Face ID) keys. Only the public key is
    stored — the biometric itself never leaves the user's device."""
    __tablename__ = 'webauthn_credentials'

    credential_pk = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    credential_id = sa.Column(sa.String(512), unique=True, nullable=False)   # base64url
    public_key = sa.Column(sa.Text, nullable=False)                          # base64url COSE key
    sign_count = sa.Column(sa.BigInteger, nullable=False, default=0)
    label = sa.Column(sa.String(60), nullable=True)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    last_used_on = sa.Column(sa.DateTime, nullable=True)

    user = relationship('Users', back_populates='webauthn_credentials')
