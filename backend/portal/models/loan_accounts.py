import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class LoanLinkStatus:
    VERIFIED = 'VERIFIED'      # lender confirmed the account belongs to this user
    UNLINKED = 'UNLINKED'      # user removed it

    CHOICES = [VERIFIED, UNLINKED]


class LoanAccounts(CrudMixin, Base):
    """A loan whose ownership the lender has confirmed for this user.

    The loan number is sensitive: it is stored encrypted (for display of the last
    digits and lender calls) plus a keyed hash used only to detect duplicates.
    Financial figures are copied from the lender's response; NULL means the lender
    did not supply that value — nothing is estimated."""
    __tablename__ = 'loan_accounts'
    __table_args__ = (
        sa.UniqueConstraint('user_id', 'provider_id', 'account_ref_hash', name='uq_loan_user_account'),
    )

    loan_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    provider_id = sa.Column(sa.Integer, sa.ForeignKey('loan_providers.provider_id'), nullable=False, index=True)

    account_ref_hash = sa.Column(sa.String(64), nullable=False, index=True)
    account_ref_encrypted = sa.Column(sa.Text, nullable=False)
    account_last4 = sa.Column(sa.String(4), nullable=False)
    customer_ref_encrypted = sa.Column(sa.Text, nullable=True)        # lender customer ID (encrypted)
    provider_reference = sa.Column(sa.String(128), nullable=True)     # lender's opaque account reference

    status = sa.Column(sa.String(20), nullable=False, default=LoanLinkStatus.VERIFIED, index=True)

    # Lender-supplied details (all optional).
    product_name = sa.Column(sa.String(80), nullable=True)
    loan_status = sa.Column(sa.String(30), nullable=True)            # ACTIVE | OVERDUE | CLOSED ...
    currency = sa.Column(sa.String(3), nullable=False, default='INR')
    sanctioned_amount = sa.Column(sa.Numeric(14, 2), nullable=True)
    outstanding_balance = sa.Column(sa.Numeric(14, 2), nullable=True)
    emi_amount = sa.Column(sa.Numeric(14, 2), nullable=True)
    next_due_date = sa.Column(sa.Date, nullable=True)
    data_as_of = sa.Column(sa.DateTime, nullable=True)

    verified_at = sa.Column(sa.DateTime, nullable=True)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    user = relationship('Users', back_populates='loans')
    provider = relationship('LoanProviders')

    @property
    def masked_number(self):
        return f'•••• {self.account_last4}'
