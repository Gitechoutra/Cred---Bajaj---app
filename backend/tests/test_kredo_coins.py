"""Kredo Coins: earned only on verified, delivered, eligible payments; once per payment; taken back on refund;
limits and categories set by an Admin; redemption can be switched off without touching balances."""

from decimal import Decimal

from portal import db
from portal.helpers import rewards, settlement
from portal.models.bill_pay import BillPayments
from portal.models.platform import AppNotifications, Refunds, RewardLedger
from portal.models.users import Users
from tests.conftest import auth, onboarded
from tests.test_bills import _elec_session, _ok, _verify, cashfree, provider  # noqa: F401
from tests.test_platform import _give, _hook, _pay, _points, admin  # noqa: F401


def _coin_notices():
    return [n.title for n in AppNotifications.query.filter_by(kind='REWARD').order_by(AppNotifications.notification_id)]


def test_eligible_payment_earns_one_coin_per_100_with_a_notice_and_a_payment_link(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)                                                   # ₹1,450 electricity bill
    assert _points() == 14
    assert _coin_notices() == ['14 Kredo Coins credited']
    paid_notice = AppNotifications.query.filter_by(kind='PAYMENT').one()
    assert 'points' not in (paid_notice.body or '')                               # old wording is gone
    r = _ok(c.get('/v1/rewards', headers=auth(token)))
    assert r['earned_total'] == 14 and r['earned_this_month'] == 14
    assert 'Card to bank transfers' in r['rules']['excluded'] and 'Utility bills' in r['rules']['eligible']
    h = _ok(c.get('/v1/rewards/history?show=earned', headers=auth(token)))['items'][0]
    assert h['points'] == 14 and h['payment']['id'] == p['payment_id'] and h['payment']['amount'] == '1450.00'
    assert _ok(c.get('/v1/rewards/history?show=used', headers=auth(token)))['total'] == 0


