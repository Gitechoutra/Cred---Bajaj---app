"""
Forgot password and account deletion (customers only).

    POST /v1/authentication/password/forgot   email → a 6-digit code to that address (if it has an account)
    POST /v1/authentication/password/resend   reset_id → a new code (the previous one stops working)
    POST /v1/authentication/password/reset    reset_id + code + new password → password changed, every
                                              device signed out, "password changed" email sent
    POST /v1/authentication/account/delete    password + confirm "DELETE" → the account is closed and its
                                              personal data erased (payment records are kept, as the law requires)

/password/forgot answers the same way whether or not the email has an account, and never returns
the code (except with the development-only console email provider).
"""

import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Any, Optional

from fastapi import Depends, Request
from sqlalchemy import or_
from werkzeug.security import check_password_hash, generate_password_hash

from portal import db
from portal.context import client_ip
from portal.helpers import devices
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required, clear_refresh_cookie, revoke_all_sessions, revoke_session
from portal.helpers.email import email_configured, send_email, send_password_reset_email
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import PASSWORD_MAX, Validator, validate_email, validate_password
from portal.models.bill_pay import BillPayments, SavedBillers
from portal.models.card_transfers import BankAccountStatus, BankAccounts, CardTransfers, TransferStatus
from portal.models.card_bills import CardBills
from portal.models.reminders import ReminderLogs
from portal.models.support import SupportTickets
from portal.models.base import new_public_id, utcnow
from portal.models.card_link_attempts import CardLinkAttempts
from portal.models.email_verifications import EmailVerifications
from portal.models.linked_cards import LinkedCards, LinkedCardStatus
from portal.models.login_challenges import LoginChallenges
from portal.models.otp_verifications import OTPVerifications
from portal.models.password_resets import PasswordResets, PasswordResetStatus as PRS
from portal.models.qr_payments import QrPayments
from portal.models.user_sessions import SessionStatus, UserSessions
from portal.models.users import UserRole, Users, UserStatus
from portal.models.webauthn_credentials import WebAuthnCredentials
from portal.ratelimit import json_body, rate_limit
from portal.schemas import ChangePasswordIn, RequestBody, _f, body_dict
from portal.settings import app_logger, config

from . import logger, router

RESET_MAX_AGE = timedelta(minutes=30)
SENT_MESSAGE = 'If an account exists for this email, we have sent a 6-digit code to it.'


class ForgotPasswordIn(RequestBody):
    email: Any = _f('Registered email address', 'asha@example.com')


class ResetResendIn(RequestBody):
    reset_id: Any = _f('reset_id returned by /password/forgot')


class ResetPasswordIn(ResetResendIn):
    otp: Any = _f('The 6-digit code emailed to the registered address', '123456')
    password: Any = _f('New password: 8–128 characters with a letter and a number', 'NewSecret123')
    confirm_password: Any = _f('Same as password', 'NewSecret123')


class DeleteAccountIn(RequestBody):
    password: Any = _f('Current password')
    confirm: Any = _f('Type DELETE to confirm', 'DELETE')


# ── Helpers ─────────────────────────────────────────────────────────────────

def _code_hash(reset, code):
    key = config['SECRET_KEY'].encode('utf-8')
    return hmac.new(key, f'reset:{reset.public_id}:{code}'.encode('utf-8'), hashlib.sha256).hexdigest()


def _new_code():
    n = config['PASSWORD_RESET_CODE_LENGTH']
    return f'{secrets.randbelow(10 ** n):0{n}d}'


def _mask(email):
    local, _, domain = email.partition('@')
    return f'{local[:2]}•••@{domain}'


def _payload(reset_id, email, dev_code=None):
    out = {'reset_id': reset_id, 'message': SENT_MESSAGE, 'email': _mask(email),
           'code_length': config['PASSWORD_RESET_CODE_LENGTH'], 'expires_in': config['PASSWORD_RESET_TTL_SECONDS'],
           'resend_after': config['PASSWORD_RESET_RESEND_COOLDOWN_SECONDS']}
    if dev_code is not None:
        # Development only (console email provider, refused in PROD): show the code on screen.
        out.update(dev_console_otp=True, dev_otp=dev_code)
    return out


def _sends_last_hour(user_id):
    since = utcnow() - timedelta(hours=1)
    return sum(r.send_count for r in PasswordResets.query.filter(PasswordResets.user_id == user_id,
                                                                 PasswordResets.last_sent_at >= since))


