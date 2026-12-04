"""Phase 0 fixes: mobile ownership, optional card step, the unified activity feed, bill reminders
from fetched due dates and masked UPI IDs."""

from datetime import date

from portal.helpers.emi import add_months, today_ist
from tests.conftest import auth, link_card, register, sign_up
from tests.test_bills import ELEC, _fetch, _ok, _session, _verify, cashfree, provider  # noqa: F401  (fixtures)


def _me(c, token):
    return c.get('/v1/authentication/me', headers=auth(token)).json()['response']


def _send(c, token, mobile=None):
    return c.post('/v1/authentication/mobile/send', json={'mobile_number': mobile} if mobile else {}, headers=auth(token))


def _verify_mobile(c, token, otp):
    return c.post('/v1/authentication/mobile/verify', json={'otp': otp}, headers=auth(token))


# ── mobile ownership ────────────────────────────────────────────────────────

def test_new_accounts_start_with_an_unverified_mobile(app, sent_otps):
    c, token = register(app, sent_otps)
    me = _me(c, token)
    assert me['mobile_verified'] is False and me['sms_available'] is True


def test_unverified_number_does_not_block_its_real_owner(app, sent_otps):
    from portal.models.users import Users
    c, token = register(app, sent_otps, mobile='9876543210', email='squatter@example.com')
    c2 = app.test_client()
    r = sign_up(c2, mobile='9876543210', email='owner@example.com')
    assert r.status_code == 201, r.json()
    assert Users.query.filter_by(email='squatter@example.com').first().mobile_number is None


def test_verified_number_cannot_be_registered_again(app, sent_otps):
    c, token = register(app, sent_otps)
    link_card(c, token, sent_otps)                         # card OTP proves the number
    assert _me(c, token)['mobile_verified'] is True
    r = sign_up(app.test_client(), mobile='9876543210', email='someone@example.com')
    assert r.status_code == 409 and r.json()['response']['code'] == 'ACCOUNT_EXISTS'


def test_verify_own_mobile_with_otp(app, sent_otps):
    c, token = register(app, sent_otps)
    r = _ok(_send(c, token), 201)
    assert r['destination'].endswith('3210') and len(r['dev_otp']) == 6
    bad = '000000' if r['dev_otp'] != '000000' else '111111'
    assert _verify_mobile(c, token, bad).json()['response']['code'] == 'OTP_INVALID'
    _ok(_verify_mobile(c, token, r['dev_otp']))
    assert _me(c, token)['mobile_verified'] is True
    assert _ok(_send(c, token))['already_verified'] is True


def test_change_mobile_and_conflicts(app, sent_otps):
    a, ta = register(app, sent_otps, mobile='9876543210', email='a@example.com')
    link_card(a, ta, sent_otps, mobile='9876543210')       # a's number is verified
    b, tb = register(app, sent_otps, mobile='9123456789', email='b@example.com')
    assert _send(b, tb, '9876543210').json()['response']['code'] == 'MOBILE_TAKEN'
    r = _ok(_send(b, tb, '9000011111'), 201)
    _ok(_verify_mobile(b, tb, r['dev_otp']))
    me = _me(b, tb)
    assert me['mobile_number'].endswith('1111') and me['mobile_verified'] is True


def test_card_linking_needs_a_mobile_number(app, sent_otps):
    from portal import db
    from portal.models.users import Users
    c, token = register(app, sent_otps)
    Users.query.update({'mobile_number': None})
    db.session.commit()
    r = c.post('/v1/cards/link/start', json={'provider_code': 'HDFC', 'identifiers': {'last4': '4321'}}, headers=auth(token))
    assert r.json()['response']['code'] == 'MOBILE_REQUIRED'


# ── onboarding without a card ───────────────────────────────────────────────

def test_card_step_can_be_skipped(app, sent_otps):
    c, token = register(app, sent_otps)
    st = _ok(c.get('/v1/onboarding/status', headers=auth(token)))
    assert st['next_step'] == 'card' and st['card_optional'] is True
    st = _ok(c.post('/v1/onboarding/card/skip', headers=auth(token)))
    assert st['steps']['card'] == 'DONE' and st['next_step'] == 'security' and st['card_skipped'] is True
    c.post('/v1/security/mpin', json={'new_mpin': '4826', 'confirm_mpin': '4826'}, headers=auth(token))
    assert _ok(c.get('/v1/onboarding/status', headers=auth(token)))['complete'] is True


