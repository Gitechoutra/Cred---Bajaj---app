"""
Pay several credit card bills in one payment (a "basket").

  GET  /bills/baskets/cards          every linked card with its bill: the combined card-bill dashboard
  POST /bills/baskets/cards/fetch    ask the biller for each chosen card's bill → amount due + bill_token
  POST /bills/baskets/review         price every bill and the total (nothing is created)
  POST /bills/baskets/session        one gateway order for the total → what its checkout opens with
  GET  /bills/baskets/{basket_ref}   the bills of a basket and how far each has got

Afterwards POST /bills/payments/verify (with the order id) and POST /bills/payments/{id}/cancel work on the whole
basket. Each bill keeps its own bill_payments row: its own transaction ID, biller payment, receipt and refund. If the
gateway collected the money and one biller then fails, only that bill's amount is refunded. Credit card bills are
paid from a bank account (UPI, net banking or debit card), never with another credit card. Coupons and points are
used one bill at a time, so a basket does not take them.
"""

import json
import secrets
import time
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, Optional

from fastapi import Depends
from sqlalchemy.exc import IntegrityError

from portal import db
from portal.helpers import gateways, payment_pin
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required, step_required
from portal.helpers.card_bills import open_bill, serialize_bill
from portal.helpers.encryption import encrypt
from portal.helpers.gateway_base import GatewayError
from portal.helpers.onboarding import STEPS
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import money, validate_idempotency_key
from portal.models.base import utcnow
from portal.models.bill_pay import BillPayments, Billers, PaymentStatus
from portal.providers.bill_pay import registry
from portal.providers.bill_pay.base import BillPayNotConfigured, BillProviderError
from portal.ratelimit import rate_limit
from portal.schemas import RequestBody, _f, body_dict

from . import logger, router
from .routes import (
    RETURN_PATH, RECONCILE_INTERVAL, _blocking, _price, _provider_biller_id, _sign, _validate_payment, availability,
    charged, display_status, fulfil, gateway_config, reconcile_fulfilment, reconcile_gateway, serialize_payment,
)

CATEGORY = 'CREDIT_CARD'
MAX_BILLS = 10


class BasketCardsIn(RequestBody):
    card_ids: Any = _f('Linked card ids to fetch bills for', ['c_8f3k2…'])


class BasketIn(RequestBody):
    items: Any = _f('One entry per card: card_id, amount, bill_token (from /bills/baskets/cards/fetch)',
                    [{'card_id': 'c_8f3k2…', 'amount': '12500.00', 'bill_token': '…'}])
    mpin: Any = _f('MPIN (session only)')
    idempotency_key: Any = _f('16–64 letters, digits, - or _ (session only)')


def _cards(user):
    from portal.models.linked_cards import LinkedCards, LinkedCardStatus
    return LinkedCards.query.filter_by(user_id=user.user_id, status=LinkedCardStatus.LINKED) \
        .order_by(LinkedCards.created_on).all()


def _label(card):
    return f'{card.provider.short_name} •••• {card.last4}'


def _biller_of(card):
    return Billers.query.filter_by(code=f'{CATEGORY}:{card.provider.code}', is_active=True).first()


def _mobile(user):
    m = ''.join(ch for ch in str(user.mobile_number or '') if ch.isdigit())[-10:]
    return m if len(m) == 10 else None


def _body(user, card, item):
    """The single-bill payment this basket entry stands for, checked by the same rules as paying it alone."""
    biller = _biller_of(card)
    return {'category': CATEGORY, 'biller': biller.code if biller else None, 'pay_from': 'BANK',
            'details': {'card_last4': card.last4, 'registered_mobile': _mobile(user)},
            'amount': item.get('amount'), 'bill_token': item.get('bill_token')}


