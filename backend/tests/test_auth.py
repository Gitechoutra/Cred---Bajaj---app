"""Registration, email + password login with an emailed 5-digit code, sessions, MPIN unlock."""

import logging
from datetime import timedelta

from tests.conftest import H, PASSWORD, auth, login, onboarded, register, sign_up

EMAIL = 'asha@example.com'


def _login(c, email=EMAIL, password=PASSWORD, **extra):
    return c.post('/v1/authentication/login', json={'email': email, 'password': password, **extra})


def _verify(c, challenge_id, otp, **extra):
    return c.post('/v1/authentication/login/verify', json={'challenge_id': challenge_id, 'otp': otp, **extra})


def _resend(c, challenge_id, **extra):
    return c.post('/v1/authentication/login/resend', json={'challenge_id': challenge_id, **extra})


def _wrong(code):
    return '00000' if code != '00000' else '11111'


def _challenge(challenge_id):
    from portal.models.login_challenges import LoginChallenges
    return LoginChallenges.query.filter_by(public_id=challenge_id).one()


def _age(challenge_id, **delta):
    """Move a challenge back in time (expiry / resend cooldown) without waiting."""
    from portal import db
    ch = _challenge(challenge_id)
    ch.last_sent_at -= timedelta(**delta)
    ch.expires_at -= timedelta(**delta)
    db.session.commit()


# ── Registration ────────────────────────────────────────────────────────────

def test_registration_saves_account_without_session(app, sent_otps):
    from portal.models.users import Users
    c = app.test_client()
    r = sign_up(c)
    assert r.status_code == 201
    body = r.json['response']
    assert 'access_token' not in body and body['email'] == EMAIL
    assert 'le_refresh' not in (r.headers.get('Set-Cookie') or '')          # no session from registering
    user = Users.query.filter_by(email=EMAIL).one()
    assert user.password_hash and PASSWORD not in user.password_hash        # salted hash, never the password
    assert user.email_verified_at is None                                   # registration is not email verification
    assert sent_otps['login_sends'] == []                                   # nothing emailed yet


def test_registration_rejects_existing_email_and_mobile(app, sent_otps):
    c = app.test_client()
    assert sign_up(c).status_code == 201
    r = sign_up(c, mobile='9123456780', email='ASHA@example.com')
    assert r.status_code == 409 and r.json['response']['code'] == 'EMAIL_IN_USE'
    r = sign_up(c, email='other@example.com')
    assert r.status_code == 409 and r.json['response']['code'] == 'MOBILE_IN_USE'


def test_registration_validates_every_field(app, sent_otps):
    c = app.test_client()
    r = c.post('/v1/authentication/register', json={'full_name': '', 'mobile_number': '123', 'email': 'nope',
                                                    'password': 'short', 'confirm_password': 'short'})
    errors = r.json['response']['errors']
    assert r.status_code == 400 and {'full_name', 'mobile_number', 'email', 'password'} <= set(errors)
    for bad in ('abcdefgh', '12345678'):
        r = sign_up(c, password=bad)
        assert r.status_code == 400 and 'password' in r.json['response']['errors']
    r = c.post('/v1/authentication/register', json={'full_name': 'Asha Rao', 'mobile_number': '9876543210',
                                                    'email': EMAIL, 'password': PASSWORD, 'confirm_password': 'Other123'})
    assert r.status_code == 400 and 'confirm_password' in r.json['response']['errors']


def test_registration_creates_account_with_profile(app, sent_otps):
    c, token = register(app, sent_otps)
    me = c.get('/v1/authentication/me', headers=auth(token)).json['response']
    assert me['full_name'] == 'Asha Rao'
    assert me['email'] == 'as•••@example.com'          # masked
    assert me['email_verified'] is True                 # verified by the login code
    assert me['onboarding']['steps']['account'] == 'DONE'
    assert me['onboarding']['next_step'] == 'card'


# ── Login: credentials ──────────────────────────────────────────────────────

