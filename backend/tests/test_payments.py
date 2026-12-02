"""EMI payments with an in-process fake of the Cashfree PG REST API (no network)."""

import base64
import hashlib
import hmac
import json
from decimal import Decimal

import pytest

from tests.conftest import auth, idem, link_loan, onboarded, use_fake_lender

SECRET = 'test_cashfree_secret'


def ready(app, sent_otps):
    """Onboarded user with one loan from the test-only fake lender."""
    use_fake_lender(app)
    c, token = onboarded(app, sent_otps)
    return c, token, link_loan(c, token)


class FakeCashfree:
    """Stands in for helpers.cashfree's HTTP calls; mirrors the documented entities."""

    def __init__(self):
        self.orders, self.payments, self.calls, self.n = {}, {}, [], 0

    def create_order(self, *, order_id, amount, customer_id, phone, email, name, note, tags, idempotency_key):
        self.calls.append({'order_id': order_id, 'phone': phone, 'customer_id': customer_id,
                           'idempotency_key': idempotency_key, 'amount': amount})
        self.orders[order_id] = {'order_id': order_id, 'cf_order_id': str(1000 + len(self.orders)),
                                 'order_amount': float(amount), 'order_currency': 'INR', 'order_status': 'ACTIVE',
                                 'payment_session_id': f'session_{order_id}'}
        return dict(self.orders[order_id])

    def fetch_order(self, order_id):
        return dict(self.orders[order_id])

    def fetch_order_payments(self, order_id):
        return [dict(p) for p in self.payments.values() if p['order_id'] == order_id]

    def pay(self, order_id, status='SUCCESS', group='credit_card', amount=None):
        """What happens inside Cashfree checkout."""
        self.n += 1
        pid = str(5000000 + self.n)
        o = self.orders[order_id]
        self.payments[pid] = {
            'cf_payment_id': pid, 'order_id': order_id, 'payment_status': status,
            'payment_amount': amount if amount is not None else o['order_amount'], 'payment_currency': 'INR',
            'payment_group': group, 'payment_message': 'Declined by bank' if status == 'FAILED' else 'ok',
            'payment_time': f'2026-12-02T10:00:{self.n:02d}+05:30',
        }
        if status == 'SUCCESS':
            o['order_status'] = 'PAID'
        return pid


@pytest.fixture
def cashfree(monkeypatch):
    fake = FakeCashfree()
    for name in ('create_order', 'fetch_order', 'fetch_order_payments'):
        monkeypatch.setattr(f'portal.helpers.cashfree.{name}', getattr(fake, name))
    return fake


def _session(c, token, loan, amount='15240.00', key=None):
    return c.post('/v1/payments/session', json={'loan_id': loan['loan_id'], 'amount': amount,
                                                'idempotency_key': key or idem()}, headers=auth(token))


def _verify(c, token, order_id):
    return c.post('/v1/payments/verify', json={'order_id': order_id}, headers=auth(token))


def _webhook(c, payload, timestamp='1764660000000', secret=SECRET, signature=None):
    raw = json.dumps(payload).encode()
    sig = signature or base64.b64encode(hmac.new(secret.encode(), timestamp.encode() + raw, hashlib.sha256).digest()).decode()
    return c.post('/v1/payments/webhook', content=raw, headers={
        'Content-Type': 'application/json', 'x-webhook-timestamp': timestamp, 'x-webhook-signature': sig})


def _event(cashfree, pid, kind='PAYMENT_SUCCESS_WEBHOOK'):
    p = dict(cashfree.payments[pid])
    order_id = p.pop('order_id')
    return {'type': kind, 'event_time': '2026-12-02T10:01:00+05:30',
            'data': {'order': {'order_id': order_id, 'order_amount': p['payment_amount'], 'order_currency': 'INR'},
                     'payment': p}}


# ── Quote / validation ──────────────────────────────────────────────────────

def test_quote_shows_fee_and_total(app, sent_otps):
    c, token, loan = ready(app, sent_otps)
    app.config['PAYMENT_CONVENIENCE_FEE_INR'] = '5.00'
    try:
        q = c.post('/v1/payments/quote', json={'loan_id': loan['loan_id'], 'amount': '100'}, headers=auth(token))
        body = q.json()['response']
        assert (body['amount'], body['fee'], body['total']) == ('100.00', '5.00', '105.00')
    finally:
        app.config['PAYMENT_CONVENIENCE_FEE_INR'] = '0.00'


