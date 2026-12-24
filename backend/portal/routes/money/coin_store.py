"""The Kredo Coins store: see what coins buy, spend them, and see the coupons they bought."""

from typing import Any, Optional

from fastapi import Depends

from portal import db
from portal.helpers import coin_store, rewards
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import money
from portal.models.base import iso, utcnow
from portal.models.coin_store import CoinRedemptions
from portal.ratelimit import rate_limit
from portal.schemas import RequestBody, _f, body_dict

from . import logger, router


class RedeemIn(RequestBody):
    request_id: Any = _f('A new random id for each redeem tap; a retry with the same id returns the same result', '3f9c2a7e5b1d4c8a')


def serialize_coupon(r, now=None):
    o = r.offer
    return {'id': r.public_id, 'item': r.item_key, 'title': o.title, 'code': o.code, 'value': money(o.value), 'coins': r.coins,
            'state': coin_store.coupon_state(r, now), 'terms': o.terms, 'expires_at': iso(o.ends_at), 'created_at': iso(r.created_at)}


@router.get('/rewards/store', summary='Kredo Coins store',
            description='Coins balance, what coins buy (price from the coin value), and the coupons already bought.')
def coin_store_view(auth: Auth = Depends(auth_required)):
    try:
        uid, s = auth.user.user_id, rewards.settings()
        rewards.expire(uid)
        db.session.commit()
        bal = rewards.balance(uid)
        now = utcnow()
        mine = CoinRedemptions.query.filter_by(user_id=uid).order_by(CoinRedemptions.created_at.desc()).limit(50).all()
        return ok({
            'enabled': bool(s['enabled']), 'redeem_enabled': rewards.can_redeem(s), 'balance': bal,
            'coin_value': str(coin_store.coin_value()), 'coins_per_100': s['points_per_100'],
            'items': [{'key': i['key'], 'title': i['title'], 'value': money(i['value']), 'coins': i['coins'], 'valid_days': i['valid_days'],
                       'terms': coin_store.TERMS, 'affordable': bal >= i['coins']} for i in coin_store.catalogue()],
            'coupons': [serialize_coupon(r, now) for r in mine],
        })
    except Exception:
        db.session.rollback()
        return server_error(logger, 'coin store')


@router.post('/rewards/store/{item_key}/redeem', status_code=201, summary='Spend coins on a store item',
             description='Body: request_id. Debits the coins once and issues a personal single-use fee coupon.',
             dependencies=[rate_limit('20 per minute')])
def coin_store_redeem(item_key: str, payload: Optional[RedeemIn] = None, auth: Auth = Depends(auth_required)):
    try:
        body = body_dict(payload)
        r, created = coin_store.redeem(auth.user, item_key[:20], body.get('request_id'))
        if created:
            audit('rewards.store_redeem', auth.user.user_id, 'coin_redemption', r.public_id, details={'item': r.item_key, 'coins': r.coins}, commit=False)
        db.session.commit()
        return ok({'coupon': serialize_coupon(r), 'balance': rewards.balance(auth.user.user_id), 'created': created}, 201 if created else 200)
    except coin_store.StoreError as e:
        db.session.rollback()
        return fail(str(e), 409 if e.code in ('INSUFFICIENT_COINS', 'EXPIRED', 'DISABLED', 'CONFLICT') else 400, code=e.code)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'coin store redeem')
