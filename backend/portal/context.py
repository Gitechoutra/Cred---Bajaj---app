"""
portal/context.py
=================
Per-request context and the ASGI middleware that manages it.

RequestContextMiddleware, for every HTTP request:
  * opens a database session scope and removes the session when the request ends;
  * exposes the current request to helpers that record the caller's IP / user agent
    (audit trail, device sessions) without a Request being passed down to them;
  * adds the security headers to every response.
"""

from contextvars import ContextVar

from starlette.requests import Request

from portal import database
from portal.settings import config

_current_request: ContextVar = ContextVar('current_request', default=None)


def current_request():
    return _current_request.get()


def client_ip(request=None):
    """Caller IP. Trust X-Forwarded-For only behind a proxy you control
    (run uvicorn with --proxy-headers / --forwarded-allow-ips in PROD)."""
    request = request or current_request()
    if request is None or request.client is None:
        return ''
    return (request.client.host or '')[:64]


def user_agent(request=None):
    request = request or current_request()
    if request is None:
        return None
    return (request.headers.get('User-Agent') or '')[:255]


_SECURITY_HEADERS = [
    (b'x-content-type-options', b'nosniff'),
    (b'x-frame-options', b'DENY'),
    (b'referrer-policy', b'no-referrer'),
    (b'cache-control', b'no-store'),
]
_HSTS = (b'strict-transport-security', b'max-age=31536000; includeSubDomains')
_DOC_PATHS = ('/v1/doc', '/v1/openapi.json')


class RequestContextMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        is_docs = scope.get('path', '').startswith(_DOC_PATHS)

        async def send_with_headers(message):
            if message['type'] == 'http.response.start':
                headers = list(message.get('headers', []))
                present = {k.lower() for k, _ in headers}
                extra = list(_SECURITY_HEADERS)
                if is_docs:
                    # Swagger UI is rendered in a page of its own; it may be framed by nothing,
                    # but must be allowed to cache its assets.
                    extra = [h for h in extra if h[0] != b'cache-control']
                if config['APP_ENV'] == 'PROD':
                    extra.append(_HSTS)
                headers += [(k, v) for k, v in extra if k not in present]
                message['headers'] = headers
            await send(message)

        db_token = database.begin_request_scope()
        req_token = _current_request.set(Request(scope))
        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            _current_request.reset(req_token)
            database.end_request_scope(db_token)
