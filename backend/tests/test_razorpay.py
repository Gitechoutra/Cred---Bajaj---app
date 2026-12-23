"""Razorpay: order → checkout → signature → verify / webhook → biller → refund, and every way it can go wrong.

Razorpay's own SDK runs for real; only the HTTP connection underneath it is replaced by FakeRazorpay, which answers
like api.razorpay.com. No network is touched."""

import hashlib
import hmac
import json
import time
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
import requests

from tests.conftest import auth, idem, onboarded
from tests.test_bills import ELEC, _elec_session, _ok, _session, cashfree, provider  # noqa: F401  (fixtures)

KEY, SECRET, HOOK = 'rzp_test_AbCdEf123456', 'rzp_key_secret', 'rzp_hook_secret'


class FakeRazorpay:
    def __init__(self):
        self.orders, self.payments, self.refunds, self.calls, self.n = {}, {}, {}, [], 0
        self.down, self.refund_status, self.lose_refund_answer = False, 'processed', False
        self.refuse_key = False

    # ── the customer in checkout ──
    def pay(self, order_id, status='captured', method='upi', last4='4321', kind='credit', amount=None, age=0, **extra):
        self.n += 1
        pid = f'pay_{self.n:014d}'
        o = self.orders[order_id]
        p = {'id': pid, 'entity': 'payment', 'order_id': order_id, 'status': status, 'method': method, 'currency': 'INR',
             'amount': o['amount'] if amount is None else amount, 'created_at': int(time.time()) - age, **extra}
        if method == 'card':
            p['card'] = {'last4': last4, 'type': kind, 'network': 'RuPay'}
        o['status'] = 'paid' if status == 'captured' else 'attempted'
        self.payments[pid] = p
        return pid

    # ── api.razorpay.com ──
    def request(self, method, url, auth=None, data=None, params=None, headers=None, timeout=None, **_):
        path = urlsplit(url).path
        body = json.loads(data) if data else {}
        self.calls.append((method, path, body, headers or {}))
        assert auth == (KEY, SECRET) and timeout
        if self.down:
            raise requests.ConnectionError('down')
        code, res = self.answer(method, path, body)
        r = requests.Response()
        r.status_code, r._content = code, json.dumps(res).encode()
        return r

    def answer(self, method, path, body):
        def bad(m):
            return 400, {'error': {'code': 'BAD_REQUEST_ERROR', 'description': m}}
        if self.refuse_key:
            return 401, bad('Authentication failed')[1]
        parts = path.strip('/').split('/')[1:]
        if parts == ['orders'] and method == 'POST':
            oid = f'order_{len(self.orders) + 1:014d}'
            self.orders[oid] = {'id': oid, 'status': 'created', **body}
            return 200, self.orders[oid]
        if parts[0] == 'orders':
            if parts[1] not in self.orders:
                return bad('The id provided does not exist')
            if len(parts) == 2:
                return 200, self.orders[parts[1]]
            return 200, {'items': [p for p in self.payments.values() if p['order_id'] == parts[1]]}
        if parts[0] == 'payments' and parts[-1] == 'refunds':
            return 200, {'items': [r for r in self.refunds.values() if r['payment_id'] == parts[1]]}
        if parts[0] == 'payments' and parts[-1] == 'refund':
            if self.payments[parts[1]]['status'] != 'captured':
                return bad('The refund could not be created')
            rid = f'rfnd_{len(self.refunds) + 1:014d}'
            self.refunds[rid] = {'id': rid, 'entity': 'refund', 'payment_id': parts[1], 'status': self.refund_status, **body}
            if self.lose_refund_answer:
                self.lose_refund_answer = False
                raise requests.Timeout('answer lost')
            return 200, self.refunds[rid]
        if parts[0] == 'refunds':
            return 200, self.refunds[parts[1]]
        return 200, self.payments[parts[1]]


