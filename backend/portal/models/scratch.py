"""Scratch cards.

An Admin runs a campaign (which payments qualify, the points range, a points budget). A bill that is
paid and delivered earns at most one card. What the card holds is decided by the server when the card
is made and is never sent to the app before the customer scratches it. Scratching credits the points
to the reward ledger once (`SCRATCH:<transaction>`). Cards are never deleted: they end SCRATCHED,
EXPIRED (not scratched in time) or VOID (the payment was refunded first).
"""

import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, new_public_id, utcnow


class ScratchCampaigns(CrudMixin, Base):
    __tablename__ = 'scratch_campaigns'

    campaign_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    title = sa.Column(sa.String(100), nullable=False)
    description = sa.Column(sa.String(400), nullable=True)
    fee_category = sa.Column(sa.String(20), nullable=False, default='ALL')      # see helpers/fees.py
    min_amount = sa.Column(sa.Numeric(14, 2), nullable=True)                    # smallest bill that qualifies
    min_points = sa.Column(sa.Integer, nullable=False, default=1)
    max_points = sa.Column(sa.Integer, nullable=False, default=1)
    win_percent = sa.Column(sa.SmallInteger, nullable=False, default=100)       # cards that hold points; the rest say so
    points_budget = sa.Column(sa.Integer, nullable=True)                        # most points across all cards
    per_user_limit = sa.Column(sa.Integer, nullable=True)                       # cards per customer
    card_valid_days = sa.Column(sa.SmallInteger, nullable=False, default=30)    # time to scratch
    starts_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    ends_at = sa.Column(sa.DateTime, nullable=True)
    is_active = sa.Column(sa.Boolean, nullable=False, default=True)
    created_by = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class ScratchCardStatus:
    NEW = 'UNSCRATCHED'
    SCRATCHED = 'SCRATCHED'
    EXPIRED = 'EXPIRED'
    VOID = 'VOID'
    HOLDING = (NEW, SCRATCHED)          # count against the budget


class ScratchCards(CrudMixin, Base):
    __tablename__ = 'scratch_cards'

    card_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    campaign_id = sa.Column(sa.Integer, sa.ForeignKey('scratch_campaigns.campaign_id'), nullable=False, index=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    txn_ref = sa.Column(sa.String(40), unique=True, nullable=False)             # one card per payment
    points = sa.Column(sa.Integer, nullable=False, default=0)                   # secret until scratched
    status = sa.Column(sa.String(12), nullable=False, default=ScratchCardStatus.NEW, index=True)
    expires_at = sa.Column(sa.DateTime, nullable=False)
    scratched_at = sa.Column(sa.DateTime, nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)

    campaign = relationship('ScratchCampaigns')
