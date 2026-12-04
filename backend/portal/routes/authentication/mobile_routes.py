"""
Mobile-number verification (and adding / changing the number) for a signed-in user.

    POST /mobile/send     {mobile_number?}  → a 6-digit SMS OTP to that number (default: the number on file)
    POST /mobile/verify   {otp}             → the number becomes the account's verified mobile

Needs an SMS provider (SMS_PROVIDER); without one both return 503 OTP_PROVIDER_NOT_CONFIGURED.
"""

import secrets
from datetime import timedelta
from typing import Optional

from fastapi import Depends, Request
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from portal import db
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required
from portal.helpers.mobile import holder, release_unverified
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.sms import send_otp_sms, sms_configured
from portal.helpers.validators import normalize_mobile, validate_otp
from portal.models.base import utcnow
from portal.models.otp_verifications import OTPPurpose, OTPStatus, OTPVerifications
from portal.ratelimit import rate_limit
from portal.schemas import MobileSendIn, OtpIn, body_dict
from portal.settings import config

from . import logger, router

TAKEN = 'This mobile number is already verified on another account.'


def _masked(m):
    return f'{m[:3]} ••••• {m[-4:]}'


def _pending(user):
    return (OTPVerifications.query.filter_by(user_id=user.user_id, purpose=OTPPurpose.MOBILE_VERIFY,
                                             status=OTPStatus.PENDING)
            .order_by(OTPVerifications.created_on.desc()).first())


@router.post('/mobile/send', summary='Send a mobile verification OTP',
             description='Body: mobile_number (optional — defaults to the number on file; a different number '
                         'adds / changes it once verified).',
             dependencies=[rate_limit('5 per minute'), rate_limit('15 per hour')])
def mobile_send(request: Request, payload: Optional[MobileSendIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        raw = body_dict(payload).get('mobile_number')
        if raw not in (None, ''):
            mobile, err = normalize_mobile(raw)
            if err:
                return fail(err, 400, code='VALIDATION_ERROR', errors={'mobile_number': err})
        else:
            mobile = user.mobile_number
            if not mobile:
                msg = 'Enter your mobile number.'
                return fail(msg, 400, code='VALIDATION_ERROR', errors={'mobile_number': msg})
        if mobile == user.mobile_number and user.mobile_verified_at is not None:
            return ok({'already_verified': True, 'message': 'Your mobile number is already verified.'})
        other = holder(mobile, user.user_id)
        if other is not None and other.mobile_verified_at is not None:
            return fail(TAKEN, 409, code='MOBILE_TAKEN', errors={'mobile_number': TAKEN})
        if not sms_configured():
            return fail('SMS verification is not available yet: no SMS provider is configured.', 503,
                        code='OTP_PROVIDER_NOT_CONFIGURED')

        now = utcnow()
        last = _pending(user)
        cooldown = config['OTP_RESEND_COOLDOWN_SECONDS']
        if last and last.mobile_number == mobile and (now - last.created_on).total_seconds() < cooldown:
            wait = cooldown - int((now - last.created_on).total_seconds())
            return fail(f'Please wait {wait}s before requesting another OTP.', 429, code='OTP_COOLDOWN', retry_after=wait)
        OTPVerifications.query.filter_by(user_id=user.user_id, purpose=OTPPurpose.MOBILE_VERIFY,
                                         status=OTPStatus.PENDING).update({'status': OTPStatus.SUPERSEDED})
        code = f'{secrets.randbelow(10 ** config["OTP_LENGTH"]):0{config["OTP_LENGTH"]}d}'
        otp = OTPVerifications(mobile_number=mobile, user_id=user.user_id, purpose=OTPPurpose.MOBILE_VERIFY,
                               otp_hash=generate_password_hash(code), max_attempts=config['OTP_MAX_ATTEMPTS'],
                               expires_at=now + timedelta(seconds=config['OTP_TTL_SECONDS']),
                               ip_address=(request.client.host if request.client else None))
        db.session.add(otp)
        result = send_otp_sms(mobile, code)
        if not result.get('success'):
            db.session.rollback()
            return fail('Could not send the OTP. Please try again.', 502, code='OTP_SEND_FAILED')
        db.session.commit()
        audit('MOBILE_OTP_SENT', user.user_id, 'USER', user.public_id)
        out = {'destination': _masked(mobile), 'expires_in': config['OTP_TTL_SECONDS'], 'resend_after': cooldown,
               'code_length': config['OTP_LENGTH'], 'message': f'Enter the code sent to {_masked(mobile)}.'}
        if result.get('provider') == 'console' and config['APP_ENV'] != 'PROD':
            out['dev_otp'] = code                         # development only (console provider)
        return ok(out, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'mobile/send')


@router.post('/mobile/verify', summary='Verify the mobile OTP',
             description='Body: otp. On success the number is the verified mobile of this account.',
             dependencies=[rate_limit('10 per minute')])
def mobile_verify(payload: Optional[OtpIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        code, err = validate_otp(body_dict(payload).get('otp'))
        if err:
            return fail(err, 400, code='VALIDATION_ERROR', errors={'otp': err})
        otp = _pending(user)
        if otp is None:
            return fail('Request a new code first.', 400, code='OTP_NOT_SENT')
        if utcnow() > otp.expires_at:
            otp.status = OTPStatus.EXPIRED
            db.session.commit()
            return fail('The code expired. Request a new one.', 400, code='OTP_EXPIRED')
        otp.attempts += 1
        if not check_password_hash(otp.otp_hash, code):
            remaining = otp.max_attempts - otp.attempts
            if remaining <= 0:
                otp.status = OTPStatus.FAILED
            db.session.commit()
            return fail('Incorrect code.' if remaining > 0 else 'Too many wrong attempts. Request a new code.',
                        400, code='OTP_INVALID' if remaining > 0 else 'OTP_ATTEMPTS_EXCEEDED',
                        attempts_remaining=max(remaining, 0))
        if release_unverified(otp.mobile_number, user.user_id) is not None:
            otp.status = OTPStatus.FAILED
            db.session.commit()
            return fail(TAKEN, 409, code='MOBILE_TAKEN')
        changed = otp.mobile_number != user.mobile_number
        db.session.flush()                                  # release first: mobile_number is unique
        otp.status, otp.verified_at = OTPStatus.VERIFIED, utcnow()
        user.mobile_number, user.mobile_verified_at = otp.mobile_number, utcnow()
        db.session.commit()
        audit('MOBILE_CHANGED' if changed else 'MOBILE_VERIFIED', user.user_id, 'USER', user.public_id)
        return ok({'message': 'Mobile number verified.', 'mobile_number': user.masked_mobile})
    except IntegrityError:
        db.session.rollback()
        return fail(TAKEN, 409, code='MOBILE_TAKEN')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'mobile/verify')
