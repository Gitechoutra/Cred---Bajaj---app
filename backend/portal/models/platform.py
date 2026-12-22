"""Money platform: fee rules, ledger, refunds, webhooks, reconciliation, rewards, offers, referrals,
credit scores the customer records, and in-app notifications.

Nothing here is ever deleted to hide an error: ledger and reward rows are append-only (a correction
is a new, opposite row), refunds keep every attempt, and a fee rule that has been used is closed
(effective_to) instead of edited, so every past transaction keeps the rule it was priced with.
"""

import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class PlatformSettings(CrudMixin, Base):
    """Admin-editable settings (JSON), e.g. `rewards`. Defaults live in portal/helpers/rewards.py."""
    __tablename__ = 'platform_settings'

    key = sa.Column(sa.String(40), primary_key=True)
    value = sa.Column(sa.JSON, nullable=False)
    updated_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


# ── fees ────────────────────────────────────────────────────────────────────

class FeeRules(CrudMixin, Base):
    """What Kredo charges. Editing creates a new row and closes the old one (`replaced_by`)."""
    __tablename__ = 'fee_rules'

    fee_rule_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    name = sa.Column(sa.String(80), nullable=False)
    fee_category = sa.Column(sa.String(20), nullable=False, index=True)       # see helpers/fees.py FEE_CATEGORIES
    bill_category = sa.Column(sa.String(30), nullable=True)                   # one bill type only (e.g. RENT)
    payment_method = sa.Column(sa.String(20), nullable=False, default='ANY')  # ANY | CREDIT_CARD

    kind = sa.Column(sa.String(10), nullable=False)                           # PERCENT | FLAT | SLAB
    percent = sa.Column(sa.Numeric(6, 3), nullable=False, default=0)
    flat = sa.Column(sa.Numeric(10, 2), nullable=False, default=0)
    slabs = sa.Column(sa.JSON, nullable=True)                                 # [{upto, percent, flat}] (last upto = null)
    min_fee = sa.Column(sa.Numeric(10, 2), nullable=True)
    max_fee = sa.Column(sa.Numeric(10, 2), nullable=True)
    exempt_upto = sa.Column(sa.Numeric(14, 2), nullable=True)                 # no fee up to this amount
    tax_percent = sa.Column(sa.Numeric(5, 2), nullable=False, default=0)      # on the fee (GST)
    provider_percent = sa.Column(sa.Numeric(6, 3), nullable=False, default=0)  # gateway charge passed to the customer

    effective_from = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
    effective_to = sa.Column(sa.DateTime, nullable=True)
    is_active = sa.Column(sa.Boolean, nullable=False, default=True)
    override_reason = sa.Column(sa.String(255), nullable=True)                # why it is not below the benchmark
    replaced_by = sa.Column(sa.Integer, nullable=True)
    created_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)


class FeeBenchmarks(CrudMixin, Base):
    """A competitor's published fee that an Admin checked, with where and when it was checked."""
    __tablename__ = 'fee_benchmarks'

    benchmark_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    fee_category = sa.Column(sa.String(20), nullable=False, index=True)
    competitor = sa.Column(sa.String(60), nullable=False, default='CRED')
    percent = sa.Column(sa.Numeric(6, 3), nullable=False, default=0)
    flat = sa.Column(sa.Numeric(10, 2), nullable=False, default=0)
    source = sa.Column(sa.String(255), nullable=False)
    verified_on = sa.Column(sa.Date, nullable=False)
    note = sa.Column(sa.String(255), nullable=True)
    is_active = sa.Column(sa.Boolean, nullable=False, default=True)
    created_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)


# ── ledger, refunds, webhooks, reconciliation ───────────────────────────────

class LedgerEntries(CrudMixin, Base):
    """Double-entry, append-only: the debits and credits of one (txn_ref, event) are equal."""
    __tablename__ = 'ledger_entries'
    __table_args__ = (sa.UniqueConstraint('txn_ref', 'event', 'account', 'direction', name='uq_ledger_entry'),
                      sa.CheckConstraint('amount > 0', name='ck_ledger_amount_pos'))

    entry_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    txn_ref = sa.Column(sa.String(40), nullable=False, index=True)
    event = sa.Column(sa.String(48), nullable=False)                          # COLLECTION | SETTLEMENT | REFUND:<id>
    account = sa.Column(sa.String(30), nullable=False, index=True)
    direction = sa.Column(sa.String(6), nullable=False)                       # DEBIT | CREDIT
    amount = sa.Column(sa.Numeric(14, 2), nullable=False)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)


