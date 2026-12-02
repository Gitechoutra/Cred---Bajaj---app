import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class LinkAttemptStatus:
    CHALLENGE_SENT = 'CHALLENGE_SENT'    # lender sent an OTP to the mobile registered with the loan
    VERIFIED = 'VERIFIED'
    PENDING_REVIEW = 'PENDING_REVIEW'    # lender will confirm ownership later
    FAILED = 'FAILED'
    EXPIRED = 'EXPIRED'

    OPEN = [CHALLENGE_SENT]


class LoanLinkAttempts(CrudMixin, Base):
    """One ownership-verification attempt. A loan number alone proves nothing:
    the lender must confirm ownership (e.g. an OTP to the mobile registered with
    the loan) before a LoanAccounts row is created."""
    __tablename__ = 'loan_link_attempts'

    attempt_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    provider_id = sa.Column(sa.Integer, sa.ForeignKey('loan_providers.provider_id'), nullable=False)

    account_ref_hash = sa.Column(sa.String(64), nullable=False, index=True)
    account_ref_encrypted = sa.Column(sa.Text, nullable=False)
    account_last4 = sa.Column(sa.String(4), nullable=False)
    customer_ref_encrypted = sa.Column(sa.Text, nullable=True)
    otp_hash = sa.Column(sa.String(255), nullable=True)               # MOBILE_OTP verification only

    # Opaque state the lender adapter needs to finish the challenge (encrypted).
    provider_session_ref = sa.Column(sa.String(128), nullable=True)
    provider_state_encrypted = sa.Column(sa.Text, nullable=True)
    challenge_destination = sa.Column(sa.String(40), nullable=True)   # masked, e.g. "+91 ••••• 3210"

    status = sa.Column(sa.String(20), nullable=False, default=LinkAttemptStatus.CHALLENGE_SENT, index=True)
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    max_attempts = sa.Column(sa.Integer, nullable=False, default=5)
    failure_code = sa.Column(sa.String(40), nullable=True)
    expires_at = sa.Column(sa.DateTime, nullable=False)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
    updated_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    provider = relationship('LoanProviders')
