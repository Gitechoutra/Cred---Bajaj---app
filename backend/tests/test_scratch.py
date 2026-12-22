"""Scratch cards: earned on a paid bill, secret until scratched, credited once, expiry, refunds, budget and limits."""

from datetime import timedelta

from portal import db
from portal.helpers import scratch, settlement
from portal.models.base import utcnow
from portal.models.platform import AppNotifications, Refunds
from portal.models.scratch import ScratchCards
from portal.models.users import Users
from tests.conftest import auth, onboarded
from itertools import count

from tests.test_bills import ELEC, _fetch, _ok, _session, _verify, cashfree, provider  # noqa: F401
from tests.test_platform import _points, admin  # noqa: F401

_accounts = count(1234567890)


def _pay(c, token, cashfree):
    """Pay one electricity bill (a new account number each time: the same bill cannot be paid twice)."""
    body = {**ELEC, 'details': {**ELEC['details'], 'account': str(next(_accounts))}}
    f = _ok(_fetch(c, token, body))
    s = _ok(_session(c, token, body, amount=f['bill']['amount'], bill_token=f['bill_token']), 201)
    cashfree.pay(s['checkout']['order_id'])
    return _ok(_verify(c, token, s['checkout']['order_id']))['payment']

CAMPAIGN = {'title': 'Bill day', 'min_points': '10', 'max_points': '10'}


def _campaign(admin, **kw):
    return _ok(admin.post('/scratch-campaigns', {**CAMPAIGN, **kw}), 201)['campaign']


def _cards(c, token):
    return _ok(c.get('/v1/rewards/cards', headers=auth(token)))


def _scratch(c, token, card_id):
    return c.post(f'/v1/rewards/cards/{card_id}/scratch', headers=auth(token))


def test_a_paid_bill_earns_one_card_that_is_secret_until_scratched(app, sent_otps, admin, cashfree, provider):
    _campaign(admin)
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)
    before = _points()
    d = _cards(c, token)
    assert d['to_scratch'] == 1 and len(d['cards']) == 1
    card = d['cards'][0]
    assert card['status'] == 'UNSCRATCHED' and card['points'] is None and card['won'] is None
    assert card['transaction_id'] == p['transaction_id']
    assert _ok(c.get('/v1/rewards', headers=auth(token)))['scratch_cards'] == 1
    assert AppNotifications.query.filter(AppNotifications.ref_key.like('SCRATCH:%')).count() == 1
    # The same payment synced again does not make a second card.
    txn = ScratchCards.query.one()
    scratch.issue(txn.user_id, txn.txn_ref, 1450, 'ELECTRICITY')
    db.session.commit()
    assert ScratchCards.query.count() == 1

    r = _ok(_scratch(c, token, card['id']))
    assert r['card']['points'] == 10 and r['card']['won'] is True and r['card']['status'] == 'SCRATCHED'
    assert _points() == before + 10 == r['balance']
    again = _ok(_scratch(c, token, card['id']))                     # scratching twice credits once
    assert again['card']['points'] == 10 and _points() == before + 10
    h = _ok(c.get('/v1/rewards/history', headers=auth(token)))['items']
    assert h[0]['kind'] == 'SCRATCH' and h[0]['label'] == 'Scratch card' and h[0]['points'] == 10 and h[0]['expires_at']


