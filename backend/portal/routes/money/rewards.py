"""Reward points, offers and referrals."""

from datetime import timedelta
from decimal import Decimal
from typing import Optional

from fastapi import Depends, Request

from portal import db
from portal.helpers import coin_store, rewards, scratch
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required
from portal.helpers.fees import ALL, FEE_CATEGORIES
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import money
from portal.models.base import iso, utcnow
from portal.models.platform import OfferRedemptions, Referrals, RewardLedger
from portal.models.scratch import ScratchCards, ScratchCardStatus
from portal.models.users import Users
from portal.ratelimit import rate_limit
from portal.schemas import ReferralIn, body_dict
from portal.settings import config

from . import logger, router

KIND_LABEL = {'EARN': 'Earned', 'PROMO': 'Offer bonus', 'REFERRAL': 'Referral', 'SCRATCH': 'Scratch card', 'REDEEM': 'Used', 'RETURN': 'Returned',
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
        scratch.expire(uid)
        db.session.commit()
        unscratched = ScratchCards.query.filter_by(user_id=uid, status=ScratchCardStatus.NEW).count()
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
            'enabled': bool(s['enabled']), 'balance': bal, 'scratch_cards': unscratched, 'worth': money(worth), 'earned_total': sum(earned),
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
    return ok({'offers': [serialize_offer(o, left) for o, left in coin_store.visible_offers(auth.user.user_id)],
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


@router.get('/rewards/cards', summary='My scratch cards',
            description='Cards to scratch first, then scratched, expired and void ones. What a card holds is shown only after it is scratched.')
def my_cards(auth: Auth = Depends(auth_required)):
    try:
        uid = auth.user.user_id
        scratch.expire(uid)
        db.session.commit()
        rows = ScratchCards.query.filter_by(user_id=uid).order_by(ScratchCards.card_id.desc()).limit(200).all()
        order = {ScratchCardStatus.NEW: 0, ScratchCardStatus.SCRATCHED: 1}
        rows.sort(key=lambda c: order.get(c.status, 2))
        won = [c.points for c in rows if c.status == ScratchCardStatus.SCRATCHED]
        return ok({'cards': [scratch.serialize(c) for c in rows], 'to_scratch': sum(c.status == ScratchCardStatus.NEW for c in rows),
                   'points_won': sum(won)})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'rewards/cards')


@router.post('/rewards/cards/{card_id}/scratch', summary='Scratch a card',
             description='Reveals the card and adds its points to your balance. Scratching again shows the same result.',
             dependencies=[rate_limit('30 per minute')])
def scratch_card(card_id: str, auth: Auth = Depends(auth_required)):
    try:
        card = scratch.scratch(auth.user.user_id, card_id)
        db.session.commit()
        audit('SCRATCH_CARD', auth.user.user_id, 'SCRATCH_CARD', card.public_id, details={'points': card.points})
        return ok({'card': scratch.serialize(card), 'balance': rewards.balance(auth.user.user_id),
                   'message': f'You won {card.points} points.' if card.points else 'No points on this card. Better luck next time.'})
    except scratch.ScratchError as e:
        db.session.commit()                         # keeps an expiry found on the way
        return fail(str(e), 409 if 'not found' not in str(e) else 404, code='NOT_FOUND' if 'not found' in str(e) else 'NOT_SCRATCHABLE')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'rewards/cards/scratch')
