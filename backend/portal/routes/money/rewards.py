"""Reward points, offers and referrals."""

from datetime import timedelta
from decimal import Decimal
from typing import Optional

from fastapi import Depends, Request

from portal import db
from portal.helpers import rewards
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required
from portal.helpers.fees import ALL, FEE_CATEGORIES
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import money
from portal.models.base import iso, utcnow
from portal.models.platform import OfferRedemptions, Referrals, RewardLedger
from portal.models.users import Users
from portal.ratelimit import rate_limit
from portal.schemas import ReferralIn, body_dict
from portal.settings import config

from . import logger, router

KIND_LABEL = {'EARN': 'Earned', 'PROMO': 'Offer bonus', 'REFERRAL': 'Referral', 'REDEEM': 'Used', 'RETURN': 'Returned',
              'CLAWBACK': 'Taken back', 'EXPIRE': 'Expired', 'ADJUST': 'Adjusted by Kredo'}


def serialize_offer(o, left):
    return {'id': o.public_id, 'title': o.title, 'description': o.description, 'merchant': o.merchant, 'terms': o.terms, 'url': o.url,
            'kind': o.kind, 'code': o.code, 'value': money(o.value), 'max_discount': money(o.max_discount), 'min_amount': money(o.min_amount),
            'applies_to': 'All payments' if o.fee_category == ALL else FEE_CATEGORIES.get(o.fee_category, o.fee_category),
            'starts_at': iso(o.starts_at), 'ends_at': iso(o.ends_at), 'uses_left': left, 'new_customers_only': o.audience == 'NEW'}


@router.get('/rewards', summary='My rewards', description='Points balance, what it is worth, points about to expire, and the referral code.')
def my_rewards(auth: Auth = Depends(auth_required)):
    try:
        uid, s = auth.user.user_id, rewards.settings()
        rewards.expire(uid)
        db.session.commit()
        bal = rewards.balance(uid)
        soon = utcnow() + timedelta(days=30)
        expiring = [(r, left) for r, left in rewards.lots(uid) if r.expires_at and r.expires_at <= soon]
        earned = [r.points for r in RewardLedger.query.filter(RewardLedger.user_id == uid, RewardLedger.points > 0, RewardLedger.kind != 'RETURN')]
        worth = max(0, bal) * Decimal(str(s['point_value_inr']))
        refs = Referrals.query.filter_by(referrer_id=uid).order_by(Referrals.created_at.desc()).limit(50).all()
        names = {u.user_id: u for u in Users.query.filter(Users.user_id.in_([r.referee_id for r in refs]))} if refs else {}
        mine = Referrals.query.filter_by(referee_id=uid).first()

        def first(u):
            return (u.full_name or '').split(' ')[0] or 'Someone' if u else 'Someone'
        code = rewards.referral_code(uid)
        return ok({
            'enabled': bool(s['enabled']), 'balance': bal, 'worth': money(worth), 'earned_total': sum(earned),
            'rules': {'points_per_100': s['points_per_100'], 'max_points_per_payment': s['max_points_per_payment'],
                      'point_value_inr': str(s['point_value_inr']), 'min_redeem_points': s['min_redeem_points'], 'expiry_days': s['expiry_days']},
            'expiring': {'points': sum(left for _, left in expiring), 'on': iso(min(r.expires_at for r, _ in expiring)) if expiring else None},
            'referral': {'enabled': bool(s['enabled'] and s['referral_enabled']), 'code': code,
                         'link': f"{config['FRONTEND_URL'].rstrip('/')}/welcome?mode=register&ref={code}",
                         'you_get': s['referrer_points'], 'friend_gets': s['referee_points'], 'min_amount': str(s['referral_min_amount']),
                         'used_code': mine is not None,
                         'can_apply': mine is None and utcnow() - auth.user.created_on <= timedelta(days=int(s['referral_window_days']))
                         and not rewards._has_paid(uid),
                         'friends': [{'name': first(names.get(r.referee_id)), 'status': r.status, 'joined_at': iso(r.created_at),
                                      'rewarded_at': iso(r.rewarded_at)} for r in refs]},
        })
    except Exception:
        db.session.rollback()
        return server_error(logger, 'rewards')


@router.get('/rewards/history', summary='Points history', description='Newest first. Query: page.')
def points_history(request: Request, auth: Auth = Depends(auth_required)):
    try:
        page = max(int(request.query_params.get('page', 1)), 1)
    except ValueError:
        page = 1
    items, total, pages = db.paginate(RewardLedger.query.filter_by(user_id=auth.user.user_id).order_by(RewardLedger.reward_id.desc()), page, 20)
    return ok({'items': [{'id': r.public_id, 'kind': r.kind, 'label': KIND_LABEL.get(r.kind, r.kind), 'points': r.points,
                          'description': r.description, 'transaction_id': r.txn_ref, 'expires_at': iso(r.expires_at),
                          'created_at': iso(r.created_at)} for r in items], 'total': total, 'page': page, 'pages': pages})


@router.get('/offers', summary='Offers for me', description='Live offers and coupons, and the ones already used.')
def my_offers(auth: Auth = Depends(auth_required)):
    used = (OfferRedemptions.query.filter(OfferRedemptions.user_id == auth.user.user_id, OfferRedemptions.status != 'RELEASED')
            .order_by(OfferRedemptions.created_at.desc()).limit(50).all())
    return ok({'offers': [serialize_offer(o, left) for o, left in rewards.live_offers(auth.user.user_id)],
               'used': [{'title': r.offer.title, 'code': r.offer.code, 'status': r.status, 'discount': money(r.discount), 'points': r.points,
                         'transaction_id': r.txn_ref, 'used_at': iso(r.created_at)} for r in used]})


@router.post('/rewards/referral', summary='Use a referral code', description='New customers, before their first payment. Body: code.',
             dependencies=[rate_limit('5 per minute'), rate_limit('20 per day')])
def use_referral(payload: Optional[ReferralIn] = None, auth: Auth = Depends(auth_required)):
    try:
        err = rewards.apply_referral(auth.user, body_dict(payload).get('code'))
        if err:
            db.session.rollback()
            return fail(err, 400, code='VALIDATION_ERROR', errors={'code': err})
        db.session.commit()
        audit('REFERRAL_APPLIED', auth.user.user_id, 'USER', auth.user.public_id)
        return ok({'message': 'Code added. You both earn points after your first bill payment.'}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'rewards/referral')
