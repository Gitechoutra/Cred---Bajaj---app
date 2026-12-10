"""MPIN and biometric (WebAuthn) enrolment.

The MPIN is required — it is the fallback on every device. Biometric unlock is an
optional extra that can be added only once an MPIN exists. No biometric data ever
reaches the server: the device keeps the private key and the fingerprint/face
check; the server stores a public key and verifies signatures."""

from typing import Optional

from fastapi import Depends

from portal import db
from portal.helpers import webauthn_helper
from portal.helpers.audit import audit
from portal.helpers.auth import (
    Auth, auth_required, clear_refresh_cookie, revoke_all_sessions, revoke_session, step_required,
)
from portal.helpers.mpin import check_mpin, hash_mpin
from portal.helpers.onboarding import mark_complete_if_done
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import Validator, clean_text, validate_mpin
from portal.models.audit_logs import AuditLogs
from portal.models.base import iso, utcnow
from portal.models.user_sessions import UserSessions, SessionStatus
from portal.models.webauthn_credentials import WebAuthnCredentials
from portal.ratelimit import rate_limit
from portal.schemas import BiometricRegisterIn, MpinIn, body_dict
from portal.settings import config

from . import logger, router


@router.get('/settings', summary='Security settings', description='MPIN status and enrolled biometric devices.')
def security_settings(auth: Auth = Depends(auth_required)):
    user = auth.user
    sessions = (UserSessions.query.filter_by(user_id=user.user_id, status=SessionStatus.ACTIVE)
                .filter(UserSessions.expires_at > utcnow())
                .order_by(UserSessions.last_active_at.desc()).all())
    return ok({
        'sessions': [{'session_id': s.public_id, 'current': s.session_id == auth.session.session_id,
                      'user_agent': s.user_agent, 'created_on': iso(s.created_on),
                      'last_active_at': iso(s.last_active_at)} for s in sessions],
        'has_mpin': bool(user.mpin_hash),
        'mpin_set_at': iso(user.mpin_set_at),
        'idle_lock_minutes': config['SESSION_IDLE_LOCK_MINUTES'],
        'biometrics': [{'id': c.credential_pk, 'label': c.label or 'This device',
                        'created_on': iso(c.created_on), 'last_used_on': iso(c.last_used_on)}
                       for c in user.webauthn_credentials.all()],
    })


# What the customer is shown of their own account trail.
ACTIVITY = {
    'USER_REGISTERED': 'Account created', 'EMAIL_VERIFIED': 'Email verified', 'MOBILE_CHANGED': 'Mobile number changed',
    'USER_LOGIN': 'Signed in', 'LOGIN_FAILED': 'Failed sign-in', 'USER_LOGOUT': 'Signed out', 'APP_UNLOCK': 'App unlocked',
    'SESSION_REVOKED': 'Device signed out', 'SESSIONS_REVOKED': 'Other devices signed out', 'MPIN_SET': 'MPIN created', 'MPIN_CHANGE': 'MPIN changed',
    'MPIN_LOCKOUT': 'Signed out after wrong MPINs', 'BIOMETRIC_ENROLLED': 'Biometric unlock added',
    'BIOMETRIC_REMOVED': 'Biometric unlock removed', 'PASSWORD_CHANGE': 'Password change failed', 'PASSWORD_CHANGED': 'Password changed',
    'PASSWORD_RESET_REQUESTED': 'Password reset requested', 'PASSWORD_RESET_DONE': 'Password reset',
    'PROFILE_UPDATED': 'Profile updated', 'CARD_LINKED': 'Card linked', 'CARD_REMOVED': 'Card removed',
    'BANK_ACCOUNT_ADDED': 'Bank account added', 'BANK_ACCOUNT_REMOVED': 'Bank account removed', 'BANK_ACCOUNT_UPDATED': 'Bank account updated',
}


@router.get('/activity', summary='Account activity', description='Sign-ins and changes on my account, newest first. Query: page.')
def account_activity(page: int = 1, auth: Auth = Depends(auth_required)):
    q = (AuditLogs.query.filter(AuditLogs.user_id == auth.user.user_id, AuditLogs.action.in_(list(ACTIVITY)))
         .order_by(AuditLogs.created_on.desc(), AuditLogs.log_id.desc()))
    rows, total, pages = db.paginate(q, max(page, 1), 15)

    def label(r):
        if r.status != 'SUCCESS' and r.action in ('USER_LOGIN', 'APP_UNLOCK', 'MPIN_CHANGE', 'PASSWORD_RESET_DONE'):
            return {'USER_LOGIN': 'Failed sign-in', 'APP_UNLOCK': 'Failed unlock', 'MPIN_CHANGE': 'MPIN change failed',
                    'PASSWORD_RESET_DONE': 'Password reset failed'}[r.action]
        return ACTIVITY[r.action]
    return ok({'items': [{'id': r.log_id, 'label': label(r), 'ok': r.status == 'SUCCESS' and r.action not in ('LOGIN_FAILED', 'MPIN_LOCKOUT', 'PASSWORD_CHANGE'),
                          'user_agent': r.user_agent, 'ip_address': r.ip_address, 'at': iso(r.created_on)} for r in rows],
               'total': total, 'page': max(page, 1), 'pages': pages})


@router.post('/mpin', status_code=201, summary='Create or change the MPIN',
             description='Create the 4-digit MPIN (onboarding: after a card is linked) or change it '
                         '(requires current_mpin). Body: new_mpin, confirm_mpin[, current_mpin].',
             dependencies=[rate_limit('10 per minute')])
