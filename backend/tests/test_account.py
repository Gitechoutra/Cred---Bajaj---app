"""Forgot password and account deletion."""

from datetime import timedelta

from tests.conftest import H, PASSWORD, auth, idem, link_loan, onboarded, register, use_fake_lender

EMAIL = 'asha@example.com'
NEW = 'BrandNew456'


def _forgot(c, email=EMAIL):
    return c.post('/v1/authentication/password/forgot', json={'email': email})


def _reset(c, reset_id, otp, password=NEW, confirm=None):
    return c.post('/v1/authentication/password/reset', json={
        'reset_id': reset_id, 'otp': otp, 'password': password, 'confirm_password': confirm or password})


def _login(c, password, email=EMAIL):
    return c.post('/v1/authentication/login', json={'email': email, 'password': password})


def _row(reset_id):
    from portal.models.password_resets import PasswordResets
    return PasswordResets.query.filter_by(public_id=reset_id).one()


# ── Forgot password ─────────────────────────────────────────────────────────

def test_forgot_password_end_to_end(app, sent_otps):
    c, token = register(app, sent_otps)
    r = _forgot(app.test_client())
    body = r.json()['response']
    assert r.status_code == 200 and body['code_length'] == 6 and body['email'] == 'as•••@example.com'
    code = sent_otps['reset:' + EMAIL]
    assert code not in r.text and len(code) == 6
    assert code not in _row(body['reset_id']).otp_hash                      # stored only as an HMAC

    r = _reset(app.test_client(), body['reset_id'], code)
    assert r.status_code == 200, r.json()
    assert _login(app.test_client(), PASSWORD).status_code == 401           # old password no longer works
    assert _login(app.test_client(), NEW).status_code == 200
    r = c.get('/v1/authentication/me', headers=auth(token))                 # every device signed out
    assert r.status_code == 401 and r.json()['response']['code'] == 'SESSION_ENDED'
    assert _reset(app.test_client(), body['reset_id'], code).json()['response']['code'] == 'RESET_INVALID'   # single use


def test_unknown_email_gets_the_same_answer_and_no_email(app, sent_otps):
    register(app, sent_otps)
    known, unknown = _forgot(app.test_client()), _forgot(app.test_client(), 'nobody@example.com')
    assert known.status_code == unknown.status_code == 200
    k, u = known.json()['response'], unknown.json()['response']
    assert set(k) == set(u) and k['message'] == u['message'] and len(u['reset_id']) == 32
    assert sent_otps.get('reset_sends') == [EMAIL]
    assert _reset(app.test_client(), u['reset_id'], '123456').json()['response']['code'] == 'RESET_INVALID'


def test_staff_accounts_cannot_use_customer_reset(app, sent_otps):
    r = _forgot(app.test_client(), 'admin@test.local')
    assert r.status_code == 200 and 'reset_sends' not in sent_otps


def test_wrong_codes_are_limited(app, sent_otps):
    register(app, sent_otps)
    rid = _forgot(app.test_client()).json()['response']['reset_id']
    real = sent_otps['reset:' + EMAIL]
    wrong = '000000' if real != '000000' else '111111'
    for left in (4, 3, 2, 1):
        r = _reset(app.test_client(), rid, wrong).json()['response']
        assert r['code'] == 'OTP_INVALID' and r['attempts_remaining'] == left
    assert _reset(app.test_client(), rid, wrong).json()['response']['code'] == 'OTP_ATTEMPTS_EXCEEDED'
    assert _reset(app.test_client(), rid, real).json()['response']['code'] == 'OTP_ATTEMPTS_EXCEEDED'
    assert _login(app.test_client(), PASSWORD).status_code == 200            # password untouched


def test_expired_code_and_resend(app, sent_otps):
    from portal import db
    register(app, sent_otps)
    c = app.test_client()
    rid = _forgot(c).json()['response']['reset_id']
    old = sent_otps['reset:' + EMAIL]
    r = c.post('/v1/authentication/password/resend', json={'reset_id': rid})
    assert r.status_code == 429 and r.json()['response']['code'] == 'OTP_COOLDOWN'
    row = _row(rid)
    row.last_sent_at -= timedelta(seconds=61)
    row.expires_at -= timedelta(minutes=11)
    db.session.commit()
    assert _reset(c, rid, old).json()['response']['code'] == 'OTP_EXPIRED'
    assert c.post('/v1/authentication/password/resend', json={'reset_id': rid}).status_code == 200
    assert _reset(c, rid, sent_otps['reset:' + EMAIL]).status_code == 200


def test_new_request_voids_the_previous_code(app, sent_otps):
    register(app, sent_otps)
    first = _forgot(app.test_client()).json()['response']['reset_id']
    old = sent_otps['reset:' + EMAIL]
    second = _forgot(app.test_client()).json()['response']['reset_id']
    assert _reset(app.test_client(), first, old).json()['response']['code'] == 'RESET_INVALID'
    assert _reset(app.test_client(), second, sent_otps['reset:' + EMAIL]).status_code == 200