class RefundState:
    PENDING = 'PENDING'          # accepted by the gateway
    SUCCESS = 'SUCCESS'          # money returned
    FAILED = 'FAILED'            # could not be created, or the gateway failed it
    COUNTED = [PENDING, SUCCESS]


class Refunds(CrudMixin, Base):
    __tablename__ = 'refunds'
    __table_args__ = (sa.CheckConstraint('amount > 0', name='ck_refund_amount_pos'),)

    refund_pk = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    bill_payment_id = sa.Column(sa.Integer, sa.ForeignKey('bill_payments.bill_payment_id'), nullable=False, index=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    refund_id = sa.Column(sa.String(40), unique=True, nullable=False)         # our id at the gateway (idempotent)
    amount = sa.Column(sa.Numeric(14, 2), nullable=False)
    reason = sa.Column(sa.String(255), nullable=True)
    status = sa.Column(sa.String(12), nullable=False, default=RefundState.PENDING, index=True)
    provider_ref = sa.Column(sa.String(64), nullable=True)
    error = sa.Column(sa.String(255), nullable=True)
    initiated_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)   # staff; NULL = automatic
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    completed_at = sa.Column(sa.DateTime, nullable=True)

    payment = relationship('BillPayments')


class WebhookEvents(CrudMixin, Base):
    """Every correctly signed gateway notification, once (event_key = hash of the raw body)."""
    __tablename__ = 'webhook_events'

    webhook_event_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    provider = sa.Column(sa.String(30), nullable=False)
    event_key = sa.Column(sa.String(64), unique=True, nullable=False)
    event_type = sa.Column(sa.String(60), nullable=True)
    order_ref = sa.Column(sa.String(64), nullable=True, index=True)
    status = sa.Column(sa.String(12), nullable=False, default='RECEIVED')     # RECEIVED | PROCESSED | IGNORED | ERROR
    deliveries = sa.Column(sa.Integer, nullable=False, default=1)
    received_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
    processed_at = sa.Column(sa.DateTime, nullable=True)


class ReconciliationRuns(CrudMixin, Base):
    __tablename__ = 'reconciliation_runs'

    run_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    started_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)      # NULL = scheduled
    started_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
    finished_at = sa.Column(sa.DateTime, nullable=True)
    checked = sa.Column(sa.Integer, nullable=False, default=0)
    updated = sa.Column(sa.Integer, nullable=False, default=0)
    errors = sa.Column(sa.Integer, nullable=False, default=0)
    mismatches = sa.Column(sa.JSON, nullable=True)                            # [{ref, problem}]


# ── rewards, offers, referrals ──────────────────────────────────────────────

class RewardLedger(CrudMixin, Base):
    """Reward points, append-only. Balance = sum(points). `ref_key` makes every credit happen once."""
    __tablename__ = 'reward_ledger'

    reward_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    kind = sa.Column(sa.String(12), nullable=False)       # EARN | PROMO | REFERRAL | SCRATCH | REDEEM | RETURN | CLAWBACK | EXPIRE | ADJUST
    points = sa.Column(sa.Integer, nullable=False)        # + credit / − debit
    ref_key = sa.Column(sa.String(80), unique=True, nullable=False)
    description = sa.Column(sa.String(160), nullable=False)
    txn_ref = sa.Column(sa.String(40), nullable=True, index=True)
    expires_at = sa.Column(sa.DateTime, nullable=True)    # credits only
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)