def test_amount_validation(app, sent_otps):
    c, token, loan = ready(app, sent_otps)
    for bad in ('0', '-5', '1e5', '10.123', '999999999'):
        r = c.post('/v1/payments/quote', json={'loan_id': loan['loan_id'], 'amount': bad}, headers=auth(token))
        assert r.status_code == 400, bad


def test_config_never_exposes_the_secret(app, sent_otps):
    c, token, _ = ready(app, sent_otps)
    body = c.get('/v1/payments/config', headers=auth(token)).json()['response']
    assert body['provider'] == 'CASHFREE' and body['mode'] == 'test' and body['environment'] == 'sandbox'
    assert SECRET not in json.dumps(body) and 'TEST_APP_ID' not in json.dumps(body)


# ── Session → checkout → verify ─────────────────────────────────────────────

def test_full_payment_flow_success(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    r = _session(c, token, loan)
    assert r.status_code == 201, r.json()
    s = r.json()['response']
    co = s['checkout']
    assert s['payment']['status'] == 'CREATED' and co['provider'] == 'CASHFREE' and co['environment'] == 'sandbox'
    assert co['amount'] == '15240.00' and co['payment_session_id'] == f"session_{co['order_id']}"
    assert co['order_id'] == s['payment']['receipt_number'] and co['order_id'].startswith('LE')
    assert SECRET not in json.dumps(s)
    call = cashfree.calls[0]
    assert call['phone'] == '9876543210' and call['amount'] == Decimal('15240.00')
    assert len(call['idempotency_key']) == 36                            # a UUID, as Cashfree requires

    pid = cashfree.pay(co['order_id'])
    r = _verify(c, token, co['order_id'])
    p = r.json()['response']['payment']
    assert r.status_code == 200 and p['status'] == 'SUCCESS' and p['provider_payment_id'] == pid
    assert p['payment_method'] == 'credit_card' and p['settlement_status'] == 'NOT_CONFIGURED'
    assert p['verified_via'] == 'API_FETCH' and p['provider'] == 'CASHFREE'

    hist = c.get('/v1/payments', headers=auth(token)).json()['response']
    assert hist['total'] == 1 and hist['payments'][0]['receipt_number'] == co['order_id']
    l2 = next(l for l in c.get('/v1/loans', headers=auth(token)).json()['response']['loans'] if l['loan_id'] == loan['loan_id'])
    assert l2['paid_in_app_since_update'] == '15240.00' and l2['payable_balance'] == '297210.75'


def test_verify_before_paying_changes_nothing(app, sent_otps, cashfree):
    """The browser saying "done" proves nothing: without a payment at Cashfree it stays open."""
    c, token, loan = ready(app, sent_otps)
    oid = _session(c, token, loan).json()['response']['checkout']['order_id']
    r = _verify(c, token, oid)
    assert r.status_code == 202 and r.json()['response']['payment']['status'] == 'CREATED'


def test_failed_payment_reported(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    oid = _session(c, token, loan).json()['response']['checkout']['order_id']
    cashfree.pay(oid, status='FAILED')
    p = _verify(c, token, oid).json()['response']['payment']
    assert p['status'] == 'FAILED' and p['failure_reason'] == 'Declined by bank'


def test_retry_after_failure_in_the_same_checkout_succeeds(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    oid = _session(c, token, loan).json()['response']['checkout']['order_id']
    cashfree.pay(oid, status='FAILED')
    ok_pid = cashfree.pay(oid, status='SUCCESS')
    p = _verify(c, token, oid).json()['response']['payment']
    assert p['status'] == 'SUCCESS' and p['provider_payment_id'] == ok_pid and p['failure_reason'] is None


def test_pending_payment_stays_open_and_blocks_another(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    oid = _session(c, token, loan).json()['response']['checkout']['order_id']
    cashfree.pay(oid, status='PENDING')
    assert _verify(c, token, oid).json()['response']['payment']['status'] == 'PENDING'
    assert _session(c, token, loan, amount='100.00').json()['response']['code'] == 'PAYMENT_IN_PROGRESS'


def test_tampered_amount_rejected(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    oid = _session(c, token, loan).json()['response']['checkout']['order_id']
    cashfree.pay(oid, amount=1.00)               # gateway says ₹1 was paid for a ₹15,240 order
    r = _verify(c, token, oid)
    assert r.json()['response']['code'] == 'PAYMENT_MISMATCH'
    from portal.models.loan_payments import LoanPayments
    assert LoanPayments.query.one().status == 'CREATED'


def test_cannot_verify_another_users_order(app, sent_otps, cashfree):
    c1, t1, loan = ready(app, sent_otps)
    oid = _session(c1, t1, loan).json()['response']['checkout']['order_id']
    cashfree.pay(oid)
    from tests.conftest import register
    c2, t2 = register(app, sent_otps, mobile='9123456780', email='b@example.com')
    assert _verify(c2, t2, oid).status_code == 404


# ── Idempotency / one open payment per loan / cancel ────────────────────────

def test_idempotent_session_and_conflict(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    key = idem()
    a = _session(c, token, loan, key=key).json()['response']
    b = _session(c, token, loan, key=key).json()['response']
    assert a['payment']['payment_id'] == b['payment']['payment_id'] and len(cashfree.orders) == 1
    assert b['checkout']['payment_session_id'] == a['checkout']['payment_session_id']    # resumable
    assert _session(c, token, loan, amount='100.00', key=key).json()['response']['code'] == 'IDEMPOTENCY_CONFLICT'


def test_no_second_payment_while_one_is_open(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    first = _session(c, token, loan).json()['response']
    r = _session(c, token, loan, amount='100.00')
    assert r.status_code == 409 and r.json()['response']['code'] == 'PAYMENT_IN_PROGRESS'
    pid = first['payment']['payment_id']
    assert c.post(f'/v1/payments/{pid}/cancel', headers=auth(token)).json()['response']['payment']['status'] == 'CANCELLED'
    assert _session(c, token, loan, amount='100.00').status_code == 201


def test_closing_checkout_after_user_dropped_cancels(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    s = _session(c, token, loan).json()['response']
    cashfree.pay(s['checkout']['order_id'], status='USER_DROPPED')       # no money moved
    r = c.post(f"/v1/payments/{s['payment']['payment_id']}/cancel", headers=auth(token))
    assert r.json()['response']['payment']['status'] == 'CANCELLED'


def test_cancel_does_not_hide_a_real_attempt(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    s = _session(c, token, loan).json()['response']
    cashfree.pay(s['checkout']['order_id'], status='PENDING')
    r = c.post(f"/v1/payments/{s['payment']['payment_id']}/cancel", headers=auth(token))
    assert r.json()['response']['payment']['status'] == 'PENDING'
    assert _session(c, token, loan, amount='100.00').json()['response']['code'] == 'PAYMENT_IN_PROGRESS'


def test_cancel_reports_a_success_that_already_happened(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    s = _session(c, token, loan).json()['response']
    cashfree.pay(s['checkout']['order_id'])
    r = c.post(f"/v1/payments/{s['payment']['payment_id']}/cancel", headers=auth(token))
    assert r.json()['response']['payment']['status'] == 'SUCCESS'


def test_open_payment_is_reconciled_on_read(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    s = _session(c, token, loan).json()['response']
    cashfree.pay(s['checkout']['order_id'])
    p = c.get(f"/v1/payments/{s['payment']['payment_id']}", headers=auth(token)).json()['response']['payment']
    assert p['status'] == 'SUCCESS' and p['verified_via'] == 'RECONCILE'


# ── Webhook ─────────────────────────────────────────────────────────────────

def test_webhook_requires_a_valid_signature(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    oid = _session(c, token, loan).json()['response']['checkout']['order_id']
    event = _event(cashfree, cashfree.pay(oid))
    assert _webhook(c, event, signature='bad').status_code == 401
    assert _webhook(c, event, secret='wrong-secret').status_code == 401
    raw = json.dumps(event).encode()
    r = c.post('/v1/payments/webhook', content=raw, headers={'Content-Type': 'application/json'})
    assert r.status_code == 401                                          # no headers at all
    from portal.models.loan_payments import LoanPayments
    assert LoanPayments.query.one().status == 'CREATED'


def test_signed_webhook_applies_success(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    s = _session(c, token, loan).json()['response']
    event = _event(cashfree, cashfree.pay(s['checkout']['order_id']))
    r = _webhook(c, event)
    assert r.status_code == 200 and r.json()['response'] == {'received': True}
    p = c.get(f"/v1/payments/{s['payment']['payment_id']}", headers=auth(token)).json()['response']['payment']
    assert p['status'] == 'SUCCESS' and p['verified_via'] == 'WEBHOOK'
    assert _webhook(c, event).status_code == 200                         # redelivery is harmless


def test_signed_webhook_with_wrong_amount_is_ignored(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    oid = _session(c, token, loan).json()['response']['checkout']['order_id']
    event = _event(cashfree, cashfree.pay(oid))
    event['data']['payment']['payment_amount'] = 1.0
    assert _webhook(c, event).status_code == 200
    from portal.models.loan_payments import LoanPayments
    assert LoanPayments.query.one().status == 'CREATED'


def test_failed_webhook_then_alert(app, sent_otps, cashfree, monkeypatch):
    mails = []
    monkeypatch.setattr('portal.helpers.notify.send_email', lambda to, subject, body: mails.append(subject) or True)
    c, token, loan = ready(app, sent_otps)
    oid = _session(c, token, loan).json()['response']['checkout']['order_id']
    _webhook(c, _event(cashfree, cashfree.pay(oid, status='FAILED'), 'PAYMENT_FAILED_WEBHOOK'))
    from portal.models.loan_payments import LoanPayments
    assert LoanPayments.query.one().status == 'FAILED' and mails == ['LendEase: Payment failed']


def test_signature_matches_cashfree_algorithm():
    """Base64(HMAC-SHA256(secret, timestamp + raw body)) — computed independently of the helper."""
    from portal.helpers.cashfree import verify_webhook_signature
    raw, ts = b'{"type":"PAYMENT_SUCCESS_WEBHOOK","data":{"payment":{"payment_amount":170.00}}}', '1700000000000'
    sig = base64.b64encode(hmac.new(SECRET.encode(), ts.encode() + raw, hashlib.sha256).digest()).decode()
    assert verify_webhook_signature(raw, ts, sig) is True
    assert verify_webhook_signature(raw.replace(b'170.00', b'170'), ts, sig) is False   # raw body matters
    assert verify_webhook_signature(raw, '1700000000001', sig) is False


# ── Configuration / cards / misc ────────────────────────────────────────────

def test_payments_not_configured(app, sent_otps):
    c, token, loan = ready(app, sent_otps)
    app.config['CASHFREE_APP_ID'] = ''
    try:
        r = _session(c, token, loan)
        assert r.status_code == 503 and r.json()['response']['code'] == 'PAYMENT_NOT_CONFIGURED'
    finally:
        app.config['CASHFREE_APP_ID'] = 'TEST_APP_ID'


def test_production_blocked_without_settlement_partner(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    app.config['CASHFREE_ENV'] = 'production'
    try:
        r = _session(c, token, loan)
        assert r.status_code == 503 and 'settlement' in r.json()['response']['message']
        app.config['LOAN_SETTLEMENT_PROVIDER'] = 'partner'
        r = _session(c, token, loan)
        assert r.status_code == 201 and r.json()['response']['checkout']['environment'] == 'production'
        assert r.json()['response']['payment']['provider_mode'] == 'live'
    finally:
        app.config['CASHFREE_ENV'], app.config['LOAN_SETTLEMENT_PROVIDER'] = 'sandbox', ''


def test_provider_error_creates_nothing(app, sent_otps, monkeypatch):
    from portal.helpers import cashfree as cf

    def boom(**kw):
        raise cf.CashfreeError('Payment provider unreachable. Please try again.')
    monkeypatch.setattr('portal.helpers.cashfree.create_order', boom)
    c, token, loan = ready(app, sent_otps)
    r = _session(c, token, loan)
    assert r.status_code == 502 and r.json()['response']['code'] == 'PAYMENT_PROVIDER_ERROR'
    from portal.models.loan_payments import LoanPayments
    assert LoanPayments.query.count() == 0


def test_other_users_payment_is_invisible(app, sent_otps, cashfree):
    c1, t1, loan = ready(app, sent_otps)
    s = _session(c1, t1, loan).json()['response']
    from tests.conftest import register
    c2, t2 = register(app, sent_otps, mobile='9123456780', email='b@example.com')
    assert c2.get(f"/v1/payments/{s['payment']['payment_id']}", headers=auth(t2)).status_code == 404


def test_payment_uses_linked_card(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    s = _session(c, token, loan).json()['response']
    assert s['card']['last4'] == '4321' and s['payment']['card_label'] == 'HDFC card •••• 4321'


def test_payment_rejects_unknown_card(app, sent_otps, cashfree):
    c, token, loan = ready(app, sent_otps)
    r = c.post('/v1/payments/session', json={'loan_id': loan['loan_id'], 'amount': '100.00', 'card_id': 'nope',
                                             'idempotency_key': idem()}, headers=auth(token))
    assert r.status_code == 400 and 'card_id' in r.json()['response']['errors']


def test_otp_loan_payment_without_lender_figures(app, sent_otps, cashfree):
    """A loan verified by OTP has no lender figures: any amount within the configured limits is allowed."""
    from tests.conftest import link_otp_loan, use_otp_lender
    use_otp_lender()
    c, token = onboarded(app, sent_otps)
    loan = link_otp_loan(c, token, sent_otps)
    assert loan['payable_balance'] is None
    r = _session(c, token, loan, amount='5000.00')
    assert r.status_code == 201 and r.json()['response']['payment']['loan_label'].startswith('OTP Lender Loan')


def test_history_status_filter_and_payment_alert(app, sent_otps, cashfree, monkeypatch):
    mails = []
    monkeypatch.setattr('portal.helpers.notify.send_email', lambda to, subject, body: mails.append(subject) or True)
    c, token, loan = ready(app, sent_otps)
    oid = _session(c, token, loan).json()['response']['checkout']['order_id']
    cashfree.pay(oid)
    _verify(c, token, oid)
    assert mails == ['LendEase: Payment successful']
    assert c.get('/v1/payments?status=SUCCESS', headers=auth(token)).json()['response']['total'] == 1
    assert c.get('/v1/payments?status=FAILED', headers=auth(token)).json()['response']['total'] == 0


def test_return_url_carries_the_order_id(app):
    from portal.helpers.cashfree import return_url_for
    assert return_url_for('LE123') == 'http://localhost:3000/dashboard/payment-return?order_id=LE123'
    app.config['CASHFREE_RETURN_URL'] = 'https://app.example.com/pay/return?src=cf'
    try:
        assert return_url_for('LE123') == 'https://app.example.com/pay/return?src=cf&order_id=LE123'
    finally:
        app.config['CASHFREE_RETURN_URL'] = ''


def test_http_client_builds_the_documented_request(app, monkeypatch):
    """The real client (no fakes above it): URL per environment, auth headers, body shape, errors."""
    import requests
    from portal.helpers import cashfree as cf
    sent = {}

    class Resp:
        def __init__(self, status, body):
            self.status_code, self._body = status, body

        def json(self):
            return self._body

    def fake_request(method, url, headers=None, timeout=None, json=None, **kw):
        sent.update(method=method, url=url, headers=headers, body=json)
        return Resp(200, {'order_id': json['order_id'], 'order_amount': json['order_amount'], 'payment_session_id': 's1'})
    monkeypatch.setattr(requests, 'request', fake_request)
    app.config['CASHFREE_NOTIFY_URL'] = 'https://api.example.com/v1/payments/webhook'
    try:
        cf.create_order(order_id='LE1', amount=Decimal('15240.00'), customer_id='abc123', phone='9876543210',
                        email='a@example.com', name='Asha Rao', note='Personal Loan EMI', tags={'k': 'v'},
                        idempotency_key='5f0c2a4e-0000-5000-8000-000000000000')
    finally:
        app.config['CASHFREE_NOTIFY_URL'] = ''
    assert sent['method'] == 'POST' and sent['url'] == 'https://sandbox.cashfree.com/pg/orders'
    h = sent['headers']
    assert h['x-client-id'] == 'TEST_APP_ID' and h['x-client-secret'] == SECRET and h['x-api-version'] == '2025-01-01'
    assert h['x-idempotency-key'] == '5f0c2a4e-0000-5000-8000-000000000000'
    b = sent['body']
    assert b['order_amount'] == 15240.0 and b['order_currency'] == 'INR'
    assert b['customer_details'] == {'customer_id': 'abc123', 'customer_phone': '9876543210',
                                     'customer_email': 'a@example.com', 'customer_name': 'Asha Rao'}
    assert b['order_meta'] == {'return_url': 'http://localhost:3000/dashboard/payment-return?order_id=LE1',
                               'notify_url': 'https://api.example.com/v1/payments/webhook', 'payment_methods': 'cc'}

    app.config['CASHFREE_ENV'] = 'production'
    try:
        monkeypatch.setattr(requests, 'request', lambda *a, **k: Resp(401, {'code': 'request_failed', 'message': 'auth'}))
        with pytest.raises(cf.CashfreeError):
            cf.fetch_order_payments('LE1')
        captured = {}
        monkeypatch.setattr(requests, 'request', lambda m, url, **k: captured.update(url=url) or Resp(200, []))
        assert cf.fetch_order_payments('LE1') == [] and captured['url'] == 'https://api.cashfree.com/pg/orders/LE1/payments'
    finally:
        app.config['CASHFREE_ENV'] = 'sandbox'
