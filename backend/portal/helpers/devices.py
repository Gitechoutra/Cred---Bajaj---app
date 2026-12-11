"""Devices a customer has confirmed. Email + password alone signs in only from one of these; any other
device also needs the code emailed to the customer (NEW_DEVICE_CODE_ENABLED)."""

import secrets
from datetime import timedelta

from fastapi import Request

from portal import db
from portal.context import user_agent
from portal.helpers.auth import hash_token
from portal.models.base import utcnow
from portal.models.trusted_devices import TrustedDevices
from portal.settings import config

COOKIE = 'kredo_device'
PATH = '/v1/authentication'
TRUST_DAYS = 180


def _find(user, request: Request):
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    return TrustedDevices.query.filter(TrustedDevices.user_id == user.user_id, TrustedDevices.token_hash == hash_token(raw),
                                       TrustedDevices.expires_at > utcnow()).first()


def is_trusted(user, request: Request):
    """Is this the customer's confirmed device? (The caller commits.)"""
    d = _find(user, request)
    if d is not None:
        d.last_used_at = utcnow()
    return d is not None


def trust(user, request: Request):
    """Remember this device. Returns the token for its cookie. An existing token is kept, so two customers
    sharing a browser are both remembered on it. (The caller commits.)"""
    raw = request.cookies.get(COOKIE)
    if not raw or len(raw) != 64:
        raw = secrets.token_urlsafe(48)
    TrustedDevices.query.filter(TrustedDevices.user_id == user.user_id,
                                TrustedDevices.expires_at <= utcnow()).delete(synchronize_session=False)
    if _find(user, request) is None:
        # Also covers a cookie we refused to reuse: the new token is the one that gets stored.
        db.session.add(TrustedDevices(user_id=user.user_id, token_hash=hash_token(raw), user_agent=user_agent(request),
                                      expires_at=utcnow() + timedelta(days=TRUST_DAYS)))
    return raw


def set_cookie(resp, raw):
    resp.set_cookie(COOKIE, raw, max_age=TRUST_DAYS * 86400, httponly=True,
                    secure=config['REFRESH_COOKIE_SECURE'], samesite='strict', path=PATH)
    return resp


def forget_all(user_id):
    """The password changed or the account closed: every device must be confirmed again."""
    TrustedDevices.query.filter_by(user_id=user_id).delete(synchronize_session=False)
