import sqlalchemy as sa

from portal.database import Base
from .base import CrudMixin, utcnow


class LoanVerificationMethod:
    LENDER_API = 'LENDER_API'      # the lender's own API confirms ownership (see providers/loan_data)
    MOBILE_OTP = 'MOBILE_OTP'      # OTP to the user's verified mobile number

    CHOICES = [LENDER_API, MOBILE_OTP]


class LoanProviders(CrudMixin, Base):
    """Master data: lenders whose loans users can link.

    A LENDER_API provider is offered only when the adapter named in `adapter` is
    configured (providers/loan_data/registry.py). A MOBILE_OTP provider is offered
    when SMS delivery is configured."""
    __tablename__ = 'loan_providers'

    provider_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    code = sa.Column(sa.String(30), unique=True, nullable=False)
    display_name = sa.Column(sa.String(100), nullable=False)
    adapter = sa.Column(sa.String(30), nullable=True)                # loan_data adapter (LENDER_API only)
    verification_method = sa.Column(sa.String(20), nullable=False, default=LoanVerificationMethod.MOBILE_OTP)

    logo_url = sa.Column(sa.String(255), nullable=True)
    brand_color = sa.Column(sa.String(7), nullable=True)

    # What the user must enter and its format (validated server-side), e.g.
    # [{"key": "loan_account_number", "label": "Loan account number", "pattern": "[A-Z0-9]{6,20}", "hint": "…"},
    #  {"key": "customer_id", "label": "Customer ID", "pattern": "[A-Z0-9]{4,20}", "hint": "…"}]
    # `loan_account_number` is always required.
    required_identifiers = sa.Column(sa.JSON, nullable=False)

    is_active = sa.Column(sa.Boolean, nullable=False, default=True)
    sort_order = sa.Column(sa.SmallInteger, nullable=False, default=100)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