def set_mpin(payload: Optional[MpinIn] = None, auth: Auth = Depends(step_required('account', 'card'))):
    try:
        user = auth.user
        body = body_dict(payload)
        if user.mpin_hash:
            if not check_mpin(user.mpin_hash, str(body.get('current_mpin') or '')[:8]):
                user.mpin_failed_attempts += 1
                remaining = config['MPIN_MAX_ATTEMPTS'] - user.mpin_failed_attempts
                if remaining <= 0:
                    revoke_all_sessions(user.user_id, 'MPIN_ATTEMPTS_EXCEEDED')
                    user.mpin_failed_attempts = 0
                    db.session.commit()
                    audit('MPIN_LOCKOUT', user.user_id, status='FAILED')
                    resp = fail('Too many wrong MPIN attempts. Please sign in again.', 401,
                                code='SESSION_ENDED')
                    clear_refresh_cookie(resp)
                    return resp
                db.session.commit()
                audit('MPIN_CHANGE', user.user_id, status='FAILED')
                return fail('Current MPIN is incorrect.', 400, code='MPIN_INVALID', attempts_remaining=remaining,
                            errors={'current_mpin': 'Current MPIN is incorrect.'})

        v = Validator()
        mpin, e = validate_mpin(body.get('new_mpin'))
        v.check('new_mpin', e)
        if mpin and str(body.get('confirm_mpin') or '') != mpin:
            v.check('confirm_mpin', 'The two MPINs do not match.')
        if mpin and user.mpin_hash and check_mpin(user.mpin_hash, mpin):
            v.check('new_mpin', 'Choose an MPIN different from your current one.')
        if not v.ok:
            return v.response()

        first_time = not user.mpin_hash
        user.mpin_hash = hash_mpin(mpin)
        user.mpin_set_at = utcnow()
        user.mpin_failed_attempts = 0
        mark_complete_if_done(user)
        db.session.commit()
        audit('MPIN_SET' if first_time else 'MPIN_CHANGE', user.user_id)
        return ok({'message': 'MPIN saved.', 'has_mpin': True}, 201 if first_time else 200)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'mpin')


@router.post('/webauthn/register/options', summary='Biometric enrolment: options',
             description='Begin fingerprint / Face ID enrolment on this device (requires an MPIN).',
             dependencies=[rate_limit('10 per minute')])
def biometric_register_options(auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        if not user.mpin_hash:
            return fail('Create your MPIN before enabling biometrics.', 400, code='MPIN_NOT_SET')
        opts = webauthn_helper.registration_options(user, auth.session, user.webauthn_credentials.all())
        db.session.commit()
        return ok({'options': opts})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'webauthn/register/options')


@router.post('/webauthn/register/verify', status_code=201, summary='Biometric enrolment: verify',
             description='Finish biometric enrolment with the attestation from the device.',
             dependencies=[rate_limit('10 per minute')])
def biometric_register_verify(payload: Optional[BiometricRegisterIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        if not user.mpin_hash:
            return fail('Create your MPIN before enabling biometrics.', 400, code='MPIN_NOT_SET')
        body = body_dict(payload)
        try:
            cred_id, pub, count = webauthn_helper.verify_registration(auth.session, body.get('credential') or {})
        except Exception as e:
            db.session.commit()          # challenge consumed
            logger.info(f'[webauthn] registration rejected: {e.__class__.__name__}')
            return fail('Biometric setup could not be verified. Please try again.', 400,
                        code='BIOMETRIC_SETUP_FAILED')
        if WebAuthnCredentials.query.filter_by(credential_id=cred_id).first():
            return fail('This device is already enrolled.', 409, code='DUPLICATE')
        label = clean_text(body.get('label'))[:60] or 'This device'
        db.session.add(WebAuthnCredentials(user_id=user.user_id, credential_id=cred_id,
                                           public_key=pub, sign_count=count, label=label))
        db.session.commit()
        audit('BIOMETRIC_ENROLLED', user.user_id)
        return ok({'message': 'Biometric unlock enabled.'}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'webauthn/register/verify')


@router.delete('/webauthn/{credential_pk}', summary='Remove a biometric device',
               description='Remove an enrolled biometric device.')
def remove_biometric(credential_pk: int, auth: Auth = Depends(auth_required)):
    user = auth.user
    c = WebAuthnCredentials.query.filter_by(credential_pk=credential_pk, user_id=user.user_id).first()
    if not c:
        return fail('Not found.', 404, code='NOT_FOUND')
    db.session.delete(c)
    db.session.commit()
    audit('BIOMETRIC_REMOVED', user.user_id)
    return ok({'message': 'Biometric device removed.'})


@router.delete('/sessions/{session_id}', summary='Sign out another device', description='Sign out another device.')
def revoke_device_session(session_id: str, auth: Auth = Depends(auth_required)):
    user = auth.user
    s = UserSessions.query.filter_by(public_id=session_id[:32], user_id=user.user_id,
                                     status=SessionStatus.ACTIVE).first()
    if not s or s.session_id == auth.session.session_id:
        return fail('Session not found.', 404, code='NOT_FOUND')
    revoke_session(s, 'REVOKED_BY_USER')
    db.session.commit()
    audit('SESSION_REVOKED', user.user_id, 'SESSION', s.public_id)
    return ok({'message': 'Device signed out.'})


@router.post('/sessions/revoke-others', summary='Sign out other devices',
             description='Sign out every device except this one.', dependencies=[rate_limit('10 per minute')])
def revoke_other_sessions(auth: Auth = Depends(auth_required)):
    user = auth.user
    n = 0
    for s in UserSessions.query.filter_by(user_id=user.user_id, status=SessionStatus.ACTIVE):
        if s.session_id != auth.session.session_id:
            revoke_session(s, 'REVOKED_BY_USER')
            n += 1
    db.session.commit()
    audit('SESSIONS_REVOKED', user.user_id, details={'count': n})
    return ok({'message': f'Signed out {n} other device(s).', 'revoked': n})
