"""
Cashfree Payment Gateway — server-side client (https://www.cashfree.com/docs/api-reference/payments).

    POST {base}/orders                     create an order → payment_session_id for the JS SDK
    GET  {base}/orders/{order_id}          the order (status ACTIVE / PAID / EXPIRED / …, session id)
    GET  {base}/orders/{order_id}/payments every payment attempt on the order (the source of truth)

    base = https://sandbox.cashfree.com/pg   (CASHFREE_ENV=sandbox)
           https://api.cashfree.com/pg       (CASHFREE_ENV=production)

Auth headers: x-client-id / x-client-secret / x-api-version. The secret key never leaves the
server and is never logged.

Webhook signature (headers x-webhook-signature, x-webhook-timestamp):
    Base64( HMAC-SHA256( key = secret key, message = timestamp + raw request body ) )
computed over the exact raw body — re-serialising the JSON would change it.
"""

import base64
import hashlib
import hmac
import logging
import uuid
from decimal import Decimal
from urllib.parse import quote

import requests

from portal.settings import config

logger = logging.getLogger('lendease.cashfree')
TIMEOUT = 20
BASE_URLS = {'sandbox': 'https://sandbox.cashfree.com/pg', 'production': 'https://api.cashfree.com/pg'}

# payment_status values documented for PaymentEntity.
SUCCESS, PENDING, FAILED = 'SUCCESS', 'PENDING', 'FAILED'
NOT_ATTEMPTED, USER_DROPPED, CANCELLED, VOID = 'NOT_ATTEMPTED', 'USER_DROPPED', 'CANCELLED', 'VOID'
NO_MONEY_TAKEN = (NOT_ATTEMPTED, USER_DROPPED, CANCELLED, VOID)


class CashfreeError(Exception):
    """Gateway unreachable or request refused. The message is safe to show to the user."""


def environment():
    return 'production' if config.get('CASHFREE_ENV') == 'production' else 'sandbox'


def payment_config():
    """What the app may tell the browser about payments. Never includes the secret."""
    app_id, secret = config.get('CASHFREE_APP_ID') or '', config.get('CASHFREE_SECRET_KEY') or ''
    configured = bool(app_id and secret)
    env = environment()
    mode = 'live' if env == 'production' else 'test'
    settlement = config.get('LOAN_SETTLEMENT_PROVIDER') or ''
    # Live money must not be collected for an EMI we cannot remit to the lender.
    live_blocked = configured and mode == 'live' and not settlement
    return {
        'configured': configured and not live_blocked,
        'provider': 'CASHFREE' if configured else None,
        'mode': mode if configured else None,               # test | live (stored on each payment)
        'environment': env if configured else None,         # sandbox | production (for the JS SDK)
        'settlement_configured': bool(settlement),
        'message': (
            'The payment provider (Cashfree) has not been configured for this app, so EMIs cannot be collected.'
            if not configured else
            'Live payments are disabled until a lender settlement partner is configured.' if live_blocked else
            'Test mode (Cashfree sandbox) — no real money moves and the lender is not credited.' if mode == 'test' else
            None
        ),
    }


def _headers(idempotency_key=None):
    h = {
        'x-client-id': config['CASHFREE_APP_ID'],
        'x-client-secret': config['CASHFREE_SECRET_KEY'],
        'x-api-version': config['CASHFREE_API_VERSION'],
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'x-request-id': uuid.uuid4().hex,
    }
    if idempotency_key:
        h['x-idempotency-key'] = idempotency_key
    return h


def _request(method, path, idempotency_key=None, **kwargs):
    url = BASE_URLS[environment()] + path
    try:
        resp = requests.request(method, url, headers=_headers(idempotency_key), timeout=TIMEOUT, **kwargs)
    except requests.RequestException as e:
        logger.error(f'Cashfree {method} {path} network error: {e.__class__.__name__}')
        raise CashfreeError('Payment provider unreachable. Please try again.') from e
    if resp.status_code >= 400:
        try:
            body = resp.json()
            detail = f"{body.get('code', '')} {body.get('message', '')}"
        except ValueError:
            detail = ''
        logger.error(f'Cashfree {method} {path} -> HTTP {resp.status_code} {detail[:160]}')
        raise CashfreeError('Payment provider rejected the request.')
    try:
        return resp.json()
    except ValueError as e:
        raise CashfreeError('Payment provider returned an unexpected response.') from e


def idempotency_uuid(user_public_id, key):
    """Cashfree's x-idempotency-key must be a UUID: derive a stable one from our own key."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f'lendease:{user_public_id}:{key}'))


def return_url_for(order_id, return_path=None):
    base = (f"{config['FRONTEND_URL']}{return_path}" if return_path
            else config.get('CASHFREE_RETURN_URL') or f"{config['FRONTEND_URL']}/dashboard/payment-return")
    sep = '&' if '?' in base else '?'
    return f'{base}{sep}order_id={quote(order_id)}'


def create_order(*, order_id, amount: Decimal, customer_id, phone, email, name, note, tags, idempotency_key,
                 return_path=None):
    """Create a Cashfree order. Returns the OrderEntity (incl. payment_session_id)."""
    meta = {'return_url': return_url_for(order_id, return_path)}
    if config.get('CASHFREE_NOTIFY_URL'):
        meta['notify_url'] = config['CASHFREE_NOTIFY_URL']
    if config.get('CASHFREE_PAYMENT_METHODS'):
        meta['payment_methods'] = config['CASHFREE_PAYMENT_METHODS']
    customer = {'customer_id': customer_id, 'customer_phone': phone}
    if email:
        customer['customer_email'] = email
    if name:
        customer['customer_name'] = name[:100]
    body = {
        'order_id': order_id,
        'order_amount': float(amount),          # number with at most 2 decimals
        'order_currency': 'INR',
        'customer_details': customer,
        'order_meta': meta,
        'order_note': note[:200],
        'order_tags': {k: str(v)[:255] for k, v in (tags or {}).items()},
    }
    return _request('POST', '/orders', idempotency_key=idempotency_key, json=body)


def create_refund(order_id, *, refund_id, amount: Decimal, note):
    """Refund (part of) a paid order. Idempotent on refund_id at Cashfree."""
    return _request('POST', f'/orders/{quote(order_id)}/refunds',
                    json={'refund_id': refund_id, 'refund_amount': float(amount), 'refund_note': note[:100]})


def fetch_order(order_id):
    return _request('GET', f'/orders/{quote(order_id)}')


def fetch_order_payments(order_id):
    data = _request('GET', f'/orders/{quote(order_id)}/payments')
    return data if isinstance(data, list) else []


def verify_webhook_signature(raw_body: bytes, timestamp, signature):
    """An unconfigured secret, or a missing header, REJECTS the webhook."""
    secret = config.get('CASHFREE_SECRET_KEY') or ''
    if not (secret and timestamp and signature and raw_body is not None):
        return False
    message = str(timestamp).encode('utf-8') + raw_body
    expected = base64.b64encode(hmac.new(secret.encode('utf-8'), message, hashlib.sha256).digest()).decode('ascii')
    return hmac.compare_digest(expected, str(signature))
