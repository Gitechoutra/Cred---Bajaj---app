import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class UserStatus:
    ACTIVE = 'ACTIVE'
    SUSPENDED = 'SUSPENDED'
    DELETED = 'DELETED'        # closed by the customer: personal data erased, cannot sign in again

    CHOICES = [ACTIVE, SUSPENDED]      # what an Admin may set; DELETED is final


class UserRole:
    """USER = a customer (registers in the app). ADMIN / SUPPORT = staff accounts, created and
    kept in sync from .env at startup (portal/seeders/seed_staff_accounts.py). Admin can add more SUPPORT
    accounts (support agents / senior support) in the console; their desk level lives in staff_profiles."""
    USER = 'USER'
    ADMIN = 'ADMIN'
    SUPPORT = 'SUPPORT'

    STAFF = [ADMIN, SUPPORT]
    CHOICES = [USER, ADMIN, SUPPORT]


class Users(CrudMixin, Base):
    __tablename__ = 'users'

    user_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    role = sa.Column(sa.String(20), nullable=False, default=UserRole.USER, server_default=UserRole.USER, index=True)

    # E.164, e.g. +919876543210 — verified by SMS OTP at registration/login. Required for
    # customers (enforced at registration); staff accounts have none.
    mobile_number = sa.Column(sa.String(16), unique=True, nullable=True, index=True)
    full_name = sa.Column(sa.String(100), nullable=True)
    email = sa.Column(sa.String(254), unique=True, nullable=True)
    email_verified_at = sa.Column(sa.DateTime, nullable=True)          # set by the email OTP check
    # Set when the user proves the mobile number with an SMS OTP (mobile verification or card linking).
    # An unverified number is not reserved: someone who verifies it takes it over.
    mobile_verified_at = sa.Column(sa.DateTime, nullable=True)
    status = sa.Column(sa.String(20), nullable=False, default=UserStatus.ACTIVE)

    # Login password — only a salted scrypt hash is stored. NULL for accounts created before
    # password login (set with `python manage.py set-password`).
    password_hash = sa.Column(sa.String(255), nullable=True)
    password_set_at = sa.Column(sa.DateTime, nullable=True)

    # MPIN — only a peppered scrypt hash is stored (see helpers/mpin.py).
    mpin_hash = sa.Column(sa.String(255), nullable=True)
    mpin_set_at = sa.Column(sa.DateTime, nullable=True)
    mpin_failed_attempts = sa.Column(sa.Integer, nullable=False, default=0)

    # Onboarding fact that is not derivable from other tables.
    onboarded_at = sa.Column(sa.DateTime, nullable=True)
    card_step_skipped_at = sa.Column(sa.DateTime, nullable=True)    # card linking is optional in onboarding

    # Notification preferences (emails to the verified address).
    payment_alerts = sa.Column(sa.Boolean, nullable=False, default=True, server_default=sa.true())
    login_alerts = sa.Column(sa.Boolean, nullable=False, default=True, server_default=sa.true())
    # Due-date reminders by email (Settings → Notifications): master switch + per kind.
    reminders_enabled = sa.Column(sa.Boolean, nullable=False, default=True, server_default=sa.true())
    remind_cards = sa.Column(sa.Boolean, nullable=False, default=True, server_default=sa.true())
    remind_bills = sa.Column(sa.Boolean, nullable=False, default=True, server_default=sa.true())
    remind_loans = sa.Column(sa.Boolean, nullable=False, default=True, server_default=sa.true())

    # Legacy (Razorpay saved cards) — unused since the switch to Cashfree; kept to avoid dropping data.
    razorpay_customer_id = sa.Column(sa.String(40), nullable=True)

    last_login = sa.Column(sa.DateTime, nullable=True)
    deleted_at = sa.Column(sa.DateTime, nullable=True)              # set when the customer closes the account
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    sessions = relationship('UserSessions', back_populates='user', lazy='dynamic')
    webauthn_credentials = relationship('WebAuthnCredentials', back_populates='user', lazy='dynamic')
    cards = relationship('LinkedCards', back_populates='user', lazy='dynamic')

    @property
    def masked_mobile(self):
        m = self.mobile_number or ''
        return f'{m[:3]} ••••• {m[-4:]}' if len(m) >= 8 else m

    @property
    def masked_email(self):
        e = self.email or ''
        if '@' not in e:
            return None
        local, domain = e.split('@', 1)
        return f'{local[:2]}•••@{domain}'

    def __repr__(self):
        return f'<User {self.user_id}>'
