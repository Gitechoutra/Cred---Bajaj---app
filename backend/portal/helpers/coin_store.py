"""Kredo Coins: what the store offers, and the rules for spending coins there.

Earning rate and coin value live in one place: the rewards settings (helpers/rewards.py DEFAULTS, which an
Admin can change in the console): `points_per_100` (coins earned per ₹100 paid) and `point_value_inr`
(what one coin is worth). A store item's price in coins is derived from its rupee value and that coin value,
so the two can never disagree.

Every item is a real Kredo reward: a single-use coupon that takes money off Kredo's own convenience fee on
one payment. No partner brands are offered.
"""

import secrets
from datetime import timedelta
from decimal import ROUND_UP, Decimal

from portal import db
from portal.helpers import rewards
from portal.models.base import utcnow
from portal.models.coin_store import CoinRedemptions
from portal.models.platform import OfferRedemptions, Offers

AUDIENCE = 'COINS'              # offers rows issued by the store: personal, shown only to their owner

# key, ₹ off Kredo's fee, days the coupon stays valid
ITEMS = [
    {'key': 'FEE25', 'title': '₹25 off Kredo’s fee', 'value': Decimal('25'), 'valid_days': 30},
    {'key': 'FEE50', 'title': '₹50 off Kredo’s fee', 'value': Decimal('50'), 'valid_days': 30},
    {'key': 'FEE100', 'title': '₹100 off Kredo’s fee', 'value': Decimal('100'), 'valid_days': 60},
]
TERMS = ('Single use. Takes up to the amount shown off Kredo’s convenience fee (and the tax on it) on one bill, card bill '
         'or transfer payment — never off the bill itself. If the fee is smaller, the rest is not paid out. Coins spent on a '
         'coupon that expires unused are not returned.')
_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'


class StoreError(Exception):
    """Safe to show to the customer. `code` tells the app which state to show."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def coin_value():
    return Decimal(str(rewards.settings()['point_value_inr']))


def price(item):
    """Coins needed for an item, from its rupee value and what one coin is worth."""
    v = coin_value()
    return int((item['value'] / v).to_integral_value(rounding=ROUND_UP)) if v > 0 else None


def catalogue():
    return [{**i, 'coins': price(i)} for i in ITEMS if price(i)]


def find(key):
    return next((i for i in catalogue() if i['key'] == str(key or '').upper()), None)


def coupon_state(r, now=None):
    """ISSUED (ready to use) · USED · EXPIRED."""
    now = now or utcnow()
    used = OfferRedemptions.query.filter(OfferRedemptions.offer_id == r.offer_id, OfferRedemptions.status != 'RELEASED').first()
    if used:
        return 'USED'
    if r.offer.ends_at and r.offer.ends_at <= now:
        return 'EXPIRED'
    return 'ISSUED'


def owned_offer_ids(user_id):
    return {r.offer_id for r in CoinRedemptions.query.filter_by(user_id=user_id)}


def visible_offers(user_id):
    """rewards.live_offers without other customers' store coupons."""
    mine = None
    out = []
    for o, left in rewards.live_offers(user_id):
        if o.audience == AUDIENCE:
            mine = owned_offer_ids(user_id) if mine is None else mine
            if o.offer_id not in mine:
                continue
        out.append((o, left))
    return out


def redeem(user, key, request_id):
    """Spend coins on an item. Returns (redemption, created). Idempotent on request_id. The caller commits."""
    uid = user.user_id
    rid = str(request_id or '').strip()[:40]
    if len(rid) < 8:
        raise StoreError('Something went wrong. Please try again.', 'BAD_REQUEST')
    rewards.lock_user(uid)                                    # one spend at a time per customer
    same = CoinRedemptions.query.filter_by(user_id=uid, request_id=rid).first()
    if same:
        return same, False
    s = rewards.settings()
    if not s['enabled']:
        raise StoreError('Kredo Coins are switched off right now.', 'DISABLED')
    if not rewards.can_redeem(s):
        raise StoreError('Redeeming Kredo Coins is not open yet. Your coins are safe.', 'DISABLED')
    item = find(key)
    if not item:
        raise StoreError('This reward is no longer available.', 'EXPIRED')
    rewards.expire(uid)
    have = rewards.balance(uid)
    if have < item['coins']:
        raise StoreError(f"You need {item['coins'] - have:,} more Kredo Coins for this reward.", 'INSUFFICIENT_COINS')
    now = utcnow()
    code = 'KC' + ''.join(secrets.choice(_ALPHABET) for _ in range(10))
    offer = Offers(title=item['title'], description='Kredo Coins reward', terms=TERMS, kind='FEE_FLAT', code=code,
                   value=item['value'], max_discount=item['value'], fee_category='ALL', audience=AUDIENCE, starts_at=now,
                   ends_at=now + timedelta(days=item['valid_days']), total_limit=1, per_user_limit=1, is_active=True, created_by=uid)
    db.session.add(offer)
    db.session.flush()
    r = CoinRedemptions(user_id=uid, item_key=item['key'], coins=item['coins'], offer_id=offer.offer_id, request_id=rid)
    db.session.add(r)
    db.session.flush()
    if not rewards.post(uid, 'REDEEM', -item['coins'], f'STORE:{r.public_id}', f"Redeemed: {item['title']}"):
        raise StoreError('Something went wrong. Please try again.', 'CONFLICT')
    return r, True