def _items(user, body):
    """[(card, item)] for the request, or an error response."""
    raw = body.get('items')
    if not isinstance(raw, list) or not raw:
        return None, fail('Choose at least one card bill to pay.', 400, code='VALIDATION_ERROR')
    if len(raw) > MAX_BILLS:
        return None, fail(f'Pay up to {MAX_BILLS} bills at a time.', 400, code='VALIDATION_ERROR')
    mine = {c.public_id: c for c in _cards(user)}
    out, seen = [], set()
    for it in raw:
        it = it if isinstance(it, dict) else {}
        card = mine.get(str(it.get('card_id') or '')[:32])
        if card is None:
            return None, fail('One of the cards was not found. Refresh and try again.', 404, code='NOT_FOUND')
        if card.card_id in seen:
            return None, fail(f'{_label(card)} is in the list twice.', 400, code='VALIDATION_ERROR')
        seen.add(card.card_id)
        out.append((card, it))
    return out, None


def _check(user, pairs, provider=None):
    """Validate every bill as if it were paid on its own. Returns ([(card, ctx)], error response)."""
    if _mobile(user) is None:
        return None, fail('Add your mobile number in Settings: card bills are found by the mobile number registered '
                          'with the card.', 400, code='MOBILE_REQUIRED')
    out = []
    for card, it in pairs:
        ctx, err = _validate_payment(user, _body(user, card, it), provider)
        if err:
            msg = (getattr(err, 'body', b'') or b'').decode('utf-8', 'ignore')
            return None, _named(card, err, msg)
        out.append((card, ctx))
    return out, None


def _named(card, err, raw):
    """Put the card's name in front of an item's error, so the customer knows which bill to fix."""

    try:
        data = json.loads(raw)
        msg = data['response']['message']
        return fail(f'{_label(card)}: {msg}', err.status_code, code=data['response'].get('code') or 'VALIDATION_ERROR',
                    card_id=card.public_id)
    except (ValueError, KeyError, TypeError):
        return err


def _priced(user, checked):
    lines, total = [], Decimal('0.00')
    for card, ctx in checked:
        q, _, err = _price(user, ctx, {})
        if err:
            return None, None, err
        lines.append((card, ctx, q))
        total += q.total
    return lines, total, None


def _line(card, ctx, q):
    return {'card_id': card.public_id, 'label': _label(card), 'account_label': ctx['label'], **q.payload()}


def _closed_to_new():
    gw = gateway_config()
    if registry.get_provider(CATEGORY) is None:
        return fail(BillPayNotConfigured.user_message, 503, code='BILLPAY_NOT_CONFIGURED')
    if not gw['configured']:
        return fail(f"The payment gateway ({gw['label']}) is not configured yet.", 503, code='PAYMENT_NOT_CONFIGURED')
    return None


def _charge(order_id, total, basket_ref):
    """What the gateway sees: one order for the whole basket (it reads only these fields)."""
    return SimpleNamespace(provider_order_id=order_id, total=total, receipt_number=basket_ref, currency='INR',
                           pay_from='BANK', public_id=basket_ref)


def _note(n):
    return f'Credit card bills · {n} card{"s" if n != 1 else ""} · pay with UPI, net banking or debit card'


def basket_state(txns):
    states = [display_status(t) for t in txns]
    if all(s == 'PAID' for s in states):
        return 'PAID'
    if any(s in ('PROCESSING', 'AWAITING_PAYMENT') for s in states):
        return 'AWAITING_PAYMENT' if all(s == 'AWAITING_PAYMENT' for s in states) else 'PROCESSING'
    if all(s == 'CANCELLED' for s in states):
        return 'CANCELLED'
    return 'PARTLY_PAID' if 'PAID' in states else 'FAILED'


def serialize_basket(txns):
    first = txns[0]
    return {'basket_ref': first.basket_ref, 'state': basket_state(txns), 'total': money(charged(first)),
            'currency': first.currency, 'provider': first.provider, 'provider_mode': first.provider_mode,
            'order_id': first.provider_order_id, 'created_at': serialize_payment(first)['created_at'],
            'payments': [serialize_payment(t) for t in txns]}


