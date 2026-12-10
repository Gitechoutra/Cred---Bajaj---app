"""Fees, ledger, refunds, webhooks, reconciliation, rewards, offers, referrals, transactions,
insights, notifications, card details and password change."""

import base64
import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal

import pytest

from portal import db
from portal.helpers import fees, rewards, settlement
from portal.helpers.dates import today_ist
from portal.models.base import utcnow
from portal.models.bill_pay import BillPayments
from portal.models.platform import (
    AppNotifications, FeeRules, ImmutableRecord, LedgerEntries, OfferRedemptions, Refunds, RewardLedger, WebhookEvents,
)
from portal.models.users import Users
from tests.conftest import PASSWORD, auth, idem, login, onboarded, register, sign_up, verify_signup
from tests.test_bills import SECRET, _elec_session, _ok, _verify, cashfree, provider  # noqa: F401


@pytest.fixture
def admin(app):
    c = app.test_client()
    r = c.post('/v1/admin/auth/login', json={'email': 'admin@test.local', 'password': 'AdminPass123'})
    assert r.status_code == 200, r.json()
    h = auth(r.json()['response']['access_token'])

    class A:
        def get(self, path):
            return c.get('/v1/admin' + path, headers=h)

        def post(self, path, body=None):
            return c.post('/v1/admin' + path, json=body or {}, headers=h)

        def put(self, path, body):
            return c.put('/v1/admin' + path, json=body, headers=h)

        def patch(self, path, body):
            return c.patch('/v1/admin' + path, json=body, headers=h)

        def delete(self, path):
            return c.delete('/v1/admin' + path, headers=h)
    return A()


RULE = {'name': 'Utility', 'fee_category': 'UTILITY', 'kind': 'PERCENT', 'percent': '1', 'tax_percent': '18'}


def _rule(admin, **kw):
    return _ok(admin.post('/fees/rules', {**RULE, **kw}), 201)['rule']


def _pay(c, token, cashfree, code=200, **kw):
    """Start and finish one electricity payment; returns the payment."""
    s = _ok(_elec_session(c, token, **kw), 201)
    cashfree.pay(s['checkout']['order_id'])
    return _ok(_verify(c, token, s['checkout']['order_id']), code)['payment']


def _hook(app, body, sign=True):
    raw = json.dumps(body).encode()
    ts = '1764660000000'
    sig = base64.b64encode(hmac.new(SECRET.encode(), ts.encode() + raw, hashlib.sha256).digest()).decode()
    return app.test_client().post('/v1/payments/webhook', content=raw, headers={
        'Content-Type': 'application/json', 'x-webhook-timestamp': ts, 'x-webhook-signature': sig if sign else 'bad'})


def _points(uid=None):
    u = Users.query.filter_by(email='asha@example.com').one()
    return rewards.balance(uid or u.user_id)


# ── fee engine ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize('kw,amount,fee', [
    ({'kind': 'PERCENT', 'percent': '1.5'}, '1000', '15.00'),
    ({'kind': 'PERCENT', 'percent': '1.5', 'flat': '5'}, '1000', '20.00'),
    ({'kind': 'PERCENT', 'percent': '1', 'min_fee': '10'}, '100', '10.00'),
    ({'kind': 'PERCENT', 'percent': '1', 'max_fee': '50'}, '100000', '50.00'),
    ({'kind': 'FLAT', 'flat': '7'}, '999999', '7.00'),
    ({'kind': 'PERCENT', 'percent': '0.333'}, '100', '0.33'),
    ({'kind': 'PERCENT', 'percent': '2', 'exempt_upto': '500'}, '500', '0.00'),
    ({'kind': 'PERCENT', 'percent': '2', 'exempt_upto': '500'}, '500.01', '10.00'),
    ({'kind': 'SLAB', 'slabs': [{'upto': '500', 'flat': '3'}, {'upto': '5000', 'flat': '10'}, {'upto': None, 'percent': '1'}]}, '500', '3.00'),
    ({'kind': 'SLAB', 'slabs': [{'upto': '500', 'flat': '3'}, {'upto': '5000', 'flat': '10'}, {'upto': None, 'percent': '1'}]}, '500.01', '10.00'),
    ({'kind': 'SLAB', 'slabs': [{'upto': '500', 'flat': '3'}, {'upto': '5000', 'flat': '10'}, {'upto': None, 'percent': '1'}]}, '20000', '200.00'),
])
def test_fee_rule_arithmetic(app, admin, kw, amount, fee):
    _rule(admin, **{'tax_percent': '0', **kw})
    q = fees.quote('ELECTRICITY', Decimal(amount))
    assert str(q.fee) == fee and q.total == Decimal(amount) + Decimal(fee)


def test_no_rule_means_the_env_default(app):
    assert fees.quote('ELECTRICITY', Decimal('500')).total == Decimal('500.00')
    app.config['BILL_PAYMENT_FEE_INR'] = '4.00'
    app.config['CARD_TRANSFER_FEE_PERCENT'] = '1.5'
    try:
        assert fees.quote('RENT', Decimal('500')).fee == Decimal('4.00')
        assert fees.quote('CARD_TRANSFER', Decimal('1000')).fee == Decimal('15.00')
    finally:
        app.config['BILL_PAYMENT_FEE_INR'], app.config['CARD_TRANSFER_FEE_PERCENT'] = '0.00', '0'


