"""Kredo Coins (stored as reward "points"), coupons and referrals.

Coins are an append-only ledger (reward_ledger); the balance is the sum. Every credit has a unique
`ref_key`, so a webhook, a status check and a page reload can never credit the same thing twice.
Coins are earned only from settlement.sync_bill, i.e. after the server has verified with the gateway that
the bill was collected AND delivered; the browser or app never tells us a payment succeeded.

Earning rules (all Admin-editable, see DEFAULTS): `points_per_100` coins per ₹100 of the bill amount,
`max_points_per_payment`, `max_points_per_month` (0 = no monthly limit) and `eligible_categories` (fee
categories from helpers/fees.py). Card-to-bank transfers (BENEFICIARY) never earn coins.

Redemption: coins and fee coupons only ever reduce Kredo's own fee (and the tax on it) — never the amount
the biller receives — and coins cannot be turned into cash. `redemption_enabled` switches spending off
everywhere (store and checkout) without touching anyone's balance. REDEMPTION_TYPES lists the ways coins
can be spent; only those marked LIVE have code behind them, the rest are shown as "Coming soon" until their
value and rules are approved.
"""

import secrets
from datetime import timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from portal import db
from portal.helpers.fees import ALL, FEE_CATEGORIES, fee_category
from portal.models.base import utcnow
from portal.models.bill_pay import BillPayments, FulfilmentStatus, PaymentStatus
from portal.models.platform import (
    OfferRedemptions, Offers, PlatformSettings, ReferralCodes, Referrals, RewardLedger,
)
from portal.models.users import Users

CENT = Decimal('0.01')
NEVER_EARN = ('BENEFICIARY',)               # card-to-bank transfers: never earn coins, whatever the settings say
EARN_CATEGORIES = [c for c in FEE_CATEGORIES if c not in NEVER_EARN]
DEFAULTS = {
    'enabled': True, 'points_per_100': 1, 'max_points_per_payment': 500, 'point_value_inr': '0.10',
    'min_redeem_points': 100, 'expiry_days': 365,
    'max_points_per_month': 0, 'eligible_categories': list(EARN_CATEGORIES), 'redemption_enabled': True,
    'referral_enabled': True, 'referrer_points': 100, 'referee_points': 50, 'referral_min_amount': '100',
    'referral_window_days': 7,
}


# Ways to spend coins. LIVE ones work today; PLANNED ones are shown as "Coming soon" and have no code path
# that spends coins. To launch one: approve its value and rules, build it, then mark it LIVE here.
REDEMPTION_TYPES = [
    {'key': 'FEE_COUPON', 'title': 'Fee coupons', 'text': "Money off Kredo's convenience fee on one payment.", 'status': 'LIVE'},
    {'key': 'CASHBACK', 'title': 'Cashback', 'text': 'Turn coins into cashback.', 'status': 'PLANNED'},
    {'key': 'BILL_DISCOUNT', 'title': 'Bill payment discounts', 'text': 'Use coins for money off a bill payment.', 'status': 'PLANNED'},
    {'key': 'GIFT_VOUCHER', 'title': 'Gift vouchers', 'text': 'Swap coins for vouchers from partner brands.', 'status': 'PLANNED'},
    {'key': 'EXCLUSIVE_OFFER', 'title': 'Exclusive Kredo offers', 'text': 'Members-only deals unlocked with coins.', 'status': 'PLANNED'},
]


class OfferError(Exception):
    """Safe to show to the customer."""


def settings():
    row = db.session.get(PlatformSettings, 'rewards')
    s = {**DEFAULTS, **(row.value if row and isinstance(row.value, dict) else {})}
    s['eligible_categories'] = [c for c in (s.get('eligible_categories') or []) if c in EARN_CATEGORIES]
    return s


def can_redeem(s=None):
    s = s or settings()
    return bool(s['enabled'] and s['redemption_enabled'])


def eligible(bill_code, s=None):
    """Does a payment of this bill type earn coins?"""
    s = s or settings()
    cat = fee_category(bill_code)
    return cat not in NEVER_EARN and cat in s['eligible_categories']


def coins_for(amount, s=None):
    """Coins one payment earns before the monthly limit: whole coins only, capped per payment."""
    s = s or settings()
    pts = int((Decimal(str(amount)) / 100 * Decimal(str(s['points_per_100']))).to_integral_value(rounding=ROUND_DOWN))
    return max(0, min(pts, int(s['max_points_per_payment'] or 0)))


def month_start(now=None):
    """Start of this calendar month in India, as naive UTC (how the database stores times)."""
    ist = (now or utcnow()) + timedelta(hours=5, minutes=30)
    return ist.replace(day=1, hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5, minutes=30)