@pytest.fixture
def rzp(app, monkeypatch):
    fake = FakeRazorpay()

    class Session:
        def __getattr__(self, method):
            return lambda url, **kw: fake.request(method.upper(), url, **kw)
    monkeypatch.setattr('razorpay.client.requests.Session', Session)
    old = dict(app.config)
    app.config.update(PAYMENT_GATEWAY='razorpay', PAYMENT_MODE='test', RAZORPAY_KEY_ID=KEY, RAZORPAY_KEY_SECRET=SECRET,
                      RAZORPAY_WEBHOOK_SECRET=HOOK)
    yield fake
    app.config.update(old)


def sig(order_id, pid, secret=SECRET):
    return hmac.new(secret.encode(), f'{order_id}|{pid}'.encode(), hashlib.sha256).hexdigest()


def verify(c, token, order_id, pid=None):
    body = {'order_id': order_id}
    if pid:
        body.update(razorpay_payment_id=pid, razorpay_signature=sig(order_id, pid))
    return c.post('/v1/bills/payments/verify', json=body, headers=auth(token))


def hook(c, event, secret=HOOK, **entities):
    raw = json.dumps({'event': event, 'payload': {k: {'entity': v} for k, v in entities.items()}}).encode()
    return c.post('/v1/payments/razorpay/webhook', content=raw, headers={
        'Content-Type': 'application/json', 'x-razorpay-signature': hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()})


def start(c, token, **kw):
    r = _ok(_elec_session(c, token, **{'pay_from': 'BANK', **kw}), 201)
    return r['payment'], r['checkout']


def start_other(c, token, **kw):
    """A second bill, for another account."""
    body = {**ELEC, 'details': {**ELEC['details'], 'account': '1234567899'}}
    f = _ok(c.post('/v1/bills/fetch', json=body, headers=auth(token)))
    r = _ok(_session(c, token, body, amount=f['bill']['amount'], bill_token=f['bill_token'], **{'pay_from': 'BANK', **kw}), 201)
    return r['payment'], r['checkout']


def cancel(c, token, p):
    return c.post(f"/v1/bills/payments/{p['payment_id']}/cancel", headers=auth(token))


def get(c, token, p):
    return _ok(c.get(f"/v1/bills/payments/{p['payment_id']}", headers=auth(token)))['payment']


def row(p):
    from portal import db
    from portal.models.bill_pay import BillPayments
    db.session.expire_all()
    return BillPayments.query.filter_by(public_id=p['payment_id']).one()


# ── order creation ──────────────────────────────────────────────────────────

