import sqlalchemy as sa

from portal.database import Base
from .base import CrudMixin, utcnow


class ProviderType:
    BANK = 'BANK'
    NBFC = 'NBFC'

    CHOICES = [BANK, NBFC]


class ProviderStatus:
    ACTIVE = 'ACTIVE'              # offered for linking
    COMING_SOON = 'COMING_SOON'    # listed, but linking not open yet
    INACTIVE = 'INACTIVE'          # hidden

    CHOICES = [ACTIVE, COMING_SOON, INACTIVE]


class VerificationMethod:
    MOBILE_OTP = 'MOBILE_OTP'      # OTP to the user's verified mobile number

    CHOICES = [MOBILE_OTP]


class CardProviders(CrudMixin, Base):
    """Master data: banks / NBFCs whose credit cards users can link. The app reads
    the provider list, logos and required identifiers from this table only."""
    __tablename__ = 'card_providers'

    provider_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    code = sa.Column(sa.String(30), unique=True, nullable=False)
    name = sa.Column(sa.String(100), nullable=False)
    short_name = sa.Column(sa.String(40), nullable=False)
    provider_type = sa.Column(sa.String(10), nullable=False, default=ProviderType.BANK)

    logo_url = sa.Column(sa.String(255), nullable=True)               # served by the frontend (/banks/…)
    brand_color = sa.Column(sa.String(7), nullable=True)              # fallback badge when no logo

    offers_credit_card = sa.Column(sa.Boolean, nullable=False, default=True)
    card_product_name = sa.Column(sa.String(100), nullable=True)      # card brand, when it differs from the issuer

    status = sa.Column(sa.String(20), nullable=False, default=ProviderStatus.ACTIVE, index=True)
    verification_method = sa.Column(sa.String(20), nullable=False, default=VerificationMethod.MOBILE_OTP)
    # [{"key": "last4", "label": "Last 4 digits of your card", "pattern": "\\d{4}", "hint": "…"}]
    required_identifiers = sa.Column(sa.JSON, nullable=False)

    is_popular = sa.Column(sa.Boolean, nullable=False, default=False)
    sort_order = sa.Column(sa.SmallInteger, nullable=False, default=100)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