def test_failed_and_unpaid_payments_earn_nothing(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    provider.outcome = 'FAILED'                                                    # collected, biller not paid → refunded
    _pay(c, token, cashfree)
    s = _ok(_elec_session(c, token), 201)                                         # started, never paid (pending)
    _verify(c, token, s['checkout']['order_id'])
    assert RewardLedger.query.count() == 0 and _coin_notices() == []


def test_cancelled_payment_earns_nothing(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    s = _ok(_elec_session(c, token), 201)
    r = c.post(f"/v1/bills/payments/{s['payment']['payment_id']}/cancel", headers=auth(token))
    assert r.status_code in (200, 409)
    assert RewardLedger.query.count() == 0


def test_frontend_cannot_claim_success(app, sent_otps, cashfree, provider):
    """Verify asks the gateway; an unpaid order stays unpaid however often the app says otherwise."""
    c, token = onboarded(app, sent_otps)
    s = _ok(_elec_session(c, token), 201)
    for _ in range(3):
        _verify(c, token, s['checkout']['order_id'])
    assert RewardLedger.query.count() == 0
    txn = BillPayments.query.one()
    rewards.paid(txn.user_id, txn.receipt_number, txn.amount, 'Electricity')      # even a direct call checks the record
    db.session.commit()
    assert RewardLedger.query.count() == 0


def test_duplicate_confirmations_credit_once(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)
    order = BillPayments.query.one().provider_order_id
    for _ in range(3):
        _verify(c, token, order)
        _hook(app, {'type': 'PAYMENT_SUCCESS_WEBHOOK', 'data': {'order': {'order_id': order}}})
    txn = BillPayments.query.one()
    for _ in range(3):
        settlement.sync_bill(txn)
        rewards.paid(txn.user_id, txn.receipt_number, txn.amount, 'Electricity')
    db.session.commit()
    assert _points() == 14 and RewardLedger.query.filter_by(kind='EARN').count() == 1
    assert _coin_notices() == ['14 Kredo Coins credited'] and p['state'] == 'PAID'


def test_full_refund_takes_coins_back_once(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)
    _ok(admin.post(f"/payments/{p['payment_id']}/refund", {'reason': 'Duplicate bill'}), 201)
    r = Refunds.query.one()
    for _ in range(2):
        settlement.apply_refund_state(r, r.payment, 'SUCCESS')
    db.session.commit()
    assert _points() == 0 and RewardLedger.query.filter_by(kind='CLAWBACK').count() == 1
    assert _coin_notices() == ['14 Kredo Coins credited', '14 Kredo Coins taken back']
    assert RewardLedger.query.filter_by(kind='EARN').count() == 1                 # nothing is deleted
    me = _ok(c.get('/v1/rewards', headers=auth(token)))
    assert me['balance'] == 0 and me['earned_total'] == 0 and me['earned_this_month'] == 0


def test_category_switched_off_earns_nothing(app, sent_otps, admin, cashfree, provider):
    s = _ok(admin.put('/rewards', {'eligible_categories': ['CARD_BILL', 'LOAN']}))['settings']
    assert s['eligible_categories'] == ['CARD_BILL', 'LOAN']
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)
    assert p['state'] == 'PAID' and _points() == 0


def test_transfers_can_never_be_made_eligible(app, sent_otps, admin):
    assert admin.put('/rewards', {'eligible_categories': ['BENEFICIARY']}).status_code == 400
    assert admin.put('/rewards', {'eligible_categories': 'UTILITY'}).status_code == 400
    assert not rewards.eligible('CARD_TRANSFER')
    assert all(rewards.eligible(code) for code in ('CREDIT_CARD', 'ELECTRICITY', 'MOBILE_PREPAID', 'DTH', 'BROADBAND', 'LOAN_REPAYMENT'))


def test_per_payment_limit(app, sent_otps, admin, cashfree, provider):
    _ok(admin.put('/rewards', {'max_points_per_payment': 10}))
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    assert _points() == 10                                                         # 14 capped at 10 a payment


def test_monthly_limit(app, sent_otps, admin, cashfree, provider, monkeypatch):
    _ok(admin.put('/rewards', {'max_points_per_month': 20}))
    monkeypatch.setattr(rewards, 'earned_this_month', lambda uid: 12)              # 12 already earned this month
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    assert _points() == 8
    assert admin.put('/rewards', {'max_points_per_month': -1}).status_code == 400


def test_monthly_limit_reached_earns_nothing(app, sent_otps, admin, cashfree, provider, monkeypatch):
    _ok(admin.put('/rewards', {'max_points_per_month': 20}))
    monkeypatch.setattr(rewards, 'earned_this_month', lambda uid: 20)
    c, token = onboarded(app, sent_otps)
    assert _pay(c, token, cashfree)['state'] == 'PAID' and _points() == 0 and _coin_notices() == []


def test_rate_is_configurable(app, sent_otps, admin, cashfree, provider):
    _ok(admin.put('/rewards', {'points_per_100': '2.5'}))
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    assert _points() == 36                                                         # ₹1,450 × 2.5 / 100 = 36.25 → 36


def test_redemption_switch_keeps_balances_and_blocks_spending(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    _give(admin, 1000)
    _ok(admin.put('/rewards', {'redemption_enabled': False}))
    me = _ok(c.get('/v1/rewards', headers=auth(token)))
    assert me['balance'] == 1000 and me['redeem']['enabled'] is False
    assert {o['key']: o['status'] for o in me['redeem']['options']} == {
        'FEE_COUPON': 'PAUSED', 'CASHBACK': 'PLANNED', 'BILL_DISCOUNT': 'PLANNED', 'GIFT_VOUCHER': 'PLANNED', 'EXCLUSIVE_OFFER': 'PLANNED'}
    r = c.post('/v1/rewards/store/FEE25/redeem', json={'request_id': 'abcdef123456'}, headers=auth(token))
    assert r.status_code == 409 and r.json()['response']['code'] == 'DISABLED'
    assert _ok(c.get('/v1/rewards/store', headers=auth(token)))['redeem_enabled'] is False
    _ok(admin.put('/rewards', {'redemption_enabled': True}))
    assert _ok(c.post('/v1/rewards/store/FEE25/redeem', json={'request_id': 'abcdef123456'}, headers=auth(token)), 201)['created']


def test_admin_sees_totals_and_customer_history(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    _give(admin, 5)
    o = _ok(admin.get('/rewards'))
    assert o['totals']['issued'] == 19 and o['totals']['from_payments'] == 14 and o['totals']['customers'] == 1
    assert [x['code'] for x in o['categories']] == rewards.EARN_CATEGORIES and o['never_earn'] == ['Card to bank transfers']
    u = Users.query.filter_by(email='asha@example.com').one()
    h = _ok(admin.get(f'/customers/{u.public_id}/coins'))
    assert h['balance'] == 19 and h['earned'] == 19 and h['this_month'] == 14 and h['total'] == 2
    assert h['items'][1]['payment']['amount'] == '1450.00'
    assert 'Adjusted' in h['items'][0]['label']
    assert admin.get('/customers/nope/coins').status_code == 404
    assert _coin_notices()[-1] == '5 Kredo Coins added'


def test_only_admins_see_customer_coins(app, sent_otps):
    c, token = onboarded(app, sent_otps)
    u = Users.query.filter_by(email='asha@example.com').one()
    assert c.get(f'/v1/admin/customers/{u.public_id}/coins', headers=auth(token)).status_code in (401, 403)


def test_coins_for_rounds_down():
    s = {**rewards.DEFAULTS}
    assert rewards.coins_for(Decimal('99.99'), s) == 0
    assert rewards.coins_for(Decimal('100'), s) == 1
    assert rewards.coins_for(Decimal('1999'), s) == 19
    assert rewards.coins_for(Decimal('10000000'), s) == 500                       # per-payment cap