# ── combined card-bill dashboard ────────────────────────────────────────────

@router.get('/baskets/cards', summary='All card bills',
            description='Every linked credit card with its open bill, and the totals still to pay. '
                        "payable says whether Kredo can pay that card's bill (a biller exists for the issuer).")
def basket_cards(auth: Auth = Depends(auth_required)):
    try:
        rows, due, minimum = [], Decimal('0.00'), Decimal('0.00')
        for c in _cards(auth.user):
            bill = serialize_bill(open_bill(c))
            if bill:
                due += Decimal(bill['remaining'])
                minimum += Decimal(bill['minimum_remaining'])
            pv = c.provider
            rows.append({'card_id': c.public_id, 'label': _label(c), 'bank': pv.short_name, 'last4': c.last4,
                         'provider': {'code': pv.code, 'name': pv.name, 'short_name': pv.short_name,
                                      'logo_url': pv.logo_url, 'brand_color': pv.brand_color},
                         'bill': bill, 'payable': _biller_of(c) is not None})
        rows.sort(key=lambda r: (r['bill'] is None, (r['bill'] or {}).get('due_date') or ''))
        return ok({'cards': rows, 'total_remaining': money(due), 'minimum_remaining': money(minimum),
                   'with_bills': sum(1 for r in rows if r['bill']), **availability(CATEGORY),
                   'gateway': gateway_config()['label'], 'mode': gateway_config()['mode'], 'max_bills': MAX_BILLS})
    except Exception:
        return server_error(logger, 'bills/baskets/cards')


@router.post('/baskets/cards/fetch', summary="Fetch the chosen cards' bills",
             description='Asks the biller for each card (by issuer, last 4 digits and your registered mobile) and returns '
                         'the amount due with a bill_token for each. Body: card_ids.',
             dependencies=[rate_limit('10 per minute')])