def test_new_password_is_validated(app, sent_otps):
    register(app, sent_otps)
    rid = _forgot(app.test_client()).json()['response']['reset_id']
    code = sent_otps['reset:' + EMAIL]
    assert 'password' in _reset(app.test_client(), rid, code, password='short').json()['response']['errors']
    assert 'confirm_password' in _reset(app.test_client(), rid, code, confirm='Other1234').json()['response']['errors']
    r = _reset(app.test_client(), rid, code, password=PASSWORD).json()['response']
    assert r['errors']['password'] == 'Choose a password different from your current one.'


def test_reset_also_verifies_an_unverified_email(app, sent_otps):
    from tests.conftest import sign_up
    sign_up(app.test_client())                                               # never verified
    rid = _forgot(app.test_client()).json()['response']['reset_id']
    assert _reset(app.test_client(), rid, sent_otps['reset:' + EMAIL]).status_code == 200
    assert _login(app.test_client(), NEW).status_code == 200                 # no sign-up code needed now


def test_hourly_limit_sends_nothing_more(app, sent_otps):
    register(app, sent_otps)
    app.config['PASSWORD_RESET_MAX_PER_HOUR'] = 2
    try:
        for _ in range(3):
            assert _forgot(app.test_client()).status_code == 200
        assert sent_otps['reset_sends'] == [EMAIL, EMAIL]
    finally:
        app.config['PASSWORD_RESET_MAX_PER_HOUR'] = 5


# ── Account deletion ────────────────────────────────────────────────────────

def _delete(c, token, password=PASSWORD, confirm='DELETE'):
    return c.post('/v1/authentication/account/delete', json={'password': password, 'confirm': confirm},
                  headers=auth(token))


def test_delete_account_erases_personal_data(app, sent_otps):
    from portal.models.linked_cards import LinkedCards
    from portal.models.users import Users
    c, token = onboarded(app, sent_otps)
    assert _delete(c, token, confirm='delete').json()['response']['errors'] == {'confirm': 'Type DELETE to confirm.'}
    assert 'password' in _delete(c, token, password='Wrong1234').json()['response']['errors']

    r = _delete(c, token)
    cookie = r.headers.get('set-cookie') or ''
    assert r.status_code == 200 and 'le_refresh=' in cookie and 'Max-Age=0' in cookie    # cookie cleared
    u = Users.query.filter_by(role='USER').one()
    assert u.status == 'DELETED' and u.deleted_at is not None
    assert (u.email, u.mobile_number, u.full_name, u.password_hash, u.mpin_hash) == (None,) * 5
    assert {c_.status for c_ in LinkedCards.query.all()} == {'REMOVED'}
    assert c.get('/v1/authentication/me', headers=auth(token)).status_code == 401
    assert _login(app.test_client(), PASSWORD).status_code == 401
    # The email and mobile can be used for a new account.
    from tests.conftest import sign_up
    assert sign_up(app.test_client()).status_code == 201


def test_delete_keeps_payment_records(app, sent_otps, monkeypatch):
    from portal.models.loan_payments import LoanPayments
    from tests.test_payments import FakeCashfree
    fake = FakeCashfree()
    for name in ('create_order', 'fetch_order', 'fetch_order_payments'):
        monkeypatch.setattr(f'portal.helpers.cashfree.{name}', getattr(fake, name))
    use_fake_lender(app)
    c, token = onboarded(app, sent_otps)
    loan = link_loan(c, token)
    s = c.post('/v1/payments/session', json={'loan_id': loan['loan_id'], 'amount': '100.00', 'idempotency_key': idem()},
               headers=auth(token)).json()['response']
    r = _delete(c, token)
    assert r.status_code == 409 and r.json()['response']['code'] == 'PAYMENT_IN_PROGRESS'
    fake.pay(s['checkout']['order_id'])
    c.post('/v1/payments/verify', json={'order_id': s['checkout']['order_id']}, headers=auth(token))
    assert _delete(c, token).status_code == 200
    p = LoanPayments.query.one()
    assert p.status == 'SUCCESS' and p.receipt_number == s['checkout']['order_id']    # kept for the law


def test_deleted_account_cannot_be_reactivated_by_admin(app, sent_otps):
    from portal.models.users import Users
    c, token = register(app, sent_otps)
    _delete(c, token)
    uid = Users.query.filter_by(role='USER').one().public_id
    a = app.test_client()
    t = a.post('/v1/admin/auth/login', json={'email': 'admin@test.local', 'password': 'AdminPass123'}).json()['response']['access_token']
    r = a.patch(f'/v1/admin/users/{uid}/status', json={'status': 'ACTIVE'}, headers=auth(t))
    assert r.status_code == 409 and r.json()['response']['code'] == 'ACCOUNT_DELETED'


def test_staff_cannot_use_customer_delete(app, sent_otps):
    a = app.test_client()
    t = a.post('/v1/admin/auth/login', json={'email': 'admin@test.local', 'password': 'AdminPass123'}).json()['response']['access_token']
    assert _delete(a, t, password='AdminPass123').status_code == 403
