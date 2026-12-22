"""
Razorpay — server-side client, on Razorpay's official Python SDK (https://razorpay.com/docs/api/).

    POST /v1/orders                        create an order → the id Razorpay Checkout opens with
    GET  /v1/orders/{id}                   the order (created / attempted / paid)
    GET  /v1/orders/{id}/payments          every payment attempt on the order (the source of truth)
    POST /v1/payments/{id}/refund          refund (part of) a captured payment

RAZORPAY_KEY_ID is public (the browser needs it). RAZORPAY_KEY_SECRET and RAZORPAY_WEBHOOK_SECRET never
leave the server and are never logged. PAYMENT_MODE=test accepts only rzp_test_ keys, which cannot move
real money; live needs rzp_live_ keys AND PAYMENT_MODE=live.

Payments are returned in the shape the bill code already checks (order_id, payment_status, payment_amount in
rupees, …), so one set of rules decides what counts as paid, whichever gateway collected the money.
"""

import logging
import time
from datetime import datetime, timezone
from decimal import Decimal

import razorpay
import requests
from razorpay.errors import BadRequestError, GatewayError as RzpGatewayError, ServerError, SignatureVerificationError

from portal.helpers.gateway_base import FAILED, PENDING, SUCCESS, USER_DROPPED, GatewayError
from portal.settings import config

logger = logging.getLogger('lendease.razorpay')
TIMEOUT = 15
KEY_PREFIX = {'test': 'rzp_test_', 'live': 'rzp_live_'}
# A payment authorised within this many minutes is captured by itself. A later one is never captured, and Razorpay
# returns it, so an attempt still unfinished after this long can safely be called failed.
CAPTURE_MINUTES = 30
CHECKOUT_SECONDS = 600


class RazorpayError(GatewayError):
    """Razorpay unreachable or request refused. The message is safe to show to the user."""


def mode():
    return 'live' if (config.get('PAYMENT_MODE') or 'test') == 'live' else 'test'


def configured():
    key = config.get('RAZORPAY_KEY_ID') or ''
    return bool(key.startswith(KEY_PREFIX[mode()]) and config.get('RAZORPAY_KEY_SECRET'))


def _client():
    return razorpay.Client(auth=(config.get('RAZORPAY_KEY_ID') or '', config.get('RAZORPAY_KEY_SECRET') or ''))


def _call(what, fn):
    """fn(client) → the SDK's answer. Every kind of failure becomes a RazorpayError."""
    try:
        res = fn(_client())
    except BadRequestError as e:
        if 'authentication failed' in str(e).lower():
            logger.error(f'Razorpay {what}: the API key was refused. Check RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in backend/.env, '
                         'then restart the backend.')
            raise RazorpayError('Payments are not available: Razorpay did not accept the test key set up for Kredo. No money was taken.'
                                if mode() == 'test' else 'Payments are not available right now. No money was taken.') from e
        logger.error(f'Razorpay {what} refused: {str(e)[:160]}')
        raise RazorpayError('Payment provider rejected the request.') from e
    except (RzpGatewayError, ServerError) as e:
        logger.error(f'Razorpay {what} failed: {str(e)[:160]}')
        raise RazorpayError('Payment provider could not complete the request. Please try again.') from e
    except (requests.RequestException, ValueError) as e:
        logger.error(f'Razorpay {what} error: {e.__class__.__name__}')
        raise RazorpayError('Payment provider unreachable. Please try again.') from e
    if not isinstance(res, dict):
        raise RazorpayError('Payment provider returned an unexpected response.')
    return res


def paise(amount):
    return int((Decimal(amount) * 100).to_integral_exact())


# ── orders and payments ─────────────────────────────────────────────────────

def create_order(*, receipt, amount: Decimal, notes):
    return _call('create order', lambda c: c.order.create({
        'amount': paise(amount), 'currency': 'INR', 'receipt': receipt[:40], 'partial_payment': False,
        'notes': {k: str(v)[:250] for k, v in notes.items()},
        'payment': {'capture': 'automatic', 'capture_options': {'automatic_expiry_period': CAPTURE_MINUTES,
                                                                 'manual_expiry_period': 7200, 'refund_speed': 'normal'}},
    }, timeout=TIMEOUT))


def fetch_order(order_id):
    return _call('fetch order', lambda c: c.order.fetch(order_id, timeout=TIMEOUT))


def fetch_order_payments(order_id):
    items = _call('fetch order payments', lambda c: c.order.payments(order_id, {'expand[]': 'card'}, timeout=TIMEOUT)).get('items')
    return [normalise(p) for p in items or [] if isinstance(p, dict)]


def normalise(p):
    """Razorpay's payment entity → the attempt our bill code checks."""
    st, pid = p.get('status'), str(p.get('id') or '')
    card = p.get('card') if isinstance(p.get('card'), dict) else None
    if p.get('method') == 'card' and st in ('authorized', 'captured') and not (card and card.get('last4')):
        # Which card was charged decides whether the biller may be paid.
        card = _call('fetch payment', lambda c: c.payment.fetch(pid, {'expand[]': 'card'}, timeout=TIMEOUT)).get('card')
    message = p.get('error_description')
    if st == 'captured':
        status = SUCCESS
    elif st == 'authorized':
        status = PENDING
    elif st == 'created':
        # Started, no answer yet: the customer may still approve it in their UPI app after closing our window.
        fresh = time.time() - float(p.get('created_at') or 0) < CAPTURE_MINUTES * 60
        status, message = (PENDING, message) if fresh else (FAILED, 'The payment was not completed in time.')
    elif st == 'refunded':
        status, message = FAILED, 'The payment was returned to you.'
    else:
        status = USER_DROPPED if p.get('error_reason') == 'payment_cancelled' else FAILED
    created = p.get('created_at')
    return {
        'order_id': p.get('order_id'), 'cf_payment_id': pid, 'payment_status': status,
        'payment_amount': str(Decimal(int(p['amount'])) / 100) if str(p.get('amount', '')).isdigit() else None,
        'payment_currency': p.get('currency') or 'unknown', 'payment_group': _group(p, card),
        'payment_method': {'card': {'card_number': (card or {}).get('last4')}} if card else None,
        'payment_message': message,
        'payment_time': datetime.fromtimestamp(int(created), timezone.utc).isoformat() if created else '',
    }