def test_no_campaign_means_no_card_and_cards_need_rewards_on(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    assert _cards(c, token)['cards'] == []
    _campaign(admin)
    _ok(admin.put('/rewards', {'enabled': False}))
    _pay(c, token, cashfree)
    assert _cards(c, token)['cards'] == []


def test_campaign_conditions(app, sent_otps, admin, cashfree, provider):
    _campaign(admin, fee_category='CARD_BILL')                       # electricity does not qualify
    _campaign(admin, min_amount='5000')                              # too small
    _campaign(admin, starts_at=(utcnow() + timedelta(days=2)).isoformat() + 'Z')
    off = _campaign(admin)
    _ok(admin.patch(f"/scratch-campaigns/{off['id']}", {'is_active': False}))
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    assert _cards(c, token)['cards'] == []
    _ok(admin.patch(f"/scratch-campaigns/{off['id']}", {'is_active': True}))
    _pay(c, token, cashfree)
    assert len(_cards(c, token)['cards']) == 1


def test_budget_and_per_customer_limit(app, sent_otps, admin, cashfree, provider):
    a = _campaign(admin, points_budget='15', title='Small budget')   # one card of 10 fits, a second does not
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    _pay(c, token, cashfree)
    assert len(_cards(c, token)['cards']) == 1
    row = next(x for x in _ok(admin.get('/scratch-campaigns'))['campaigns'] if x['id'] == a['id'])
    assert row['cards'] == 1 and row['budget_left'] == 5 and row['points_waiting'] == 10
    _ok(admin.patch(f"/scratch-campaigns/{a['id']}", {'is_active': False}))
    _campaign(admin, per_user_limit='1', title='Once each')
    _pay(c, token, cashfree)
    _pay(c, token, cashfree)
    assert len(_cards(c, token)['cards']) == 2                      # one from each campaign


def test_a_losing_card_says_so_and_gives_nothing(app, sent_otps, admin, cashfree, provider, monkeypatch):
    _campaign(admin, win_percent='50')
    monkeypatch.setattr(scratch.secrets, 'randbelow', lambda n: 99)  # the draw lands outside the 50 %
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    before = _points()
    card = _cards(c, token)['cards'][0]
    r = _ok(_scratch(c, token, card['id']))
    assert r['card']['won'] is False and r['card']['points'] == 0 and 'Better luck' in r['message']
    assert _points() == before


def test_expired_and_refunded_cards(app, sent_otps, admin, cashfree, provider):
    _campaign(admin)
    c, token = onboarded(app, sent_otps)
    p1 = _pay(c, token, cashfree)
    p2 = _pay(c, token, cashfree)
    first = ScratchCards.query.filter_by(txn_ref=p1['transaction_id']).one()
    first.expires_at = utcnow() - timedelta(minutes=1)
    db.session.commit()
    r = _scratch(c, token, first.public_id)
    assert r.status_code == 409 and 'expired' in r.json()['response']['message']
    assert {x['status'] for x in _cards(c, token)['cards']} == {'EXPIRED', 'UNSCRATCHED'}

    # Refund before scratching: the card is void.
    _ok(admin.post(f"/payments/{p2['payment_id']}/refund", {'reason': 'Test'}), 201)
    r = Refunds.query.one()
    settlement.apply_refund_state(r, r.payment, 'SUCCESS')
    db.session.commit()
    second = ScratchCards.query.filter_by(txn_ref=p2['transaction_id']).one()
    assert second.status == 'VOID'
    assert _scratch(c, token, second.public_id).status_code == 409


def test_points_from_a_card_are_taken_back_on_a_full_refund(app, sent_otps, admin, cashfree, provider):
    _campaign(admin)
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)
    card = _cards(c, token)['cards'][0]
    _ok(_scratch(c, token, card['id']))
    assert _points() == 14 + 10
    _ok(admin.post(f"/payments/{p['payment_id']}/refund", {'reason': 'Test'}), 201)
    r = Refunds.query.one()
    settlement.apply_refund_state(r, r.payment, 'SUCCESS')
    db.session.commit()
    assert _points() == 0


def test_other_customers_cannot_scratch_and_admin_validation(app, sent_otps, admin, cashfree, provider):
    for bad in ({'max_points': '5', 'min_points': '10'}, {'title': ''}, {'win_percent': '0'}, {'fee_category': 'BENEFICIARY'},
                {'card_valid_days': '0'}, {'min_points': ''}):
        assert admin.post('/scratch-campaigns', {**CAMPAIGN, **bad}).status_code == 400, bad
    _campaign(admin)
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    card = _cards(c, token)['cards'][0]
    c2, token2 = onboarded(app, sent_otps, mobile='9876500001', email='ben@example.com')
    assert _scratch(c2, token2, card['id']).status_code == 404
    assert _cards(c2, token2)['cards'] == []
    assert c.get('/v1/admin/scratch-campaigns', headers=auth(token)).status_code in (401, 403)
    # Deleting the account removes the customer's cards.
    u = Users.query.filter_by(email='asha@example.com').one()
    from portal.routes.authentication.account_routes import erase_customer
    erase_customer(u)
    db.session.commit()
    assert ScratchCards.query.count() == 0
