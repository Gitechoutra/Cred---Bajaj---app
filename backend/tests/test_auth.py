"""Registration with an emailed 6-digit verification code, email + password login (no code),
sessions, MPIN unlock."""

import logging
from datetime import timedelta

from tests.conftest import H, PASSWORD, auth, login, onboarded, register, sign_up, verify_signup

EMAIL = 'asha@example.com'


def _login(c, email=EMAIL, password=PASSWORD, **extra):
    return c.post('/v1/authentication/login', json={'email': email, 'password': password, **extra})


def _verify(c, challenge_id, otp, **extra):
    return c.post('/v1/authentication/register/verify', json={'challenge_id': challenge_id, 'otp': otp, **extra})


def _resend(c, challenge_id, **extra):
    return c.post('/v1/authentication/register/resend', json={'challenge_id': challenge_id, **extra})


def _wrong(code):
    return '000000' if code != '000000' else '111111'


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


def _signup_cid(c, **kw):
    r = sign_up(c, **kw)
    assert r.status_code == 201, r.json()
    return r.json()['response']['challenge_id']


# ── Registration: account + emailed code ────────────────────────────────────

def test_registration_emails_a_code_and_starts_no_session(app, sent_otps, caplog):
    from portal.models.users import Users
    c = app.test_client()
    with caplog.at_level(logging.DEBUG):
        r = sign_up(c)
    assert r.status_code == 201
    body = r.json()['response']
    code = sent_otps['signup:' + EMAIL]
    assert body['challenge_id'] and body['email'] == 'as•••@example.com'
    assert body['code_length'] == 6 and body['expires_in'] == 300 and body['resend_after'] == 60
    assert len(code) == 6 and code.isdigit()
    assert sent_otps['signup_sends'] == [EMAIL]                             # only the registered address
    assert code not in r.text and code not in caplog.text                  # never in the response or logs
    assert 'access_token' not in body
    assert 'le_refresh' not in (r.headers.get('Set-Cookie') or '')          # no session before the code
    user = Users.query.filter_by(email=EMAIL).one()
    assert user.password_hash and PASSWORD not in user.password_hash        # salted hash, never the password
    assert user.email_verified_at is None                                   # not verified until the code


def test_verifying_the_code_verifies_the_email_and_signs_in(app, sent_otps):
    c = app.test_client()
    cid = _signup_cid(c)
    r = _verify(c, cid, sent_otps['signup:' + EMAIL])
    body = r.json()['response']
    assert r.status_code == 200 and body['access_token'] and body['is_new_user'] is True
    assert 'le_refresh' in (r.headers.get('Set-Cookie') or '')
    me = c.get('/v1/authentication/me', headers=auth(body['access_token'])).json()['response']
    assert me['full_name'] == 'Asha Rao'
    assert me['email'] == 'as•••@example.com'          # masked
    assert me['email_verified'] is True
    assert me['onboarding']['steps']['account'] == 'DONE'
    assert me['onboarding']['next_step'] == 'card'


def test_registration_rejects_existing_email_without_revealing_which_field(app, sent_otps):
    c = app.test_client()
    assert sign_up(c).status_code == 201
    r = sign_up(c, mobile='9123456780', email='ASHA@example.com')
    body = r.json()['response']
    assert r.status_code == 409 and body['code'] == 'ACCOUNT_EXISTS' and 'errors' not in body
    assert 'email' not in body['message'].lower() and 'mobile' not in body['message'].lower()
    assert sent_otps['signup_sends'] == [EMAIL]


def test_registration_validates_every_field(app, sent_otps):
    c = app.test_client()
    r = c.post('/v1/authentication/register', json={'full_name': '', 'mobile_number': '123', 'email': 'nope',
                                                    'password': 'short', 'confirm_password': 'short'})
    errors = r.json()['response']['errors']
    assert r.status_code == 400 and {'full_name', 'mobile_number', 'email', 'password'} <= set(errors)
    for bad in ('abcdefgh', '12345678'):
        r = sign_up(c, password=bad)
        assert r.status_code == 400 and 'password' in r.json()['response']['errors']
    r = c.post('/v1/authentication/register', json={'full_name': 'Asha Rao', 'mobile_number': '9876543210',
                                                    'email': EMAIL, 'password': PASSWORD, 'confirm_password': 'Other123'})
    assert r.status_code == 400 and 'confirm_password' in r.json()['response']['errors']
    assert sent_otps['signup_sends'] == []


