"""Sign-in for the Admin and Support portals — one router per role, each with its own refresh cookie.

    POST /v1/{admin|support}/auth/login     email + password → session for that portal only
    GET  /v1/{admin|support}/auth/session   is there a session on this device? (refresh cookie)
    POST /v1/{admin|support}/auth/refresh   new access token (rotates the refresh cookie)
    POST /v1/{admin|support}/auth/logout
    GET  /v1/{admin|support}/auth/me

A customer account, or the other portal's account, gets the same "Incorrect email or password."
as a wrong password. Staff sessions are short (STAFF_SESSION_HOURS) and end when idle
(STAFF_IDLE_MINUTES); there is no app lock / MPIN for staff.
"""

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Request
from werkzeug.security import check_password_hash

from portal import db
from portal.helpers.audit import audit
from portal.helpers.auth import (
    CSRF_HEADER, CSRF_VALUE, Auth, clear_refresh_cookie, create_session, hash_token, is_usable, issue_access_token,
    revoke_session, rotate_refresh, set_refresh_cookie, staff_idle_limit, staff_required,
)
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import PASSWORD_MAX, validate_email
from portal.models.base import iso, utcnow
from portal.models.user_sessions import SessionStatus, UserSessions
from portal.models.users import Users, UserStatus
from portal.ratelimit import json_body, rate_limit
from portal.schemas import LoginIn, body_dict
from portal.settings import config

from . import logger


def staff_payload(user):
    return {'user_id': user.public_id, 'full_name': user.full_name, 'email': user.email, 'role': user.role,
            'last_login': iso(user.last_login)}


def make_auth_router(role):
    scope = role.lower()
    portal_name = 'Admin' if scope == 'admin' else 'Support'
    cookie_name, cookie_path = f'le_{scope}_refresh', f'/v1/{scope}/auth'
    router = APIRouter(prefix=f'/{scope}/auth', tags=[f'{scope} portal'])

    async def _email_key(request: Request):
        email, _ = validate_email((await json_body(request)).get('email'))
        return f'{scope}-login:' + (email or '-')

    def _session_response(user, session, raw, status=200):
        resp = ok({'access_token': issue_access_token(user, session, scope=scope),
                   'expires_in': int(config['JWT_ACCESS_TOKEN_EXPIRES'].total_seconds()),
                   'user': staff_payload(user)}, status)
        return set_refresh_cookie(resp, raw, name=cookie_name, path=cookie_path,
                                  max_age=config['STAFF_SESSION_HOURS'] * 3600)

    def _from_cookie(request: Request):
        """(session, error_response) for this portal's refresh cookie."""
        if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
            return None, fail('Missing request header.', 403, code='CSRF_CHECK_FAILED')
        raw = request.cookies.get(cookie_name)
        if not raw:
            return None, fail('No active session on this device.', 401, code='NO_SESSION')
        h = hash_token(raw)
        session = UserSessions.query.filter_by(refresh_token_hash=h).first()
        if session is None:
            reused = UserSessions.query.filter_by(previous_refresh_hash=h).first()
            if reused and reused.status == SessionStatus.ACTIVE:
                revoke_session(reused, 'REFRESH_TOKEN_REUSE')
                db.session.commit()
                logger.warning(f'[{scope}] refresh token reuse — session {reused.session_id} revoked')
            return None, fail('Session ended. Please sign in again.', 401, code='SESSION_ENDED')
        user = session.user
        if not is_usable(session) or user.role != role:
            return None, fail('Session ended. Please sign in again.', 401, code='SESSION_ENDED')
        if user.status != UserStatus.ACTIVE:
            return None, fail('Account is not active.', 403, code='ACCOUNT_INACTIVE')
        if utcnow() - session.last_active_at > staff_idle_limit():
            revoke_session(session, 'STAFF_IDLE')
            db.session.commit()
            return None, fail('Session ended. Please sign in again.', 401, code='SESSION_ENDED')
        return session, None

    @router.post('/login', summary=f'{portal_name} sign-in',
                 description=f'Email + password for the {portal_name} account configured in .env. '
                             'Any other account gets the same answer as a wrong password.',
                 dependencies=[rate_limit('10 per minute'), rate_limit('10 per 15 minutes', key_func=_email_key)])
    def login(payload: Optional[LoginIn] = None):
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
            # Always run one hash check so unknown emails and wrong passwords take as long.
            from portal.routes.authentication.routes import _dummy_hash
            valid = check_password_hash(stored or _dummy_hash(), password[:PASSWORD_MAX + 1])
            if not (stored and valid and len(password) <= PASSWORD_MAX) or user.role != role:
                audit(f'{role}_LOGIN_FAILED', user.user_id if user else None, 'STAFF_LOGIN', status='FAILED')
                return fail('Incorrect email or password.', 401, code='INVALID_CREDENTIALS')
            if user.status != UserStatus.ACTIVE:
                return fail('This account is disabled.', 403, code='ACCOUNT_INACTIVE')

            now = utcnow()
            user.last_login = now
            session, raw = create_session(user)
            session.expires_at = now + timedelta(hours=config['STAFF_SESSION_HOURS'])
            db.session.commit()
            audit(f'{role}_LOGIN', user.user_id, 'SESSION', session.public_id)
            return _session_response(user, session, raw)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{scope}/login')

    @router.get('/session', summary=f'{portal_name} session on this device')
    def device_session(request: Request):
        session, err = _from_cookie(request)
        if err:
            return ok({'has_session': False})
        return ok({'has_session': True, 'user': staff_payload(session.user)})

    @router.post('/refresh', summary=f'{portal_name} token refresh', dependencies=[rate_limit('30 per minute')])
    def refresh(request: Request):
        try:
            session, err = _from_cookie(request)
            if err:
                return err
            raw = rotate_refresh(session)
            session.last_active_at = utcnow()
            db.session.commit()
            return _session_response(session.user, session, raw)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{scope}/refresh')

    @router.post('/logout', summary=f'{portal_name} sign-out')
    def logout(request: Request):
        try:
            session, _ = _from_cookie(request)
            if session:
                revoke_session(session, 'LOGOUT')
                db.session.commit()
                audit(f'{role}_LOGOUT', session.user_id, 'SESSION', session.public_id)
            return clear_refresh_cookie(ok({'message': 'Signed out.'}), name=cookie_name, path=cookie_path)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{scope}/logout')

    @router.get('/me', summary=f'{portal_name} profile')
    def me(auth: Auth = Depends(staff_required(role))):
        return ok(staff_payload(auth.user))

    return router
