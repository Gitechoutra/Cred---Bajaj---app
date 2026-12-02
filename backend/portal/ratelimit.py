"""
portal/ratelimit.py
===================
Request rate limits as FastAPI dependencies, on the `limits` library (fixed window).

    @router.post('/login', dependencies=[rate_limit('10 per minute'),
                                         rate_limit('10 per 15 minutes', key_func=login_email_key)])

Each limit is counted per route and per key (the client IP unless key_func says otherwise).
Storage comes from RATELIMIT_STORAGE_URI — use a shared store such as redis:// in production
so limits hold across workers. RATELIMIT_ENABLED=False (tests) turns every limit off.
"""

from fastapi import Depends, Request
from limits import parse
from limits.storage import storage_from_string
from limits.strategies import FixedWindowRateLimiter

from portal.context import client_ip
from portal.helpers.responses import ApiError, fail
from portal.settings import config

_limiter = None


def _get_limiter():
    global _limiter
    if _limiter is None:
        _limiter = FixedWindowRateLimiter(storage_from_string(config['RATELIMIT_STORAGE_URI']))
    return _limiter


def reset():
    """Clear every counter (tests)."""
    global _limiter
    _limiter = None


def rate_limited_response():
    return fail('Too many requests. Please slow down and try again shortly.', 429, code='RATE_LIMITED')


async def json_body(request: Request):
    """The request's JSON object, or {} — for key functions that rate-limit by a body field."""
    try:
        data = await request.json()
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def rate_limit(limit: str, key_func=None):
    """Dependency enforcing `limit` (e.g. '10 per minute'). key_func(request) may be async."""
    item = parse(limit)

    async def dependency(request: Request):
        if not config.get('RATELIMIT_ENABLED', True):
            return
        if key_func is None:
            key = client_ip(request) or '-'
        else:
            key = key_func(request)
            if hasattr(key, '__await__'):
                key = await key
        route = request.scope.get('route')
        endpoint = f"{request.method}:{getattr(route, 'path', request.url.path)}"
        if not _get_limiter().hit(item, endpoint, str(key)):
            raise ApiError(rate_limited_response())

    return Depends(dependency)


def default_rate_limit():
    """The app-wide limit (RATELIMIT_DEFAULT) applied to every route."""
    return rate_limit(config.get('RATELIMIT_DEFAULT') or '300 per minute')