def test_registration_refused_when_email_is_not_configured(app, sent_otps, monkeypatch):
    from portal.models.users import Users
    monkeypatch.setattr('portal.routes.authentication.routes.email_configured', lambda: False)
    r = sign_up(app.test_client())
    assert r.status_code == 503 and r.json()['response']['code'] == 'EMAIL_PROVIDER_NOT_CONFIGURED'
    assert Users.query.filter_by(email=EMAIL).first() is None          # no half-created account


def test_console_provider_shows_the_code_in_development(app):
    """Without SMTP (EMAIL_PROVIDER=console, never allowed in PROD) the code is shown on screen."""
    c = app.test_client()
    body = sign_up(c).json()['response']
    assert body['dev_console_otp'] is True and len(body['dev_otp']) == 6
    assert _verify(c, body['challenge_id'], body['dev_otp']).status_code == 200


# ── Login: email + password only ────────────────────────────────────────────

def test_verified_account_logs_in_with_password_only(app, sent_otps):
    register(app, sent_otps)
    sends_before = list(sent_otps['signup_sends'])
    c2 = app.test_client()
    r = _login(c2, email='  Asha@Example.com ')
    body = r.json()['response']
    assert r.status_code == 200 and body['access_token'] and body['requires_unlock'] is False
    assert 'challenge_id' not in body and body['is_new_user'] is False
    assert 'le_refresh' in (r.headers.get('Set-Cookie') or '')
    assert sent_otps['signup_sends'] == sends_before                      # no code on login
    assert c2.get('/v1/authentication/me', headers=auth(body['access_token'])).status_code == 200


def test_login_goes_straight_to_the_app(app, sent_otps):
    c, token = onboarded(app, sent_otps)                # has an MPIN
    c2 = app.test_client()
    body = login(c2)
    assert body['requires_unlock'] is False and body['access_token']
    assert body['user']['full_name'] == 'Asha Rao' and body['user']['onboarding']['complete'] is True
    assert c2.get('/v1/cards', headers=auth(body['access_token'])).status_code == 200


def test_wrong_password_and_unknown_email_look_the_same(app, sent_otps):
    register(app, sent_otps)
    c = app.test_client()
    wrong_pw = _login(c, password='Wrong1234')
    unknown = _login(c, email='nobody@example.com')
    assert wrong_pw.status_code == unknown.status_code == 401
    assert wrong_pw.json()['response'] == unknown.json()['response'] == {
        'code': 'INVALID_CREDENTIALS', 'message': 'Incorrect email or password.'}
    assert 'le_refresh' not in (wrong_pw.headers.get('Set-Cookie') or '')


def test_account_without_password_cannot_log_in(app, sent_otps):
    from portal import db
    from portal.models.users import Users
    register(app, sent_otps)
    Users.query.filter_by(email=EMAIL).update({'password_hash': None})      # e.g. created before password login
    db.session.commit()
    r = _login(app.test_client())
    assert r.status_code == 401 and r.json()['response']['code'] == 'INVALID_CREDENTIALS'


def test_unverified_account_gets_a_new_code_instead_of_a_session(app, sent_otps):
    c = app.test_client()
    old_cid = _signup_cid(c)                            # registration never finished
    old_code = sent_otps['signup:' + EMAIL]
    r = _login(c)
    body = r.json()['response']
    assert r.status_code == 403 and body['code'] == 'EMAIL_NOT_VERIFIED'
    assert body['challenge_id'] != old_cid and 'access_token' not in body
    assert 'le_refresh' not in (r.headers.get('Set-Cookie') or '')
    assert sent_otps['signup_sends'] == [EMAIL, EMAIL]
    assert _verify(c, old_cid, old_code).json()['response']['code'] == 'VERIFICATION_RESTART'   # superseded
    assert _verify(c, body['challenge_id'], sent_otps['signup:' + EMAIL]).status_code == 200
    assert _login(app.test_client()).status_code == 200                     # verified: password only from now on
    assert len(sent_otps['signup_sends']) == 2