def _deliver(reset, code):
    """Email the code. Returns the dev code to show (console provider only) or None."""
    result = send_password_reset_email(reset.email, code, reset.user.full_name)
    if not result.get('success'):
        reset.status = PRS.SEND_FAILED
        db.session.commit()
        audit('PASSWORD_RESET_SEND_FAILED', reset.user_id, 'PASSWORD_RESET', reset.public_id, status='FAILED')
        return None
    if result.get('provider') == 'console' and config['APP_ENV'] != 'PROD':
        return code
    return None


def _find_reset(body, lock=False):
    rid = str(body.get('reset_id') or '').strip()[:32]
    if not rid:
        return None
    q = PasswordResets.query.filter_by(public_id=rid)
    if lock:
        q = q.with_for_update()
    reset = q.first()
    if reset is None or reset.status in (PRS.USED, PRS.SUPERSEDED):
        return None
    if utcnow() - reset.created_on > RESET_MAX_AGE:
        return None
    user = reset.user
    if user.role != UserRole.USER or user.status != UserStatus.ACTIVE or user.email != reset.email:
        return None
    return reset


def _invalid():
    return fail('This reset request has ended. Request a new code.', 400, code='RESET_INVALID')


async def _email_key(request: Request):
    email, _ = validate_email((await json_body(request)).get('email'))
    return 'reset-email:' + (email or '-')


async def _reset_key(request: Request):
    return 'reset-id:' + str((await json_body(request)).get('reset_id') or '-')[:32]


# ── Forgot password ─────────────────────────────────────────────────────────

@router.post('/password/forgot', summary='Forgot password: send a code',
             description='Emails a 6-digit code to the address if it belongs to a customer account. The answer is '
                         'the same either way, and returns a reset_id for /password/reset.',
             dependencies=[rate_limit('5 per minute'), rate_limit('5 per 15 minutes', key_func=_email_key)])
def forgot_password(request: Request, payload: Optional[ForgotPasswordIn] = None):
    try:
        email, err = validate_email(body_dict(payload).get('email'), required=True)
        if err:
            return fail(err, 400, code='VALIDATION_ERROR', errors={'email': err})
        if not email_configured():
            return fail('Password reset is temporarily unavailable: email delivery is not configured.', 503,
                        code='EMAIL_PROVIDER_NOT_CONFIGURED')

        user = Users.query.filter_by(email=email, role=UserRole.USER).first()
        if user is None or user.status != UserStatus.ACTIVE or not user.password_hash:
            return ok(_payload(new_public_id(), email))                  # same answer, nothing sent
        if _sends_last_hour(user.user_id) >= config['PASSWORD_RESET_MAX_PER_HOUR']:
            audit('PASSWORD_RESET_LIMIT', user.user_id, 'PASSWORD_RESET', status='FAILED')
            return ok(_payload(new_public_id(), email))

        PasswordResets.query.filter(PasswordResets.user_id == user.user_id,
                                    PasswordResets.status.in_([PRS.PENDING, PRS.SEND_FAILED, PRS.FAILED])) \
            .update({'status': PRS.SUPERSEDED}, synchronize_session=False)
        now = utcnow()
        reset = PasswordResets(user_id=user.user_id, email=user.email, otp_hash='-', status=PRS.PENDING,
                               expires_at=now + timedelta(seconds=config['PASSWORD_RESET_TTL_SECONDS']),
                               last_sent_at=now, send_count=1, ip_address=client_ip(request))
        db.session.add(reset)
        db.session.flush()
        code = _new_code()
        reset.otp_hash = _code_hash(reset, code)
        db.session.commit()
        audit('PASSWORD_RESET_REQUESTED', user.user_id, 'PASSWORD_RESET', reset.public_id)
        return ok(_payload(reset.public_id, email, _deliver(reset, code)))
    except Exception:
        db.session.rollback()
        return server_error(logger, 'password/forgot')


@router.post('/password/resend', summary='Forgot password: resend the code',
             dependencies=[rate_limit('5 per minute'), rate_limit('6 per 15 minutes', key_func=_reset_key)])
