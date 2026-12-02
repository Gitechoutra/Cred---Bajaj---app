"""Scanner history. The browser reports a UPI QR it handed to the user's UPI app; the
server re-validates it. The app never learns — or claims — the outcome of that payment."""

import re
from decimal import Decimal, InvalidOperation

from typing import Optional

from fastapi import Depends, Request

from portal import db
from portal.helpers.auth import Auth, step_required
from portal.helpers.onboarding import STEPS
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import clean_text, money
from portal.models.base import iso
from portal.models.qr_payments import QrPayments, QrPaymentStatus
from portal.ratelimit import rate_limit
from portal.schemas import ScanPaymentIn, body_dict

from . import logger, router

VPA_RE = re.compile(r'^[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z][a-zA-Z0-9]{1,63}$')


def serialize(q):
    return {'id': q.public_id, 'payee_vpa': q.payee_vpa, 'payee_name': q.payee_name,
            'is_merchant': bool(q.merchant_code), 'amount': money(q.amount), 'note': q.note,
            'status': q.status, 'created_at': iso(q.created_at)}


def _int_arg(request, name, default):
    try:
        return int(request.query_params.get(name, default))
    except (TypeError, ValueError):
        return default


@router.get('/payments', summary='Scanned UPI hand-offs',
            description='Recent scanned UPI codes handed to the UPI app (newest first). Query: limit (1–100).')
def scan_payments(request: Request, auth: Auth = Depends(step_required(*STEPS))):
    limit = min(max(_int_arg(request, 'limit', 20), 1), 100)
    rows = (QrPayments.query.filter_by(user_id=auth.user.user_id)
            .order_by(QrPayments.created_at.desc()).limit(limit).all())
    return ok({'payments': [serialize(r) for r in rows]})

@router.post('/payments', status_code=201, summary='Record a UPI hand-off',
             description='Record that a scanned UPI payment was handed to the UPI app.',
             dependencies=[rate_limit('60 per hour')])
def record_scan_payment(payload: Optional[ScanPaymentIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    try:
        body = body_dict(payload)
        vpa = str(body.get('payee_vpa') or '').strip()
        if not VPA_RE.match(vpa):
            return fail('Invalid UPI ID.', 400, code='VALIDATION_ERROR')
        amount = None
        if body.get('amount') not in (None, ''):
            try:
                amount = Decimal(str(body['amount']))
            except InvalidOperation:
                return fail('Invalid amount.', 400, code='VALIDATION_ERROR')
            if not amount.is_finite() or amount <= 0 or amount > Decimal('10000000') \
                    or amount != amount.quantize(Decimal('0.01')):
                return fail('Invalid amount.', 400, code='VALIDATION_ERROR')
        q = QrPayments(user_id=auth.user.user_id, payee_vpa=vpa,
                       payee_name=clean_text(body.get('payee_name'))[:80] or None,
                       merchant_code=re.sub(r'\D', '', str(body.get('merchant_code') or ''))[:10] or None,
                       amount=amount, note=clean_text(body.get('note'))[:80] or None,
                       status=QrPaymentStatus.HANDED_OFF)
        db.session.add(q)
        db.session.commit()
        return ok({'payment': serialize(q)}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'scan/payments')