def test_card_skip_needs_a_verified_account(app, sent_otps):
    c, token = register(app, sent_otps, verify_email=False)
    assert c.post('/v1/onboarding/card/skip', headers=auth(token)).status_code == 403


# ── activity feed ───────────────────────────────────────────────────────────

def test_activity_feed_merges_every_kind(app, sent_otps, cashfree, provider):  # noqa: F811
    from tests.conftest import onboarded
    c, token = onboarded(app, sent_otps)
    # a paid bill
    f = _ok(_fetch(c, token))
    s = _ok(_session(c, token, ELEC, amount='1450.00', bill_token=f['bill_token']), 201)
    cashfree.pay(s['checkout']['order_id'])
    _ok(_verify(c, token, s['checkout']['order_id']))
    # a payment recorded on a tracked loan
    loan = _ok(c.post('/v1/tracked-loans', json={'category': 'LOAN', 'product_key': 'personal', 'lender_name': 'HDFC Bank',
                                                 'principal': '100000', 'annual_rate': '12', 'tenure_months': 12,
                                                 'first_emi_date': add_months(today_ist(), 1).isoformat()},
                      headers=auth(token)), 201)['loan']
    c.post(f"/v1/tracked-loans/{loan['id']}/payments", json={'kind': 'EMI'}, headers=auth(token))
    # a UPI hand-off
    c.post('/v1/scan/payments', json={'payee_vpa': 'shop@okaxis', 'payee_name': 'Corner Shop', 'amount': '120'}, headers=auth(token))

    feed = _ok(c.get('/v1/activity', headers=auth(token)))
    kinds = {i['kind'] for i in feed['items']}
    assert kinds == {'BILL', 'RECORDED', 'UPI'} and feed['total'] == 3
    bill = next(i for i in feed['items'] if i['kind'] == 'BILL')
    assert bill['status_label'] == 'Paid' and bill['href'].startswith('/dashboard/bill-pay/payments/')
    only = _ok(c.get('/v1/activity?kind=RECORDED', headers=auth(token)))['items']
    assert [i['kind'] for i in only] == ['RECORDED'] and only[0]['amount'] == '8885.00'
    page2 = _ok(c.get('/v1/activity?per_page=2&page=2', headers=auth(token)))
    assert len(page2['items']) == 1 and page2['pages'] == 2


def test_activity_is_private(app, sent_otps):
    c, token = register(app, sent_otps)
    c.post('/v1/scan/payments', json={'payee_vpa': 'shop@okaxis', 'amount': '50'}, headers=auth(token))
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert _ok(c2.get('/v1/activity', headers=auth(t2)))['items'] == []


# ── bills: reminders from fetched due dates, masked UPI IDs ─────────────────

def test_paying_and_saving_keeps_the_fetched_due_date_as_reminder(app, sent_otps, cashfree, provider):  # noqa: F811
    from tests.conftest import onboarded
    c, token = onboarded(app, sent_otps)
    f = _ok(_fetch(c, token))
    due = date.fromisoformat(f['bill']['due_date'])
    s = _ok(_session(c, token, ELEC, amount='1450.00', bill_token=f['bill_token'], save=True), 201)
    saved = _ok(c.get('/v1/bills/saved', headers=auth(token)))['billers'][0]
    assert saved['next_due_date'] == due.isoformat() and saved['frequency'] == 'MONTHLY'
    cashfree.pay(s['checkout']['order_id'])
    _ok(_verify(c, token, s['checkout']['order_id']))
    saved = _ok(c.get('/v1/bills/saved', headers=auth(token)))['billers'][0]
    assert saved['next_due_date'] == add_months(due, 1).isoformat()          # moved to the next cycle


def test_upi_ids_are_masked_in_lists(app, sent_otps):
    c, token = register(app, sent_otps)
    r = _ok(c.post('/v1/bills/saved', json={'category': 'RENT', 'details': {
        'landlord_name': 'R Kumar', 'payee_type': 'UPI', 'payee_upi': 'rkumar@okhdfc',
        'property_address': 'Flat 2, MG Road, Pune', 'due_day': 5}}, headers=auth(token)), 201)['biller']
    assert r['account_label'] == 'R Kumar · UPI rk•••@okhdfc'