def resend_reset_code(payload: Optional[ResetResendIn] = None):
    try:
        reset = _find_reset(body_dict(payload), lock=True)
        if reset is None:
            db.session.rollback()
            return _invalid()
        now = utcnow()
        if reset.status != PRS.SEND_FAILED:
            waited = (now - reset.last_sent_at).total_seconds()
            if waited < config['PASSWORD_RESET_RESEND_COOLDOWN_SECONDS']:
                wait = int(config['PASSWORD_RESET_RESEND_COOLDOWN_SECONDS'] - waited) + 1
                db.session.rollback()
                return fail(f'Please wait {wait}s before requesting a new code.', 429, code='OTP_COOLDOWN',
                            retry_after=wait)
        if (reset.send_count >= config['PASSWORD_RESET_MAX_SENDS']
                or _sends_last_hour(reset.user_id) >= config['PASSWORD_RESET_MAX_PER_HOUR']):
            db.session.rollback()
            return fail('Too many codes requested. Please try again later.', 429, code='OTP_LIMIT')
        code = _new_code()
        reset.otp_hash = _code_hash(reset, code)
        reset.status, reset.attempts = PRS.PENDING, 0
        reset.expires_at = now + timedelta(seconds=config['PASSWORD_RESET_TTL_SECONDS'])
        reset.last_sent_at, reset.send_count = now, reset.send_count + 1
        db.session.commit()
        audit('PASSWORD_RESET_RESENT', reset.user_id, 'PASSWORD_RESET', reset.public_id)
        return ok(_payload(reset.public_id, reset.email, _deliver(reset, code)))
    except Exception:
        db.session.rollback()
        return server_error(logger, 'password/resend')


@router.post('/password/reset', summary='Forgot password: set a new password',
             description='reset_id + the emailed code + the new password. Signs the account out everywhere.',
             dependencies=[rate_limit('10 per minute'), rate_limit('20 per 15 minutes', key_func=_reset_key)])
