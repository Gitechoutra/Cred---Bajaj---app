"""
Customer registration with email verification, email + password login, session refresh,
app unlock (MPIN or biometric) and logout.

Flow:
  /register          name, mobile, email, password → the account is saved and a 6-digit code is
                     emailed to the registered address; returns a challenge_id.
  /register/resend   challenge_id → a new code to the same address (the previous code stops working).
  /register/verify   challenge_id + code → the email is verified and the session starts
                     (refresh token in an httpOnly cookie + access token).
  /login             email + password → session on a device confirmed before. On a new device a code is
                     emailed (403 NEW_DEVICE with a challenge_id → /register/verify). An account
                     whose email is not verified yet gets a new verification code instead
                     (403 EMAIL_NOT_VERIFIED with a challenge_id) and finishes on /register/verify.
On every app open the SPA calls /session; an idle-locked session is unlocked with the MPIN
(/unlock) or biometrics (/webauthn/verify).

Verification codes are never stored in clear: only an HMAC keyed with the server secret and the
challenge id is kept. Outside the development-only console email provider they are never
returned by the API or written to logs.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from typing import Optional

from fastapi import Depends, Request
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from portal import db
from portal.context import client_ip
from portal.helpers import devices, rewards, webauthn_helper
from portal.helpers.audit import audit
from portal.helpers.auth import (
    Auth, auth_required, clear_refresh_cookie, create_session, is_locked,
    issue_access_token, revoke_all_sessions, revoke_session, rotate_refresh, session_from_cookie,
    set_refresh_cookie,
)
from portal.helpers.email import email_configured, send_new_device_code_email, send_signup_code_email, send_verification_email
from portal.helpers.mpin import check_mpin
from portal.helpers.notify import login_alert
from portal.helpers.onboarding import mark_complete_if_done, status_for
from portal.helpers.mobile import release_unverified
from portal.helpers.sms import sms_configured
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import (
    PASSWORD_MAX, Validator, normalize_mobile, validate_email, validate_name, validate_otp, validate_signup_otp,
    validate_password,
)
from portal.models.base import iso, utcnow
from portal.models.email_verifications import EmailVerifications, EmailVerificationStatus
from portal.models.login_challenges import LoginChallenges, LoginChallengeStatus as LCS
from portal.models.users import UserRole, Users, UserStatus
from portal.models.webauthn_credentials import WebAuthnCredentials
from portal.ratelimit import json_body, rate_limit
from portal.schemas import (
    ChallengeIn, CodeVerifyIn, LoginIn, OtpIn, PreferencesIn, ProfileIn, RegisterIn, UnlockIn, WebAuthnAssertionIn,
    body_dict,
)
from portal.settings import config

from . import logger, router

# A sign-up verification can be resumed (resend / verify) for this long after the code was first sent.
VERIFICATION_MAX_AGE = timedelta(minutes=30)
CODE_SENT_MESSAGE = 'A 6-digit verification code has been sent to your registered email address.'
ACCOUNT_EXISTS = ("We couldn't create an account with these details. "
                  'If you already have a Kredo account, sign in or reset your password.')


def user_payload(user):
    return {
        'user_id': user.public_id,
        'full_name': user.full_name,
        'email': user.masked_email,
        'email_verified': user.email_verified_at is not None,
        'mobile_number': user.masked_mobile,
        'mobile_verified': user.mobile_verified_at is not None,
        'sms_available': sms_configured(),
        'has_mpin': bool(user.mpin_hash),
        'biometric_enabled': user.webauthn_credentials.count() > 0,
        'notifications': {'payment_alerts': bool(user.payment_alerts), 'login_alerts': bool(user.login_alerts),
                          'reminders_enabled': bool(user.reminders_enabled), 'remind_cards': bool(user.remind_cards),
                          'remind_bills': bool(user.remind_bills), 'remind_loans': bool(user.remind_loans),
                          'email_available': email_configured() and user.email_verified_at is not None},
        'created_on': iso(user.created_on),
        'onboarding': status_for(user),
    }


def _lock_payload(user):
    """What the lock screen may show before the user has proved who they are."""
    return {'full_name': user.full_name, 'mobile_number': user.masked_mobile,
            'has_mpin': bool(user.mpin_hash), 'biometric_enabled': user.webauthn_credentials.count() > 0}


def _session_response(user, session, raw_refresh, extra=None, status=200):
    body = {'access_token': issue_access_token(user, session),
            'expires_in': int(config['JWT_ACCESS_TOKEN_EXPIRES'].total_seconds()),
            'user': user_payload(user)}
    body.update(extra or {})
    resp = ok(body, status)
    set_refresh_cookie(resp, raw_refresh)
    return resp


# ── Sign-up verification helpers ────────────────────────────────────────────

_dummy_password_hash = None


def _dummy_hash():
    """Checked when the email is unknown, so a wrong email and a wrong password take as long."""
    global _dummy_password_hash
    if _dummy_password_hash is None:
        _dummy_password_hash = generate_password_hash(secrets.token_urlsafe(16))
    return _dummy_password_hash


def _code_hash(challenge, code):
    key = config['SECRET_KEY'].encode('utf-8')
    return hmac.new(key, f'signup:{challenge.public_id}:{code}'.encode('utf-8'), hashlib.sha256).hexdigest()


def _new_code():
    n = config['SIGNUP_OTP_LENGTH']
    return f'{secrets.randbelow(10 ** n):0{n}d}'


async def _email_rate_key(request: Request):
    email, _ = validate_email((await json_body(request)).get('email'))
    return 'login-email:' + (email or '-')


async def _challenge_rate_key(request: Request):
    return 'signup-challenge:' + str((await json_body(request)).get('challenge_id') or '-')[:32]


def _codes_sent_last_hour(user_id):
    since = utcnow() - timedelta(hours=1)
    rows = LoginChallenges.query.filter(LoginChallenges.user_id == user_id,
                                        LoginChallenges.last_sent_at >= since).all()
    return sum(r.send_count for r in rows)


def _restart(message='This verification has ended. Sign in with your email and password to get a new code.'):
    return fail(message, 400, code='VERIFICATION_RESTART')


def _find_challenge(body, lock=False):
    """The verification named by challenge_id (sign-up or new device), if it can still be used; else None."""
    cid = str(body.get('challenge_id') or '').strip()[:32]
    if not cid:
        return None
    q = LoginChallenges.query.filter_by(public_id=cid)
    if lock:
        q = q.with_for_update()
    ch = q.first()
    if ch is None or ch.status in (LCS.VERIFIED, LCS.SUPERSEDED):
        return None
    if utcnow() - ch.created_on > VERIFICATION_MAX_AGE:
        return None
    user = ch.user
    # The code only ever goes to the account's current registered address. Sign-up: only until it is verified.
    if user.status != UserStatus.ACTIVE or user.email != ch.email \
            or (user.email_verified_at is None) != (ch.purpose == 'SIGNUP'):
        return None
    return ch


def _code_payload(ch, delivery):
    cfg = config
    out = {'challenge_id': ch.public_id, 'message': CODE_SENT_MESSAGE, 'email': ch.user.masked_email,
           'purpose': ch.purpose, 'code_length': cfg['SIGNUP_OTP_LENGTH'], 'expires_in': cfg['SIGNUP_OTP_TTL_SECONDS'],
           'resend_after': cfg['SIGNUP_OTP_RESEND_COOLDOWN_SECONDS'],
           'dev_console_otp': delivery.get('provider') == 'console'}
    return out


def _deliver_code(ch, code):
    """Email the code. Returns (payload, error_response); on failure the verification stays
    resumable with an immediate resend."""
    send = send_new_device_code_email if ch.purpose == 'DEVICE' else send_signup_code_email
    delivery = send(ch.email, code, ch.user.full_name)
    if not delivery.get('success'):
        ch.status = LCS.SEND_FAILED
        db.session.commit()
        audit(f'{ch.purpose}_CODE_SEND_FAILED', ch.user_id, ch.purpose, ch.public_id, status='FAILED')
        return None, fail('We could not send the verification code right now. Please try again in a moment.', 502,
                          code='EMAIL_SEND_FAILED', challenge_id=ch.public_id, resend_after=0)
    payload = _code_payload(ch, delivery)
    # Development only (console email provider, refused in PROD): show the code on screen.
    if delivery.get('provider') == 'console' and config['APP_ENV'] != 'PROD':
        payload['dev_otp'] = code
    return payload, None


def _start_verification(user, request, purpose='SIGNUP'):
    """Issue a new code: SIGNUP for an account whose email is not verified yet, DEVICE for a new device.
    Returns (payload, error_response)."""
    cfg = config
    if _codes_sent_last_hour(user.user_id) >= cfg['SIGNUP_OTP_MAX_PER_HOUR']:
        return None, fail('Too many verification codes requested. Please try again later.', 429, code='OTP_LIMIT')
    # A new verification replaces any earlier one: its code stops working.
    LoginChallenges.query.filter(LoginChallenges.user_id == user.user_id,
                                 LoginChallenges.status.in_([LCS.PENDING, LCS.SEND_FAILED, LCS.FAILED])) \
        .update({'status': LCS.SUPERSEDED}, synchronize_session=False)
    now = utcnow()
    ch = LoginChallenges(user_id=user.user_id, email=user.email, purpose=purpose, otp_hash='-', status=LCS.PENDING,
                         expires_at=now + timedelta(seconds=cfg['SIGNUP_OTP_TTL_SECONDS']),
                         last_sent_at=now, send_count=1, ip_address=client_ip(request))
    db.session.add(ch)
    db.session.flush()                      # assigns public_id, which keys the code hash
    code = _new_code()
    ch.otp_hash = _code_hash(ch, code)
    db.session.commit()
    audit(f'{purpose}_CODE_SENT', user.user_id, purpose, ch.public_id)
    return _deliver_code(ch, code)


def _email_unavailable():
    return fail('Registration is temporarily unavailable: email delivery is not configured.', 503,
                code='EMAIL_PROVIDER_NOT_CONFIGURED')


# ── Registration: account + code to the registered email ────────────────────

@router.post('/register', status_code=201, summary='Register',
             description='Create a customer account: full_name, mobile_number, email, password, confirm_password. '
                         'A 6-digit code is emailed to the address and a challenge_id is returned; the account '
                         'is usable once the code is verified on /register/verify.',
             dependencies=[rate_limit('5 per minute'), rate_limit('20 per hour')])
def register(request: Request, payload: Optional[RegisterIn] = None):
    try:
        body = body_dict(payload)
        v = Validator()
        name, e = validate_name(body.get('full_name'), required=True)
        v.check('full_name', e)
        mobile, e = normalize_mobile(body.get('mobile_number'))
        v.check('mobile_number', e)
        email, e = validate_email(body.get('email'), required=True)
        v.check('email', e)
        password, e = validate_password(body.get('password'))
        v.check('password', e)
        if password and body.get('confirm_password') != password:
            v.check('confirm_password', 'Passwords do not match.')
        if not v.ok:
            return v.response()

        # One message for both cases, so the form does not reveal which email or number is registered.
        if Users.query.filter_by(email=email).first():
            return fail(ACCOUNT_EXISTS, 409, code='ACCOUNT_EXISTS')
        if not email_configured():
            return _email_unavailable()
        # A number another account never verified is not reserved (helpers/mobile.py).
        if release_unverified(mobile) is not None:
            db.session.rollback()
            return fail(ACCOUNT_EXISTS, 409, code='ACCOUNT_EXISTS')
        db.session.flush()

        now = utcnow()
        user = Users(full_name=name, mobile_number=mobile, email=email, status=UserStatus.ACTIVE,
                     password_hash=generate_password_hash(password), password_set_at=now)
        db.session.add(user)
        db.session.commit()
        audit('USER_REGISTERED', user.user_id, 'USER', user.public_id)
        if body.get('referral_code'):                        # an unknown code never blocks signing up
            rewards.apply_referral(user, body['referral_code'])
            db.session.commit()

        sent, err = _start_verification(user, request)
        if err:
            return err
        sent['message'] = 'Account created. Enter the 6-digit code sent to your email to verify it.'
        return ok(sent, 201)
    except IntegrityError:
        db.session.rollback()
        return fail(ACCOUNT_EXISTS, 409, code='ACCOUNT_EXISTS')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'register')


@router.post('/register/resend', summary='Resend the verification code',
             description='Send a new code for this verification (challenge_id) to the same registered address. '
                         'Allowed once the 60-second cooldown has passed; the previous code stops working.',
             dependencies=[rate_limit('5 per minute'), rate_limit('6 per 15 minutes', key_func=_challenge_rate_key)])
def register_resend(payload: Optional[ChallengeIn] = None):
    try:
        ch = _find_challenge(body_dict(payload), lock=True)
        if ch is None:
            db.session.rollback()
            return _restart()
        cfg = config
        now = utcnow()
        if ch.status != LCS.SEND_FAILED:
            waited = (now - ch.last_sent_at).total_seconds()
            if waited < cfg['SIGNUP_OTP_RESEND_COOLDOWN_SECONDS']:
                wait = int(cfg['SIGNUP_OTP_RESEND_COOLDOWN_SECONDS'] - waited) + 1
                db.session.rollback()
                return fail(f'Please wait {wait}s before requesting a new code.', 429,
                            code='OTP_COOLDOWN', retry_after=wait)
        if ch.send_count >= cfg['SIGNUP_OTP_MAX_SENDS']:
            db.session.rollback()
            return _restart('Too many codes requested for this verification. Sign in with your email and '
                            'password to get a new code.')
        if _codes_sent_last_hour(ch.user_id) >= cfg['SIGNUP_OTP_MAX_PER_HOUR']:
            db.session.rollback()
            return fail('Too many verification codes requested. Please try again later.', 429, code='OTP_LIMIT')

        code = _new_code()
        ch.otp_hash = _code_hash(ch, code)      # the previous code no longer matches
        ch.status, ch.attempts = LCS.PENDING, 0
        ch.expires_at = now + timedelta(seconds=cfg['SIGNUP_OTP_TTL_SECONDS'])
        ch.last_sent_at, ch.send_count = now, ch.send_count + 1
        db.session.commit()
        audit(f'{ch.purpose}_CODE_RESENT', ch.user_id, ch.purpose, ch.public_id)
        sent, err = _deliver_code(ch, code)
        return err or ok(sent)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'register/resend')


@router.post('/register/verify', summary='Verify the email (sign-up code)',
             description='Verify the emailed sign-up code (challenge_id + otp). On success the email address is '
                         'verified, the session starts (refresh token in an httpOnly cookie) and an access token '
                         'is returned. Later sign-ins need only email + password.',
             dependencies=[rate_limit('10 per minute'), rate_limit('30 per 15 minutes', key_func=_challenge_rate_key)])
def register_verify(request: Request, payload: Optional[CodeVerifyIn] = None):
    try:
        body = body_dict(payload)
        code, err = validate_signup_otp(body.get('otp'))
        if err:
            return fail(err, 400, code='VALIDATION_ERROR', errors={'otp': err})
        ch = _find_challenge(body, lock=True)
        if ch is None:
            db.session.rollback()
            return _restart()
        cfg = config
        if ch.status == LCS.SEND_FAILED:
            db.session.rollback()
            return fail('The code was not sent. Request a new code.', 400, code='OTP_NOT_SENT')
        if ch.status == LCS.FAILED:
            db.session.rollback()
            return fail('Too many incorrect codes. Request a new code.', 400, code='OTP_ATTEMPTS_EXCEEDED',
                        attempts_remaining=0)
        if ch.status == LCS.EXPIRED or utcnow() > ch.expires_at:
            ch.status = LCS.EXPIRED
            db.session.commit()
            return fail('This code has expired. Request a new code.', 400, code='OTP_EXPIRED')

        ch.attempts += 1
        if not hmac.compare_digest(_code_hash(ch, code), ch.otp_hash):
            remaining = cfg['SIGNUP_OTP_MAX_ATTEMPTS'] - ch.attempts
            if remaining <= 0:
                ch.status = LCS.FAILED
            db.session.commit()
            audit(f'{ch.purpose}_CODE_INVALID', ch.user_id, ch.purpose, ch.public_id, status='FAILED')
            if remaining <= 0:
                return fail('Too many incorrect codes. Request a new code.', 400, code='OTP_ATTEMPTS_EXCEEDED',
                            attempts_remaining=0)
            return fail(f'Incorrect code. {remaining} attempt{"" if remaining == 1 else "s"} left.', 400,
                        code='OTP_INVALID', attempts_remaining=remaining)

        now = utcnow()
        ch.status, ch.verified_at = LCS.VERIFIED, now        # single use
        user = ch.user
        new_device = ch.purpose == 'DEVICE'
        if not new_device:
            user.email_verified_at = now                     # the code proves the address
        mark_complete_if_done(user)
        first_login = user.last_login is None
        user.last_login = now
        session, raw = create_session(user)
        device = devices.trust(user, request)
        db.session.commit()
        if not new_device:
            audit('EMAIL_VERIFIED', user.user_id, 'SIGNUP', ch.public_id)
        audit('USER_LOGIN', user.user_id, 'SESSION', session.public_id,
              details={'method': 'PASSWORD_NEW_DEVICE_CODE' if new_device else 'SIGNUP_EMAIL_OTP'})
        if new_device:
            login_alert(user, request.headers.get('User-Agent'))
        return devices.set_cookie(_session_response(user, session, raw, {'is_new_user': first_login,
                                                                         'requires_unlock': False}), device)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'register/verify')


# ── Login: email + password ─────────────────────────────────────────────────

@router.post('/login', summary='Login (email + password)',
             description='Check email + password and start the session (refresh token in an httpOnly cookie + '
                         'access token). On a device not confirmed before, a 6-digit code is emailed instead and the '
                         'response is 403 NEW_DEVICE with a challenge_id for /register/verify. A wrong email and a wrong password get the same answer. '
                         'If the account has not verified its email yet, a new 6-digit code is emailed instead and '
                         'the response is 403 EMAIL_NOT_VERIFIED with a challenge_id for /register/verify.',
             dependencies=[rate_limit('10 per minute'), rate_limit('10 per 15 minutes', key_func=_email_rate_key)])
def login(request: Request, payload: Optional[LoginIn] = None):
    try:
        body = body_dict(payload)
        email, _ = validate_email(body.get('email'))
        password = body.get('password') if isinstance(body.get('password'), str) else ''
        if not email or not password:
            errors = {}
            if not email:
                errors['email'] = 'Enter your email address.'
            if not password:
                errors['password'] = 'Enter your password.'
            return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)

        user = Users.query.filter_by(email=email).first()
        stored = user.password_hash if user and user.password_hash else None
        valid = check_password_hash(stored or _dummy_hash(), password[:PASSWORD_MAX + 1])
        # Staff (Admin / Support) sign in on their own portals only; here they look like a wrong password.
        if not (stored and valid and len(password) <= PASSWORD_MAX) or user.role != UserRole.USER:
            audit('LOGIN_FAILED', user.user_id if user else None, 'LOGIN', status='FAILED')
            return fail('Incorrect email or password.', 401, code='INVALID_CREDENTIALS')
        if user.status != UserStatus.ACTIVE:
            return fail('This account is suspended. Contact support.', 403, code='ACCOUNT_INACTIVE')

        if user.email_verified_at is None:
            # Registration was never finished: verify the email first (no session until then).
            if not email_configured():
                return _email_unavailable()
            sent, err = _start_verification(user, request)
            if err:
                return err
            audit('LOGIN_EMAIL_UNVERIFIED', user.user_id, 'LOGIN', status='FAILED')
            sent.pop('message', None)
            return fail('Verify your email address to finish creating your account. We have sent a 6-digit '
                        'code to it.', 403, code='EMAIL_NOT_VERIFIED', **sent)

        if config['NEW_DEVICE_CODE_ENABLED'] and not devices.is_trusted(user, request):
            if not email_configured():
                return fail('We could not send your sign-in code: email delivery is not configured.', 503,
                            code='EMAIL_PROVIDER_NOT_CONFIGURED')
            sent, err = _start_verification(user, request, 'DEVICE')
            if err:
                return err
            sent.pop('message', None)
            return fail("You're signing in on a new device. Enter the 6-digit code we emailed you.", 403,
                        code='NEW_DEVICE', **sent)

        now = utcnow()
        mark_complete_if_done(user)
        first_login = user.last_login is None
        user.last_login = now
        session, raw = create_session(user)
        db.session.commit()
        audit('USER_LOGIN', user.user_id, 'SESSION', session.public_id, details={'method': 'PASSWORD'})
        if not first_login:
            login_alert(user, request.headers.get('User-Agent'))
        return _session_response(user, session, raw, {'is_new_user': first_login, 'requires_unlock': False})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'login')


# ── Session on this device ──────────────────────────────────────────────────

@router.get('/session', summary='Session on this device',
            description='Is there a signed-in session on this device (refresh cookie)? '
                        'Used on app open to decide between the lock screen and sign-in.')
def device_session(request: Request):
    session, err = session_from_cookie(request)
    if err:
        return ok({'has_session': False})
    return ok({'has_session': True, 'idle_locked': is_locked(session), 'user': _lock_payload(session.user)})


@router.post('/refresh', summary='Refresh the access token',
             description='Silently renew the access token while the app is in use. '
                         'Refused once the session is idle-locked.',
             dependencies=[rate_limit('30 per minute')])
def refresh(request: Request):
    try:
        session, err = session_from_cookie(request)
        if err:
            return err
        if is_locked(session):
            if not session.user.mpin_hash:
                revoke_session(session, 'IDLE_NO_MPIN')
                db.session.commit()
                return fail('Session ended. Please sign in again.', 401, code='SESSION_ENDED')
            return fail('App locked. Unlock with your MPIN.', 401, code='APP_LOCKED')
        raw = rotate_refresh(session)
        session.last_active_at = utcnow()
        db.session.commit()
        return _session_response(session.user, session, raw)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'refresh')


def _unlock_success(session, method):
    user = session.user
    user.mpin_failed_attempts = 0
    session.last_active_at = utcnow()
    raw = rotate_refresh(session)
    db.session.commit()
    audit('APP_UNLOCK', user.user_id, 'SESSION', session.public_id, details={'method': method})
    return _session_response(user, session, raw)


@router.post('/unlock', summary='Unlock with MPIN',
             description='Unlock the app on this device with the 4-digit MPIN. Too many wrong MPINs '
                         'sign out every device; the user must then sign in again.',
             dependencies=[rate_limit('10 per minute')])
def unlock_with_mpin(request: Request, payload: Optional[UnlockIn] = None):
    try:
        session, err = session_from_cookie(request)
        if err:
            return err
        user = session.user
        if not user.mpin_hash:
            return fail('No MPIN set. Please sign in again.', 400, code='MPIN_NOT_SET')
        if check_mpin(user.mpin_hash, str(body_dict(payload).get('mpin') or '')[:8]):
            return _unlock_success(session, 'MPIN')

        user.mpin_failed_attempts += 1
        remaining = config['MPIN_MAX_ATTEMPTS'] - user.mpin_failed_attempts
        if remaining <= 0:
            revoke_all_sessions(user.user_id, 'MPIN_ATTEMPTS_EXCEEDED')
            user.mpin_failed_attempts = 0
            db.session.commit()
            audit('MPIN_LOCKOUT', user.user_id, status='FAILED')
            resp = fail('Too many wrong MPIN attempts. For your security, please sign in again.',
                        401, code='SESSION_ENDED')
            clear_refresh_cookie(resp)
            return resp
        db.session.commit()
        return fail('Incorrect MPIN.', 401, code='MPIN_INVALID', attempts_remaining=remaining)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'unlock')


@router.post('/webauthn/options', summary='Biometric unlock: challenge',
             description='Get a WebAuthn challenge to unlock with fingerprint / Face ID.',
             dependencies=[rate_limit('20 per minute')])
def biometric_unlock_options(request: Request):
    try:
        session, err = session_from_cookie(request)
        if err:
            return err
        creds = session.user.webauthn_credentials.all()
        if not creds:
            return fail('Biometric unlock is not set up on this account.', 400, code='BIOMETRIC_NOT_SET')
        opts = webauthn_helper.authentication_options(session, creds)
        db.session.commit()
        return ok({'options': opts})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'webauthn/options')


@router.post('/webauthn/verify', summary='Biometric unlock: verify',
             description='Verify the WebAuthn assertion and unlock.',
             dependencies=[rate_limit('20 per minute')])
def biometric_unlock_verify(request: Request, payload: Optional[WebAuthnAssertionIn] = None):
    try:
        session, err = session_from_cookie(request)
        if err:
            return err
        credential = body_dict(payload).get('credential') or {}
        stored = WebAuthnCredentials.query.filter_by(
            user_id=session.user_id, credential_id=str(credential.get('id', ''))[:512]).first()
        if not stored:
            webauthn_helper._pop_challenge(session)
            db.session.commit()
            return fail('This device key is not registered.', 401, code='BIOMETRIC_FAILED')
        try:
            stored.sign_count = webauthn_helper.verify_authentication(session, credential, stored)
        except Exception as e:
            db.session.commit()          # challenge already consumed
            logger.info(f'[webauthn] assertion rejected: {e.__class__.__name__}')
            return fail('Biometric verification failed. Use your MPIN.', 401, code='BIOMETRIC_FAILED')
        stored.last_used_on = utcnow()
        return _unlock_success(session, 'BIOMETRIC')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'webauthn/verify')


@router.post('/logout', summary='Sign out on this device',
             description='Sign out on this device: revokes the session and clears the cookie.')
def logout(request: Request):
    try:
        session, err = session_from_cookie(request)
        if session:
            revoke_session(session, 'LOGOUT')
            db.session.commit()
            audit('USER_LOGOUT', session.user_id, 'SESSION', session.public_id)
        resp = ok({'message': 'Signed out.'})
        clear_refresh_cookie(resp)
        return resp
    except Exception:
        db.session.rollback()
        return server_error(logger, 'logout')


# ── Profile ─────────────────────────────────────────────────────────────────

@router.get('/me', summary='Current user', description='Current user profile and onboarding state.')
def me(auth: Auth = Depends(auth_required)):
    return ok(user_payload(auth.user))


@router.patch('/me', summary='Update profile',
              description='Complete or update the account details: full_name, email (optional once an email is on file).',
              dependencies=[rate_limit('20 per minute')])
def update_me(payload: Optional[ProfileIn] = None, auth: Auth = Depends(auth_required)):
    try:
        body = body_dict(payload)
        user = auth.user
        v = Validator()
        name, e = validate_name(body.get('full_name'), required=True)
        v.check('full_name', e)
        # Email may be omitted to keep the current address (it is required only when none is on file).
        email, e = validate_email(body.get('email'), required=user.email is None)
        v.check('email', e)
        if not v.ok:
            return v.response()
        email = email or user.email
        other = Users.query.filter(Users.email == email, Users.user_id != user.user_id).first()
        if other:
            return fail('This email address is already used by another account.', 409, code='EMAIL_IN_USE',
                        errors={'email': 'This email address is already used by another account.'})
        if email != user.email:
            user.email_verified_at = None          # a new address must be verified again
        user.full_name, user.email = name, email
        db.session.commit()
        audit('PROFILE_UPDATED', user.user_id)
        return ok(user_payload(user))
    except IntegrityError:
        db.session.rollback()
        return fail('This email address is already used by another account.', 409, code='EMAIL_IN_USE',
                    errors={'email': 'This email address is already used by another account.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'me/patch')


# ── Email verification ──────────────────────────────────────────────────────

@router.post('/email/send', summary='Send email verification code',
             description="Send a 6-digit code to the user's email address.",
             dependencies=[rate_limit('5 per minute')])
def send_email_otp(auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        cfg = config
        if not user.email:
            return fail('Add your email address first.', 400, code='EMAIL_MISSING')
        if user.email_verified_at:
            return fail('Your email address is already verified.', 409, code='ALREADY_VERIFIED')
        if not email_configured():
            return fail('Email verification is not available: no email provider is configured.', 503,
                        code='EMAIL_PROVIDER_NOT_CONFIGURED')
        now = utcnow()
        q = EmailVerifications.query.filter_by(user_id=user.user_id)
        last = q.order_by(EmailVerifications.created_on.desc()).first()
        if last and (now - last.created_on).total_seconds() < cfg['OTP_RESEND_COOLDOWN_SECONDS']:
            wait = cfg['OTP_RESEND_COOLDOWN_SECONDS'] - int((now - last.created_on).total_seconds())
            return fail(f'Please wait {wait}s before requesting another code.', 429,
                        code='OTP_COOLDOWN', retry_after=wait)
        if q.filter(EmailVerifications.created_on >= now - timedelta(hours=1)).count() >= cfg['OTP_MAX_PER_HOUR']:
            return fail('Too many codes requested. Please try again later.', 429, code='OTP_LIMIT')

        EmailVerifications.query.filter_by(user_id=user.user_id, status=EmailVerificationStatus.PENDING)                 .update({'status': EmailVerificationStatus.SUPERSEDED})
        code = f'{secrets.randbelow(10 ** cfg["OTP_LENGTH"]):0{cfg["OTP_LENGTH"]}d}'
        ev = EmailVerifications(user_id=user.user_id, email=user.email, otp_hash=generate_password_hash(code),
                                max_attempts=cfg['OTP_MAX_ATTEMPTS'],
                                expires_at=now + timedelta(seconds=cfg['OTP_TTL_SECONDS']))
        db.session.add(ev)
        db.session.commit()

        result = send_verification_email(user.email, code)
        if not result['success']:
            ev.status = EmailVerificationStatus.FAILED
            db.session.commit()
            return fail('Could not send the email. Please try again.', 502, code='EMAIL_SEND_FAILED')
        body = {'message': 'Code sent.', 'email': user.masked_email, 'expires_in': cfg['OTP_TTL_SECONDS'],
                'resend_after': cfg['OTP_RESEND_COOLDOWN_SECONDS'],
                'dev_console_otp': result['provider'] == 'console'}
        # Development only (console email provider, refused in PROD): show the code on screen.
        if result['provider'] == 'console' and cfg['APP_ENV'] != 'PROD':
            body['dev_otp'] = code
        return ok(body)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'email/send')


@router.post('/email/verify', summary='Verify email code', description='Verify the email code. Body: otp.',
             dependencies=[rate_limit('10 per minute')])
def verify_email_otp(payload: Optional[OtpIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        code, err = validate_otp(body_dict(payload).get('otp'))
        if err:
            return fail(err, 400, code='VALIDATION_ERROR', errors={'otp': err})
        ev = (EmailVerifications.query.filter_by(user_id=user.user_id, email=user.email,
                                                 status=EmailVerificationStatus.PENDING)
              .order_by(EmailVerifications.created_on.desc()).first())
        if not ev:
            return fail('No active code. Please request a new one.', 400, code='OTP_NOT_FOUND')
        if utcnow() > ev.expires_at:
            ev.status = EmailVerificationStatus.EXPIRED
            db.session.commit()
            return fail('Code expired. Please request a new one.', 400, code='OTP_EXPIRED')
        ev.attempts += 1
        if not check_password_hash(ev.otp_hash, code):
            remaining = ev.max_attempts - ev.attempts
            if remaining <= 0:
                ev.status = EmailVerificationStatus.FAILED
            db.session.commit()
            return fail('Incorrect code.' if remaining > 0 else 'Too many wrong attempts. Request a new code.',
                        400, code='OTP_INVALID', attempts_remaining=max(remaining, 0))
        ev.status, ev.verified_at = EmailVerificationStatus.VERIFIED, utcnow()
        user.email_verified_at = utcnow()
        mark_complete_if_done(user)
        db.session.commit()
        audit('EMAIL_VERIFIED', user.user_id)
        return ok(user_payload(user))
    except Exception:
        db.session.rollback()
        return server_error(logger, 'email/verify')


# ── Notification preferences ────────────────────────────────────────────────

@router.patch('/preferences', summary='Notification preferences',
              description='Update email alert preferences. Body (booleans): payment_alerts, login_alerts, '
                          'reminders_enabled (due-date reminders), remind_cards, remind_bills, remind_loans.',
              dependencies=[rate_limit('30 per minute')])
def preferences(payload: Optional[PreferencesIn] = None, auth: Auth = Depends(auth_required)):
    try:
        body = body_dict(payload)
        user = auth.user
        for key in ('payment_alerts', 'login_alerts', 'reminders_enabled', 'remind_cards', 'remind_bills', 'remind_loans'):
            if key in body:
                if not isinstance(body[key], bool):
                    return fail('Use true or false.', 400, code='VALIDATION_ERROR', errors={key: 'Use true or false.'})
                setattr(user, key, body[key])
        db.session.commit()
        audit('PREFERENCES_UPDATED', user.user_id,
              details={k: getattr(user, k) for k in ('payment_alerts', 'login_alerts', 'reminders_enabled', 'remind_cards', 'remind_bills', 'remind_loans')})
        return ok(user_payload(user))
    except Exception:
        db.session.rollback()
        return server_error(logger, 'preferences')