def earned_this_month(user_id):
    """Coins earned from payments this month, after any taken back for refunds."""
    since = month_start()
    earn = db.session.query(func.coalesce(func.sum(RewardLedger.points), 0)).filter(
        RewardLedger.user_id == user_id, RewardLedger.kind == 'EARN', RewardLedger.created_at >= since).scalar() or 0
    back = db.session.query(func.coalesce(func.sum(RewardLedger.points), 0)).filter(
        RewardLedger.user_id == user_id, RewardLedger.kind == 'CLAWBACK', RewardLedger.ref_key.like('CLAWBACK:EARN:%'),
        RewardLedger.created_at >= since).scalar() or 0
    return max(0, int(earn) + int(back))


def _notify(user_id, ref_key, title, body):
    from portal.helpers.settlement import notify     # settlement imports this module
    notify(user_id, 'REWARD', ref_key, title, body, '/dashboard/rewards?tab=history')


def coins_label(n):
    n = abs(int(n))
    return f'{n:,} Kredo Coin' + ('' if n == 1 else 's')


# ── ledger ──────────────────────────────────────────────────────────────────

def post(user_id, kind, points, ref_key, description, txn_ref=None, expires_at=None):
    """Append one row. False when `ref_key` was already posted. The caller commits."""
    if not points or RewardLedger.query.filter_by(ref_key=ref_key).first():
        return False
    try:
        with db.session.begin_nested():
            db.session.add(RewardLedger(user_id=user_id, kind=kind, points=points, ref_key=ref_key,
                                        description=description[:160], txn_ref=txn_ref, expires_at=expires_at))
        return True
    except IntegrityError:
        return False


def _expiry():
    days = int(settings()['expiry_days'] or 0)
    return utcnow() + timedelta(days=days) if days > 0 else None


def balance(user_id):
    return int(db.session.query(func.coalesce(func.sum(RewardLedger.points), 0))
               .filter(RewardLedger.user_id == user_id).scalar() or 0)


def lots(user_id):
    """Unspent credits, soonest to expire first: [(row, points left)]. Debits use the earliest-expiring credit first."""
    rows = RewardLedger.query.filter_by(user_id=user_id).order_by(RewardLedger.reward_id).all()
    spent = -sum(r.points for r in rows if r.points < 0)
    out = []
    for r in sorted((r for r in rows if r.points > 0), key=lambda r: (r.expires_at is None, r.expires_at or r.created_at, r.reward_id)):
        used = min(spent, r.points)
        spent -= used
        if r.points - used > 0:
            out.append((r, r.points - used))
    return out


def expire(user_id):
    """Take back credits whose expiry date has passed. The caller commits."""
    now = utcnow()
    n = 0
    for r, left in lots(user_id):
        if r.expires_at and r.expires_at <= now and post(user_id, 'EXPIRE', -left, f'EXPIRE:{r.reward_id}', 'Kredo Coins expired'):
            n += left
    return n


def lock_user(user_id):
    """Serialise a customer's point and coupon spending, so two payments cannot spend the same points."""
    db.session.query(Users.user_id).filter(Users.user_id == user_id).with_for_update().one()


# ── coupons and points on a payment ─────────────────────────────────────────

def _has_paid(user_id):
    return BillPayments.query.filter_by(user_id=user_id, status=PaymentStatus.SUCCESS,
                                        fulfilment_status=FulfilmentStatus.SUCCESS).first() is not None


def is_live(o, now=None):
    now = now or utcnow()
    return bool(o.is_active and o.starts_at <= now and (o.ends_at is None or o.ends_at > now))


def uses_left(o, user_id):
    """(left for this customer, left overall or None)."""
    used = OfferRedemptions.query.filter(OfferRedemptions.offer_id == o.offer_id, OfferRedemptions.status != 'RELEASED')
    mine = used.filter(OfferRedemptions.user_id == user_id).count()
    total = None if o.total_limit is None else max(0, o.total_limit - used.count())
    return max(0, (o.per_user_limit or 1) - mine), total


def live_offers(user_id):
    now = utcnow()
    out = []
    for o in (Offers.query.filter(Offers.is_active.is_(True), Offers.starts_at <= now,
                                  or_(Offers.ends_at.is_(None), Offers.ends_at > now)).order_by(Offers.created_at.desc())):
        if o.audience == 'NEW' and _has_paid(user_id):
            continue
        mine, total = uses_left(o, user_id)
        out.append((o, mine if total is None else min(mine, total)))
    return out