def _group(p, card):
    method = p.get('method')
    if method == 'card':
        kind = (card or {}).get('type')
        return f'{kind}_card' if kind in ('credit', 'debit', 'prepaid') else 'card'
    if method == 'upi':
        payer = (p.get('upi') or {}).get('payer_account_type') if isinstance(p.get('upi'), dict) else None
        return 'upi_credit_card' if payer == 'credit_card' else 'upi'        # RuPay credit card on UPI is credit
    return {'netbanking': 'net_banking'}.get(method, method)


# ── checkout ────────────────────────────────────────────────────────────────

def checkout_options(*, order_id, amount, description, name, email, phone, pay_from):
    """Options for Razorpay Checkout. Only the kind of payment the customer chose is offered: their credit
    card, or a bank account (UPI, net banking, debit card). The server still checks what was really used."""
    instruments = [{'method': 'card', 'types': ['credit']}] if pay_from != 'BANK' else \
        [{'method': 'upi'}, {'method': 'netbanking'}, {'method': 'card', 'types': ['debit']}]
    return {
        'key': config['RAZORPAY_KEY_ID'], 'order_id': order_id, 'amount': paise(amount), 'currency': 'INR',
        'name': 'Kredo', 'description': description[:250],
        'prefill': {k: v for k, v in (('name', name), ('email', email), ('contact', f'+91{phone}' if phone else None)) if v},
        'config': {'display': {'blocks': {'kredo': {'name': 'Bank account' if pay_from == 'BANK' else 'Credit card',
                                                    'instruments': instruments}},
                               'sequence': ['block.kredo'], 'preferences': {'show_default_blocks': False}}},
        # One attempt per order: trying again starts a new payment, so two attempts can never both be charged.
        'retry': {'enabled': False}, 'timeout': CHECKOUT_SECONDS,
    }


# ── signatures ──────────────────────────────────────────────────────────────

def _valid(check):
    try:
        return bool(check())
    except (SignatureVerificationError, TypeError, ValueError):
        return False


def verify_payment_signature(order_id, payment_id, signature):
    """HMAC-SHA256(order id | payment id, key secret). order_id is OUR record's, never the browser's."""
    if not (config.get('RAZORPAY_KEY_SECRET') and order_id and payment_id and signature):
        return False
    return _valid(lambda: _client().utility.verify_payment_signature({
        'razorpay_order_id': order_id, 'razorpay_payment_id': payment_id, 'razorpay_signature': str(signature)}))


def verify_webhook_signature(raw_body: bytes, signature):
    """HMAC-SHA256(raw body, webhook secret). An unconfigured secret, or a missing header, REJECTS the webhook."""
    secret = config.get('RAZORPAY_WEBHOOK_SECRET') or ''
    if not (secret and signature and raw_body):
        return False
    return _valid(lambda: _client().utility.verify_webhook_signature(raw_body.decode('utf-8'), str(signature), secret))


# ── refunds ─────────────────────────────────────────────────────────────────

REFUND_STATUS = {'processed': 'SUCCESS', 'pending': 'PENDING', 'failed': 'FAILED'}


def _own_refunds(payment_id, refund_id):
    items = _call('list refunds', lambda c: c.payment.fetch_multiple_refund(payment_id, {'count': 100}, timeout=TIMEOUT)).get('items')
    return [r for r in items or [] if isinstance(r.get('notes'), dict) and r['notes'].get('refund_id') == refund_id]


def create_refund(payment_id, *, refund_id, amount: Decimal, note):
    """Refund (part of) a captured payment, once per refund_id: an earlier one Razorpay accepted is returned instead."""
    if not payment_id:
        raise RazorpayError('This payment has no Razorpay payment id to refund.')
    earlier = _own_refunds(payment_id, refund_id)
    live = next((r for r in earlier if r.get('status') != 'failed'), None)
    if live:
        return live
    key = refund_id + (f'-r{len(earlier)}' if earlier else '')
    return _call('refund', lambda c: c.payment.refund(payment_id, {
        'amount': paise(amount), 'speed': 'normal', 'receipt': key[:40], 'notes': {'refund_id': refund_id, 'reason': note[:250]},
    }, headers={'X-Refund-Idempotency': key}, timeout=TIMEOUT))


def fetch_refund(payment_id, refund_id, provider_ref=None):
    if str(provider_ref or '').startswith('rfnd_'):
        return _call('fetch refund', lambda c: c.refund.fetch(provider_ref, timeout=TIMEOUT))
    rows = _own_refunds(payment_id, refund_id)
    return next((r for r in rows if r.get('status') != 'failed'), rows[0] if rows else {})
