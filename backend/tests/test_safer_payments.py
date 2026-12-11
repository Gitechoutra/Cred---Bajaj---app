"""MPIN before paying, paying from a bank account, confirmed cards, new-device codes, health check."""

import pytest

from tests.conftest import PASSWORD, auth, idem, onboarded, register, verify_signup
from tests.test_bills import (  # noqa: F401  (fixtures)
    ELEC, _elec_session, _fetch, _ok, _session, _verify, cashfree, provider,
)

CC = {'category': 'CREDIT_CARD', 'biller': 'CREDIT_CARD:HDFC',
      'details': {'card_last4': '4321', 'registered_mobile': '9876543210'}}


def _cc_session(c, token, **kw):
    f = _ok(_fetch(c, token, CC))
    return _session(c, token, CC, amount='5000', bill_token=f['bill_token'], **kw)


# ── MPIN ────────────────────────────────────────────────────────────────────

def test_payment_needs_the_mpin(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    r = _elec_session(c, token, mpin='')
    assert r.status_code == 400 and r.json()['response']['code'] == 'MPIN_REQUIRED'
    r = _elec_session(c, token, mpin='1111')
    assert r.status_code == 400 and r.json()['response']['code'] == 'MPIN_INVALID'
    assert r.json()['response']['attempts_remaining'] == 4 and cashfree.orders == {}
    _ok(_elec_session(c, token), 201)
    from portal.models.users import Users
    assert Users.query.filter_by(email='asha@example.com').first().mpin_failed_attempts == 0


def test_too_many_wrong_mpins_sign_out(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    for _ in range(4):
        assert _elec_session(c, token, mpin='1111').status_code == 400
    r = _elec_session(c, token, mpin='1111')
    assert r.status_code == 401 and r.json()['response']['code'] == 'SESSION_ENDED'
    assert c.get('/v1/cards', headers=auth(token)).status_code == 401 and cashfree.orders == {}


def test_replaying_a_payment_key_still_needs_the_mpin(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    key = idem()
    first = _ok(_elec_session(c, token, key=key), 201)
    assert _elec_session(c, token, key=key, mpin='1111').json()['response']['code'] == 'MPIN_INVALID'
    again = _ok(_elec_session(c, token, key=key))
    assert again['payment']['payment_id'] == first['payment']['payment_id'] and len(cashfree.orders) == 1


def test_card_transfer_needs_the_mpin(app, sent_otps):
    from portal.providers.card_transfer import registry
    from tests.test_card_transfers import FakeTransferProvider
    c, token = onboarded(app, sent_otps)
    registry.set_test_provider(FakeTransferProvider())
    try:
        r = c.post('/v1/card-transfers', json={'amount': '500', 'idempotency_key': idem()}, headers=auth(token))
    finally:
        registry.set_test_provider(None)
    assert r.json()['response']['code'] == 'MPIN_REQUIRED'


# ── paying from a bank account ──────────────────────────────────────────────

@pytest.mark.parametrize('group', ['upi', 'net_banking', 'debit_card'])
def test_card_bill_is_paid_from_a_bank_account(app, sent_otps, cashfree, provider, group):
    c, token = onboarded(app, sent_otps)
    s = _ok(_cc_session(c, token), 201)                      # a card_id is sent, but never used for a card bill
    oid = s['checkout']['order_id']
    assert s['payment']['pay_from'] == 'BANK' and s['payment']['card'] is None
    assert cashfree.orders[oid]['methods'] == 'upi,nb,dc'
    cashfree.pay(oid, group=group)
    assert _ok(_verify(c, token, oid))['payment']['state'] == 'PAID' and len(provider.paid) == 1


@pytest.mark.parametrize('group', ['credit_card', 'upi_credit_card', 'pay_later'])
def test_card_bill_paid_by_credit_is_refunded(app, sent_otps, cashfree, provider, group):
    c, token = onboarded(app, sent_otps)
    oid = _ok(_cc_session(c, token), 201)['checkout']['order_id']
    cashfree.pay(oid, group=group)
    p = _ok(_verify(c, token, oid))['payment']
    assert p['state'] == 'FAILED' and p['refund_status'] == 'REQUESTED' and provider.paid == []
    assert 'UPI' in p['fulfilment_message']


def test_any_bill_can_be_paid_from_a_bank_account_without_a_linked_card(app, sent_otps, cashfree, provider):
    from portal import db
    from portal.models.linked_cards import LinkedCards
    c, token = onboarded(app, sent_otps)
    LinkedCards.query.update({'status': 'REMOVED'})
    from portal.models.users import Users, utcnow
    Users.query.update({'card_step_skipped_at': utcnow()})
    db.session.commit()
    oid = _ok(_elec_session(c, token, pay_from='BANK', card_id=''), 201)['checkout']['order_id']
    cashfree.pay(oid, group='upi')
    p = _ok(_verify(c, token, oid))['payment']
    assert p['state'] == 'PAID' and p['pay_label'] == 'UPI, net banking or debit card'


def test_pay_from_is_checked_and_part_of_the_payment_key(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    assert 'pay_from' in _elec_session(c, token, pay_from='CASH').json()['response']['errors']
    key = idem()
    _ok(_elec_session(c, token, key=key), 201)
    assert _elec_session(c, token, key=key, pay_from='BANK').json()['response']['code'] == 'IDEMPOTENCY_CONFLICT'


# ── confirmed cards ─────────────────────────────────────────────────────────

def test_linked_card_is_confirmed_only_by_a_real_payment(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)

    def card():
        return _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]
    assert card()['confirmed'] is False and 'not confirmed' in card()['verification_label']
    oid = _ok(_elec_session(c, token), 201)['checkout']['order_id']
    cashfree.pay(oid, last4='1111')                           # another card proves nothing
    _verify(c, token, oid)
    assert card()['confirmed'] is False
    oid = _ok(_elec_session(c, token), 201)['checkout']['order_id']
    cashfree.pay(oid)
    _verify(c, token, oid)
    assert card()['confirmed'] is True


# ── new devices ─────────────────────────────────────────────────────────────

@pytest.fixture
def device_codes(app, sent_otps, monkeypatch):
    app.config['NEW_DEVICE_CODE_ENABLED'] = True

    def fake(to_email, code, full_name=None):
        sent_otps['device:' + to_email] = code
        return {'success': True, 'provider': 'smtp'}
    monkeypatch.setattr('portal.routes.authentication.routes.send_new_device_code_email', fake)
    return sent_otps


def _login(c):
    return c.post('/v1/authentication/login', json={'email': 'asha@example.com', 'password': PASSWORD})


def test_new_device_needs_a_code_once(app, device_codes):
    c, _ = register(app, device_codes)
    assert _login(c).status_code == 200                      # the device that signed up is already confirmed
    other = app.test_client()
    r = _login(other)
    body = r.json()['response']
    assert r.status_code == 403 and body['code'] == 'NEW_DEVICE' and 'access_token' not in body
    assert other.get('/v1/authentication/session', headers={'X-Requested-With': 'lendease'}).json()['response']['has_session'] is False
    assert verify_signup(other, body['challenge_id'], '000000' if device_codes['device:asha@example.com'] != '000000' else '111111').status_code == 400
    r = verify_signup(other, body['challenge_id'], device_codes['device:asha@example.com'])
    assert r.status_code == 200 and r.json()['response']['access_token']
    assert verify_signup(other, body['challenge_id'], device_codes['device:asha@example.com']).status_code == 400   # once
    assert _login(other).status_code == 200


def test_wrong_password_on_a_new_device_sends_nothing(app, device_codes):
    register(app, device_codes)
    r = app.test_client().post('/v1/authentication/login', json={'email': 'asha@example.com', 'password': 'Wrong1234'})
    assert r.status_code == 401 and 'device:asha@example.com' not in device_codes


def test_one_customers_device_is_not_trusted_for_another(app, device_codes):
    c, _ = register(app, device_codes)
    register(app, device_codes, mobile='9876500000', email='b@example.com')
    r = c.post('/v1/authentication/login', json={'email': 'b@example.com', 'password': PASSWORD})
    assert r.json()['response']['code'] == 'NEW_DEVICE'
    # Both stay confirmed on the shared browser.
    assert verify_signup(c, r.json()['response']['challenge_id'], device_codes['device:b@example.com']).status_code == 200
    assert _login(c).status_code == 200


def test_changing_the_password_forgets_devices(app, device_codes):
    c, token = register(app, device_codes)
    r = c.post('/v1/authentication/password/change', headers=auth(token), json={
        'current_password': PASSWORD, 'new_password': 'Another456', 'confirm_password': 'Another456'})
    assert r.status_code == 200, r.json()
    r = c.post('/v1/authentication/login', json={'email': 'asha@example.com', 'password': 'Another456'})
    assert r.json()['response']['code'] == 'NEW_DEVICE'


# ── health ──────────────────────────────────────────────────────────────────

def test_health(app):
    assert app.test_client().get('/v1/health').json() == {'status': 'ok'}
