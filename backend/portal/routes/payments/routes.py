"""
The gateways' signed server-to-server payment notifications.

    POST /payments/webhook             Cashfree
    POST /payments/razorpay/webhook    Razorpay (payment.authorized, payment.captured, payment.failed, order.paid,
                                       refund.created, refund.processed, refund.failed)

Cashfree's URL is the one set in the Cashfree dashboard (Developers → Webhooks) and in CASHFREE_NOTIFY_URL,
so it stays here. Razorpay's is set in its dashboard together with RAZORPAY_WEBHOOK_SECRET. Each gateway
has its own signature check and can only touch its own payments. Every order created by the app is a bill
payment: the notification is handed to Bills & Payments, which checks the order id, amount and currency before
changing anything.
"""

import hashlib
import json

from fastapi import Depends, Request
from sqlalchemy.exc import IntegrityError

from portal import db
from portal.helpers import cashfree as cf
from portal.helpers import razorpay_gateway as rz
from portal.helpers import settlement
from portal.helpers.gateway_base import GatewayError
from portal.helpers.responses import fail, ok, server_error
from portal.models.base import utcnow
from portal.models.platform import WebhookEvents
from portal.ratelimit import rate_limit

from . import logger, router

REFUND_EVENT = 'REFUND_STATUS_WEBHOOK'
WEBHOOK_EVENTS = ('PAYMENT_SUCCESS_WEBHOOK', 'PAYMENT_FAILED_WEBHOOK', 'PAYMENT_USER_DROPPED_WEBHOOK')


async def _raw_body(request: Request) -> bytes:
    return await request.body()


def _record(raw, event, order_id, provider='CASHFREE'):
    """Log the notification. None when this exact one was already handled; one that failed half-way
    (still RECEIVED) is processed again."""
    key = hashlib.sha256(raw if provider == 'CASHFREE' else provider.encode() + b':' + raw).hexdigest()
    row = WebhookEvents.query.filter_by(event_key=key).first()
    if row is None:
        row = WebhookEvents(provider=provider, event_key=key, event_type=event[:60] or None, order_ref=order_id or None)
        try:
            with db.session.begin_nested():
                db.session.add(row)
            db.session.commit()
            return row
        except IntegrityError:
            row = WebhookEvents.query.filter_by(event_key=key).first()
    row.deliveries += 1
    db.session.commit()
    return None if row.status in ('PROCESSED', 'IGNORED') else row


@router.post('/webhook', summary='Cashfree webhook',
             description='Cashfree payment webhooks (PAYMENT_SUCCESS_WEBHOOK / PAYMENT_FAILED_WEBHOOK / '
                         'PAYMENT_USER_DROPPED_WEBHOOK). Requires x-webhook-signature = Base64(HMAC-SHA256('
                         'x-webhook-timestamp + raw body, secret key)).',
             dependencies=[rate_limit('300 per minute')])
def cashfree_webhook(request: Request, raw: bytes = Depends(_raw_body)):
    if not cf.verify_webhook_signature(raw, request.headers.get('x-webhook-timestamp'),
                                       request.headers.get('x-webhook-signature')):
        return fail('Invalid signature.', 401, code='INVALID_SIGNATURE')
    try:
        try:
            payload = json.loads(raw or b'{}')
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        event = str(payload.get('type') or '')
        data = payload.get('data') if isinstance(payload.get('data'), dict) else {}
        order = data.get('order') if isinstance(data.get('order'), dict) else {}
        payment = data.get('payment') if isinstance(data.get('payment'), dict) else {}
        order_id = str(order.get('order_id') or '')[:64]
        if event == REFUND_EVENT:
            refund = data.get('refund') if isinstance(data.get('refund'), dict) else {}
            order_id = str(refund.get('order_id') or '')[:64]
        row = _record(raw, event, order_id)
        if row is None:
            return ok({'received': True, 'duplicate': True})          # already handled: nothing is applied twice
        handled = False
        if event in WEBHOOK_EVENTS and order_id:
            from portal.routes.bills.routes import handle_gateway_webhook
            handled = handle_gateway_webhook(order_id, payment, event)
        elif event == REFUND_EVENT:
            handled = settlement.refund_webhook(data)
        row.status, row.processed_at = 'PROCESSED' if handled else 'IGNORED', utcnow()
        db.session.commit()
        # Always 200 for a correctly signed webhook, so Cashfree does not retry what we have handled.
        return ok({'received': True})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'payments/webhook')


RZP_PAYMENT_EVENTS = ('payment.authorized', 'payment.captured', 'payment.failed', 'order.paid')
RZP_REFUND_EVENTS = ('refund.created', 'refund.processed', 'refund.failed')


@router.post('/razorpay/webhook', summary='Razorpay webhook',
             description='Razorpay events: ' + ', '.join(RZP_PAYMENT_EVENTS + RZP_REFUND_EVENTS) + '. Requires '
                         'x-razorpay-signature = HMAC-SHA256(raw body, RAZORPAY_WEBHOOK_SECRET).',
             dependencies=[rate_limit('300 per minute')])
def razorpay_webhook(request: Request, raw: bytes = Depends(_raw_body)):
    if not rz.verify_webhook_signature(raw, request.headers.get('x-razorpay-signature')):
        return fail('Invalid signature.', 401, code='INVALID_SIGNATURE')
    try:
        try:
            body = json.loads(raw)
        except ValueError:
            body = {}

        def entity(name):
            x = ((body.get('payload') or {}).get(name) or {}).get('entity')
            return x if isinstance(x, dict) else {}
        body = body if isinstance(body, dict) else {}
        event, payment, refund = str(body.get('event') or ''), entity('payment'), entity('refund')
        order_id = str(payment.get('order_id') or entity('order').get('id') or '')[:64]
        # The signed body is the key: a repeat delivery is byte-for-byte the same event, and unlike the
        # x-razorpay-event-id header it cannot be altered.
        row = _record(raw, event, order_id, 'RAZORPAY')
        if row is None:
            return ok({'received': True, 'duplicate': True})          # already handled: nothing is applied twice
        handled = False
        if event in RZP_PAYMENT_EVENTS and order_id:
            from portal.routes.bills.routes import handle_gateway_webhook
            # Events can arrive late or out of order. "Captured" is final, so the signed event is enough; for
            # anything else Razorpay is asked how the order stands now.
            final = rz.normalise(payment) if payment.get('status') == 'captured' else None
            handled = handle_gateway_webhook(order_id, final, event, 'RAZORPAY')
        elif event in RZP_REFUND_EVENTS:
            handled = settlement.razorpay_refund_webhook(refund)
        row.status, row.processed_at = 'PROCESSED' if handled else 'IGNORED', utcnow()
        db.session.commit()
        return ok({'received': True})
    except GatewayError:
        db.session.rollback()
        # Not 2xx, so Razorpay sends the event again later.
        return fail('Razorpay could not be reached to confirm this event.', 503, code='PAYMENT_PROVIDER_ERROR')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'payments/razorpay/webhook')
