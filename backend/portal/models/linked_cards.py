import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class LinkedCardStatus:
    LINKED = 'LINKED'
    REMOVED = 'REMOVED'


class LinkedCards(CrudMixin, Base):
    """A credit card the user linked after the OTP check. Only display-safe
    identifiers (e.g. last 4 digits) are stored — never a full card number or CVV.
    gateway_token_id / gateway_token_saved_at are legacy (Razorpay saved cards) and unused since
    the switch to Cashfree; kept to avoid dropping data."""
    __tablename__ = 'linked_cards'

    card_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    provider_id = sa.Column(sa.Integer, sa.ForeignKey('card_providers.provider_id'), nullable=False, index=True)

    last4 = sa.Column(sa.String(4), nullable=False)
    identifiers = sa.Column(sa.JSON, nullable=True)                   # other declared identifiers (non-sensitive)
    verification_method = sa.Column(sa.String(20), nullable=False)

    # Entered by the customer (no issuer feed). Never a full card number or CVV.
    nickname = sa.Column(sa.String(40), nullable=True)
    network = sa.Column(sa.String(12), nullable=True)                 # VISA | MASTERCARD | RUPAY | AMEX | DINERS
    holder_name = sa.Column(sa.String(100), nullable=True)
    expiry_month = sa.Column(sa.SmallInteger, nullable=True)
    expiry_year = sa.Column(sa.SmallInteger, nullable=True)
    credit_limit = sa.Column(sa.Numeric(14, 2), nullable=True)
    statement_day = sa.Column(sa.SmallInteger, nullable=True)         # day of the month the statement is generated
    due_day = sa.Column(sa.SmallInteger, nullable=True)

    status = sa.Column(sa.String(20), nullable=False, default=LinkedCardStatus.LINKED, index=True)
    is_primary = sa.Column(sa.Boolean, nullable=False, default=False)
    gateway_token_id = sa.Column(sa.String(64), nullable=True)
    gateway_token_saved_at = sa.Column(sa.DateTime, nullable=True)
    verified_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)     # the OTP reached the customer's mobile
    # The gateway charged a credit card with these last 4 digits for this customer. Until then the card is only
    # what the customer typed in: the OTP goes to their own mobile, not through the card's bank.
    confirmed_at = sa.Column(sa.DateTime, nullable=True)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    user = relationship('Users', back_populates='cards')
    provider = relationship('CardProviders')
