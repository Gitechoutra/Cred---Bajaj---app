"""
EMI payments through Cashfree Payment Gateway.

Flow
  POST /quote       amount → fee and total
  POST /session     creates a Cashfree order (our order_id = the receipt number) and returns its
                    payment_session_id; the browser opens Cashfree checkout with the JS SDK
  POST /verify      after checkout closes: the server fetches the order's payments from Cashfree
  POST /webhook     Cashfree's signed server-to-server notification
  POST /{id}/cancel the user closed checkout: cancelled only if Cashfree saw no real attempt
  GET  /{id}        one payment (open payments are reconciled with Cashfree on read)

A payment's status is changed ONLY by data fetched from Cashfree server-to-server or by a
signature-verified webhook, after checking the order id, amount and currency. The browser can
never mark a payment successful.

Duplicates: every session carries an idempotency key (unique per user, also sent to Cashfree as
x-idempotency-key), and a new payment for a loan is refused while an earlier one is unresolved.

Collection vs settlement: Cashfree collects the money into the merchant account. Crediting the
lender needs a settlement partner; until one is configured settlement_status is NOT_CONFIGURED
and production mode is refused (helpers/cashfree.payment_config).
"""

import json
import secrets
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

from fastapi import Depends, Request
from sqlalchemy.exc import IntegrityError

from portal import db
from portal.helpers import cashfree as cf
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required, step_required
from portal.helpers.loan_math import payable_balance
from portal.helpers.notify import payment_status_alert
from portal.helpers.onboarding import STEPS
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import Validator, money, validate_amount, validate_choice, validate_idempotency_key
from portal.models.base import iso, utcnow
from portal.models.linked_cards import LinkedCards, LinkedCardStatus
from portal.models.loan_accounts import LoanAccounts, LoanLinkStatus
from portal.models.loan_payments import LoanPayments, PaymentStatus, PaymentType, SettlementStatus
from portal.ratelimit import rate_limit
from portal.schemas import PaymentSessionIn, PaymentVerifyIn, QuoteIn, body_dict
from portal.settings import config

from . import logger, router

RECONCILE_INTERVAL = timedelta(seconds=10)
RESUME_WINDOW = timedelta(minutes=15)       # an untouched checkout blocks a new one for this long
PAYABLE_LOAN_STATUSES = (None, 'ACTIVE', 'OVERDUE')
WEBHOOK_EVENTS = ('PAYMENT_SUCCESS_WEBHOOK', 'PAYMENT_FAILED_WEBHOOK', 'PAYMENT_USER_DROPPED_WEBHOOK')
CENT = Decimal('0.01')


def _fee():
    return Decimal(config['PAYMENT_CONVENIENCE_FEE_INR']).quantize(CENT)


def _card_label(card):
    return f'{card.provider.short_name} card {"•••• " + card.last4}' if card else None


def serialize_payment(p):
    loan = p.loan
    return {
        'card_id': p.card.public_id if p.card else None,
        'card_label': _card_label(p.card),
        'payment_id': p.public_id,
        'loan_id': loan.public_id if loan else None,
        'loan_label': f'{loan.product_name or "Loan"} {loan.masked_number}' if loan else None,
        'provider_name': loan.provider.display_name if loan and loan.provider else None,
        'payment_type': p.payment_type,
        'amount': money(p.amount), 'fee': money(p.fee), 'total': money(p.total),
        'currency': p.currency,
        'status': p.status,
        'settlement_status': p.settlement_status,
        'provider': p.provider,
        'provider_mode': p.provider_mode,
        'provider_order_id': p.provider_order_id,
        'provider_payment_id': p.provider_payment_id,
        'payment_method': p.payment_method,
        'receipt_number': p.receipt_number,
        'failure_reason': p.failure_reason,
        'verified_via': p.verified_via,
        'created_at': iso(p.created_at),
        'completed_at': iso(p.completed_at),
    }