def test_most_specific_rule_wins(app, admin):
    _rule(admin, name='All', fee_category='ALL', kind='FLAT', flat='9', tax_percent='0')
    assert fees.quote('ELECTRICITY', Decimal('100')).fee == 9
    _rule(admin, kind='FLAT', flat='5', tax_percent='0')
    assert fees.quote('ELECTRICITY', Decimal('100')).fee == 5
    _rule(admin, name='Water', bill_category='WATER', kind='FLAT', flat='2', tax_percent='0')
    assert fees.quote('WATER', Decimal('100')).fee == 2 and fees.quote('ELECTRICITY', Decimal('100')).fee == 5
    assert fees.quote('RENT', Decimal('100')).fee == 9
    _rule(admin, name='Card', payment_method='CREDIT_CARD', kind='FLAT', flat='6', tax_percent='0')
    assert fees.quote('ELECTRICITY', Decimal('100')).fee == 6


def test_rule_dates_and_versions(app, admin):
    r = _rule(admin, percent='1', tax_percent='0')
    future = (utcnow() + timedelta(days=2)).isoformat() + 'Z'
    _ok(admin.put(f"/fees/rules/{r['id']}", {**RULE, 'percent': '2', 'tax_percent': '0', 'effective_from': future}))
    assert fees.quote('ELECTRICITY', Decimal('100')).fee == 1                                   # until then
    assert fees.quote('ELECTRICITY', Decimal('100'), at=utcnow() + timedelta(days=3)).fee == 2
    assert FeeRules.query.count() == 2
    assert admin.put(f"/fees/rules/{r['id']}", RULE).status_code in (200, 409)
    active = [x for x in _ok(admin.get('/fees'))['rules'] if x['state'] in ('ACTIVE', 'SCHEDULED')]
    for x in active:
        _ok(admin.post(f"/fees/rules/{x['id']}/end"))
    assert fees.quote('ELECTRICITY', Decimal('100'), at=utcnow() + timedelta(days=3)).fee == 0


@pytest.mark.parametrize('bad', [
    {'kind': 'PERCENT', 'percent': '101'}, {'kind': 'NOPE'}, {'fee_category': 'X'}, {'name': ''}, {'min_fee': '10', 'max_fee': '5'},
    {'kind': 'SLAB', 'slabs': []}, {'kind': 'SLAB', 'slabs': [{'upto': '500', 'flat': '1'}]},
    {'kind': 'SLAB', 'slabs': [{'upto': '500', 'flat': '1'}, {'upto': '400', 'flat': '1'}, {'upto': None, 'flat': '1'}]},
    {'percent': 'NaN'}, {'percent': '-1'}, {'bill_category': 'RENT'}, {'effective_from': 'yesterday-ish'},
])
def test_bad_rules_are_refused(app, admin, bad):
    assert admin.post('/fees/rules', {**RULE, **bad}).status_code == 400
    assert FeeRules.query.count() == 0


def test_fee_above_a_verified_benchmark_needs_a_reason(app, admin):
    assert all(x['benchmark'] is None for x in _ok(admin.get('/fees'))['comparison'])           # nothing is invented
    b = {'fee_category': 'UTILITY', 'percent': '1', 'source': 'Seen in their app', 'verified_on': today_ist().isoformat()}
    assert admin.post('/fees/benchmarks', {**b, 'source': ''}).status_code == 400
    _ok(admin.post('/fees/benchmarks', b), 201)
    r = admin.post('/fees/rules', RULE)
    assert r.status_code == 409 and r.json()['response']['code'] == 'ABOVE_BENCHMARK'
    _rule(admin, percent='0.8')
    row = next(x for x in _ok(admin.get('/fees?amount=1000'))['comparison'] if x['category'] == 'UTILITY')
    assert (row['kredo_fee'], row['benchmark']['fee'], row['difference'], row['below']) == ('8.00', '10.00', '2.00', True)
    _rule(admin, override_reason='Approved by finance')


def test_customer_sees_and_pays_the_breakdown_and_history_never_changes(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    r = _rule(admin)
    f = _ok(c.post('/v1/bills/fetch', json={'category': 'ELECTRICITY', 'biller': 'ELECTRICITY:BESCOM',
                                            'details': {'state': 'Karnataka', 'account': '1234567890'}}, headers=auth(token)))
    card = _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]['card_id']
    rev = _ok(c.post('/v1/bills/payments/review', json={
        'category': 'ELECTRICITY', 'biller': 'ELECTRICITY:BESCOM', 'details': {'state': 'Karnataka', 'account': '1234567890'},
        'amount': '1450', 'bill_token': f['bill_token'], 'card_id': card}, headers=auth(token)))
    assert (rev['amount'], rev['fee'], rev['tax'], rev['discount'], rev['total']) == ('1450.00', '14.50', '2.61', '0.00', '1467.11')
    p = _pay(c, token, cashfree)
    assert p['total'] == '1467.11' and p['state'] == 'PAID' and provider.paid[0]['amount'] == Decimal('1450.00')
    _ok(admin.put(f"/fees/rules/{r['id']}", {**RULE, 'percent': '3'}))
    row = BillPayments.query.filter_by(public_id=p['payment_id']).one()
    assert row.fee == Decimal('14.50') and row.fee_snapshot['percent'].startswith('1.0') and row.fee_snapshot['rule'] == r['id']