class Offers(CrudMixin, Base):
    """FEE_PERCENT / FEE_FLAT reduce Kredo's fee on one payment (with a coupon code); BONUS_POINTS adds
    points once the payment is paid; INFO is a merchant offer shown with its terms."""
    __tablename__ = 'offers'

    offer_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    title = sa.Column(sa.String(100), nullable=False)
    description = sa.Column(sa.String(400), nullable=True)
    merchant = sa.Column(sa.String(80), nullable=True)
    terms = sa.Column(sa.Text, nullable=True)
    url = sa.Column(sa.String(300), nullable=True)                            # INFO: the merchant's page
    kind = sa.Column(sa.String(14), nullable=False)
    code = sa.Column(sa.String(20), unique=True, nullable=True)
    value = sa.Column(sa.Numeric(10, 2), nullable=False, default=0)
    max_discount = sa.Column(sa.Numeric(10, 2), nullable=True)
    min_amount = sa.Column(sa.Numeric(14, 2), nullable=True)
    fee_category = sa.Column(sa.String(20), nullable=False, default='ALL')
    audience = sa.Column(sa.String(10), nullable=False, default='ALL')         # ALL | NEW (no paid bill yet)
    starts_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    ends_at = sa.Column(sa.DateTime, nullable=True)
    total_limit = sa.Column(sa.Integer, nullable=True)
    per_user_limit = sa.Column(sa.Integer, nullable=False, default=1)
    is_active = sa.Column(sa.Boolean, nullable=False, default=True)
    created_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class OfferRedemptions(CrudMixin, Base):
    __tablename__ = 'offer_redemptions'

    redemption_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    offer_id = sa.Column(sa.Integer, sa.ForeignKey('offers.offer_id'), nullable=False, index=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    txn_ref = sa.Column(sa.String(40), unique=True, nullable=False)           # one offer per payment
    status = sa.Column(sa.String(10), nullable=False, default='HELD')         # HELD | REDEEMED | RELEASED
    discount = sa.Column(sa.Numeric(10, 2), nullable=False, default=0)
    points = sa.Column(sa.Integer, nullable=False, default=0)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    offer = relationship('Offers')


class ReferralCodes(CrudMixin, Base):
    __tablename__ = 'referral_codes'

    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), primary_key=True)
    code = sa.Column(sa.String(12), unique=True, nullable=False)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)


class Referrals(CrudMixin, Base):
    __tablename__ = 'referrals'

    referral_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    referrer_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    referee_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), unique=True, nullable=False)
    status = sa.Column(sa.String(10), nullable=False, default='JOINED')       # JOINED | REWARDED
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    rewarded_at = sa.Column(sa.DateTime, nullable=True)


# ── customer extras ─────────────────────────────────────────────────────────

class CreditScores(CrudMixin, Base):
    """A score the customer typed in from their own bureau report. Never estimated by Kredo."""
    __tablename__ = 'credit_scores'

    score_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    score = sa.Column(sa.Integer, nullable=False)
    bureau = sa.Column(sa.String(20), nullable=False)
    checked_on = sa.Column(sa.Date, nullable=False)
    source = sa.Column(sa.String(10), nullable=False, default='MANUAL')
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)


class AppNotifications(CrudMixin, Base):
    __tablename__ = 'app_notifications'
    __table_args__ = (sa.UniqueConstraint('user_id', 'ref_key', name='uq_app_notification'),)

    notification_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    kind = sa.Column(sa.String(12), nullable=False)                           # PAYMENT | REFUND | REWARD | NOTICE
    title = sa.Column(sa.String(120), nullable=False)
    body = sa.Column(sa.String(400), nullable=True)
    path = sa.Column(sa.String(160), nullable=True)
    ref_key = sa.Column(sa.String(80), nullable=False)
    read_at = sa.Column(sa.DateTime, nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)


class Broadcasts(CrudMixin, Base):
    """A notice the Admin sent to customers (one app_notifications row each)."""
    __tablename__ = 'broadcasts'

    broadcast_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    title = sa.Column(sa.String(120), nullable=False)
    body = sa.Column(sa.String(400), nullable=False)
    path = sa.Column(sa.String(160), nullable=True)
    audience = sa.Column(sa.String(12), nullable=False, default='ALL')         # ALL | ONBOARDED
    recipients = sa.Column(sa.Integer, nullable=False, default=0)
    created_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)


# ── append-only guard ───────────────────────────────────────────────────────

class ImmutableRecord(Exception):
    pass


def _refuse(mapper, connection, target):
    raise ImmutableRecord(f'{target.__tablename__} rows are append-only')


event.listen(LedgerEntries, 'before_update', _refuse)
event.listen(LedgerEntries, 'before_delete', _refuse)
event.listen(RewardLedger, 'before_update', _refuse)