# ── Applying gateway truth ──────────────────────────────────────────────────

def _amount(entity):
    try:
        return Decimal(str(entity.get('payment_amount'))).quantize(CENT)
    except (InvalidOperation, TypeError, ValueError):
        return None


def _failure_reason(entity):
    err = entity.get('error_details') or {}
    return (entity.get('payment_message') or err.get('error_description') or 'The payment was declined.')[:255]


def apply_gateway_payment(txn, entity, via):
    """Update txn from a Cashfree PaymentEntity obtained server-side (or from a verified webhook),
    after checking it belongs to this order and, when money moved, the amount and currency."""
    if str(entity.get('order_id') or '') != txn.provider_order_id:
        raise ValueError('order mismatch')
    status = entity.get('payment_status')
    if status in (cf.SUCCESS, cf.PENDING):
        if _amount(entity) != Decimal(txn.total).quantize(CENT) or (entity.get('payment_currency') or 'INR') != txn.currency:
            raise ValueError('amount mismatch')

    pid = str(entity.get('cf_payment_id') or '')[:64] or None
    method = (entity.get('payment_group') or '')[:30] or None
    if txn.status == PaymentStatus.SUCCESS:
        return txn                                          # terminal
    before = txn.status
    if status == cf.SUCCESS:
        other = LoanPayments.query.filter(LoanPayments.provider_payment_id == pid,
                                          LoanPayments.payment_id != txn.payment_id).first() if pid else None
        if other:
            raise ValueError('payment id already used')
        txn.status = PaymentStatus.SUCCESS
        txn.provider_payment_id = pid
        txn.payment_method = method
        txn.completed_at = utcnow()
        txn.failure_reason = None
        txn.settlement_status = (SettlementStatus.PENDING if config.get('LOAN_SETTLEMENT_PROVIDER')
                                 else SettlementStatus.NOT_CONFIGURED)
    elif status == cf.PENDING:
        txn.status = PaymentStatus.PENDING
        txn.provider_payment_id = txn.provider_payment_id or pid
        txn.payment_method = method or txn.payment_method
    elif status == cf.FAILED and txn.status in PaymentStatus.OPEN + [PaymentStatus.CANCELLED]:
        txn.status = PaymentStatus.FAILED
        txn.provider_payment_id = txn.provider_payment_id or pid
        txn.payment_method = method or txn.payment_method
        txn.failure_reason = _failure_reason(entity)
    # USER_DROPPED / NOT_ATTEMPTED / CANCELLED / VOID: no money moved — the status is left as it is
    # (closing checkout cancels it through /cancel).
    txn.verified_via = via
    txn.last_reconciled_at = utcnow()
    if txn.status != before and txn.status in (PaymentStatus.SUCCESS, PaymentStatus.FAILED):
        payment_status_alert(txn)
    return txn


def _pick(items):
    """The attempt that decides the payment: a success, else one still processing, else the latest."""
    real = [i for i in items if i.get('payment_status') != cf.NOT_ATTEMPTED]
    for wanted in (cf.SUCCESS, cf.PENDING):
        hit = next((i for i in real if i.get('payment_status') == wanted), None)
        if hit:
            return hit
    real.sort(key=lambda i: str(i.get('payment_completion_time') or i.get('payment_time') or ''), reverse=True)
    return real[0] if real else None


def reconcile(txn, source='RECONCILE'):
    """Pull the truth for a payment from Cashfree (every attempt on its order). Returns True when an
    attempt that may have moved money exists (success, processing or failed)."""
    pick = _pick(cf.fetch_order_payments(txn.provider_order_id))
    if pick:
        apply_gateway_payment(txn, pick, source)
    else:
        txn.last_reconciled_at = utcnow()
    return bool(pick) and pick.get('payment_status') in (cf.SUCCESS, cf.PENDING, cf.FAILED)


