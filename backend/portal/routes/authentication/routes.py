"""
Customer registration, email + password login with a one-time code sent to the registered
email, session refresh, app unlock (MPIN or biometric) and logout.

Flow:
  /register      name, mobile, email, password → the account is saved (no session).
  /login         email + password → a 5-digit code is emailed to the account's registered
                 address; returns a challenge_id for this login attempt only.
  /login/resend  challenge_id → a new code to the same registered address (old code void).
  /login/verify  challenge_id + code → session (refresh token in an httpOnly cookie) and an
                 access token. The code also verifies the email address.
On every app open the SPA calls /session; an idle-locked session is unlocked with the MPIN
(/unlock) or biometrics (/webauthn/verify).

Login codes are never returned by the API, written to logs or stored in clear: only an HMAC
keyed with the server secret and the challenge id is kept.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from flask import current_app, request
from flask_restx import Resource
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from portal import db
from portal.extensions import limiter
from portal.helpers import webauthn_helper
from portal.helpers.audit import audit
from portal.helpers.auth import (
    auth_required, clear_refresh_cookie, create_session, current_user, is_locked,
    issue_access_token, revoke_all_sessions, revoke_session, rotate_refresh, session_from_cookie,
    set_refresh_cookie,
)
from portal.helpers.email import email_configured, login_email_configured, send_login_code_email, send_verification_email
from portal.helpers.mpin import check_mpin
from portal.helpers.notify import login_alert
from portal.helpers.onboarding import mark_complete_if_done, status_for
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import (
    PASSWORD_MAX, Validator, normalize_mobile, validate_email, validate_login_otp, validate_name, validate_otp,
    validate_password,
)
from portal.models.base import iso, utcnow
from portal.models.email_verifications import EmailVerifications, EmailVerificationStatus
from portal.models.login_challenges import LoginChallenges, LoginChallengeStatus as LCS
from portal.models.users import Users, UserStatus
from portal.models.webauthn_credentials import WebAuthnCredentials

from . import ns, logger

# A login attempt can be resumed (resend / verify) for this long after the password check.
LOGIN_CHALLENGE_MAX_AGE = timedelta(minutes=30)
CODE_SENT_MESSAGE = 'A 5-digit verification code has been sent to your registered email address.'


def _json():
    return request.get_json(silent=True) or {}


def user_payload(user):
    return {
        'user_id': user.public_id,
        'full_name': user.full_name,
        'email': user.masked_email,
        'email_verified': user.email_verified_at is not None,
        'mobile_number': user.masked_mobile,
        'has_mpin': bool(user.mpin_hash),
        'biometric_enabled': user.webauthn_credentials.count() > 0,
        'notifications': {'payment_alerts': bool(user.payment_alerts), 'login_alerts': bool(user.login_alerts),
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
            'expires_in': int(current_app.config['JWT_ACCESS_TOKEN_EXPIRES'].total_seconds()),
            'user': user_payload(user)}
    body.update(extra or {})
    resp = ok(body, status)
    set_refresh_cookie(resp, raw_refresh)
    return resp


# ── Login-code helpers ──────────────────────────────────────────────────────

_dummy_password_hash = None


def _dummy_hash():
    """Checked when the email is unknown, so a wrong email and a wrong password take as long."""
    global _dummy_password_hash
    if _dummy_password_hash is None:
        _dummy_password_hash = generate_password_hash(secrets.token_urlsafe(16))
    return _dummy_password_hash


def _code_hash(challenge, code):
    key = current_app.config['SECRET_KEY'].encode('utf-8')
    return hmac.new(key, f'login:{challenge.public_id}:{code}'.encode('utf-8'), hashlib.sha256).hexdigest()


def _new_code():
    n = current_app.config['LOGIN_OTP_LENGTH']
    return f'{secrets.randbelow(10 ** n):0{n}d}'


def _email_rate_key():
    email, _ = validate_email(_json().get('email'))
    return 'login-email:' + (email or '-')


def _challenge_rate_key():
    return 'login-challenge:' + str(_json().get('challenge_id') or '-')[:32]


def _codes_sent_last_hour(user_id):
    since = utcnow() - timedelta(hours=1)
    rows = LoginChallenges.query.filter(LoginChallenges.user_id == user_id,
                                        LoginChallenges.last_sent_at >= since).all()
    return sum(r.send_count for r in rows)


def _restart(message='This sign-in attempt has ended. Please sign in again.'):
    return fail(message, 400, code='LOGIN_RESTART')


def _find_challenge(lock=False):
    """The login attempt named by challenge_id, if it can still be used; else None."""
    cid = str(_json().get('challenge_id') or '').strip()[:32]
    if not cid:
        return None
    q = LoginChallenges.query.filter_by(public_id=cid)
    if lock:
        q = q.with_for_update()
    ch = q.first()
    if ch is None or ch.status in (LCS.VERIFIED, LCS.SUPERSEDED):
        return None
    if utcnow() - ch.created_on > LOGIN_CHALLENGE_MAX_AGE:
        return None
    user = ch.user
    # The code only ever goes to the account's current registered address.
    if user.status != UserStatus.ACTIVE or user.email != ch.email:
        return None
    return ch


def _deliver_code(ch, code):
    """Email the code; on failure the attempt stays resumable with an immediate resend."""
    cfg = current_app.config
    if not send_login_code_email(ch.email, code, ch.user.full_name):
        ch.status = LCS.SEND_FAILED
        db.session.commit()
        audit('LOGIN_CODE_SEND_FAILED', ch.user_id, 'LOGIN', ch.public_id, status='FAILED')
        return fail('We could not send the verification code right now. Please try again in a moment.', 502,
                    code='EMAIL_SEND_FAILED', challenge_id=ch.public_id, resend_after=0)
    return ok({'challenge_id': ch.public_id, 'message': CODE_SENT_MESSAGE, 'email': ch.user.masked_email,
               'code_length': cfg['LOGIN_OTP_LENGTH'], 'expires_in': cfg['LOGIN_OTP_TTL_SECONDS'],
               'resend_after': cfg['LOGIN_OTP_RESEND_COOLDOWN_SECONDS']})


# ── Registration ────────────────────────────────────────────────────────────

@ns.route('/register')
class Register(Resource):
    @ns.doc(description='Create a customer account: full_name, mobile_number, email, password, confirm_password. '
                        'No session is started — the user then signs in with email + password + email code.')
    @limiter.limit('5 per minute')
    @limiter.limit('20 per hour')
    def post(self):
        try:
            body = _json()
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

            if Users.query.filter_by(email=email).first():
                msg = 'An account with this email address already exists. Sign in instead.'
                return fail(msg, 409, code='EMAIL_IN_USE', errors={'email': msg})
            if Users.query.filter_by(mobile_number=mobile).first():
                msg = 'An account with this mobile number already exists.'
                return fail(msg, 409, code='MOBILE_IN_USE', errors={'mobile_number': msg})

            now = utcnow()
            user = Users(full_name=name, mobile_number=mobile, email=email, status=UserStatus.ACTIVE,
                         password_hash=generate_password_hash(password), password_set_at=now)
            db.session.add(user)
            db.session.commit()
            audit('USER_REGISTERED', user.user_id, 'USER', user.public_id)
            return ok({'message': 'Account created. Sign in with your email and password.',
                       'email': user.email}, 201)
        except IntegrityError:
            db.session.rollback()
            return fail('An account with this email address or mobile number already exists.', 409, code='CONFLICT')
        except Exception:
            db.session.rollback()
            return server_error(logger, 'register')


# ── Login: email + password → code to the registered email ──────────────────

@ns.route('/login')
class Login(Resource):
    @ns.doc(description="Check email + password. When correct, a 5-digit code is emailed to the account's "
                        'registered address and a challenge_id for this attempt is returned. A wrong email '
                        'and a wrong password get the same answer.')
    @limiter.limit('10 per minute')
    @limiter.limit('10 per 15 minutes', key_func=_email_rate_key)
    def post(self):
        try:
            body = _json()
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
            if not (stored and valid and len(password) <= PASSWORD_MAX):
                audit('LOGIN_FAILED', user.user_id if user else None, 'LOGIN', status='FAILED')
                return fail('Incorrect email or password.', 401, code='INVALID_CREDENTIALS')
            if user.status != UserStatus.ACTIVE:
                return fail('This account is suspended. Contact support.', 403, code='ACCOUNT_INACTIVE')
            if not login_email_configured():
                return fail('Sign-in is temporarily unavailable: email delivery is not configured.', 503,
                            code='EMAIL_PROVIDER_NOT_CONFIGURED')

            cfg = current_app.config
            if _codes_sent_last_hour(user.user_id) >= cfg['LOGIN_OTP_MAX_PER_HOUR']:
                return fail('Too many verification codes requested. Please try again later.', 429, code='OTP_LIMIT')

            # A new login attempt replaces any earlier one: its code stops working.
            LoginChallenges.query.filter(LoginChallenges.user_id == user.user_id,
                                         LoginChallenges.status.in_([LCS.PENDING, LCS.SEND_FAILED, LCS.FAILED])) \
                .update({'status': LCS.SUPERSEDED}, synchronize_session=False)
            now = utcnow()
            ch = LoginChallenges(user_id=user.user_id, email=user.email, otp_hash='-', status=LCS.PENDING,
                                 expires_at=now + timedelta(seconds=cfg['LOGIN_OTP_TTL_SECONDS']),
                                 last_sent_at=now, send_count=1, ip_address=(request.remote_addr or '')[:64])
            db.session.add(ch)
            db.session.flush()                      # assigns public_id, which keys the code hash
            code = _new_code()
            ch.otp_hash = _code_hash(ch, code)
            db.session.commit()
            audit('LOGIN_PASSWORD_OK', user.user_id, 'LOGIN', ch.public_id)
            return _deliver_code(ch, code)
        except Exception:
            db.session.rollback()
            return server_error(logger, 'login')


@ns.route('/login/resend')
class LoginResend(Resource):
    @ns.doc(description='Send a new code for this login attempt (challenge_id) to the same registered address. '
                        'Allowed once the 60-second cooldown has passed; the previous code stops working.')
    @limiter.limit('5 per minute')
    @limiter.limit('6 per 15 minutes', key_func=_challenge_rate_key)
    def post(self):
        try:
            ch = _find_challenge(lock=True)
            if ch is None:
                db.session.rollback()
                return _restart()
            cfg = current_app.config
            now = utcnow()
            if ch.status != LCS.SEND_FAILED:
                waited = (now - ch.last_sent_at).total_seconds()
                if waited < cfg['LOGIN_OTP_RESEND_COOLDOWN_SECONDS']:
                    wait = int(cfg['LOGIN_OTP_RESEND_COOLDOWN_SECONDS'] - waited) + 1
                    db.session.rollback()
                    return fail(f'Please wait {wait}s before requesting a new code.', 429,
                                code='OTP_COOLDOWN', retry_after=wait)
            if ch.send_count >= cfg['LOGIN_OTP_MAX_SENDS']:
                db.session.rollback()
                return _restart('Too many codes requested for this sign-in. Please sign in again.')
            if _codes_sent_last_hour(ch.user_id) >= cfg['LOGIN_OTP_MAX_PER_HOUR']:
                db.session.rollback()
                return fail('Too many verification codes requested. Please try again later.', 429, code='OTP_LIMIT')

            code = _new_code()
            ch.otp_hash = _code_hash(ch, code)      # the previous code no longer matches
            ch.status, ch.attempts = LCS.PENDING, 0
            ch.expires_at = now + timedelta(seconds=cfg['LOGIN_OTP_TTL_SECONDS'])
            ch.last_sent_at, ch.send_count = now, ch.send_count + 1
            db.session.commit()
            audit('LOGIN_CODE_RESENT', ch.user_id, 'LOGIN', ch.public_id)
            return _deliver_code(ch, code)
        except Exception:
            db.session.rollback()
            return server_error(logger, 'login/resend')


@ns.route('/login/verify')
class LoginVerify(Resource):
    @ns.doc(description='Verify the emailed code for this login attempt (challenge_id + otp). On success the '
                        'session starts (refresh token in an httpOnly cookie) and an access token is returned.')
    @limiter.limit('10 per minute')
    @limiter.limit('30 per 15 minutes', key_func=_challenge_rate_key)
    def post(self):
        try:
            code, err = validate_login_otp(_json().get('otp'))
            if err:
                return fail(err, 400, code='VALIDATION_ERROR', errors={'otp': err})
            ch = _find_challenge(lock=True)
            if ch is None:
                db.session.rollback()
                return _restart()
            cfg = current_app.config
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
                remaining = cfg['LOGIN_OTP_MAX_ATTEMPTS'] - ch.attempts
                if remaining <= 0:
                    ch.status = LCS.FAILED
                db.session.commit()
                audit('LOGIN_CODE_INVALID', ch.user_id, 'LOGIN', ch.public_id, status='FAILED')
                if remaining <= 0:
                    return fail('Too many incorrect codes. Request a new code.', 400, code='OTP_ATTEMPTS_EXCEEDED',
                                attempts_remaining=0)
                return fail(f'Incorrect code. {remaining} attempt{"" if remaining == 1 else "s"} left.', 400,
                            code='OTP_INVALID', attempts_remaining=remaining)

            now = utcnow()
            ch.status, ch.verified_at = LCS.VERIFIED, now        # single use
            user = ch.user
            if user.email_verified_at is None:
                user.email_verified_at = now                     # the code proves the address
            mark_complete_if_done(user)
            first_login = user.last_login is None
            user.last_login = now
            session, raw = create_session(user)
            db.session.commit()
            audit('USER_LOGIN', user.user_id, 'SESSION', session.public_id, details={'method': 'PASSWORD_EMAIL_OTP'})
            if not first_login:
                login_alert(user, request.headers.get('User-Agent'))
            return _session_response(user, session, raw, {'is_new_user': first_login, 'requires_unlock': False})
        except Exception:
            db.session.rollback()
            return server_error(logger, 'login/verify')


# ── Session on this device ──────────────────────────────────────────────────

@ns.route('/session')
class DeviceSession(Resource):
    @ns.doc(description='Is there a signed-in session on this device (refresh cookie)? '
                        'Used on app open to decide between the lock screen and sign-in.')
    def get(self):
        session, err = session_from_cookie()
        if err:
            return ok({'has_session': False})
        return ok({'has_session': True, 'idle_locked': is_locked(session), 'user': _lock_payload(session.user)})


@ns.route('/refresh')
class Refresh(Resource):
    @ns.doc(description='Silently renew the access token while the app is in use. '
                        'Refused once the session is idle-locked.')
    @limiter.limit('30 per minute')
    def post(self):
        try:
            session, err = session_from_cookie()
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


@ns.route('/unlock')
class UnlockWithMpin(Resource):
    @ns.doc(description='Unlock the app on this device with the 4-digit MPIN. Too many wrong MPINs '
                        'sign out every device; the user must then sign in again.')
    @limiter.limit('10 per minute')
    def post(self):
        try:
            session, err = session_from_cookie()
            if err:
                return err
            user = session.user
            if not user.mpin_hash:
                return fail('No MPIN set. Please sign in again.', 400, code='MPIN_NOT_SET')
            if check_mpin(user.mpin_hash, str(_json().get('mpin') or '')[:8]):
                return _unlock_success(session, 'MPIN')

            user.mpin_failed_attempts += 1
            remaining = current_app.config['MPIN_MAX_ATTEMPTS'] - user.mpin_failed_attempts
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


@ns.route('/webauthn/options')
class BiometricUnlockOptions(Resource):
    @ns.doc(description='Get a WebAuthn challenge to unlock with fingerprint / Face ID.')
    @limiter.limit('20 per minute')
    def post(self):
        try:
            session, err = session_from_cookie()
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


@ns.route('/webauthn/verify')
class BiometricUnlockVerify(Resource):
    @ns.doc(description='Verify the WebAuthn assertion and unlock.')
    @limiter.limit('20 per minute')
    def post(self):
        try:
            session, err = session_from_cookie()
            if err:
                return err
            credential = _json().get('credential') or {}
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


@ns.route('/logout')
class Logout(Resource):
    @ns.doc(description='Sign out on this device: revokes the session and clears the cookie.')
    def post(self):
        try:
            session, err = session_from_cookie()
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

@ns.route('/me')
class Me(Resource):
    @ns.doc(description='Current user profile and onboarding state.')
    @auth_required
    def get(self):
        return ok(user_payload(current_user()))

    @ns.doc(description='Complete or update the account details: full_name, email (optional once an email is on file).')
    @limiter.limit('20 per minute')
    @auth_required
    def patch(self):
        try:
            body = _json()
            user = current_user()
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

@ns.route('/email/send')
class SendEmailOTP(Resource):
    @ns.doc(description="Send a 6-digit code to the user's email address.")
    @limiter.limit('5 per minute')
    @auth_required
    def post(self):
        try:
            user = current_user()
            cfg = current_app.config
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


@ns.route('/email/verify')
class VerifyEmailOTP(Resource):
    @ns.doc(description='Verify the email code. Body: otp.')
    @limiter.limit('10 per minute')
    @auth_required
    def post(self):
        try:
            user = current_user()
            code, err = validate_otp(_json().get('otp'))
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

@ns.route('/preferences')
class Preferences(Resource):
    @ns.doc(description='Update email alert preferences. Body: payment_alerts, login_alerts (booleans).')
    @limiter.limit('30 per minute')
    @auth_required
    def patch(self):
        try:
            body = _json()
            user = current_user()
            for key in ('payment_alerts', 'login_alerts'):
                if key in body:
                    if not isinstance(body[key], bool):
                        return fail('Use true or false.', 400, code='VALIDATION_ERROR', errors={key: 'Use true or false.'})
                    setattr(user, key, body[key])
            db.session.commit()
            audit('PREFERENCES_UPDATED', user.user_id,
                  details={'payment_alerts': user.payment_alerts, 'login_alerts': user.login_alerts})
            return ok(user_payload(user))
        except Exception:
            db.session.rollback()
            return server_error(logger, 'preferences')