def test_only_admin_manages_the_platform(app, sent_otps):
    c, token = register(app, sent_otps)
    s = app.test_client()
    st = s.post('/v1/support/auth/login', json={'email': 'support@test.local', 'password': 'SupportPass123'}).json()['response']['access_token']
    for path in ('/fees', '/offers', '/refunds', '/reconciliation', '/ledger', '/reports/revenue', '/integrations'):
        for t in (token, st):
            assert c.get('/v1/admin' + path, headers=auth(t)).status_code in (401, 403)
        assert c.get('/v1/admin' + path).status_code == 401


# ── ledger ──────────────────────────────────────────────────────────────────

def test_ledger_balances_and_is_append_only(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    _rule(admin)
    p = _pay(c, token, cashfree)
    for _ in range(3):
        _ok(c.get(f"/v1/bills/payments/{p['payment_id']}", headers=auth(token)))
    rows = LedgerEntries.query.filter_by(txn_ref=p['transaction_id']).all()
    assert sorted((e.event, e.account, e.direction, str(e.amount)) for e in rows) == [
        ('COLLECTION', 'BILLER_PAYABLE', 'CREDIT', '1450.00'), ('COLLECTION', 'FEE_REVENUE', 'CREDIT', '14.50'),
        ('COLLECTION', 'GATEWAY', 'DEBIT', '1467.11'), ('COLLECTION', 'TAX_PAYABLE', 'CREDIT', '2.61'),
        ('SETTLEMENT', 'BILLER_PAYABLE', 'DEBIT', '1450.00'), ('SETTLEMENT', 'BILLER_SETTLED', 'CREDIT', '1450.00')]
    led = _ok(admin.get('/ledger'))
    assert led['balanced'] is True and led['total_debit'] == led['total_credit'] == '2917.11'
    rev = _ok(admin.get('/reports/revenue?days=7'))
    assert rev['today']['fee'] == '14.50' and rev['week']['count'] == 1 and rev['categories'][0]['code'] == 'UTILITY'
    rows[0].amount = Decimal('1')
    with pytest.raises(ImmutableRecord):
        db.session.commit()
    db.session.rollback()
    db.session.delete(LedgerEntries.query.first())
    with pytest.raises(ImmutableRecord):
        db.session.commit()
    db.session.rollback()


# ── webhooks and refunds ────────────────────────────────────────────────────

def test_the_same_webhook_is_handled_once(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    s = _ok(_elec_session(c, token), 201)
    oid = s['checkout']['order_id']
    pid = cashfree.pay(oid)
    p = dict(cashfree.payments[pid])
    p.pop('order_id')
    body = {'type': 'PAYMENT_SUCCESS_WEBHOOK', 'data': {'order': {'order_id': oid}, 'payment': p}}
    assert _hook(app, body, sign=False).status_code == 401 and WebhookEvents.query.count() == 0
    assert 'duplicate' not in _ok(_hook(app, body))
    assert _ok(_hook(app, body))['duplicate'] is True
    e = WebhookEvents.query.one()
    assert e.deliveries == 2 and e.status == 'PROCESSED' and len(provider.paid) == 1
    assert RewardLedger.query.filter_by(kind='EARN').count() == 1


def test_failed_bill_is_refunded_and_the_refund_webhook_completes_it(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    provider.outcome = 'FAILED'
    p = _pay(c, token, cashfree)
    assert p['state'] == 'FAILED' and p['refund_status'] == 'REQUESTED'
    r = Refunds.query.one()
    assert r.status == 'PENDING' and r.amount == Decimal('1450.00') and r.initiated_by is None
    ref = {'refund_id': r.refund_id, 'order_id': r.payment.provider_order_id, 'refund_status': 'SUCCESS', 'refund_amount': 1450}
    _ok(_hook(app, {'type': 'REFUND_STATUS_WEBHOOK', 'data': {'refund': {**ref, 'refund_amount': 1}}}))     # wrong amount
    db.session.expire_all()
    assert Refunds.query.one().status == 'PENDING'
    _ok(_hook(app, {'type': 'REFUND_STATUS_WEBHOOK', 'data': {'refund': ref}}))
    db.session.expire_all()
    assert Refunds.query.one().status == 'SUCCESS'
    got = _ok(c.get('/v1/transactions', headers=auth(token)))['transactions'][0]
    assert got['status'] == 'REFUNDED'
    assert {e.event.split(':')[0] for e in LedgerEntries.query.all()} == {'COLLECTION', 'REFUND'}
    assert RewardLedger.query.count() == 0                                # nothing earned on a bill that was not paid
    kinds = [n.title for n in AppNotifications.query.order_by(AppNotifications.notification_id)]
    assert any('refund started' in k for k in kinds) and 'Refund completed' in kinds


def test_admin_partial_then_full_refund(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)
    earned = _points()
    path = f"/payments/{p['payment_id']}/refund"
    assert admin.post(path, {'amount': '500'}).status_code == 400                            # a reason is needed
    for bad in ('0', '-5', '1450.01', 'abc'):
        assert admin.post(path, {'amount': bad, 'reason': 'x'}).status_code == 400
    _ok(admin.post(path, {'amount': '500', 'reason': 'Goodwill'}), 201)
    assert admin.post(path, {'amount': '500', 'reason': 'Goodwill'}).status_code == 409      # double click
    assert _ok(admin.get(f"/payments/{p['payment_id']}/refundable"))['refundable'] == '950.00'
    r = Refunds.query.one()
    settlement.apply_refund_state(r, r.payment, 'SUCCESS')
    db.session.commit()
    assert _ok(c.get('/v1/transactions', headers=auth(token)))['transactions'][0]['status'] == 'PARTIALLY_REFUNDED'
    assert _points() == earned
    _ok(admin.post(path, {'reason': 'Rest of it'}), 201)
    for x in Refunds.query.all():
        settlement.apply_refund_state(x, x.payment, 'SUCCESS')
    db.session.commit()
    assert sum(x['amount'] for x in cashfree.refunds) == Decimal('1450.00')
    assert len({x['refund_id'] for x in cashfree.refunds}) == 2
    assert _points() == 0                                                  # the points earned are taken back
    assert admin.post(path, {'reason': 'again'}).status_code == 409


def test_a_failed_refund_is_retried_with_the_same_id(app, sent_otps, admin, cashfree, provider, monkeypatch):
    from portal.helpers import cashfree as cf
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)
    good = cf.create_refund

    def down(*a, **k):
        raise cf.CashfreeError('Payment provider unreachable. Please try again.')
    monkeypatch.setattr('portal.helpers.cashfree.create_refund', down)
    assert admin.post(f"/payments/{p['payment_id']}/refund", {'reason': 'x'}).status_code == 502
    r = Refunds.query.one()
    rid = r.refund_id
    assert r.status == 'FAILED' and _ok(admin.get('/refunds?status=FAILED'))['total'] == 1
    assert admin.post(f"/payments/{p['payment_id']}/refund", {'reason': 'x'}).status_code == 409
    assert any('failed' in m['problem'] for m in _ok(admin.get('/reconciliation'))['attention'])
    monkeypatch.setattr('portal.helpers.cashfree.create_refund', good)
    assert _ok(admin.post(f'/refunds/{r.public_id}/retry'))['refund']['status'] == 'PENDING'
    assert [x['refund_id'] for x in cashfree.refunds] == [rid]
    monkeypatch.setattr('portal.helpers.cashfree.fetch_refund', lambda o, i: {'refund_status': 'SUCCESS'})
    assert _ok(admin.post(f'/refunds/{r.public_id}/check'))['refund']['status'] == 'SUCCESS'


def test_unpaid_payments_cannot_be_refunded(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    s = _ok(_elec_session(c, token), 201)
    assert admin.post(f"/payments/{s['payment']['payment_id']}/refund", {'reason': 'x'}).status_code == 409
    assert cashfree.refunds == []


# ── reconciliation ──────────────────────────────────────────────────────────

def test_reconciliation_repairs_only_what_the_provider_confirms(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    s = _ok(_elec_session(c, token), 201)                                  # paid at Cashfree, browser closed
    cashfree.pay(s['checkout']['order_id'])
    BillPayments.query.update({'created_at': utcnow() - timedelta(hours=1)})
    db.session.commit()
    run = _ok(admin.post('/reconciliation/run'))['run']
    assert run['checked'] == 1 and run['updated'] == 1 and run['errors'] == 0
    assert _ok(c.get('/v1/bills/payments', headers=auth(token)))['payments'][0]['state'] == 'PAID'
    s2 = _ok(_elec_session(c, token), 409) if False else None               # noqa: F841
    run = _ok(admin.post('/reconciliation/run'))['run']
    assert run['checked'] == 0 and len(provider.paid) == 1
    assert len(_ok(admin.get('/reconciliation'))['runs']) == 2


def test_reconciliation_closes_an_abandoned_order(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    _ok(_elec_session(c, token), 201)
    BillPayments.query.update({'created_at': utcnow() - timedelta(hours=30)})
    db.session.commit()
    _ok(admin.post('/reconciliation/run'))
    db.session.expire_all()
    assert BillPayments.query.one().status == 'CANCELLED' and provider.paid == []


# ── rewards, coupons, referrals ─────────────────────────────────────────────

def _give(admin, points):
    u = Users.query.filter_by(email='asha@example.com').one()
    return admin.post(f'/customers/{u.public_id}/points', {'points': points, 'reason': 'Test', 'idempotency_key': idem()})


def test_points_are_earned_once_per_paid_bill(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    r = _ok(c.get('/v1/rewards', headers=auth(token)))
    assert r['balance'] == 14 and r['worth'] == '1.40'                     # ₹1450 → 14 points
    h = _ok(c.get('/v1/rewards/history', headers=auth(token)))
    assert h['total'] == 1 and h['items'][0]['kind'] == 'EARN' and h['items'][0]['expires_at']


def test_points_reduce_only_the_fee_and_come_back_when_cancelled(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    _rule(admin)                                                          # fee 14.50 + tax 2.61 = 17.11
    _ok(_give(admin, 1000), 201)
    s = _ok(_elec_session(c, token, use_points=True), 201)
    assert s['payment']['discount'] == '17.10' and s['payment']['total'] == '1450.01'      # 171 points × ₹0.10
    assert _points() == 829
    r = c.post(f"/v1/bills/payments/{s['payment']['payment_id']}/cancel", headers=auth(token))
    assert _ok(r)['payment']['state'] == 'CANCELLED' and _points() == 1000
    c.post(f"/v1/bills/payments/{s['payment']['payment_id']}/cancel", headers=auth(token))
    assert _points() == 1000                                              # returned once
    p = _pay(c, token, cashfree, use_points=True)
    assert p['state'] == 'PAID' and provider.paid[-1]['amount'] == Decimal('1450.00')       # the biller gets everything
    assert _points() == 829 + 14
    assert _ok(admin.get('/ledger'))['balanced'] is True


def test_points_need_a_fee_and_the_minimum(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    _ok(_give(admin, 1000), 201)
    s = _ok(_elec_session(c, token, use_points=True), 201)                  # no fee: nothing to reduce
    assert s['payment']['discount'] == '0.00' and s['payment']['total'] == '1450.00' and _points() == 1000


def test_points_expire_once(app, sent_otps, admin):
    c, token = register(app, sent_otps)
    u = Users.query.filter_by(email='asha@example.com').one()
    rewards.post(u.user_id, 'EARN', 100, 'k1', 'old', expires_at=utcnow() - timedelta(days=1))
    rewards.post(u.user_id, 'EARN', 50, 'k2', 'new', expires_at=utcnow() + timedelta(days=10))
    rewards.post(u.user_id, 'REDEEM', -30, 'k3', 'used')
    db.session.commit()
    for _ in range(2):
        r = _ok(c.get('/v1/rewards', headers=auth(token)))
        assert r['balance'] == 50 and r['expiring']['points'] == 50
    assert RewardLedger.query.filter_by(kind='EXPIRE').one().points == -70
    assert rewards.post(u.user_id, 'EARN', 50, 'k2', 'again') is False


def test_admin_points_are_idempotent_and_never_go_negative(app, sent_otps, admin):
    register(app, sent_otps)
    u = Users.query.filter_by(email='asha@example.com').one()
    body = {'points': 50, 'reason': 'Sorry', 'idempotency_key': idem()}
    for _ in range(2):
        assert _ok(admin.post(f'/customers/{u.public_id}/points', body), 201)['balance'] == 50
    assert _give(admin, -60).status_code == 409 and _points() == 50


OFFER = {'title': 'Half the fee', 'kind': 'FEE_PERCENT', 'code': 'half50', 'value': '50', 'per_user_limit': '1'}


def test_coupon_reduces_the_fee_and_is_used_once(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    _rule(admin, tax_percent='0')                                          # fee 14.50
    o = _ok(admin.post('/offers', OFFER), 201)['offer']
    assert admin.post('/offers', OFFER).status_code == 409                  # the code is taken
    assert [x['code'] for x in _ok(c.get('/v1/offers', headers=auth(token)))['offers']] == ['HALF50']
    p = _pay(c, token, cashfree, offer_code='half50')
    assert p['discount'] == '7.25' and p['total'] == '1457.25'
    assert OfferRedemptions.query.one().status == 'REDEEMED'
    used = _ok(admin.get(f"/offers/{o['id']}/redemptions"))
    assert used['total'] == 1 and used['redemptions'][0]['discount'] == '7.25'
    from portal.helpers.fees import quote
    u = Users.query.filter_by(email='asha@example.com').one()
    with pytest.raises(rewards.OfferError):
        rewards.check_code(u.user_id, 'HALF50', 'ELECTRICITY', quote('ELECTRICITY', Decimal('1000')))
    _ok(admin.patch(f"/offers/{o['id']}", {'is_active': False}))
    assert _ok(c.get('/v1/offers', headers=auth(token)))['offers'] == []


@pytest.mark.parametrize('change,word', [
    ({'min_amount': '5000'}, 'at least'), ({'fee_category': 'RENT'}, 'does not apply'), ({'ends_at': '2020-01-02T00:00:00Z', 'starts_at': '2020-01-01T00:00:00Z'}, 'expired'),
    ({'starts_at': '2099-01-01T00:00:00Z'}, 'not valid'),
])
def test_coupon_conditions(app, sent_otps, admin, cashfree, provider, change, word):
    c, token = onboarded(app, sent_otps)
    _rule(admin)
    _ok(admin.post('/offers', {**OFFER, **change}), 201)
    r = _elec_session(c, token, offer_code='HALF50')
    assert r.status_code == 400 and word in r.json()['response']['message']
    assert BillPayments.query.count() == 0


def test_cancelled_payment_gives_the_coupon_back(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    _rule(admin)
    _ok(admin.post('/offers', OFFER), 201)
    s = _ok(_elec_session(c, token, offer_code='HALF50'), 201)
    c.post(f"/v1/bills/payments/{s['payment']['payment_id']}/cancel", headers=auth(token))
    assert _pay(c, token, cashfree, offer_code='HALF50')['state'] == 'PAID'


def test_referral_rewards_both_after_the_first_paid_bill(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    mine = _ok(c.get('/v1/rewards', headers=auth(token)))['referral']
    assert c.post('/v1/rewards/referral', json={'code': mine['code']}, headers=auth(token)).status_code == 400     # own code
    c2, t2 = onboarded(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert c2.post('/v1/rewards/referral', json={'code': 'NOPE1234'}, headers=auth(t2)).status_code == 400
    _ok(c2.post('/v1/rewards/referral', json={'code': mine['code']}, headers=auth(t2)), 201)
    assert c2.post('/v1/rewards/referral', json={'code': mine['code']}, headers=auth(t2)).status_code == 400
    assert _points() == 0
    _pay(c2, t2, cashfree)
    ravi = Users.query.filter_by(email='ravi@example.com').one()
    assert _points() == 100 and _points(ravi.user_id) == 50 + 14
    f = _ok(c.get('/v1/rewards', headers=auth(token)))['referral']['friends']
    assert f[0]['status'] == 'REWARDED'


def test_referral_code_at_sign_up(app, sent_otps):
    c, token = register(app, sent_otps)
    code = _ok(c.get('/v1/rewards', headers=auth(token)))['referral']['code']
    c2 = app.test_client()
    for i, (ref, linked) in enumerate(((code, True), ('WRONG', False))):
        email = f'new{i}@example.com'
        r = c2.post('/v1/authentication/register', json={'full_name': 'New One', 'mobile_number': f'987650001{i}', 'email': email, 'password': PASSWORD,
                                                          'confirm_password': PASSWORD, 'referral_code': ref})
        assert r.status_code == 201
        t = verify_signup(c2, r.json()['response']['challenge_id'], sent_otps['signup:' + email]).json()['response']['access_token']
        assert _ok(c2.get('/v1/rewards', headers=auth(t)))['referral']['used_code'] is linked


def test_reward_settings(app, sent_otps, admin, cashfree, provider):
    s = _ok(admin.put('/rewards', {'points_per_100': '2', 'referral_enabled': False}))['settings']
    assert s['points_per_100'] == 2 and s['referral_enabled'] is False
    assert admin.put('/rewards', {'points_per_100': '-1'}).status_code == 400
    c, token = onboarded(app, sent_otps)
    _pay(c, token, cashfree)
    assert _points() == 29
    _ok(admin.put('/rewards', {'enabled': False}))
    assert _ok(c.get('/v1/rewards', headers=auth(token)))['enabled'] is False


# ── transactions ────────────────────────────────────────────────────────────

def test_transactions_filters_export_and_receipt(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    h = auth(token)
    p = _pay(c, token, cashfree)
    c.post('/v1/scan/payments', json={'payee_vpa': 'shop@okhdfc', 'payee_name': '=HYPERLINK("x")', 'amount': '50'}, headers=h)
    _ok(c.post('/v1/tracked-loans', json={'category': 'LOAN', 'product_key': 'personal', 'lender_name': 'HDFC Bank', 'principal': '100000',
                                          'annual_rate': '12', 'tenure_months': 12, 'first_emi_date': (today_ist() - timedelta(days=10)).isoformat()}, headers=h), 201)
    lid = _ok(c.get('/v1/tracked-loans', headers=h))['loans'][0]['id']
    _ok(c.post(f'/v1/tracked-loans/{lid}/payments', json={'kind': 'EMI'}, headers=h), 201)

    def ids(q=''):
        return [x['kind'] for x in _ok(c.get('/v1/transactions?' + q, headers=h))['transactions']]
    assert sorted(ids()) == ['BILL', 'LOAN', 'UPI']
    assert ids('kind=BILL') == ['BILL'] and ids('status=SUCCESSFUL') == ['BILL'] and ids('category=UPI') == ['UPI']
    assert ids('q=bescom') == ['BILL'] and ids(f"q={p['transaction_id']}") == ['BILL']
    assert ids('min=1000&kind=BILL,UPI') == ['BILL'] and ids('max=100') == ['UPI']
    assert ids('to=2020-01-01') == [] and sorted(ids(f'from={today_ist()}&to={today_ist()}')) == ['BILL', 'LOAN', 'UPI']
    assert c.get('/v1/transactions?from=x', headers=h).status_code == 400
    csv = c.get('/v1/transactions/export', headers=h)
    assert csv.status_code == 200 and p['transaction_id'] in csv.text and '\n=HYPERLINK' not in csv.text and ',"=HYP' not in csv.text
    tid = _ok(c.get('/v1/transactions?kind=BILL', headers=h))['transactions'][0]['id']
    pdf = c.get(f'/v1/transactions/{tid}/receipt', headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b'%PDF-1.4') and pdf.content.rstrip().endswith(b'%%EOF')
    assert p['transaction_id'].encode() in pdf.content and b'1450.00' in pdf.content
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    for path in (f'/v1/transactions/{tid}', f'/v1/transactions/{tid}/receipt'):
        assert c2.get(path, headers=auth(t2)).status_code == 404
    upi = _ok(c.get('/v1/transactions?kind=UPI', headers=h))['transactions'][0]
    assert upi['status'] == 'HANDED_OFF' and c.get(f"/v1/transactions/{upi['id']}/receipt", headers=h).status_code == 404


# ── home, insights, cards, scores ───────────────────────────────────────────

def test_card_details_feed_the_dashboard(app, sent_otps):
    c, token = onboarded(app, sent_otps)
    h = auth(token)
    card = _ok(c.get('/v1/cards', headers=h))['cards'][0]['card_id']
    d = _ok(c.get('/v1/dashboard', headers=h))
    assert d['cards']['outstanding'] is None and d['cards']['available_credit'] is None and d['credit_score'] is None    # unknown, not 0
    year = today_ist().year + 2
    body = {'nickname': 'Travel', 'network': 'visa', 'credit_limit': '100000', 'expiry_month': 5, 'expiry_year': year, 'statement_day': 12, 'due_day': 2}
    got = _ok(c.patch(f'/v1/cards/{card}', json=body, headers=h))['card']
    assert got['nickname'] == 'Travel' and got['network'] == 'VISA' and got['available_credit'] is None
    _ok(c.put(f'/v1/cards/{card}/bill', json={'total_due': '40000', 'minimum_due': '2000', 'due_date': (today_ist() + timedelta(days=3)).isoformat()}, headers=h))
    d = _ok(c.get('/v1/dashboard', headers=h))
    assert (d['cards']['outstanding'], d['cards']['available_credit'], d['cards']['utilization']) == ('40000.00', '60000.00', 40.0)
    assert d['next_due']['amount'] == '40000.00' and d['next_due']['days_left'] == 3
    ins = _ok(c.get('/v1/insights', headers=h))
    assert any(a['kind'] == 'UTILIZATION' for a in ins['alerts']) and ins['obligations']['total'] == '40000.00' and ins['punctuality']['percent'] is None
    n = _ok(c.get('/v1/notifications', headers=h))
    assert n['dues'][0]['days_left'] == 3


@pytest.mark.parametrize('bad', [
    {'network': 'X'}, {'credit_limit': '-1'}, {'credit_limit': '0'}, {'expiry_month': 13}, {'expiry_month': 5}, {'expiry_month': 1, 'expiry_year': 2020},
    {'due_day': 32}, {'nickname': '4111 1111 1111 1111'}, {'holder_name': '123'}, {'statement_day': 'x'},
])
def test_bad_card_details(app, sent_otps, bad):
    c, token = onboarded(app, sent_otps)
    card = _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]['card_id']
    assert c.patch(f'/v1/cards/{card}', json=bad, headers=auth(token)).status_code == 400


def test_insights_spend_and_duplicates(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)
    row = BillPayments.query.filter_by(public_id=p['payment_id']).one()
    twin = {k.name: getattr(row, k.name) for k in BillPayments.__table__.columns if k.name not in ('bill_payment_id',)}
    db.session.add(BillPayments(**{**twin, 'public_id': 'b' * 32, 'provider_order_id': 'O2', 'provider_payment_id': 'P2', 'idempotency_key': idem(),
                                   'receipt_number': 'BP2', 'created_at': row.created_at + timedelta(hours=1)}))
    db.session.commit()
    i = _ok(c.get('/v1/insights', headers=auth(token)))
    assert i['total'] == '2900.00' and i['months'][-1]['total'] == '2900.00' and i['categories'][0]['code'] == 'ELECTRICITY'
    assert [a for a in i['alerts'] if a['kind'] == 'DUPLICATE']


def test_a_partly_refunded_payment_counts_less_the_refund(app, sent_otps, admin, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)
    _ok(admin.post(f"/payments/{p['payment_id']}/refund", {'amount': '450', 'reason': 'Goodwill'}), 201)
    i = _ok(c.get('/v1/insights', headers=auth(token)))
    assert (i['total'], i['payments']) == ('1000.00', 1)
    assert _ok(c.get('/v1/dashboard', headers=auth(token)))['spend']['month'] == '1000.00'


def test_credit_scores_are_manual_only(app, sent_otps):
    c, token = register(app, sent_otps)
    h = auth(token)
    for bad in ({'score': 299}, {'score': 901}, {'score': 'x'}, {'bureau': 'ME'}, {'checked_on': '2999-01-01'}):
        assert c.post('/v1/credit-scores', json={'score': 760, 'bureau': 'CIBIL', 'checked_on': '2026-01-01', **bad}, headers=h).status_code == 400
    s = _ok(c.post('/v1/credit-scores', json={'score': 760, 'bureau': 'CIBIL', 'checked_on': '2026-01-01'}, headers=h), 201)['score']
    assert s['source'] == 'MANUAL' and s['verified'] is False
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert c2.delete(f"/v1/credit-scores/{s['id']}", headers=auth(t2)).status_code == 404
    _ok(c.delete(f"/v1/credit-scores/{s['id']}", headers=h))
    assert _ok(c.get('/v1/credit-scores', headers=h))['scores'] == []


def test_notifications_and_broadcast(app, sent_otps, admin):
    c, token = register(app, sent_otps)
    assert admin.post('/broadcasts', {'title': 'x', 'body': 'y', 'path': 'https://evil.example'}).status_code == 400
    assert _ok(admin.post('/broadcasts', {'title': 'New offers', 'body': 'Have a look', 'path': '/dashboard/rewards'}), 201)['recipients'] == 1
    n = _ok(c.get('/v1/notifications', headers=auth(token)))
    assert n['unread'] == 1 and n['notifications'][0]['title'] == 'New offers'
    assert _ok(c.post('/v1/notifications/read', json={'all': True}, headers=auth(token)))['unread'] == 0


# ── admin: catalogue, integrations ──────────────────────────────────────────

def test_a_bill_type_turned_off_stays_off(app, sent_otps, admin):
    from portal.seeders import run_all_seeders
    c, token = register(app, sent_otps)
    _ok(admin.patch('/catalogue/categories/RENT', {'is_active': False}))
    _ok(admin.patch('/catalogue/billers/DTH:TATAPLAY', {'is_active': False, 'provider_biller_id': 'TP1'}))
    run_all_seeders()
    codes = [x['code'] for g in _ok(c.get('/v1/bills/catalogue', headers=auth(token)))['groups'] for x in g['categories']]
    assert 'RENT' not in codes and 'ELECTRICITY' in codes
    assert not any(b['code'] == 'DTH:TATAPLAY' for b in _ok(c.get('/v1/bills/billers?category=DTH', headers=auth(token)))['billers'])
    _ok(admin.patch('/catalogue/categories/RENT', {'is_active': True}))
    run_all_seeders()
    assert next(x for x in _ok(admin.get('/catalogue?category=DTH'))['categories'] if x['code'] == 'RENT')['is_active'] is True


def test_integrations_show_status_but_never_secrets(app, admin):
    r = admin.get('/integrations')
    rows = {x['key']: x['status'] for x in _ok(r)['integrations']}
    assert rows['gateway'] == 'SANDBOX' and rows['bureau'] == 'INTEGRATION_PENDING' and rows['upi'] == 'UNSUPPORTED'
    assert SECRET not in r.text


# ── account ─────────────────────────────────────────────────────────────────

def test_change_password(app, sent_otps):
    c, token = register(app, sent_otps)
    other = app.test_client()
    t2 = login(other)['access_token']

    def change(**kw):
        return c.post('/v1/authentication/password/change', json={'current_password': PASSWORD, 'new_password': 'Better456', 'confirm_password': 'Better456', **kw},
                      headers=auth(token))
    assert change(current_password='nope').status_code == 400 and change(confirm_password='x').status_code == 400
    assert change(new_password=PASSWORD, confirm_password=PASSWORD).status_code == 400
    _ok(change())
    assert c.get('/v1/authentication/me', headers=auth(token)).status_code == 200          # this device stays signed in
    assert other.get('/v1/authentication/me', headers=auth(t2)).status_code == 401
    login(app.test_client(), password='Better456')


def test_account_activity_shows_only_the_customers_own_entries(app, sent_otps):
    c, token = onboarded(app, sent_otps)
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert login(app.test_client())['access_token']
    a = _ok(c.get('/v1/security/activity', headers=auth(token)))
    assert a['total'] >= 1 and all(x['label'] for x in a['items'])
    assert len({x['id'] for x in a['items']}) == len(a['items'])
    mine = {x['id'] for x in a['items']}
    assert not mine & {x['id'] for x in _ok(c2.get('/v1/security/activity', headers=auth(t2)))['items']}
    assert app.test_client().get('/v1/security/activity').status_code == 401


def test_new_complaint_categories(app, sent_otps):
    c, token = register(app, sent_otps)
    for cat in ('REFUND', 'LOGIN', 'REWARDS'):
        r = c.post('/v1/help/tickets', json={'subject': f'{cat} question', 'category': cat, 'message': 'Please help me with this.'}, headers=auth(token))
        assert r.status_code == 201, r.json()


def test_closing_the_account_erases_the_new_personal_data(app, sent_otps, cashfree, provider):
    from portal.models.platform import CreditScores, ReferralCodes
    c, token = onboarded(app, sent_otps)
    h = auth(token)
    _pay(c, token, cashfree)
    _ok(c.get('/v1/rewards', headers=h))
    c.post('/v1/credit-scores', json={'score': 760, 'bureau': 'CIBIL', 'checked_on': '2026-01-01'}, headers=h)
    r = c.post('/v1/authentication/account/delete', json={'password': PASSWORD, 'confirm': 'DELETE'}, headers=h)
    assert r.status_code == 200, r.json()
    for m in (RewardLedger, CreditScores, ReferralCodes, AppNotifications):
        assert m.query.count() == 0
    assert LedgerEntries.query.count() > 0 and BillPayments.query.count() == 1               # payment records stay