def _resolve_open_payments(loan):
    """Before a new payment: settle earlier open payments for this loan. Returns the payment
    that must be finished first, or None."""
    now = utcnow()
    for p in LoanPayments.query.filter(LoanPayments.loan_id == loan.loan_id,
                                       LoanPayments.status.in_(PaymentStatus.OPEN)).all():
        if p.last_reconciled_at is None or now - p.last_reconciled_at > RECONCILE_INTERVAL:
            try:
                reconcile(p)
            except (cf.CashfreeError, ValueError) as e:
                logger.warning(f'[payments] reconcile before new session failed: {e.__class__.__name__}')
                return p                                   # cannot prove it is safe to start another
        if p.status == PaymentStatus.PENDING:
            return p
        if p.status == PaymentStatus.CREATED:
            if now - p.created_at < RESUME_WINDOW:
                return p
            p.status = PaymentStatus.CANCELLED
    return None


def _validate_request(user, body):
    """Shared by /quote and /session. Returns (loan, amount, payment_type, error_response)."""
    v = Validator()
    amount, e = validate_amount(body.get('amount'), 'Payment amount', required=True, allow_zero=False)
    v.check('amount', e)
    ptype, e = validate_choice(body.get('payment_type') or PaymentType.EMI, PaymentType.CHOICES, 'Payment type')
    v.check('payment_type', e)
    loan = LoanAccounts.query.filter_by(public_id=str(body.get('loan_id') or '')[:32], user_id=user.user_id,
                                        status=LoanLinkStatus.VERIFIED).first()
    if loan is None:
        return None, None, None, fail('Loan not found.', 404, code='NOT_FOUND')
    if loan.loan_status not in PAYABLE_LOAN_STATUSES:
        return None, None, None, fail('This loan is not accepting payments.', 409, code='LOAN_NOT_PAYABLE')
    if v.ok:
        lo, hi = Decimal(config['MIN_EMI_PAYMENT_INR']), Decimal(config['MAX_EMI_PAYMENT_INR'])
        if amount < lo:
            v.check('amount', f'Minimum payment is ₹{money(lo)}.')
        elif amount > hi:
            v.check('amount', f'Maximum payment is ₹{money(hi)}.')
        else:
            payable = payable_balance(loan)
            if payable is not None and payable <= 0:
                v.check('amount', 'Nothing is due on this loan right now.')
            elif payable is not None and amount > payable:
                v.check('amount', f'Amount cannot exceed the payable balance of ₹{money(payable)}.')
    if not v.ok:
        return None, None, None, v.response()
    return loan, amount, ptype, None


def _payment_card(user, body):
    """The linked credit card to pay with: the one requested, else the primary card."""
    q = LinkedCards.query.filter_by(user_id=user.user_id, status=LinkedCardStatus.LINKED)
    card_id = str(body.get('card_id') or '')[:32]
    if card_id:
        return q.filter_by(public_id=card_id).first()
    return q.order_by(LinkedCards.is_primary.desc(), LinkedCards.created_on.asc()).first()


def _checkout_payload(txn, cfg, session_id):
    """What the browser needs to open Cashfree checkout. Never contains the secret key."""
    card = txn.card
    return {
        'payment': serialize_payment(txn),
        'checkout': {
            'provider': 'CASHFREE',
            'environment': cfg['environment'],           # Cashfree({mode}) in the JS SDK
            'order_id': txn.provider_order_id,
            'payment_session_id': session_id,            # None when the order can no longer be paid
            'amount': money(txn.total), 'currency': txn.currency,
        },
        'card': {'card_id': card.public_id, 'label': _card_label(card), 'last4': card.last4} if card else None,
        'mode': cfg['mode'],
        'notice': cfg['message'],
    }


# ── Config / quote ──────────────────────────────────────────────────────────

@router.get('/config', summary='Payment configuration',
            description='Is the payment provider configured, which mode, and the convenience fee.',
            dependencies=[Depends(auth_required)])