def test_unverified_account_with_wrong_password_gets_nothing(app, sent_otps):
    c = app.test_client()
    _signup_cid(c)
    r = _login(c, password='Wrong1234')
    assert r.status_code == 401 and r.json()['response']['code'] == 'INVALID_CREDENTIALS'
    assert sent_otps['signup_sends'] == [EMAIL]


def test_changed_email_is_verified_again_at_next_login(app, sent_otps):
    c, token = register(app, sent_otps)
    r = c.patch('/v1/authentication/me', json={'full_name': 'Asha Rao', 'email': 'asha.new@example.com'},
                headers=auth(token))
    assert r.status_code == 200 and r.json()['response']['email_verified'] is False
    r = _login(app.test_client(), email='asha.new@example.com')
    assert r.status_code == 403 and r.json()['response']['code'] == 'EMAIL_NOT_VERIFIED'
    assert sent_otps['signup_sends'][-1] == 'asha.new@example.com'          # only the current address


# ── Sign-up code verification ───────────────────────────────────────────────

def test_wrong_code_counts_attempts(app, sent_otps):
    c = app.test_client()
    cid = _signup_cid(c)
    r = _verify(c, cid, _wrong(sent_otps['signup:' + EMAIL]))
    assert r.status_code == 400 and r.json()['response']['code'] == 'OTP_INVALID'
    assert r.json()['response']['attempts_remaining'] == 4


def test_five_wrong_codes_invalidate_the_code(app, sent_otps):
    c = app.test_client()
    cid = _signup_cid(c)
    real = sent_otps['signup:' + EMAIL]
    for _ in range(4):
        assert _verify(c, cid, _wrong(real)).json()['response']['code'] == 'OTP_INVALID'
    r = _verify(c, cid, _wrong(real))
    assert r.json()['response']['code'] == 'OTP_ATTEMPTS_EXCEEDED' and r.json()['response']['attempts_remaining'] == 0
    r = _verify(c, cid, real)                           # the real code is dead too
    assert r.status_code == 400 and r.json()['response']['code'] == 'OTP_ATTEMPTS_EXCEEDED'
    _age(cid, seconds=61)
    assert _resend(c, cid).status_code == 200          # a new code works
    assert _verify(c, cid, sent_otps['signup:' + EMAIL]).status_code == 200


def test_expired_code_asks_for_a_new_one(app, sent_otps):
    c = app.test_client()
    cid = _signup_cid(c)
    code = sent_otps['signup:' + EMAIL]
    _age(cid, minutes=5, seconds=1)
    r = _verify(c, cid, code)
    assert r.status_code == 400 and r.json()['response']['code'] == 'OTP_EXPIRED'
    assert 'Request a new code' in r.json()['response']['message']
    assert _resend(c, cid).status_code == 200
    assert _verify(c, cid, sent_otps['signup:' + EMAIL]).status_code == 200


def test_code_is_single_use(app, sent_otps):
    c = app.test_client()
    cid = _signup_cid(c)
    code = sent_otps['signup:' + EMAIL]
    assert _verify(c, cid, code).status_code == 200
    r = _verify(app.test_client(), cid, code)
    assert r.status_code == 400 and r.json()['response']['code'] == 'VERIFICATION_RESTART'
    assert _resend(c, cid).json()['response']['code'] == 'VERIFICATION_RESTART'


def test_code_is_stored_only_as_a_hash(app, sent_otps):
    cid = _signup_cid(app.test_client())
    row = _challenge(cid)
    code = sent_otps['signup:' + EMAIL]
    assert code not in row.otp_hash and len(row.otp_hash) == 64


def test_one_users_code_cannot_verify_another(app, sent_otps):
    a, b = app.test_client(), app.test_client()
    cid_a = _signup_cid(a)
    cid_b = _signup_cid(b, mobile='9123456780', email='ravi@example.com', name='Ravi Kumar')
    code_a, code_b = sent_otps['signup:' + EMAIL], sent_otps['signup:ravi@example.com']
    if code_a != code_b:
        assert _verify(b, cid_b, code_a).json()['response']['code'] == 'OTP_INVALID'
    # Even a matching number is bound to its own verification: A's code on A's challenge signs in A only.
    assert _verify(a, cid_a, code_a).json()['response']['user']['full_name'] == 'Asha Rao'
    assert _verify(b, cid_b, code_b).json()['response']['user']['full_name'] == 'Ravi Kumar'


