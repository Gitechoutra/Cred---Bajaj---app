"""
Session handling and the auth dependencies used by every protected route.

Model
-----
* Access token: JWT, 15 min, sent as `Authorization: Bearer`, kept in memory by the SPA.
  Carries `sid` (the session's public id).
* Refresh token: 384-bit random string in an httpOnly, SameSite=Strict cookie scoped
  to /v1/authentication. Stored only as SHA-256. Rotated on every use; replaying a
  rotated token revokes the session (theft detection).
* App lock: a session idle for SESSION_IDLE_LOCK_MINUTES is LOCKED server-side —
  API calls and silent refresh are refused until the user unlocks with MPIN or biometric.

Routes declare what they need as a dependency:

    def handler(auth: Auth = Depends(auth_required)): ...           # signed in, not locked
    def handler(auth: Auth = Depends(step_required('account'))): ... # + onboarding steps done
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Request

from portal import db
from portal.context import client_ip, user_agent
from portal.models.base import utcnow
from portal.models.users import UserRole, Users, UserStatus
from portal.models.user_sessions import UserSessions, SessionStatus
from portal.settings import app_logger, config
from .jwt import TokenError, create_access_token, decode_access_token
from .responses import ApiError, fail

CSRF_HEADER = 'X-Requested-With'
CSRF_VALUE = 'lendease'
_ACTIVITY_WRITE_INTERVAL = timedelta(seconds=60)


@dataclass
class Auth:
    """The signed-in user and this device's session, resolved by auth_required."""
    user: Users
    session: UserSessions


def hash_token(raw):
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def idle_limit():
    return timedelta(minutes=config['SESSION_IDLE_LOCK_MINUTES'])


def is_locked(session):
    return utcnow() - session.last_active_at > idle_limit()


def is_usable(session):
    return (session is not None and session.status == SessionStatus.ACTIVE
            and session.expires_at > utcnow())


def create_session(user):
    """Create a device session; returns (session, raw_refresh_token)."""
    raw = secrets.token_urlsafe(48)
    s = UserSessions(
        user_id=user.user_id,
        refresh_token_hash=hash_token(raw),
        status=SessionStatus.ACTIVE,
        last_active_at=utcnow(),
        expires_at=utcnow() + timedelta(days=config['SESSION_ABSOLUTE_DAYS']),
        ip_address=client_ip(),
        user_agent=user_agent() or '',
    )
    db.session.add(s)
    db.session.flush()
    return s, raw


def rotate_refresh(session):
    raw = secrets.token_urlsafe(48)
    session.previous_refresh_hash = session.refresh_token_hash
    session.refresh_token_hash = hash_token(raw)
    return raw


def revoke_session(session, reason):
    session.status = SessionStatus.REVOKED
    session.revoked_reason = reason[:50]


def revoke_all_sessions(user_id, reason):
    for s in UserSessions.query.filter_by(user_id=user_id, status=SessionStatus.ACTIVE):
        revoke_session(s, reason)


USER_SCOPE = 'user'


def issue_access_token(user, session, scope=USER_SCOPE):
    """`scope` names the API family the token is for: 'user', 'admin' or 'support'."""
    return create_access_token(identity=str(user.user_id),
                               additional_claims={'sid': session.public_id, 'scope': scope})


def forbidden():
    return fail('You do not have access to this area.', 403, code='FORBIDDEN')


def set_refresh_cookie(resp, raw, name=None, path='/v1/authentication', max_age=None):
    """The customer app's refresh cookie by default; staff portals pass their own name / path."""
    resp.set_cookie(
        name or config['REFRESH_COOKIE_NAME'], raw,
        max_age=max_age if max_age is not None else config['SESSION_ABSOLUTE_DAYS'] * 86400,
        httponly=True, secure=config['REFRESH_COOKIE_SECURE'], samesite='strict',
        path=path,
    )
    return resp


def clear_refresh_cookie(resp, name=None, path='/v1/authentication'):
    resp.delete_cookie(name or config['REFRESH_COOKIE_NAME'], path=path)
    return resp