def payment_config():
    cfg = cf.payment_config()
    cfg['convenience_fee'] = money(_fee())
    return ok(cfg)


@router.post('/quote', summary='Quote a payment',
             description='Validate an amount and return the fee and total that would be charged.',
             dependencies=[rate_limit('30 per minute')])
def quote(payload: Optional[QuoteIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    loan, amount, ptype, err = _validate_request(auth.user, body_dict(payload))
    if err:
        return err
    fee = _fee()
    return ok({'loan_id': loan.public_id, 'payment_type': ptype, 'amount': money(amount),
               'fee': money(fee), 'total': money(amount + fee), 'currency': 'INR'})


# ── Payment session (Cashfree order) ────────────────────────────────────────

@router.post('/session', status_code=201, summary='Create a payment session',
             description='Create a Cashfree order for an EMI payment and return its payment_session_id for the '
                         'Cashfree JS SDK. Idempotent per idempotency_key, and refused while an earlier payment '
                         'for the same loan is unresolved.',
             dependencies=[rate_limit('10 per minute')])
def payment_session(payload: Optional[PaymentSessionIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    try:
        user = auth.user
        cfg = cf.payment_config()
        if not cfg['configured']:
            return fail(cfg['message'], 503, code='PAYMENT_NOT_CONFIGURED')
        body = body_dict(payload)
        key, e = validate_idempotency_key(body.get('idempotency_key'))
        if e:
            return fail(e, 400, code='VALIDATION_ERROR', errors={'idempotency_key': e})
        loan, amount, ptype, err = _validate_request(user, body)
        if err:
            return err
        card = _payment_card(user, body)
        if card is None:
            return fail('Choose one of your linked credit cards to pay with.', 400, code='VALIDATION_ERROR',
                        errors={'card_id': 'Choose one of your linked credit cards to pay with.'})

        existing = LoanPayments.query.filter_by(user_id=user.user_id, idempotency_key=key).first()
        if existing:
            if existing.loan_id != loan.loan_id or Decimal(existing.amount) != amount:
                return fail('This request key was already used for a different payment.', 409,
                            code='IDEMPOTENCY_CONFLICT')
            session_id = None
            if existing.status == PaymentStatus.CREATED:
                try:
                    order = cf.fetch_order(existing.provider_order_id)
                except cf.CashfreeError as ce:
                    return fail(str(ce), 502, code='PAYMENT_PROVIDER_ERROR')
                if order.get('order_status') == 'ACTIVE':
                    session_id = order.get('payment_session_id')
            return ok(_checkout_payload(existing, cfg, session_id))

        blocking = _resolve_open_payments(loan)
        if blocking is not None:
            db.session.commit()
            return fail('A payment for this loan is still being processed. Wait for it to finish before '
                        'starting another.', 409, code='PAYMENT_IN_PROGRESS', payment_id=blocking.public_id)

        fee = _fee()
        order_id = f'LE{utcnow():%y%m%d%H%M%S}{secrets.token_hex(4).upper()}'   # also the receipt number
        txn = LoanPayments(
            user_id=user.user_id, loan_id=loan.loan_id, linked_card_id=card.card_id,
            payment_type=ptype, amount=amount, fee=fee, total=amount + fee, currency='INR',
            provider='CASHFREE', provider_mode=cfg['mode'], provider_order_id=order_id,
            idempotency_key=key, receipt_number=order_id)
        db.session.add(txn)
        db.session.flush()       # reserve the idempotency key before calling the gateway

        try:
            order = cf.create_order(
                order_id=order_id, amount=txn.total, customer_id=user.public_id,
                phone=(user.mobile_number or '')[-10:], email=user.email, name=user.full_name,
                note=f'{loan.product_name or "Loan"} {loan.masked_number} {ptype.replace("_", " ").title()}',
                tags={'payment_ref': txn.public_id, 'purpose': 'LOAN_EMI'},
                idempotency_key=cf.idempotency_uuid(user.public_id, key))
        except cf.CashfreeError as ce:
            db.session.rollback()
            return fail(str(ce), 502, code='PAYMENT_PROVIDER_ERROR')
        try:
            order_amount = Decimal(str(order.get('order_amount'))).quantize(CENT)
        except (InvalidOperation, TypeError, ValueError):
            order_amount = None
        if order.get('order_id') != order_id or order_amount != txn.total or not order.get('payment_session_id'):
            db.session.rollback()
            logger.error('[payments/session] Cashfree returned an unexpected order')
            return fail('Payment provider returned an unexpected order.', 502, code='PAYMENT_PROVIDER_ERROR')

        db.session.commit()
        audit('PAYMENT_SESSION_CREATED', user.user_id, 'PAYMENT', txn.public_id,
              details={'amount': str(amount), 'mode': cfg['mode']})
        return ok(_checkout_payload(txn, cfg, order['payment_session_id']), 201)
    except IntegrityError:
        db.session.rollback()
        return fail('Duplicate payment request.', 409, code='IDEMPOTENCY_CONFLICT')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'payments/session')


# ── Verification ────────────────────────────────────────────────────────────

@router.post('/verify', summary='Verify a payment',
             description='Called after Cashfree checkout closes (or on the return URL). The server fetches the '
                         "order's payments from Cashfree and only then changes the payment's status. Body: order_id.",
             dependencies=[rate_limit('20 per minute')])
def payment_verify(payload: Optional[PaymentVerifyIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        body = body_dict(payload)
        order_id = str(body.get('order_id') or '')[:64]
        txn = LoanPayments.query.filter_by(provider_order_id=order_id, user_id=user.user_id).first() if order_id else None
        if not txn:
            return fail('Payment not found.', 404, code='NOT_FOUND')
        if txn.status == PaymentStatus.SUCCESS:
            return ok({'payment': serialize_payment(txn)})
        try:
            reconcile(txn, 'API_FETCH')
        except cf.CashfreeError:
            db.session.rollback()
            # We could not confirm: keep the payment as it is; the webhook or the next check settles it.
            return ok({'payment': serialize_payment(txn),
                       'message': 'Confirmation is pending with the payment provider.'}, 202)
        except ValueError as ve:
            db.session.rollback()
            logger.error(f'[payments/verify] gateway data mismatch: {ve}')
            audit('PAYMENT_VERIFY', user.user_id, 'PAYMENT', txn.public_id, status='FAILED',
                  details={'reason': 'mismatch'})
            return fail('Payment details did not match this order.', 400, code='PAYMENT_MISMATCH')
        db.session.commit()
        audit('PAYMENT_VERIFY', user.user_id, 'PAYMENT', txn.public_id, details={'status': txn.status})
        return ok({'payment': serialize_payment(txn)}, 202 if txn.status in PaymentStatus.OPEN else 200)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'payments/verify')


async def _raw_body(request: Request) -> bytes:
    return await request.body()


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
        if event in WEBHOOK_EVENTS and order_id:
            txn = LoanPayments.query.filter_by(provider_order_id=order_id).first()
            if txn is None:
                # Not an EMI payment: bill payments share this webhook URL.
                from portal.routes.bills.routes import handle_gateway_webhook
                handle_gateway_webhook(order_id, payment, event)
            if txn:
                try:
                    apply_gateway_payment(txn, {**payment, 'order_id': order_id}, 'WEBHOOK')
                    db.session.commit()
                    audit('PAYMENT_WEBHOOK', txn.user_id, 'PAYMENT', txn.public_id,
                          details={'event': event, 'status': txn.status})
                except ValueError as ve:
                    db.session.rollback()
                    logger.error(f'[payments/webhook] rejected {event}: {ve}')
        # Always 200 for a correctly signed webhook, so Cashfree does not retry what we have handled.
        return ok({'received': True})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'payments/webhook')


# ── History / single payment ────────────────────────────────────────────────

def _int_arg(request, name, default):
    try:
        return int(request.query_params.get(name, default))
    except (TypeError, ValueError):
        return default


@router.get('', summary='Payment history',
            description='Payment history, newest first. Query: page, per_page (max 50), loan_id, '
                        'status (SUCCESS | FAILED | PENDING | CREATED | OPEN).')
def payment_history(request: Request, auth: Auth = Depends(auth_required)):
    user = auth.user
    page = max(_int_arg(request, 'page', 1), 1)
    per_page = min(max(_int_arg(request, 'per_page', 10), 1), 50)
    q = LoanPayments.query.filter(LoanPayments.user_id == user.user_id,
                                  LoanPayments.status != PaymentStatus.CANCELLED)
    status = (request.query_params.get('status') or '').upper()
    if status in (PaymentStatus.SUCCESS, PaymentStatus.FAILED, PaymentStatus.PENDING, PaymentStatus.CREATED):
        q = q.filter(LoanPayments.status == status)
    elif status == 'OPEN':
        q = q.filter(LoanPayments.status.in_(PaymentStatus.OPEN))
    loan_id = (request.query_params.get('loan_id') or '')[:32]
    if loan_id:
        q = q.join(LoanAccounts).filter(LoanAccounts.public_id == loan_id)
    items, total, pages = db.paginate(q.order_by(LoanPayments.created_at.desc()), page, per_page)
    return ok({'payments': [serialize_payment(x) for x in items],
               'page': page, 'pages': pages, 'total': total})


def _owned(payment_id, user):
    return LoanPayments.query.filter_by(public_id=payment_id[:32], user_id=user.user_id).first()


@router.get('/{payment_id}', summary='One payment',
            description='One payment (owner only). Open payments are reconciled with Cashfree on read.',
            dependencies=[rate_limit('60 per minute')])
def get_payment(payment_id: str, auth: Auth = Depends(auth_required)):
    try:
        txn = _owned(payment_id, auth.user)
        if not txn:
            return fail('Payment not found.', 404, code='NOT_FOUND')
        if (txn.status in PaymentStatus.OPEN
                and (txn.last_reconciled_at is None or utcnow() - txn.last_reconciled_at > RECONCILE_INTERVAL)
                and utcnow() - txn.created_at < timedelta(days=2)):
            try:
                reconcile(txn)
                db.session.commit()
            except (cf.CashfreeError, ValueError) as e:
                db.session.rollback()
                logger.warning(f'[payments/get] reconcile skipped: {e.__class__.__name__}')
        return ok({'payment': serialize_payment(txn)})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'payments/get')


@router.post('/{payment_id}/cancel', summary='Cancel a payment',
             description='Called when the user closes checkout. Cancels the payment only if Cashfree has no '
                         'real attempt on the order; otherwise returns the reconciled status.',
             dependencies=[rate_limit('20 per minute')])
def cancel_payment(payment_id: str, auth: Auth = Depends(auth_required)):
    try:
        txn = _owned(payment_id, auth.user)
        if not txn:
            return fail('Payment not found.', 404, code='NOT_FOUND')
        if txn.status == PaymentStatus.CREATED:
            try:
                had_attempt = reconcile(txn, 'CANCEL')
            except (cf.CashfreeError, ValueError):
                db.session.rollback()
                return fail('Could not confirm the payment status with the provider. Please check again shortly.',
                            503, code='PAYMENT_PROVIDER_ERROR', payment=serialize_payment(txn))
            if not had_attempt and txn.status == PaymentStatus.CREATED:
                txn.status = PaymentStatus.CANCELLED
            db.session.commit()
            audit('PAYMENT_CANCEL', txn.user_id, 'PAYMENT', txn.public_id, details={'status': txn.status})
        return ok({'payment': serialize_payment(txn)})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'payments/cancel')