def test_wrong_password_and_unknown_email_look_the_same(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    wrong_pw = _login(c, password='Wrong1234')
    unknown = _login(c, email='nobody@example.com')
    assert wrong_pw.status_code == unknown.status_code == 401
    assert wrong_pw.json['response'] == unknown.json['response'] == {
        'code': 'INVALID_CREDENTIALS', 'message': 'Incorrect email or password.'}
    assert sent_otps['login_sends'] == []


def test_account_without_password_cannot_log_in(app, sent_otps):
    from portal import db
    from portal.models.users import Users
    c = app.test_client()
    sign_up(c)
    Users.query.filter_by(email=EMAIL).update({'password_hash': None})      # e.g. created before password login
    db.session.commit()
    r = _login(c)
    assert r.status_code == 401 and r.json['response']['code'] == 'INVALID_CREDENTIALS'


def test_correct_password_emails_a_code_and_returns_no_code(app, sent_otps, caplog):
    c = app.test_client()
    sign_up(c)
    with caplog.at_level(logging.DEBUG):
        r = _login(c, email='  Asha@Example.com ')
    body = r.json['response']
    code = sent_otps['login:' + EMAIL]
    assert r.status_code == 200
    assert body['message'] == 'A 5-digit verification code has been sent to your registered email address.'
    assert body['code_length'] == 5 and body['expires_in'] == 300 and body['resend_after'] == 60
    assert len(code) == 5 and code.isdigit()
    assert sent_otps['login_sends'] == [EMAIL]          # only the registered address
    assert code not in r.get_data(as_text=True)         # never in the API response
    assert code not in caplog.text                      # never in the logs
    assert 'access_token' not in body                   # no session before the code


def test_code_is_stored_only_as_a_hash(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    cid = _login(c).json['response']['challenge_id']
    row = _challenge(cid)
    code = sent_otps['login:' + EMAIL]
    assert code not in row.otp_hash and len(row.otp_hash) == 64


# ── Login: code verification ────────────────────────────────────────────────

def test_correct_code_signs_in_and_goes_straight_to_the_app(app, sent_otps):
    c, token = onboarded(app, sent_otps)                # has an MPIN
    c2 = app.test_client()
    body = login(c2, sent_otps)
    assert body['requires_unlock'] is False and body['access_token']
    assert body['user']['full_name'] == 'Asha Rao' and body['user']['onboarding']['complete'] is True
    assert c2.get('/v1/cards', headers=auth(body['access_token'])).status_code == 200


def test_wrong_code_counts_attempts(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    cid = _login(c).json['response']['challenge_id']
    r = _verify(c, cid, _wrong(sent_otps['login:' + EMAIL]))
    assert r.status_code == 400 and r.json['response']['code'] == 'OTP_INVALID'
    assert r.json['response']['attempts_remaining'] == 4


def test_five_wrong_codes_invalidate_the_code(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    cid = _login(c).json['response']['challenge_id']
    real = sent_otps['login:' + EMAIL]
    for _ in range(4):
        assert _verify(c, cid, _wrong(real)).json['response']['code'] == 'OTP_INVALID'
    r = _verify(c, cid, _wrong(real))
    assert r.json['response']['code'] == 'OTP_ATTEMPTS_EXCEEDED' and r.json['response']['attempts_remaining'] == 0
    r = _verify(c, cid, real)                           # the real code is dead too
    assert r.status_code == 400 and r.json['response']['code'] == 'OTP_ATTEMPTS_EXCEEDED'
    _age(cid, seconds=61)
    assert _resend(c, cid).status_code == 200          # a new code works
    assert _verify(c, cid, sent_otps['login:' + EMAIL]).status_code == 200


def test_expired_code_asks_for_a_new_one(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    cid = _login(c).json['response']['challenge_id']
    code = sent_otps['login:' + EMAIL]
    _age(cid, minutes=5, seconds=1)
    r = _verify(c, cid, code)
    assert r.status_code == 400 and r.json['response']['code'] == 'OTP_EXPIRED'
    assert 'Request a new code' in r.json['response']['message']
    assert _resend(c, cid).status_code == 200
    assert _verify(c, cid, sent_otps['login:' + EMAIL]).status_code == 200


def test_code_is_single_use(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    cid = _login(c).json['response']['challenge_id']
    code = sent_otps['login:' + EMAIL]
    assert _verify(c, cid, code).status_code == 200
    r = _verify(app.test_client(), cid, code)
    assert r.status_code == 400 and r.json['response']['code'] == 'LOGIN_RESTART'
    assert _resend(c, cid).json['response']['code'] == 'LOGIN_RESTART'


def test_one_users_code_cannot_sign_in_another(app, sent_otps):
    a, b = app.test_client(), app.test_client()
    sign_up(a)
    sign_up(b, mobile='9123456780', email='ravi@example.com', name='Ravi Kumar')
    cid_a = _login(a).json['response']['challenge_id']
    cid_b = _login(b, email='ravi@example.com').json['response']['challenge_id']
    code_a, code_b = sent_otps['login:' + EMAIL], sent_otps['login:ravi@example.com']
    if code_a != code_b:
        assert _verify(b, cid_b, code_a).json['response']['code'] == 'OTP_INVALID'
    # Even a matching number is bound to its own login attempt: A's code on A's attempt signs in A only.
    body = _verify(a, cid_a, code_a).json['response']
    assert body['user']['full_name'] == 'Asha Rao'
    body = _verify(b, cid_b, code_b).json['response']
    assert body['user']['full_name'] == 'Ravi Kumar'


def test_code_is_bound_to_the_login_attempt_not_just_the_digits(app, sent_otps):
    """The same 5 digits on a different attempt of the same user do not match (HMAC keyed by attempt)."""
    from portal.routes.authentication.routes import _code_hash
    c = app.test_client()
    sign_up(c)
    cid1 = _login(c).json['response']['challenge_id']
    ch1 = _challenge(cid1)
    code = sent_otps['login:' + EMAIL]
    cid2 = _login(c).json['response']['challenge_id']
    assert _code_hash(_challenge(cid2), code) != ch1.otp_hash


def test_new_login_invalidates_the_previous_code(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    cid1 = _login(c).json['response']['challenge_id']
    old = sent_otps['login:' + EMAIL]
    cid2 = _login(c).json['response']['challenge_id']
    assert _verify(c, cid1, old).json['response']['code'] == 'LOGIN_RESTART'
    assert _verify(c, cid2, sent_otps['login:' + EMAIL]).status_code == 200


# ── Resend ──────────────────────────────────────────────────────────────────

def test_resend_needs_60s_and_replaces_the_code(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    cid = _login(c).json['response']['challenge_id']
    old = sent_otps['login:' + EMAIL]
    r = _resend(c, cid)
    assert r.status_code == 429 and r.json['response']['code'] == 'OTP_COOLDOWN'
    assert 0 < r.json['response']['retry_after'] <= 61
    _age(cid, seconds=61)
    r = _resend(c, cid)
    assert r.status_code == 200 and r.json['response']['challenge_id'] == cid
    new = sent_otps['login:' + EMAIL]
    if new != old:
        assert _verify(c, cid, old).json['response']['code'] == 'OTP_INVALID'
    assert _verify(c, cid, new).status_code == 200


def test_resend_only_ever_goes_to_the_registered_email(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    cid = _login(c).json['response']['challenge_id']
    _age(cid, seconds=61)
    assert _resend(c, cid, email='attacker@example.com').status_code == 200
    _age(cid, seconds=61)
    _verify(c, cid, '00000', email='attacker@example.com')
    assert set(sent_otps['login_sends']) == {EMAIL}
    assert 'login:attacker@example.com' not in sent_otps


def test_resend_limit_per_login_attempt(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    cid = _login(c).json['response']['challenge_id']
    for _ in range(4):                                  # 1 send + 4 resends = 5 codes
        _age(cid, seconds=61)
        assert _resend(c, cid).status_code == 200
    _age(cid, seconds=61)
    r = _resend(c, cid)
    assert r.json['response']['code'] == 'LOGIN_RESTART'


def test_hourly_code_limit_per_account(app, sent_otps):
    app.config['LOGIN_OTP_MAX_PER_HOUR'] = 3
    try:
        c = app.test_client()
        sign_up(c)
        for _ in range(3):
            assert _login(c).status_code == 200
        r = _login(c)
        assert r.status_code == 429 and r.json['response']['code'] == 'OTP_LIMIT'
    finally:
        app.config['LOGIN_OTP_MAX_PER_HOUR'] = 10


def test_email_change_ends_a_pending_login(app, sent_otps):
    from portal import db
    from portal.models.users import Users
    c = app.test_client()
    sign_up(c)
    cid = _login(c).json['response']['challenge_id']
    Users.query.filter_by(email=EMAIL).update({'email': 'new@example.com'})
    db.session.commit()
    r = _verify(c, cid, sent_otps['login:' + EMAIL])
    assert r.json['response']['code'] == 'LOGIN_RESTART'


# ── SMTP failure / not configured ───────────────────────────────────────────

def test_smtp_failure_is_reported_and_can_be_retried(app, sent_otps):
    c = app.test_client()
    sign_up(c)
    sent_otps['smtp_down'] = True
    r = _login(c)
    body = r.json['response']
    assert r.status_code == 502 and body['code'] == 'EMAIL_SEND_FAILED' and body['resend_after'] == 0
    assert 'access_token' not in body
    cid = body['challenge_id']
    assert _verify(c, cid, '12345').json['response']['code'] == 'OTP_NOT_SENT'
    sent_otps['smtp_down'] = False
    assert _resend(c, cid).status_code == 200          # no cooldown after a failed send
    assert _verify(c, cid, sent_otps['login:' + EMAIL]).status_code == 200


def test_login_refused_when_email_is_not_configured(app, sent_otps, monkeypatch):
    monkeypatch.setattr('portal.routes.authentication.routes.login_email_configured', lambda: False)
    c = app.test_client()
    sign_up(c)
    r = _login(c)
    assert r.status_code == 503 and r.json['response']['code'] == 'EMAIL_PROVIDER_NOT_CONFIGURED'
    assert _login(c, password='Wrong1234').status_code == 401     # still no hint about the account


def test_smtp_errors_are_caught(app, monkeypatch):
    """The real sender returns False (never raises) when the SMTP server is unreachable."""
    import smtplib
    from portal.helpers import email as email_helper

    class Boom:
        def __init__(self, *a, **k):
            raise smtplib.SMTPConnectError(421, 'down')

    with app.app_context():
        app.config.update(EMAIL_PROVIDER='smtp', SMTP_HOST='smtp.invalid', SMTP_USERNAME='u', SMTP_PASSWORD='p',
                          MAIL_FROM='from@example.com')
        try:
            monkeypatch.setattr(smtplib, 'SMTP', Boom)
            assert email_helper.send_login_code_email('asha@example.com', '12345', 'Asha') is False
        finally:
            app.config.update(EMAIL_PROVIDER='console', SMTP_HOST='', SMTP_USERNAME='', SMTP_PASSWORD='', MAIL_FROM='')


def test_login_email_is_html_with_the_code_and_warning(app, monkeypatch):
    import smtplib
    from portal.helpers import email as email_helper
    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, **k): pass
        def login(self, u, p): pass
        def send_message(self, m): sent.append(m)

    with app.app_context():
        app.config.update(EMAIL_PROVIDER='smtp', SMTP_HOST='smtp.example.com', SMTP_PORT=587, SMTP_USERNAME='u',
                          SMTP_PASSWORD='p', MAIL_FROM='from@example.com', SMTP_FROM_NAME='LendEase')
        try:
            monkeypatch.setattr(smtplib, 'SMTP', FakeSMTP)
            assert email_helper.send_login_code_email('asha@example.com', '04821', 'Asha Rao') is True
        finally:
            app.config.update(EMAIL_PROVIDER='console', SMTP_HOST='', SMTP_USERNAME='', SMTP_PASSWORD='', MAIL_FROM='')
    msg = sent[0]
    assert msg['To'] == 'asha@example.com' and 'LendEase' in msg['From'] and '04821' in msg['Subject']
    html = msg.get_body(('html',)).get_content()
    text = msg.get_body(('plain',)).get_content()
    for part in (html, text):
        assert 'Do not share this code' in part and '5 minutes' in part
    assert all(d in html for d in '04821') and 'Login verification' in html


# ── Removed mobile-OTP sign-in ──────────────────────────────────────────────

def test_mobile_otp_sign_in_is_gone(app, sent_otps):
    c = app.test_client()
    assert c.post('/v1/authentication/otp/send', json={'mobile_number': '9876543210'}).status_code == 404
    assert c.post('/v1/authentication/otp/verify', json={'mobile_number': '9876543210'}).status_code == 404


# ── Sessions / MPIN (unchanged) ─────────────────────────────────────────────

def test_mpin_lockout_ends_all_sessions(app, sent_otps):
    c, token = onboarded(app, sent_otps)
    # Lock the session (simulate idle) and then guess wrong MPINs.
    from portal.models.user_sessions import UserSessions
    from portal import db
    s = UserSessions.query.first()
    s.last_active_at = s.last_active_at - timedelta(days=1)
    db.session.commit()
    assert c.get('/v1/authentication/me', headers=auth(token)).json['response']['code'] == 'APP_LOCKED'
    for _ in range(4):
        r = c.post('/v1/authentication/unlock', json={'mpin': '9999'}, headers=H)
        assert r.json['response']['code'] == 'MPIN_INVALID'
    r = c.post('/v1/authentication/unlock', json={'mpin': '9999'}, headers=H)
    assert r.json['response']['code'] == 'SESSION_ENDED'
    r = c.post('/v1/authentication/unlock', json={'mpin': '4826'}, headers=H)
    assert r.status_code == 401                          # correct MPIN no longer helps: sign in again


def test_idle_session_still_unlocks_with_mpin(app, sent_otps):
    c, token = onboarded(app, sent_otps)
    from portal.models.user_sessions import UserSessions
    from portal import db
    s = UserSessions.query.first()
    s.last_active_at = s.last_active_at - timedelta(days=1)
    db.session.commit()
    r = c.post('/v1/authentication/unlock', json={'mpin': '1111'}, headers=H)
    assert r.status_code == 401 and r.json['response']['code'] == 'MPIN_INVALID'
    r = c.post('/v1/authentication/unlock', json={'mpin': '4826'}, headers=H)
    assert r.status_code == 200 and r.json['response']['access_token']


def test_refresh_requires_csrf_header(app, sent_otps):
    c, _ = register(app, sent_otps)
    assert c.post('/v1/authentication/refresh').json['response']['code'] == 'CSRF_CHECK_FAILED'
    assert c.post('/v1/authentication/refresh', headers=H).status_code == 200


def test_logout_revokes_session(app, sent_otps):
    c, token = register(app, sent_otps)
    assert c.post('/v1/authentication/logout', headers=H).status_code == 200
    r = c.get('/v1/authentication/me', headers=auth(token))
    assert r.status_code == 401 and r.json['response']['code'] == 'SESSION_ENDED'


def test_protected_routes_need_auth(app):
    c = app.test_client()
    for path in ('/v1/authentication/me', '/v1/loans', '/v1/payments', '/v1/onboarding/status', '/v1/cards'):
        assert c.get(path).status_code == 401