def basket_fetch(payload: Optional[BasketCardsIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user, body = auth.user, body_dict(payload)
        ids = body.get('card_ids')
        if not isinstance(ids, list) or not ids:
            return fail('Choose at least one card.', 400, code='VALIDATION_ERROR')
        pairs, err = _items(user, {'items': [{'card_id': i} for i in ids]})
        if err:
            return err
        if _mobile(user) is None:
            return fail('Add your mobile number in Settings: card bills are found by the mobile number registered with '
                        'the card.', 400, code='MOBILE_REQUIRED')
        provider = registry.get_provider(CATEGORY)
        if provider is None:
            return fail(BillPayNotConfigured.user_message, 503, code='BILLPAY_NOT_CONFIGURED')
        from .routes import TOKEN_TTL, _hash, _ds, _sync_card_bill

        out = []
        for card, _ in pairs:
            biller = _biller_of(card)
            if biller is None or not _provider_biller_id(biller, provider):
                out.append({'card_id': card.public_id, 'label': _label(card), 'error': "Kredo can't pay this bank's card bills yet."})
                continue
            details = {'card_last4': card.last4, 'registered_mobile': _mobile(user)}
            try:
                bill = registry.valid_bill(provider.fetch_bill(category=CATEGORY, biller_id=_provider_biller_id(biller, provider),
                                                               details=details))
            except BillProviderError as e:
                out.append({'card_id': card.public_id, 'label': _label(card), 'error': e.user_message})
                continue
            cat = {'code': CATEGORY}
            acct_hash, _label_ = _hash(cat, biller, details)
            _sync_card_bill(user.user_id, biller.code, card.last4, bill)
            token = _sign({'u': user.public_id, 'c': CATEGORY, 'b': biller.code, 'h': acct_hash, 'a': str(bill.amount),
                           'r': bill.bill_ref, 'p': bill.partial_allowed,
                           'm': str(bill.min_amount) if bill.min_amount is not None else None,
                           'd': _ds(bill.due_date), 'exp': int(time.time()) + TOKEN_TTL})
            kredo = serialize_bill(open_bill(card))
            out.append({'card_id': card.public_id, 'label': _label(card), 'amount_due': money(bill.amount),
                        'minimum_due': money(bill.min_amount), 'partial_allowed': bill.partial_allowed,
                        'due_date': _ds(bill.due_date), 'customer_name': bill.customer_name,
                        'kredo_remaining': kredo['remaining'] if kredo else None, 'bill_token': token})
        return ok({'bills': out})
    except Exception:
        return server_error(logger, 'bills/baskets/fetch')


@router.post('/baskets/review', summary='Review a basket',
             description='Prices each bill (fee and GST) and the total charged in one payment. Creates nothing. '
                         'Body: items [{card_id, amount, bill_token}].',
             dependencies=[rate_limit('30 per minute')])
def basket_review(payload: Optional[BasketIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    try:
        user, body = auth.user, body_dict(payload)
        pairs, err = _items(user, body)
        if err:
            return err
        checked, err = _check(user, pairs)
        if err:
            return err
        lines, total, err = _priced(user, checked)
        if err:
            return err
        return ok({'bills': [_line(c, ctx, q) for c, ctx, q in lines], 'total': money(total), 'currency': 'INR',
                   'count': len(lines), 'pay_from': 'BANK', 'pay_label': 'UPI, net banking or debit card',
                   **availability(CATEGORY), 'gateway': gateway_config()['label'], 'mode': gateway_config()['mode']})
    except Exception:
        return server_error(logger, 'bills/baskets/review')


@router.post('/baskets/session', summary='Pay a basket', status_code=201,
             description='One gateway order for every bill in the basket. Body: items, mpin, idempotency_key. '
                         'Each bill becomes its own payment with its own transaction ID.',
             dependencies=[rate_limit('10 per minute')])
def basket_session(payload: Optional[BasketIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    try:
        user, body = auth.user, body_dict(payload)
        err = _closed_to_new()
        if err:
            return err
        key, e = validate_idempotency_key(body.get('idempotency_key'))
        if e:
            return fail(e, 400, code='VALIDATION_ERROR', errors={'idempotency_key': e})
        pairs, err = _items(user, body)
        if err:
            return err
        provider = registry.get_provider(CATEGORY)
        checked, err = _check(user, pairs, provider)
        if err:
            return err
        for card, ctx in checked:
            if not _provider_biller_id(ctx['biller'], provider):
                return fail(f"{_label(card)}: Kredo can't pay this bank's card bills yet.", 503, code='BILLPAY_NOT_CONFIGURED')

        # One payment at a time per customer (same lock as a single bill), so nothing can slip in between.
        err = payment_pin.lock_and_check(user.user_id, body.get('mpin'))
        if err:
            return err
        keys = [f'B{i}:{key}'[:64] for i in range(len(checked))]
        existing = BillPayments.query.filter_by(user_id=user.user_id, idempotency_key=keys[0]).first()
        if existing:
            group = BillPayments.query.filter_by(user_id=user.user_id, basket_ref=existing.basket_ref) \
                .order_by(BillPayments.bill_payment_id).all()
            if [(t.account_hash, Decimal(t.amount)) for t in group] != [(ctx['hash'], ctx['amount']) for _, ctx in checked]:
                db.session.rollback()
                return fail('This request key was already used for a different payment.', 409, code='IDEMPOTENCY_CONFLICT')
            gw = gateways.for_payment(existing)
            charge = _charge(existing.provider_order_id, charged(existing), existing.basket_ref)
            checkout = gw.closed(charge)
            if all(t.status == PaymentStatus.CREATED for t in group):
                try:
                    checkout = gw.resume(charge, user, _note(len(group)))
                except GatewayError as ce:
                    db.session.rollback()
                    return fail(str(ce), 502, code='PAYMENT_PROVIDER_ERROR')
            db.session.commit()
            return ok({'basket': serialize_basket(group), 'checkout': checkout, 'mode': existing.provider_mode})

        for card, ctx in checked:
            blocking, why = _blocking(user, ctx['hash'], ctx['bill_ref'])
            if why == 'ALREADY_PAID':
                db.session.commit()
                return fail(f'{_label(card)}: this bill has already been paid.', 409, code='ALREADY_PAID', card_id=card.public_id)
            if blocking is not None:
                db.session.commit()
                return fail(f'{_label(card)}: a payment for this bill is still being processed. Wait for it to finish '
                            'before paying again.', 409, code='PAYMENT_IN_PROGRESS', payment_id=blocking.public_id,
                            card_id=card.public_id)

        lines, total, err = _priced(user, checked)
        if err:
            db.session.rollback()
            return err
        cfg = gateway_config()
        ref = f'BK{utcnow():%y%m%d%H%M%S}{secrets.token_hex(4).upper()}'      # the basket's reference and order id
        txns = []
        for i, (card, ctx, q) in enumerate(lines):
            t = BillPayments(
                user_id=user.user_id, category_code=CATEGORY, biller_code=ctx['biller'].code, biller_name=ctx['biller'].name,
                account_label=ctx['label'], details_encrypted=encrypt(json.dumps(ctx['details'], default=str)),
                account_hash=ctx['hash'], bill_ref=ctx['bill_ref'], amount=ctx['amount'], fee=q.fee, tax=q.tax,
                provider_charge=q.provider_charge, discount=q.discount, total=q.total, fee_snapshot=q.snapshot,
                currency='INR', provider=cfg['provider'], provider_mode=cfg['mode'], provider_order_id=ref,
                idempotency_key=keys[i], receipt_number=f'{ref}-{i + 1}', pay_from='BANK',
                basket_ref=ref, charged_total=total)
            db.session.add(t)
            txns.append(t)
        db.session.flush()
        charge = _charge(ref, total, ref)
        try:
            checkout = gateways.active().create(
                charge, user, note=_note(len(txns)), key='basket:' + key, return_path=RETURN_PATH,
                tags={'payment_ref': ref, 'purpose': 'BILL_BASKET', 'category': CATEGORY, 'bills': str(len(txns))})
        except GatewayError as ce:
            db.session.rollback()
            return fail(str(ce), 502, code='PAYMENT_PROVIDER_ERROR')
        for t in txns:
            t.provider_order_id = charge.provider_order_id               # Razorpay names its own orders
        db.session.commit()
        audit('BILL_BASKET_SESSION', user.user_id, 'BILL_PAYMENT', ref,
              details={'bills': len(txns), 'total': str(total)})
        return ok({'basket': serialize_basket(txns), 'checkout': checkout, 'mode': cfg['mode']}, 201)
    except IntegrityError:
        db.session.rollback()
        return fail('Duplicate payment request.', 409, code='IDEMPOTENCY_CONFLICT')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'bills/baskets/session')


@router.get('/baskets/{basket_ref}', summary='A basket',
            description='Every bill paid in one payment, each with its own state. Open bills are checked with the gateway '
                        'and the biller on read.', dependencies=[rate_limit('60 per minute')])
def basket_get(basket_ref: str, auth: Auth = Depends(auth_required)):
    try:
        txns = BillPayments.query.filter_by(user_id=auth.user.user_id, basket_ref=str(basket_ref)[:40]) \
            .order_by(BillPayments.bill_payment_id).all()
        if not txns:
            return fail('Payment not found.', 404, code='NOT_FOUND')
        for t in txns:
            if t.status in PaymentStatus.OPEN and (t.last_reconciled_at is None or utcnow() - t.last_reconciled_at > RECONCILE_INTERVAL):
                try:
                    reconcile_gateway(t)
                    db.session.commit()
                except (GatewayError, ValueError) as e:
                    db.session.rollback()
                    logger.warning(f'[bills/basket] reconcile skipped: {e.__class__.__name__}')
            fulfil(t)
            reconcile_fulfilment(t)
            db.session.commit()
        return ok({'basket': serialize_basket(txns)})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'bills/baskets/get')
