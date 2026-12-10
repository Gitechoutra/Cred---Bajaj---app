"""
Cashfree's signed server-to-server payment notifications.

    POST /payments/webhook

The URL is the one set in the Cashfree dashboard (Developers → Webhooks) and in CASHFREE_NOTIFY_URL,
so it stays here. Every order created by the app is a bill payment: the notification is handed to
Bills & Payments, which checks the order id, amount and currency before changing anything.
"""

import hashlib
import json

from fastapi import Depends, Request
from sqlalchemy.exc import IntegrityError

from portal import db
from portal.helpers import cashfree as cf
from portal.helpers import settlement
from portal.helpers.responses import fail, ok, server_error
from portal.models.base import utcnow
from portal.models.platform import WebhookEvents
from portal.ratelimit import rate_limit

from . import logger, router

REFUND_EVENT = 'REFUND_STATUS_WEBHOOK'
WEBHOOK_EVENTS = ('PAYMENT_SUCCESS_WEBHOOK', 'PAYMENT_FAILED_WEBHOOK', 'PAYMENT_USER_DROPPED_WEBHOOK')


async def _raw_body(request: Request) -> bytes:
    return await request.body()


def _record(raw, event, order_id):
    """Log the notification. None when this exact one was already handled; one that failed half-way
    (still RECEIVED) is processed again."""
    key = hashlib.sha256(raw).hexdigest()
    row = WebhookEvents.query.filter_by(event_key=key).first()
    if row is None:
        row = WebhookEvents(provider='CASHFREE', event_key=key, event_type=event[:60] or None, order_ref=order_id or None)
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