def check_code(user_id, code, bill_code, quote):
    """The offer behind a coupon for this payment. Returns (offer, fee discount, bonus points); raises OfferError."""
    code = str(code or '').strip().upper()[:20]
    o = Offers.query.filter_by(code=code).first() if code else None
    if o is None or not is_live(o):
        raise OfferError('This code is not valid or has expired.')
    if o.audience == 'NEW' and _has_paid(user_id):
        raise OfferError('This code is for your first payment only.')
    if o.fee_category not in (ALL, fee_category(bill_code)):
        raise OfferError('This code does not apply to this type of payment.')
    if o.min_amount is not None and quote.amount < Decimal(o.min_amount):
        raise OfferError(f'This code needs a payment of at least ₹{Decimal(o.min_amount):,.2f}.')
    mine, total = uses_left(o, user_id)
    if mine <= 0:
        raise OfferError('You have already used this code.')
    if total == 0:
        raise OfferError('This offer has been fully claimed.')
    if o.kind == 'BONUS_POINTS':
        return o, Decimal('0.00'), int(o.value)
    if quote.charges <= 0:
        raise OfferError('This payment has no fee, so there is nothing for the code to reduce.')
    d = quote.charges * Decimal(o.value) / 100 if o.kind == 'FEE_PERCENT' else Decimal(o.value)
    if o.max_discount is not None:
        d = min(d, Decimal(o.max_discount))
    return o, min(d, quote.charges).quantize(CENT, rounding=ROUND_HALF_UP), 0


def points_for(user_id, quote, already=Decimal('0')):
    """How many points can be used on this payment, and what they are worth: (points, ₹)."""
    s = settings()
    value = Decimal(str(s['point_value_inr']))
    room = quote.charges - already
    if not can_redeem(s) or value <= 0 or room <= 0:
        return 0, Decimal('0.00')
    have = balance(user_id)
    if have < int(s['min_redeem_points']):
        return 0, Decimal('0.00')
    pts = min(have, int((room / value).to_integral_value(rounding=ROUND_DOWN)))
    return pts, (pts * value).quantize(CENT, rounding=ROUND_DOWN)


def apply_to_quote(user_id, bill_code, quote, body):
    """Coupon and points chosen for a payment. Sets quote.discount and returns
    {'offer', 'offer_discount', 'bonus_points', 'points', 'points_value', 'points_available'}."""
    out = {'offer': None, 'offer_discount': Decimal('0.00'), 'bonus_points': 0, 'points': 0, 'points_value': Decimal('0.00')}
    if body.get('offer_code'):
        out['offer'], out['offer_discount'], out['bonus_points'] = check_code(user_id, body['offer_code'], bill_code, quote)
    can, worth = points_for(user_id, quote, out['offer_discount'])
    out['points_available'], out['points_available_value'] = can, worth
    if body.get('use_points') is True and can:
        out['points'], out['points_value'] = can, worth
    quote.with_discount(out['offer_discount'] + out['points_value'])
    return out


def hold(user_id, txn_ref, applied):
    """Reserve the coupon and points of a payment that is about to start. The caller commits."""
    if applied['offer'] is not None:
        db.session.add(OfferRedemptions(offer_id=applied['offer'].offer_id, user_id=user_id, txn_ref=txn_ref,
                                        discount=applied['offer_discount'], points=applied['bonus_points']))
    if applied['points']:
        post(user_id, 'REDEEM', -applied['points'], f'REDEEM:{txn_ref}', f'Used on payment {txn_ref}', txn_ref)


# ── payment outcome ─────────────────────────────────────────────────────────

def release(user_id, txn_ref):
    """The payment did not happen: give the coupon and points back."""
    r = OfferRedemptions.query.filter_by(txn_ref=txn_ref, status='HELD').first()
    if r:
        r.status = 'RELEASED'
    d = RewardLedger.query.filter_by(ref_key=f'REDEEM:{txn_ref}').first()
    if d:
        post(user_id, 'RETURN', -d.points, f'RETURN:{txn_ref}', f'Returned: payment {txn_ref} did not complete', txn_ref, _expiry())


def collected(user_id, txn_ref):
    """The money was collected after all (a retry on the same order): the discount was used."""
    r = OfferRedemptions.query.filter_by(txn_ref=txn_ref, status='RELEASED').first()
    if r:
        r.status = 'HELD'
    d = RewardLedger.query.filter_by(ref_key=f'RETURN:{txn_ref}').first()
    if d:
        post(user_id, 'REDEEM', -d.points, f'REDEEM2:{txn_ref}', f'Used on payment {txn_ref}', txn_ref)