def test_code_is_bound_to_the_verification_not_just_the_digits(app, sent_otps):
    """The same 6 digits on a different verification of the same user do not match (HMAC keyed by challenge)."""
    from portal.routes.authentication.routes import _code_hash
    c = app.test_client()
    cid1 = _signup_cid(c)
    ch1 = _challenge(cid1)
    code = sent_otps['signup:' + EMAIL]
    cid2 = _login(c).json()['response']['challenge_id']
    assert _code_hash(_challenge(cid2), code) != ch1.otp_hash


# ── Resend ──────────────────────────────────────────────────────────────────

def test_resend_needs_60s_and_replaces_the_code(app, sent_otps):
    c = app.test_client()
    cid = _signup_cid(c)
    old = sent_otps['signup:' + EMAIL]
    r = _resend(c, cid)
    assert r.status_code == 429 and r.json()['response']['code'] == 'OTP_COOLDOWN'
    assert 0 < r.json()['response']['retry_after'] <= 61
    _age(cid, seconds=61)
    r = _resend(c, cid)
    assert r.status_code == 200 and r.json()['response']['challenge_id'] == cid
    new = sent_otps['signup:' + EMAIL]
    if new != old:
        assert _verify(c, cid, old).json()['response']['code'] == 'OTP_INVALID'
    assert _verify(c, cid, new).status_code == 200


def test_resend_only_ever_goes_to_the_registered_email(app, sent_otps):
    c = app.test_client()
    cid = _signup_cid(c)
    _age(cid, seconds=61)
    assert _resend(c, cid, email='attacker@example.com').status_code == 200
    _age(cid, seconds=61)
    _verify(c, cid, '000000', email='attacker@example.com')
    assert set(sent_otps['signup_sends']) == {EMAIL}
    assert 'signup:attacker@example.com' not in sent_otps


def test_resend_limit_per_verification(app, sent_otps):
    c = app.test_client()
    cid = _signup_cid(c)
    for _ in range(4):                                  # 1 send + 4 resends = 5 codes
        _age(cid, seconds=61)
        assert _resend(c, cid).status_code == 200
    _age(cid, seconds=61)
    assert _resend(c, cid).json()['response']['code'] == 'VERIFICATION_RESTART'


def test_hourly_code_limit_per_account(app, sent_otps):
    app.config['SIGNUP_OTP_MAX_PER_HOUR'] = 3
    try:
        c = app.test_client()
        _signup_cid(c)                                  # code 1
        for _ in range(2):                              # codes 2 and 3 (unverified account signing in)
            assert _login(c).json()['response']['code'] == 'EMAIL_NOT_VERIFIED'
        r = _login(c)
        assert r.status_code == 429 and r.json()['response']['code'] == 'OTP_LIMIT'
    finally:
        app.config['SIGNUP_OTP_MAX_PER_HOUR'] = 10


def test_email_change_ends_a_pending_verification(app, sent_otps):
    from portal import db
    from portal.models.users import Users
    c = app.test_client()
    cid = _signup_cid(c)
    Users.query.filter_by(email=EMAIL).update({'email': 'new@example.com'})
    db.session.commit()
    r = _verify(c, cid, sent_otps['signup:' + EMAIL])
    assert r.json()['response']['code'] == 'VERIFICATION_RESTART'


def test_old_login_code_endpoints_are_gone(app, sent_otps):
    c = app.test_client()
    assert c.post('/v1/authentication/login/verify', json={}).status_code == 404
    assert c.post('/v1/authentication/login/resend', json={}).status_code == 404


# ── SMTP failure ────────────────────────────────────────────────────────────

