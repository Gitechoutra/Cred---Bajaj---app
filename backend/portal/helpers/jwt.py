"""Short-lived access tokens (PyJWT, HS256). Long-lived sessions use the opaque,
rotating refresh cookie handled in helpers/auth.py."""

import uuid
from datetime import datetime, timezone

import jwt

from portal.settings import config


class TokenError(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.message, self.code = message, code


def create_access_token(identity, additional_claims=None):
    now = datetime.now(timezone.utc)
    payload = {
        'sub': str(identity), 'iat': now, 'nbf': now, 'jti': str(uuid.uuid4()), 'type': 'access',
        'exp': now + config['JWT_ACCESS_TOKEN_EXPIRES'],
    }
    payload.update(additional_claims or {})
    return jwt.encode(payload, config['JWT_SECRET_KEY'], algorithm=config['JWT_ALGORITHM'])


def decode_access_token(token):
    """Returns the claims or raises TokenError (TOKEN_EXPIRED / TOKEN_INVALID)."""
    try:
        claims = jwt.decode(token, config['JWT_SECRET_KEY'], algorithms=[config['JWT_ALGORITHM']],
                            options={'require': ['exp', 'sub']})
    except jwt.ExpiredSignatureError:
        raise TokenError('Session token expired.', 'TOKEN_EXPIRED')
    except jwt.InvalidTokenError:
        raise TokenError('Invalid session. Please sign in again.', 'TOKEN_INVALID')
    if claims.get('type') != 'access':
        raise TokenError('Invalid session. Please sign in again.', 'TOKEN_INVALID')
    return claims