def paid(user_id, txn_ref, amount, category_name):
    """The bill is collected and delivered (verified by the server): earn coins, confirm the coupon, reward the
    referral. Safe to call repeatedly. The customer gets their own "coins credited" notice, so this returns 0 and
    the payment notice does not repeat it."""
    s = settings()
    r = OfferRedemptions.query.filter_by(txn_ref=txn_ref, status='HELD').first()
    if r:
        r.status = 'REDEEMED'
        if r.points and post(user_id, 'PROMO', r.points, f'PROMO:{txn_ref}', f'Offer bonus: {r.offer.title}', txn_ref, _expiry()):
            _notify(user_id, f'COINS:PROMO:{txn_ref}', f'{coins_label(r.points)} credited', f'Offer bonus: {r.offer.title}.')
    if not s['enabled']:
        return 0
    txn = BillPayments.query.filter_by(receipt_number=txn_ref, user_id=user_id).first()
    if (txn is None or txn.status != PaymentStatus.SUCCESS or txn.fulfilment_status != FulfilmentStatus.SUCCESS
            or not eligible(txn.category_code, s)):
        _referral_reward(user_id, Decimal(amount), s)
        return 0
    if RewardLedger.query.filter_by(ref_key=f'EARN:{txn_ref}').first() is None:
        pts = coins_for(amount, s)
        month_cap = int(s['max_points_per_month'] or 0)
        if month_cap:
            pts = min(pts, max(0, month_cap - earned_this_month(user_id)))
        if pts > 0 and post(user_id, 'EARN', pts, f'EARN:{txn_ref}', f'{category_name} payment', txn_ref, _expiry()):
            _notify(user_id, f'COINS:{txn_ref}', f'{coins_label(pts)} credited',
                    f'For your {category_name.lower()} payment of ₹{Decimal(amount):,.2f}.')
    _referral_reward(user_id, Decimal(amount), s)
    return 0


def refunded(user_id, txn_ref):
    """A paid bill was refunded in full: take back what it earned (once)."""
    back = 0
    for kind in ('EARN', 'PROMO', 'SCRATCH'):
        e = RewardLedger.query.filter_by(ref_key=f'{kind}:{txn_ref}').first()
        if e and post(user_id, 'CLAWBACK', -e.points, f'CLAWBACK:{kind}:{txn_ref}', f'Payment {txn_ref} was refunded', txn_ref):
            back += e.points
    if back:
        _notify(user_id, f'COINS:BACK:{txn_ref}', f'{coins_label(back)} taken back',
                f'Payment {txn_ref} was refunded, so the coins it earned were removed.')


# ── referrals ───────────────────────────────────────────────────────────────

_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'


def referral_code(user_id):
    """The customer's own code, created on first use. Commits."""
    row = db.session.get(ReferralCodes, user_id)
    while row is None:
        code = ''.join(secrets.choice(_ALPHABET) for _ in range(8))
        try:
            with db.session.begin_nested():
                db.session.add(ReferralCodes(user_id=user_id, code=code))
            db.session.commit()
        except IntegrityError:
            pass
        row = db.session.get(ReferralCodes, user_id)
    return row.code


def apply_referral(user, code):
    """Link a new customer to the person who referred them. Returns an error message or None. The caller commits."""
    s = settings()
    code = str(code or '').strip().upper()[:12]
    row = ReferralCodes.query.filter_by(code=code).first() if code else None
    if not s['enabled'] or not s['referral_enabled']:
        return 'Referrals are not running right now.'
    owner = db.session.get(Users, row.user_id) if row else None
    if owner is None or owner.status != 'ACTIVE':
        return 'That referral code was not found.'
    if row.user_id == user.user_id:
        return 'You cannot use your own code.'
    if Referrals.query.filter_by(referee_id=user.user_id).first():
        return 'You have already used a referral code.'
    if utcnow() - user.created_on > timedelta(days=int(s['referral_window_days'])) or _has_paid(user.user_id):
        return 'Referral codes are for new customers, before their first payment.'
    if Referrals.query.filter_by(referrer_id=user.user_id, referee_id=row.user_id).first():
        return 'You cannot refer each other.'
    db.session.add(Referrals(referrer_id=row.user_id, referee_id=user.user_id))
    return None


def _referral_reward(user_id, amount, s):
    if not s['referral_enabled'] or amount < Decimal(str(s['referral_min_amount'])):
        return
    ref = Referrals.query.filter_by(referee_id=user_id, status='JOINED').first()
    if ref is None:
        return
    owner = db.session.get(Users, ref.referrer_id)
    if owner is not None and owner.status == 'ACTIVE':
        if post(ref.referrer_id, 'REFERRAL', int(s['referrer_points']), f'REFERRAL:{ref.referral_id}:A', 'A friend you referred paid a bill',
                expires_at=_expiry()):
            _notify(ref.referrer_id, f'COINS:REFERRAL:{ref.referral_id}:A', f"{coins_label(s['referrer_points'])} credited",
                    'A friend you invited paid their first bill.')
    if post(user_id, 'REFERRAL', int(s['referee_points']), f'REFERRAL:{ref.referral_id}:B', 'Welcome reward for joining with a code',
            expires_at=_expiry()):
        _notify(user_id, f'COINS:REFERRAL:{ref.referral_id}:B', f"{coins_label(s['referee_points'])} credited",
                'Your welcome reward for joining with a friend\'s code.')
    ref.status, ref.rewarded_at = 'REWARDED', utcnow()
