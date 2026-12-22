"""Consistent JSON envelope: {bool, status, response} — with the real HTTP status code
set on the response as well.

Endpoints return ok(...) / fail(...) directly. Dependencies (auth, rate limits) that must
stop a request raise ApiError(fail(...)); the handler in portal/__init__.py returns it."""

from fastapi.responses import JSONResponse


class ApiError(Exception):
    """Carries a ready-made error response out of a dependency or helper."""

    def __init__(self, response: JSONResponse):
        super().__init__(response.status_code)
        self.response = response


def _respond(success, body, status):
    return JSONResponse({'bool': success, 'status': status, 'response': body}, status_code=status)


def ok(data=None, status=200):
    return _respond(True, data if data is not None else {}, status)


def fail(message, status=400, code=None, **extra):
    """An error the client shows as it is. 502 / 504 ("an outside service failed") are sent as 503: Cloudflare and
    other proxies replace the body of a 502 / 504 with their own page, and the customer would lose the message."""
    if status in (502, 504):
        status = 503
    body = {'message': message}
    if code:
        body['code'] = code
    body.update(extra)
    return _respond(False, body, status)


def server_error(logger, context):
    """Log the real exception server-side; return a generic message to the client."""
    logger.exception(f'[{context}] unhandled error')
    return fail('Something went wrong. Please try again.', 500, code='SERVER_ERROR')