def session_from_cookie(request: Request):
    """Resolve the session from the refresh cookie. Returns (session, error_response)."""
    if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        return None, fail('Missing request header.', 403, code='CSRF_CHECK_FAILED')
    raw = request.cookies.get(config['REFRESH_COOKIE_NAME'])
    if not raw:
        return None, fail('No active session on this device.', 401, code='NO_SESSION')

    h = hash_token(raw)
    session = UserSessions.query.filter_by(refresh_token_hash=h).first()
    if session is None:
        reused = UserSessions.query.filter_by(previous_refresh_hash=h).first()
        if reused and reused.status == SessionStatus.ACTIVE:
            revoke_session(reused, 'REFRESH_TOKEN_REUSE')
            db.session.commit()
            app_logger.warning(f'[auth] refresh token reuse — session {reused.session_id} revoked')
        return None, fail('Session ended. Please sign in again.', 401, code='SESSION_ENDED')

    if not is_usable(session):
        return None, fail('Session ended. Please sign in again.', 401, code='SESSION_ENDED')
    if session.user.role != UserRole.USER:          # staff sessions never work in the customer app
        return None, fail('No active session on this device.', 401, code='NO_SESSION')
    if session.user.status != UserStatus.ACTIVE:
        return None, fail('Account is not active.', 403, code='ACCOUNT_INACTIVE')
    return session, None


def _bearer_token(request: Request):
    header = request.headers.get('Authorization') or ''
    scheme, _, token = header.partition(' ')
    if scheme != 'Bearer' or not token.strip():
        raise ApiError(fail('Please sign in to continue.', 401, code='AUTH_REQUIRED'))
    return token.strip()


def _verified_session(request: Request):
    """Access token → (claims, live session). Raises ApiError otherwise."""
    try:
        claims = decode_access_token(_bearer_token(request))
    except TokenError as e:
        raise ApiError(fail(e.message, 401, code=e.code))
    sid = claims.get('sid')
    session = UserSessions.query.filter_by(public_id=sid).first() if sid else None
    if not is_usable(session) or str(session.user_id) != claims.get('sub'):
        raise ApiError(fail('Session ended. Please sign in again.', 401, code='SESSION_ENDED'))
    return claims, session


def auth_required(request: Request) -> Auth:
    """Dependency for the customer app: JWT + live session check + idle lock. Customers (role USER)
    only — staff tokens and accounts are refused."""
    claims, session = _verified_session(request)
    user = session.user
    if claims.get('scope', USER_SCOPE) != USER_SCOPE or user.role != UserRole.USER:
        raise ApiError(forbidden())
    if is_locked(session):
        raise ApiError(fail('App locked. Unlock with your MPIN.', 401, code='APP_LOCKED'))
    if user.status != UserStatus.ACTIVE:
        raise ApiError(fail('Account is not active.', 403, code='ACCOUNT_INACTIVE'))

    now = utcnow()
    if now - session.last_active_at > _ACTIVITY_WRITE_INTERVAL:
        session.last_active_at = now
        db.session.commit()
    return Auth(user=user, session=session)


def step_required(*steps):
    """Dependency factory: auth_required + the named onboarding steps must already be complete.
    The order of the journey is enforced here, on the server — the SPA's progress indicator
    is only a reflection of it."""
    def dependency(request: Request) -> Auth:
        from portal.helpers.onboarding import missing_steps
        auth = auth_required(request)
        missing = missing_steps(auth.user, steps)
        if missing:
            raise ApiError(fail('Finish the earlier setup steps first.', 403, code='ONBOARDING_INCOMPLETE',
                                missing_steps=missing))
        return auth
    return dependency


# ── Staff portals (Admin / Support) ─────────────────────────────────────────

def staff_idle_limit():
    return timedelta(minutes=config['STAFF_IDLE_MINUTES'])


def staff_required(role):
    """Dependency factory for a staff portal's APIs: a token issued by that portal's own sign-in
    (scope = role in lower case) for a live session of an ACTIVE account with exactly that role.
    Admin and Support cannot use each other's APIs, and customers cannot use either.
    A staff session idle for STAFF_IDLE_MINUTES ends (staff have no MPIN app lock)."""
    scope = role.lower()

    def dependency(request: Request) -> Auth:
        claims, session = _verified_session(request)
        user = session.user
        if claims.get('scope') != scope or user.role != role:
            raise ApiError(forbidden())
        if user.status != UserStatus.ACTIVE:
            raise ApiError(fail('Account is not active.', 403, code='ACCOUNT_INACTIVE'))
        now = utcnow()
        if now - session.last_active_at > staff_idle_limit():
            revoke_session(session, 'STAFF_IDLE')
            db.session.commit()
            raise ApiError(fail('Session ended. Please sign in again.', 401, code='SESSION_ENDED'))
        if now - session.last_active_at > _ACTIVITY_WRITE_INTERVAL:
            session.last_active_at = now
            db.session.commit()
        return Auth(user=user, session=session)
    return dependency
