"""Kredo Coins spent in the rewards store.

Each redemption debits the reward ledger once (`STORE:<public_id>`) and issues one personal, single-use
coupon (an `offers` row with audience COINS) that only takes money off Kredo's own fee. The coupon code is
shown only to the customer who redeemed it. `request_id` makes a retried or double-clicked redeem return
the same redemption instead of spending coins twice. Rows are never deleted.
"""

import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, new_public_id, utcnow


class CoinRedemptions(CrudMixin, Base):
    __tablename__ = 'coin_redemptions'
    __table_args__ = (sa.UniqueConstraint('user_id', 'request_id', name='uq_coin_redemption_request'),)

    redemption_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    item_key = sa.Column(sa.String(20), nullable=False)
    coins = sa.Column(sa.Integer, nullable=False)
    offer_id = sa.Column(sa.Integer, sa.ForeignKey('offers.offer_id'), nullable=False, unique=True)
    request_id = sa.Column(sa.String(40), nullable=False)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)

    offer = relationship('Offers')