def test_smtp_failure_is_reported_and_can_be_retried(app, sent_otps):
    from portal.models.users import Users
    c = app.test_client()
    sent_otps['smtp_down'] = True
    r = sign_up(c)
    body = r.json()['response']
    assert r.status_code == 502 and body['code'] == 'EMAIL_SEND_FAILED' and body['resend_after'] == 0
    assert 'access_token' not in body
    assert Users.query.filter_by(email=EMAIL).one().email_verified_at is None
    cid = body['challenge_id']
    assert _verify(c, cid, '123456').json()['response']['code'] == 'OTP_NOT_SENT'
    sent_otps['smtp_down'] = False
    assert _resend(c, cid).status_code == 200          # no cooldown after a failed send
    assert _verify(c, cid, sent_otps['signup:' + EMAIL]).status_code == 200


def test_smtp_errors_are_caught(app, monkeypatch):
    """The real sender reports failure (never raises) when the SMTP server is unreachable."""
    import smtplib
    from portal.helpers import email as email_helper

    class Boom:
        def __init__(self, *a, **k):
            raise smtplib.SMTPConnectError(421, 'down')

    app.config.update(EMAIL_PROVIDER='smtp', SMTP_HOST='smtp.invalid', SMTP_USERNAME='u', SMTP_PASSWORD='p',
                      MAIL_FROM='from@example.com')
    try:
        monkeypatch.setattr(smtplib, 'SMTP', Boom)
        assert email_helper.send_signup_code_email('asha@example.com', '12345', 'Asha')['success'] is False
    finally:
        app.config.update(EMAIL_PROVIDER='console', SMTP_HOST='', SMTP_USERNAME='', SMTP_PASSWORD='', MAIL_FROM='')


def test_signup_email_is_html_with_the_code_and_warning(app, monkeypatch):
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

    app.config.update(EMAIL_PROVIDER='smtp', SMTP_HOST='smtp.example.com', SMTP_PORT=587, SMTP_USERNAME='u',
                      SMTP_PASSWORD='p', MAIL_FROM='from@example.com', SMTP_FROM_NAME='Kredo')
    try:
        monkeypatch.setattr(smtplib, 'SMTP', FakeSMTP)
        assert email_helper.send_signup_code_email('asha@example.com', '04821', 'Asha Rao')['success'] is True
    finally:
        app.config.update(EMAIL_PROVIDER='console', SMTP_HOST='', SMTP_USERNAME='', SMTP_PASSWORD='', MAIL_FROM='')
    msg = sent[0]
    assert msg['To'] == 'asha@example.com' and 'Kredo' in msg['From'] and '04821' in msg['Subject']
    html = msg.get_body(('html',)).get_content()
    text = msg.get_body(('plain',)).get_content()
    for part in (html, text):
        assert 'Do not share this code' in part and '5 minutes' in part
    assert all(d in html for d in '04821') and 'Verify your email' in html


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
    assert c.get('/v1/authentication/me', headers=auth(token)).json()['response']['code'] == 'APP_LOCKED'
    for _ in range(4):
        r = c.post('/v1/authentication/unlock', json={'mpin': '9999'}, headers=H)
        assert r.json()['response']['code'] == 'MPIN_INVALID'
    r = c.post('/v1/authentication/unlock', json={'mpin': '9999'}, headers=H)
    assert r.json()['response']['code'] == 'SESSION_ENDED'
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
    assert r.status_code == 401 and r.json()['response']['code'] == 'MPIN_INVALID'
    r = c.post('/v1/authentication/unlock', json={'mpin': '4826'}, headers=H)
    assert r.status_code == 200 and r.json()['response']['access_token']


def test_refresh_requires_csrf_header(app, sent_otps):
    c, _ = register(app, sent_otps)
    assert c.post('/v1/authentication/refresh').json()['response']['code'] == 'CSRF_CHECK_FAILED'
    assert c.post('/v1/authentication/refresh', headers=H).status_code == 200


def test_logout_revokes_session(app, sent_otps):
    c, token = register(app, sent_otps)
    assert c.post('/v1/authentication/logout', headers=H).status_code == 200
    r = c.get('/v1/authentication/me', headers=auth(token))
    assert r.status_code == 401 and r.json()['response']['code'] == 'SESSION_ENDED'


def test_protected_routes_need_auth(app):
    c = app.test_client()
    for path in ('/v1/authentication/me', '/v1/loans', '/v1/payments', '/v1/onboarding/status', '/v1/cards'):
        assert c.get(path).status_code == 401