def reset_password(payload: Optional[ResetPasswordIn] = None):
    try:
        body = body_dict(payload)
        v = Validator()
        code = str(body.get('otp') or '').strip()
        n = config['PASSWORD_RESET_CODE_LENGTH']
        if not (code.isdigit() and len(code) == n):
            v.check('otp', f'Enter the {n}-digit code.')
        password, e = validate_password(body.get('password'))
        v.check('password', e)
        if password and body.get('confirm_password') != password:
            v.check('confirm_password', 'Passwords do not match.')
        if not v.ok:
            return v.response()

        reset = _find_reset(body, lock=True)
        if reset is None:
            db.session.rollback()
            return _invalid()
        if reset.status == PRS.SEND_FAILED:
            db.session.rollback()
            return fail('The code was not sent. Request a new code.', 400, code='OTP_NOT_SENT')
        if reset.status == PRS.FAILED:
            db.session.rollback()
            return fail('Too many incorrect codes. Request a new code.', 400, code='OTP_ATTEMPTS_EXCEEDED',
                        attempts_remaining=0)
        if reset.status == PRS.EXPIRED or utcnow() > reset.expires_at:
            reset.status = PRS.EXPIRED
            db.session.commit()
            return fail('This code has expired. Request a new code.', 400, code='OTP_EXPIRED')

        reset.attempts += 1
        if not hmac.compare_digest(_code_hash(reset, code), reset.otp_hash):
            remaining = config['PASSWORD_RESET_MAX_ATTEMPTS'] - reset.attempts
            if remaining <= 0:
                reset.status = PRS.FAILED
            db.session.commit()
            audit('PASSWORD_RESET_CODE_INVALID', reset.user_id, 'PASSWORD_RESET', reset.public_id, status='FAILED')
            if remaining <= 0:
                return fail('Too many incorrect codes. Request a new code.', 400, code='OTP_ATTEMPTS_EXCEEDED',
                            attempts_remaining=0)
            return fail(f'Incorrect code. {remaining} attempt{"" if remaining == 1 else "s"} left.', 400,
                        code='OTP_INVALID', attempts_remaining=remaining, errors={'otp': 'Incorrect code.'})

        user = reset.user
        if user.password_hash and check_password_hash(user.password_hash, password):
            db.session.commit()                       # the attempt still counts
            msg = 'Choose a password different from your current one.'
            return fail(msg, 400, code='VALIDATION_ERROR', errors={'password': msg})

        now = utcnow()
        user.password_hash, user.password_set_at = generate_password_hash(password), now
        if user.email_verified_at is None:
            user.email_verified_at = now              # the code proves the address
        reset.status, reset.used_at = PRS.USED, now
        revoke_all_sessions(user.user_id, 'PASSWORD_RESET')
        devices.forget_all(user.user_id)
        db.session.commit()
        audit('PASSWORD_RESET_DONE', user.user_id, 'PASSWORD_RESET', reset.public_id)
        try:
            send_email(user.email, f"{config['APP_NAME']}: your password was changed",
                       'The password for your account was just changed and every device was signed out. '
                       "If this wasn't you, reset your password again straight away and contact support.")
        except Exception:
            app_logger.warning('[password/reset] confirmation email failed')
        return ok({'message': 'Your password has been changed. Sign in with your new password.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'password/reset')


# ── Account deletion ────────────────────────────────────────────────────────

def erase_customer(user):
    """Close a customer account: erase personal data, keep the payment records the law requires.
    The caller commits."""
    uid = user.user_id
    for model in (WebAuthnCredentials, QrPayments, EmailVerifications, LoginChallenges, PasswordResets,
                  CardLinkAttempts):
        model.query.filter(model.user_id == uid).delete(synchronize_session=False)
    if user.mobile_number:
        OTPVerifications.query.filter_by(mobile_number=user.mobile_number).delete(synchronize_session=False)
    for card in LinkedCards.query.filter_by(user_id=uid):
        # Only the last 4 digits remain, for the receipts of past payments.
        card.status, card.is_primary, card.identifiers = LinkedCardStatus.REMOVED, False, None
        card.gateway_token_id = card.gateway_token_saved_at = None
        card.nickname = card.holder_name = card.expiry_month = card.expiry_year = card.credit_limit = None
    # Autopay instructions are the customer's settings, not payment records: they go first (they point at cards and bills).
    from portal.models.autopay import AutopayRules, AutopayRuns
    AutopayRuns.query.filter(AutopayRuns.user_id == uid).delete(synchronize_session=False)
    AutopayRules.query.filter(AutopayRules.user_id == uid).delete(synchronize_session=False)
    from portal.models.scratch import ScratchCards
    ScratchCards.query.filter(ScratchCards.user_id == uid).delete(synchronize_session=False)
    # Saved billers go; bill payment records stay (law), without the account details.
    BillPayments.query.filter(BillPayments.user_id == uid).update(
        {'saved_biller_id': None, 'details_encrypted': None}, synchronize_session=False)
    CardTransfers.query.filter(CardTransfers.user_id == uid).update({'saved_biller_id': None}, synchronize_session=False)
    SavedBillers.query.filter(SavedBillers.user_id == uid).delete(synchronize_session=False)
    # Bank accounts: only the last 4 digits / IFSC remain, for the records of past transfers.
    BankAccounts.query.filter(BankAccounts.user_id == uid).update(
        {'status': BankAccountStatus.REMOVED, 'account_number_encrypted': None, 'holder_name': None,
         'name_at_bank': None}, synchronize_session=False)
    # Card bills, reminder history and support conversations are personal data: erase them.
    from portal.models.platform import AppNotifications, CreditScores, OfferRedemptions, ReferralCodes, Referrals, RewardLedger
    from portal.models.tracked_loans import TrackedLoanPayments, TrackedLoans
    Referrals.query.filter(or_(Referrals.referrer_id == uid, Referrals.referee_id == uid)).delete(synchronize_session=False)
    # (Refunds and ledger rows are payment records: kept. They hold no personal data.)
    for model in (CardBills, ReminderLogs, TrackedLoanPayments, TrackedLoans, AppNotifications, CreditScores,
                  OfferRedemptions, ReferralCodes, RewardLedger):
        model.query.filter(model.user_id == uid).delete(synchronize_session=False)
    for t in SupportTickets.query.filter_by(user_id=uid).all():
        db.session.delete(t)                              # cascades to messages, notes, files, history, escalations
    from portal.models.support import PaymentCases
    for c in PaymentCases.query.filter_by(user_id=uid).all():
        db.session.delete(c)                              # support investigations of their payments (and notes)
    revoke_all_sessions(uid, 'ACCOUNT_DELETED')
    devices.forget_all(uid)
    user.full_name = user.email = user.mobile_number = None
    user.password_hash = user.password_set_at = user.mpin_hash = user.mpin_set_at = None
    user.email_verified_at = user.razorpay_customer_id = None
    user.payment_alerts = user.login_alerts = False
    user.status, user.deleted_at = UserStatus.DELETED, utcnow()


@router.post('/account/delete', summary='Delete my account',
             description='Closes the account and erases personal data (name, email, mobile, password, MPIN, '
                         'biometrics, cards, scan history). Payment records are kept for the period the law '
                         'requires, without contact details. Body: password, confirm = "DELETE".',
             dependencies=[rate_limit('5 per minute')])
def delete_account(payload: Optional[DeleteAccountIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        body = body_dict(payload)
        password = body.get('password') if isinstance(body.get('password'), str) else ''
        if str(body.get('confirm') or '').strip() != 'DELETE':
            return fail('Type DELETE to confirm.', 400, code='VALIDATION_ERROR', errors={'confirm': 'Type DELETE to confirm.'})
        if not (user.password_hash and password and len(password) <= PASSWORD_MAX
                and check_password_hash(user.password_hash, password)):
            audit('ACCOUNT_DELETE', user.user_id, status='FAILED', details={'reason': 'password'})
            return fail('Incorrect password.', 400, code='VALIDATION_ERROR', errors={'password': 'Incorrect password.'})
        if CardTransfers.query.filter(CardTransfers.user_id == user.user_id,
                                      CardTransfers.status.in_(TransferStatus.OPEN)).count():
            return fail('A payment is still being processed. Wait for it to finish, then delete your account.',
                        409, code='PAYMENT_IN_PROGRESS')

        email, name = user.email, user.full_name
        erase_customer(user)
        db.session.commit()
        audit('ACCOUNT_DELETED', user.user_id, 'USER', user.public_id)
        if email:
            try:
                send_email(email, f"{config['APP_NAME']}: your account has been deleted",
                           f"Hi {(name or '').split(' ')[0] or 'there'},\n\nYour {config['APP_NAME']} account has been "
                           'closed and your personal details erased. Records of past payments are kept only for as '
                           "long as the law requires. If you didn't do this, contact support immediately.")
            except Exception:
                app_logger.warning('[account/delete] confirmation email failed')
        return clear_refresh_cookie(ok({'message': 'Your account has been deleted.'}))
    except Exception:
        db.session.rollback()
        return server_error(logger, 'account/delete')


@router.post('/password/change', summary='Change my password',
             description='Body: current_password, new_password, confirm_password. Signs every other device out.',
             dependencies=[rate_limit('5 per minute'), rate_limit('20 per hour')])
def change_password(payload: Optional[ChangePasswordIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user, body = auth.user, body_dict(payload)
        current = body.get('current_password') if isinstance(body.get('current_password'), str) else ''
        v = Validator()
        new, e = validate_password(body.get('new_password'))
        v.check('new_password', e)
        if new and body.get('confirm_password') != new:
            v.check('confirm_password', 'Passwords do not match.')
        if not v.ok:
            return v.response()
        if not (user.password_hash and current and len(current) <= PASSWORD_MAX and check_password_hash(user.password_hash, current)):
            audit('PASSWORD_CHANGE', user.user_id, status='FAILED', details={'reason': 'password'})
            return fail('Your current password is incorrect.', 400, code='VALIDATION_ERROR',
                        errors={'current_password': 'Your current password is incorrect.'})
        if check_password_hash(user.password_hash, new):
            return fail('Choose a password you are not already using.', 400, code='VALIDATION_ERROR',
                        errors={'new_password': 'Choose a password you are not already using.'})
        user.password_hash, user.password_set_at = generate_password_hash(new), utcnow()
        for s in UserSessions.query.filter_by(user_id=user.user_id, status=SessionStatus.ACTIVE):
            if s.session_id != auth.session.session_id:
                revoke_session(s, 'PASSWORD_CHANGED')
        db.session.commit()
        devices.forget_all(user.user_id)
        db.session.commit()
        audit('PASSWORD_CHANGED', user.user_id)
        if user.email and user.email_verified_at:
            try:
                send_email(user.email, f"{config['APP_NAME']}: your password was changed",
                           'Your password was just changed and your other devices were signed out. '
                           "If this wasn't you, reset your password and contact support immediately.")
            except Exception:                              # noqa: BLE001
                app_logger.warning('[password/change] email failed')
        return ok({'message': 'Password changed. Your other devices were signed out.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'password/change')
