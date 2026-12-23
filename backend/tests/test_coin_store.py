"""Kredo Coins store: spending is once per request, never more than the balance, and the coupon is personal."""

from decimal import Decimal
from types import SimpleNamespace

from tests.conftest import auth, idem, register


def _ok(r, code=200):
    assert r.status_code == code, r.json()
    return r.json()['response']


def _user(email='asha@example.com'):
    from portal.models.users import Users
    return Users.query.filter_by(email=email).one()


def _give(user_id, coins, key='GIFT'):
    from portal import db
    from portal.helpers import rewards
    assert rewards.post(user_id, 'ADJUST', coins, f'{key}:{user_id}', 'Test coins')
    db.session.commit()


def test_store_prices_follow_the_coin_value(app, sent_otps):
    c, token = register(app, sent_otps)
    d = _ok(c.get('/v1/rewards/store', headers=auth(token)))
    assert d['balance'] == 0 and d['coupons'] == []
    value = Decimal(d['coin_value'])
    for i in d['items']:
        assert Decimal(i['coins']) * value >= Decimal(i['value']) > (Decimal(i['coins']) - 1) * value
        assert i['affordable'] is False


def test_redeem_spends_once_and_issues_a_working_coupon(app, sent_otps):
    from portal.helpers import rewards
    from portal.models.platform import RewardLedger
    c, token = register(app, sent_otps)
    u = _user()
    item = _ok(c.get('/v1/rewards/store', headers=auth(token)))['items'][0]
    _give(u.user_id, item['coins'] + 7)

    rid = idem()
    first = _ok(c.post(f"/v1/rewards/store/{item['key']}/redeem", json={'request_id': rid}, headers=auth(token)), 201)
    assert first['created'] and first['balance'] == 7 and first['coupon']['state'] == 'ISSUED'
    # A double tap or retry with the same request returns the same coupon and spends nothing more.
    again = _ok(c.post(f"/v1/rewards/store/{item['key']}/redeem", json={'request_id': rid}, headers=auth(token)), 200)
    assert again['coupon']['code'] == first['coupon']['code'] and not again['created'] and again['balance'] == 7
    assert RewardLedger.query.filter_by(user_id=u.user_id, kind='REDEEM').count() == 1

    # The coupon takes money off Kredo's fee through the existing checkout check.
    quote = SimpleNamespace(amount=Decimal('1000.00'), charges=Decimal('80.00'))
    offer, discount, bonus = rewards.check_code(u.user_id, first['coupon']['code'], 'ELECTRICITY', quote)
    assert discount == min(Decimal(item['value']), Decimal('80.00')) and bonus == 0

    # Not enough coins: nothing is spent.
    r = c.post(f"/v1/rewards/store/{item['key']}/redeem", json={'request_id': idem()}, headers=auth(token))
    assert r.status_code == 409 and r.json()['response']['code'] == 'INSUFFICIENT_COINS'
    assert rewards.balance(u.user_id) == 7


def test_store_coupons_are_private(app, sent_otps):
    c, token = register(app, sent_otps)
    u = _user()
    item = _ok(c.get('/v1/rewards/store', headers=auth(token)))['items'][0]
    _give(u.user_id, item['coins'])
    code = _ok(c.post(f"/v1/rewards/store/{item['key']}/redeem", json={'request_id': idem()}, headers=auth(token)), 201)['coupon']['code']
    assert code in [o['code'] for o in _ok(c.get('/v1/offers', headers=auth(token)))['offers']]

    c2, token2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert code not in [o['code'] for o in _ok(c2.get('/v1/offers', headers=auth(token2)))['offers']]
    assert _ok(c2.get('/v1/rewards/store', headers=auth(token2)))['coupons'] == []


def test_redeem_rejects_bad_requests(app, sent_otps):
    c, token = register(app, sent_otps)
    assert c.post('/v1/rewards/store/FEE25/redeem', json={'request_id': idem()}).status_code == 401
    r = c.post('/v1/rewards/store/NOPE/redeem', json={'request_id': idem()}, headers=auth(token))
    assert r.status_code == 409 and r.json()['response']['code'] == 'EXPIRED'
    r = c.post('/v1/rewards/store/FEE25/redeem', json={'request_id': 'x'}, headers=auth(token))
    assert r.status_code == 400