def test_order_is_made_by_the_server_and_checkout_gets_no_secret(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    r = _ok(_elec_session(c, token, pay_from='BANK', total='1', order_amount=1), 201)     # a browser-made total is ignored
    p, co = r['payment'], r['checkout']
    order = rzp.orders[co['order_id']]
    assert order['amount'] == 145000 and order['currency'] == 'INR' and order['receipt'] == p['transaction_id']
    assert order['payment']['capture'] == 'automatic' and order['partial_payment'] is False
    o = co['options']
    assert (o['key'], o['order_id'], o['amount'], o['retry']) == (KEY, co['order_id'], 145000, {'enabled': False})
    assert [i['method'] for i in o['config']['display']['blocks']['kredo']['instruments']] == ['upi', 'netbanking', 'card']
    assert co['provider'] == 'RAZORPAY' and co['environment'] == 'sandbox' and r['mode'] == 'test'
    assert SECRET not in json.dumps(r) and HOOK not in json.dumps(r)
    assert (p['provider'], p['provider_order_id'], p['state']) == ('RAZORPAY', co['order_id'], 'AWAITING_PAYMENT')


def test_card_payment_offers_credit_cards_only(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    _, co = start(c, token, pay_from='CARD')
    assert co['options']['config']['display']['blocks']['kredo']['instruments'] == [{'method': 'card', 'types': ['credit']}]


def test_only_test_keys_work_in_test_mode(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    app.config['RAZORPAY_KEY_ID'] = 'rzp_live_AbCdEf123456'
    r = _elec_session(c, token, pay_from='BANK')
    assert r.status_code == 503 and r.json()['response']['code'] == 'PAYMENT_NOT_CONFIGURED'
    assert 'Razorpay' in r.json()['response']['message'] and rzp.calls == []


def test_config_refuses_unsafe_combinations():
    from config.config import load_config, validate_config
    base = load_config('TEST')
    validate_config({**base, 'PAYMENT_GATEWAY': 'razorpay', 'RAZORPAY_KEY_ID': KEY})
    for bad in ({'RAZORPAY_KEY_ID': 'rzp_live_x'}, {'PAYMENT_MODE': 'live', 'RAZORPAY_KEY_ID': KEY}, {'PAYMENT_GATEWAY': 'paypal'},
                {'PAYMENT_MODE': 'demo'}, {'CASHFREE_ENV': 'production'}):
        with pytest.raises(RuntimeError):
            validate_config({**base, **bad})


# ── results ─────────────────────────────────────────────────────────────────

def test_successful_payment(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    pid = rzp.pay(co['order_id'])
    v = _ok(verify(c, token, co['order_id'], pid))['payment']
    assert (v['state'], v['provider_payment_id'], v['payment_method']) == ('PAID', pid, 'upi')
    assert len(provider.paid) == 1
    hist = _ok(c.get('/v1/bills/payments', headers=auth(token)))['payments']
    assert [(x['state'], x['transaction_id']) for x in hist] == [('PAID', p['transaction_id'])]
    # Refreshing the page, and verifying again, change nothing.
    assert get(c, token, p)['state'] == 'PAID' and _ok(verify(c, token, co['order_id'], pid))['payment']['state'] == 'PAID'
    assert len(provider.paid) == 1


def _start_account(c, token, account, **kw):
    body = {**ELEC, 'details': {**ELEC['details'], 'account': account}}
    f = _ok(c.post('/v1/bills/fetch', json=body, headers=auth(token)))
    r = _ok(_session(c, token, body, amount=f['bill']['amount'], bill_token=f['bill_token'], **{'pay_from': 'BANK', **kw}), 201)
    return r['payment'], r['checkout']


def test_chosen_credit_card_must_be_the_one_charged(app, sent_otps, rzp, provider, monkeypatch):  # noqa: F811
    from portal.routes.bills import routes as bill_routes
    c, token = onboarded(app, sent_otps)
    _, co = start(c, token, pay_from='CARD')
    v = _ok(verify(c, token, co['order_id'], rzp.pay(co['order_id'], method='card', last4='4321')))['payment']
    assert (v['state'], v['payment_method'], v['card_used']) == ('PAID', 'credit_card', '•••• 4321')
    # TEST mode: Razorpay's test cards can never end in the customer's real card digits, so any credit card counts.
    _, co = start_other(c, token, pay_from='CARD')
    v = _ok(verify(c, token, co['order_id'], rzp.pay(co['order_id'], method='card', last4='1111')))['payment']
    assert (v['state'], v['card_used']) == ('PAID', '•••• 1111')
    # ...but never a debit card.
    _, co = _start_account(c, token, '1234567801', pay_from='CARD')
    v = _ok(verify(c, token, co['order_id'], rzp.pay(co['order_id'], method='card', last4='1111', kind='debit')))['payment']
    assert v['state'] == 'FAILED' and v['refund_status'] == 'REFUNDED' and 'different card' in v['fulfilment_message']
    # LIVE mode: the card charged must be the one chosen.
    monkeypatch.setattr(bill_routes, '_gateway_test_mode', lambda txn: False)
    _, co = _start_account(c, token, '1234567802', pay_from='CARD')
    v = _ok(verify(c, token, co['order_id'], rzp.pay(co['order_id'], method='card', last4='1005')))['payment']
    assert v['state'] == 'FAILED' and v['refund_status'] == 'REFUNDED' and 'different card' in v['fulfilment_message']
    assert len(provider.paid) == 2 and [r['amount'] for r in rzp.refunds.values()] == [145000, 145000]


def test_failed_payment_then_retry(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    pid = rzp.pay(co['order_id'], 'failed', error_description='Insufficient funds', error_reason='insufficient_fund')
    v = _ok(verify(c, token, co['order_id']))['payment']
    assert (v['state'], v['failure_reason'], v['provider_payment_id']) == ('FAILED', 'Insufficient funds', pid) and provider.paid == []
    p2, co2 = start(c, token)                                          # trying again is a new payment and a new order
    assert p2['payment_id'] != p['payment_id'] and co2['order_id'] != co['order_id']
    assert _ok(verify(c, token, co2['order_id'], rzp.pay(co2['order_id'])))['payment']['state'] == 'PAID'
    assert get(c, token, p)['state'] == 'FAILED' and len(provider.paid) == 1


def test_customer_closes_checkout(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, _ = start(c, token)
    assert _ok(cancel(c, token, p))['payment']['state'] == 'CANCELLED'
    p, co = start(c, token)                                            # closed on the bank's page
    rzp.pay(co['order_id'], 'failed', error_reason='payment_cancelled', error_description='cancelled')
    assert _ok(cancel(c, token, p))['payment']['state'] == 'CANCELLED' and provider.paid == []


def test_pending_then_captured(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    pid = rzp.pay(co['order_id'], 'created')                           # UPI request waiting in the customer's app
    assert _ok(cancel(c, token, p))['payment']['state'] == 'PROCESSING'      # not "cancelled": it may still go through
    again = _elec_session(c, token, pay_from='BANK')
    assert again.status_code == 409 and again.json()['response']['code'] == 'PAYMENT_IN_PROGRESS'
    rzp.payments[pid]['status'] = 'authorized'
    assert verify(c, token, co['order_id'], pid).status_code == 202 and provider.paid == []
    rzp.payments[pid]['status'] = 'captured'
    assert _ok(verify(c, token, co['order_id'], pid))['payment']['state'] == 'PAID' and len(provider.paid) == 1


def test_pending_then_cancelled_or_timed_out(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    _, co = start(c, token)
    pid = rzp.pay(co['order_id'], 'created')
    assert verify(c, token, co['order_id']).status_code == 202
    rzp.payments[pid].update(status='failed', error_reason='payment_cancelled')
    assert _ok(verify(c, token, co['order_id']))['payment']['state'] == 'CANCELLED'
    _, co = start(c, token)
    pid = rzp.pay(co['order_id'], 'created')
    verify(c, token, co['order_id'])
    rzp.payments[pid]['created_at'] -= 31 * 60                         # never finished
    v = _ok(verify(c, token, co['order_id']))['payment']
    assert v['state'] == 'FAILED' and 'in time' in v['failure_reason'] and provider.paid == []


# ── verification ────────────────────────────────────────────────────────────

@pytest.mark.parametrize('forge', ['wrong secret', 'other order', 'no signature', 'not ascii'])
def test_forged_signature_changes_nothing(app, sent_otps, rzp, provider, forge):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    body = {'order_id': co['order_id'], 'razorpay_payment_id': 'pay_fake', 'razorpay_signature': {
        'wrong secret': sig(co['order_id'], 'pay_fake', 'guess'), 'other order': sig('order_other', 'pay_fake'),
        'no signature': None, 'not ascii': 'é'}[forge]}
    r = c.post('/v1/bills/payments/verify', json=body, headers=auth(token))
    assert r.status_code == 400 and r.json()['response']['code'] == 'INVALID_SIGNATURE'
    assert row(p).status == 'CREATED' and provider.paid == []


def test_valid_signature_without_a_payment_is_not_paid(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    _, co = start(c, token)
    v = verify(c, token, co['order_id'], 'pay_unknown')                # Razorpay's API has no such payment
    assert v.status_code == 202 and v.json()['response']['payment']['state'] == 'AWAITING_PAYMENT' and provider.paid == []


@pytest.mark.parametrize('extra', [{'amount': 100}, {'currency': 'USD'}])
def test_wrong_amount_or_currency_is_refused(app, sent_otps, rzp, provider, extra):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    pid = rzp.pay(co['order_id'])
    rzp.payments[pid].update(extra)
    r = verify(c, token, co['order_id'], pid)
    assert r.status_code == 400 and r.json()['response']['code'] == 'PAYMENT_MISMATCH' and row(p).status == 'CREATED'


def test_another_customer_cannot_verify_or_see_it(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    c2, t2 = onboarded(app, sent_otps, mobile='9876500000', email='b@example.com')
    pid = rzp.pay(co['order_id'])
    assert verify(c2, t2, co['order_id'], pid).status_code == 404
    assert c2.get(f"/v1/bills/payments/{p['payment_id']}", headers=auth(t2)).status_code == 404


def test_network_interruption(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    rzp.down = True
    r = _elec_session(c, token, pay_from='BANK')
    assert r.status_code == 503 and _ok(c.get('/v1/bills/payments', headers=auth(token)))['total'] == 0    # nothing half-made
    rzp.down = False
    p, co = start(c, token)
    pid = rzp.pay(co['order_id'])
    rzp.down = True                                                    # paid, but Razorpay cannot be asked right now
    v = verify(c, token, co['order_id'], pid)
    assert v.status_code == 202 and v.json()['response']['payment']['state'] == 'AWAITING_PAYMENT'
    assert cancel(c, token, p).status_code == 503 and row(p).status == 'CREATED'       # never "cancelled" on a guess
    rzp.down = False
    assert get(c, token, p)['state'] == 'PAID' and len(provider.paid) == 1


def test_refused_key_says_so_and_charges_nothing(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    rzp.refuse_key = True
    r = _elec_session(c, token, pay_from='BANK')
    # Never 502 / 504: Cloudflare replaces those with its own page and the message is lost.
    assert r.status_code == 503 and r.json()['status'] == 503
    assert 'did not accept the test key' in r.json()['response']['message'] and SECRET not in r.text and KEY not in r.text
    assert _ok(c.get('/v1/bills/payments', headers=auth(token)))['total'] == 0


def test_cashfree_is_never_contacted_while_it_has_no_keys(app, monkeypatch):
    from portal.helpers import cashfree as cf
    monkeypatch.setitem(app.config, 'CASHFREE_APP_ID', '')
    monkeypatch.setattr(cf.requests, 'request', lambda *a, **k: pytest.fail('Cashfree was contacted'))
    for call in (lambda: cf.fetch_order('x'), lambda: cf.fetch_order_payments('x'),
                 lambda: cf.create_refund('x', refund_id='r', amount=1, note='n')):
        with pytest.raises(cf.CashfreeError):
            call()


# ── duplicates ──────────────────────────────────────────────────────────────

def test_same_request_twice_is_one_payment(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    key = idem()
    a = _ok(_elec_session(c, token, pay_from='BANK', key=key), 201)
    b = _ok(_elec_session(c, token, pay_from='BANK', key=key))
    assert a['checkout']['order_id'] == b['checkout']['order_id'] and b['checkout']['options'] and len(rzp.orders) == 1
    pid = rzp.pay(a['checkout']['order_id'])
    assert _ok(_elec_session(c, token, pay_from='BANK', key=key))['checkout']['options'] is None     # paid: nothing to open
    _ok(verify(c, token, a['checkout']['order_id'], pid))
    r = _elec_session(c, token, pay_from='BANK')
    assert r.status_code == 409 and r.json()['response']['code'] == 'ALREADY_PAID'


def test_late_success_of_an_abandoned_payment_is_refunded(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    cancel(c, token, p)
    p2, co2 = start(c, token)
    _ok(verify(c, token, co2['order_id'], rzp.pay(co2['order_id'])))
    late = rzp.pay(co['order_id'])                                     # the first one goes through after all
    _ok(hook(c, 'payment.captured', payment=rzp.payments[late]))
    first = get(c, token, p)
    assert first['state'] == 'FAILED' and first['refund_status'] == 'REFUNDED' and 'newer payment' in first['fulfilment_message']
    assert get(c, token, p2)['state'] == 'PAID' and len(provider.paid) == 1


# ── webhooks ────────────────────────────────────────────────────────────────

def test_webhook_completes_a_payment_once(app, sent_otps, rzp, provider):  # noqa: F811
    from portal.models.platform import LedgerEntries, WebhookEvents
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    pay = rzp.payments[rzp.pay(co['order_id'])]
    assert _ok(hook(c, 'payment.captured', payment=pay)) == {'received': True}      # the browser never came back
    assert get(c, token, p)['state'] == 'PAID'
    assert _ok(hook(c, 'payment.captured', payment=pay))['duplicate'] is True
    _ok(hook(c, 'order.paid', payment=pay, order={'id': co['order_id']}))
    _ok(verify(c, token, co['order_id'], pay['id']))
    assert len(provider.paid) == 1
    assert LedgerEntries.query.filter_by(txn_ref=p['transaction_id'], event='COLLECTION').count() == 2
    ev = WebhookEvents.query.filter_by(event_type='payment.captured').one()
    assert (ev.provider, ev.deliveries, ev.status) == ('RAZORPAY', 2, 'PROCESSED')


def test_webhooks_out_of_order(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    pid = rzp.pay(co['order_id'])
    old = {**rzp.payments[pid], 'status': 'authorized'}
    _ok(hook(c, 'payment.captured', payment=rzp.payments[pid]))
    _ok(hook(c, 'payment.authorized', payment=old))
    _ok(hook(c, 'payment.failed', payment={**old, 'status': 'failed'}))
    assert get(c, token, p)['state'] == 'PAID' and len(provider.paid) == 1


def test_webhook_failure_and_authorised(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    pid = rzp.pay(co['order_id'], 'authorized')
    _ok(hook(c, 'payment.authorized', payment=rzp.payments[pid]))
    assert row(p).status == 'PENDING'
    rzp.payments[pid].update(status='failed', error_description='Declined')
    rzp.down = True
    r = hook(c, 'payment.failed', payment=rzp.payments[pid])
    assert r.status_code == 503 and row(p).status == 'PENDING'         # Razorpay will send it again …
    rzp.down = False
    _ok(hook(c, 'payment.failed', payment=rzp.payments[pid]))          # … and then it is handled
    assert row(p).status == 'FAILED' and provider.paid == []


def test_webhook_signature_is_required(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    pay = rzp.payments[rzp.pay(co['order_id'])]
    assert hook(c, 'payment.captured', secret='guess', payment=pay).status_code == 401
    assert hook(c, 'payment.captured', secret=SECRET, payment=pay).status_code == 401       # the API secret is not the hook secret
    assert c.post('/v1/payments/razorpay/webhook', json={'event': 'payment.captured'}).status_code == 401
    app.config['RAZORPAY_WEBHOOK_SECRET'] = ''
    assert hook(c, 'payment.captured', secret='', payment=pay).status_code == 401
    assert row(p).status == 'CREATED'


def test_webhook_for_a_wrong_amount_or_unknown_order(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    pay = rzp.payments[rzp.pay(co['order_id'])]
    _ok(hook(c, 'payment.captured', payment={**pay, 'amount': 100}))
    _ok(hook(c, 'payment.captured', payment={**pay, 'order_id': 'order_nobody'}))
    assert row(p).status == 'CREATED' and provider.paid == []


# ── refunds ─────────────────────────────────────────────────────────────────

def _paid(c, token, rzp):
    p, co = start(c, token)
    _ok(verify(c, token, co['order_id'], rzp.pay(co['order_id'])))
    return p


def test_biller_declines_then_refund_webhook(app, sent_otps, rzp, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    provider.outcome, rzp.refund_status = 'FAILED', 'pending'
    p, co = start(c, token)
    v = _ok(verify(c, token, co['order_id'], rzp.pay(co['order_id'])))['payment']
    assert (v['state'], v['refund_status']) == ('FAILED', 'REQUESTED') and v['refund_ref'].startswith('rfnd_')
    refund = next(iter(rzp.refunds.values()))
    refund['status'] = 'processed'
    _ok(hook(c, 'refund.processed', refund={**refund, 'amount': 1}))                    # wrong amount: ignored
    assert row(p).refund_status == 'REQUESTED'
    _ok(hook(c, 'refund.processed', refund=refund))
    assert _ok(hook(c, 'refund.processed', refund=refund))['duplicate'] is True
    assert get(c, token, p)['refund_status'] == 'REFUNDED'


def test_lost_refund_answer_never_refunds_twice(app, sent_otps, rzp, provider):  # noqa: F811
    from portal import db
    from portal.helpers import settlement
    from portal.models.platform import Refunds
    c, token = onboarded(app, sent_otps)
    p = _paid(c, token, rzp)
    rzp.lose_refund_answer = True
    r = settlement.start_refund(row(p), 500, 'Test')
    db.session.commit()
    assert r.status == 'FAILED' and len(rzp.refunds) == 1              # Razorpay did make it; we never heard
    settlement.retry_refund(r)
    db.session.commit()
    assert len(rzp.refunds) == 1 and Refunds.query.one().status == 'SUCCESS' and row(p).refund_status == 'PARTIAL'
    post = next(x for x in rzp.calls if x[1].endswith('/refund'))
    assert post[3]['X-Refund-Idempotency'] == r.refund_id and post[2]['amount'] == 50000


def test_failed_refund_can_be_retried(app, sent_otps, rzp, provider):  # noqa: F811
    from portal import db
    from portal.helpers import settlement
    c, token = onboarded(app, sent_otps)
    p = _paid(c, token, rzp)
    rzp.refund_status = 'failed'
    r = settlement.start_refund(row(p), row(p).total, 'Test')
    db.session.commit()
    assert r.status == 'FAILED'
    rzp.refund_status = 'pending'
    settlement.retry_refund(r)
    db.session.commit()
    assert r.status == 'PENDING' and len(rzp.refunds) == 2
    rzp.refunds[r.provider_ref]['status'] = 'processed'
    settlement.check_refund(r)
    db.session.commit()
    assert row(p).refund_status == 'REFUNDED'


# ── reconciliation, and living next to Cashfree ─────────────────────────────

def test_reconciliation_finds_a_payment_nobody_reported(app, sent_otps, rzp, provider):  # noqa: F811
    from portal import db
    from portal.helpers.reconcile import run
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    rzp.pay(co['order_id'])
    row(p).created_at -= timedelta(minutes=6)
    db.session.commit()
    assert run().errors == 0 and row(p).status == 'SUCCESS' and len(provider.paid) == 1


def test_reconciliation_finds_a_payment_made_after_the_window_was_closed(app, sent_otps, rzp, provider):  # noqa: F811
    from portal import db
    from portal.helpers.reconcile import run
    c, token = onboarded(app, sent_otps)
    p, co = start(c, token)
    cancel(c, token, p)
    assert row(p).status == 'CANCELLED'
    rzp.pay(co['order_id'])                                            # approved on the phone after closing, no webhook
    row(p).created_at -= timedelta(minutes=6)
    db.session.commit()
    assert run().errors == 0 and row(p).status == 'SUCCESS' and len(provider.paid) == 1
    old = start_other(c, token)[0]                                     # cancelled long ago: no longer asked about
    cancel(c, token, old)
    row(old).created_at -= timedelta(hours=4)
    db.session.commit()
    before = len(rzp.calls)
    run()
    assert not any(row(old).provider_order_id in x[1] for x in rzp.calls[before:])


def test_each_payment_stays_with_its_own_gateway(app, sent_otps, rzp, cashfree, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    app.config['PAYMENT_GATEWAY'] = 'cashfree'
    old = _ok(_elec_session(c, token, pay_from='BANK'), 201)
    assert old['checkout']['provider'] == 'CASHFREE' and old['checkout']['payment_session_id']
    app.config['PAYMENT_GATEWAY'] = 'razorpay'                          # switched while that one is open
    cashfree.pay(old['checkout']['order_id'], group='upi')
    before = len(rzp.calls)
    v = _ok(verify(c, token, old['checkout']['order_id']))['payment']
    assert (v['state'], v['provider']) == ('PAID', 'CASHFREE') and len(rzp.calls) == before
    _, co = start_other(c, token)
    assert co['provider'] == 'RAZORPAY' and co['order_id'] not in cashfree.orders
    # A Razorpay-signed event cannot touch a Cashfree payment, even with its order id.
    cf_order = old['checkout']['order_id']
    _ok(hook(c, 'payment.failed', payment={'id': 'pay_x', 'order_id': cf_order, 'status': 'failed', 'amount': 145000}))
    assert row(old['payment']).status == 'SUCCESS' and not any(cf_order in x[1] for x in rzp.calls)


# ── the test-mode biller ────────────────────────────────────────────────────

def test_sandbox_biller_runs_the_whole_journey(app, sent_otps, rzp):
    from portal import db
    c, token = onboarded(app, sent_otps)
    app.config['BILLPAY_PROVIDER'] = 'sandbox'                          # the rzp fixture puts every setting back
    cats = [x for g in _ok(c.get('/v1/bills/catalogue', headers=auth(token)))['groups'] for x in g['categories']]
    assert all(x['live'] for x in cats)

    def pay(amount, account):
        body = {**ELEC, 'details': {**ELEC['details'], 'account': account}}
        f = _ok(c.post('/v1/bills/fetch', json=body, headers=auth(token)))
        assert f['bill']['customer_name'] == 'TEST BILL' and f['bill']['due_date'] is None
        r = _ok(_session(c, token, body, amount=amount, bill_token=f['bill_token'], pay_from='BANK'), 201)
        o = r['checkout']['order_id']
        return verify(c, token, o, rzp.pay(o)).json()['response']['payment']
    ok = pay('500', '1234567890')
    assert ok['state'] == 'PAID' and ok['fulfilment_ref'].startswith('TEST-') and ok['provider_mode'] == 'test'
    declined = pay('500.11', '1234567891')
    assert (declined['state'], declined['refund_status']) == ('FAILED', 'REFUNDED')
    slow = pay('500.22', '1234567892')
    assert slow['state'] == 'PROCESSING'
    row(slow).completed_at -= timedelta(minutes=2)
    db.session.commit()
    assert get(c, token, slow)['state'] == 'PAID'
    # Never with live keys, never in production.
    app.config.update(PAYMENT_MODE='live', RAZORPAY_KEY_ID='rzp_live_x')
    assert _session(c, token, ELEC, amount='500').json()['response']['code'] == 'BILLPAY_NOT_CONFIGURED'
    app.config.update(PAYMENT_MODE='test', RAZORPAY_KEY_ID=KEY, APP_ENV='PROD')
    assert _session(c, token, ELEC, amount='500').json()['response']['code'] == 'BILLPAY_NOT_CONFIGURED'


def test_sandbox_card_bill_fetch_keeps_the_linked_cards_real_bill(app, sent_otps, rzp):
    from portal.models.card_bills import CardBills
    c, token = onboarded(app, sent_otps)
    app.config['BILLPAY_PROVIDER'] = 'sandbox'
    _ok(c.post('/v1/bills/fetch', headers=auth(token), json={
        'category': 'CREDIT_CARD', 'biller': 'CREDIT_CARD:HDFC', 'details': {'card_last4': '4321', 'registered_mobile': '9876543210'}}))
    assert CardBills.query.count() == 0
