"""
Bills & Payments.

Catalogue
  GET    /catalogue                  groups → categories (form fields, amount limits, availability)
  GET    /billers?category=&state=   billers of a category (electricity: per state)
Bill details (bill-payment provider)
  POST   /fetch                      fetch the bill for an account → amount due, due date, bill_token
  POST   /plans                      recharge plans (prepaid mobile, DTH)
Saved billers
  GET    /saved                      saved bills with due-date status
  POST   /saved                      save a biller
  PATCH  /saved/{id}                 edit (nickname, favourite, details, reminder)
  DELETE /saved/{id}
  POST   /saved/{id}/paid-elsewhere  move the reminder to the next cycle (no payment recorded)
  GET    /overview                   upcoming / pending bills and recent payments
Payments (the gateway, Razorpay or Cashfree, collects; the bill-payment provider pays the biller)
  POST   /payments/review            validate and price a payment (nothing is created)
  POST   /payments/session           create the gateway's order → what its checkout opens with
  POST   /payments/verify            after checkout: confirm with the gateway, then pay the biller
  GET    /payments                   history (status = PAID | PROCESSING | FAILED | CANCELLED, category, q)
  GET    /payments/{id}              receipt (open payments are reconciled on read)
  POST   /payments/{id}/cancel       checkout closed without paying

A payment is PAID only after the gateway confirmed the collection server-to-server (verify,
webhook or reconcile) AND the provider confirmed the biller was paid. A failed biller
payment is refunded. Without a bill-payment provider no session can be created, so no money
is ever collected for a bill that cannot be paid.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

from fastapi import Depends, Request
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from portal import db
from portal.helpers import fees, gateway_base as gb, gateways, payment_pin, rewards, settlement
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required, step_required
from portal.helpers.bill_catalogue import CATEGORIES, CATEGORY_BY_CODE, GROUPS
from portal.helpers.bill_forms import (
    account_of, clean, mask_handle, next_cycle, next_due_from_day, parse_amount, upgrade_details, validate_details,
)
from portal.helpers.card_bills import apply_payment, open_bill, remaining
from portal.helpers.dates import today_ist
from portal.helpers.encryption import blind_index, decrypt, encrypt
from portal.helpers.gateway_base import GatewayError
from portal.helpers.onboarding import STEPS
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import money, validate_idempotency_key
from portal.models.base import iso, utcnow
from portal.models.bill_pay import (
    BillCategories, BillPayments, Billers, FulfilmentStatus, RefundStatus, SavedBillers,
)
from portal.models.bill_pay import PaymentStatus
from portal.providers.bill_pay import registry
from portal.providers.bill_pay.base import BillPayNotConfigured, BillProviderError
from portal.ratelimit import rate_limit
from portal.schemas import BillFetchIn, BillPaymentIn, BillVerifyIn, SavedBillerIn, body_dict
from portal.settings import config

from . import logger, router

CENT = Decimal('0.01')
TOKEN_TTL = 30 * 60                       # a fetched bill may be paid within 30 minutes
RECONCILE_INTERVAL = timedelta(seconds=10)
RESUME_WINDOW = timedelta(minutes=15)
MAX_SAVED = 100
RETURN_PATH = '/dashboard/bill-pay/return'
MONTHLY_BILLS = {'MOBILE_POSTPAID', 'BROADBAND', 'CABLE_TV', 'ELECTRICITY', 'CREDIT_CARD', 'LOAN_REPAYMENT'}


# ── configuration ───────────────────────────────────────────────────────────

def gateway_config():
    """The gateway that collects new payments (the biller is paid by the bill-payment provider)."""
    return gateways.status()


def _provider_biller_id(biller, provider):
    """The biller's id at the bill-payment partner. The test-mode partner needs no mapping."""
    return biller.provider_biller_id or (biller.code if getattr(provider, 'sandbox', False) else None)


def availability(category_code):
    """Can this category be paid right now? {'live', 'reason'}."""
    if registry.get_provider(category_code) is None:
        if CATEGORY_BY_CODE.get(category_code, {}).get('payee'):
            return {'live': False, 'reason': 'Live transfers are not available yet: no payout partner is integrated to '
                                             'credit bank accounts and UPI IDs. Nothing will be charged. You can save '
                                             'the details now and get due-date reminders.'}
        return {'live': False, 'reason': BillPayNotConfigured.user_message}
    gw = gateway_config()
    if not gw['configured']:
        return {'live': False, 'reason': f"The payment gateway ({gw['label']}) is not configured yet."}
    return {'live': True, 'reason': None}


def _price(user, ctx, body):
    """The payment's price (helpers/fees.py) with the coupon / points chosen. Returns (quote, applied, error response)."""
    q = fees.quote(ctx['cat']['code'], ctx['amount'])
    try:
        return q, rewards.apply_to_quote(user.user_id, ctx['cat']['code'], q, body), None
    except rewards.OfferError as e:
        return None, None, fail(str(e), 400, code='OFFER_INVALID', errors={'offer_code': str(e)})


# ── helpers ─────────────────────────────────────────────────────────────────

def _category(code):
    cat = CATEGORY_BY_CODE.get(str(code or '').upper())
    if cat is None:
        return None
    row = BillCategories.query.filter_by(code=cat['code'], is_active=True).first()
    return cat if row else None


def _has_biller_field(cat):
    return any(f['type'] == 'biller' for f in cat['fields'])


def _biller(cat, code):
    """The biller for a request: the chosen one, or the category's only biller (rent, fees)."""
    q = Billers.query.filter_by(category_code=cat['code'], is_active=True)
    if not _has_biller_field(cat):
        return q.order_by(Billers.sort_order).first()
    return q.filter_by(code=str(code or '')[:60]).first() if code else None


def _resolve(user, body):
    """Validate category / biller / details. Returns (cat, biller, details, errors)."""
    cat = _category(body.get('category'))
    if cat is None:
        return None, None, None, {'category': 'Choose a bill type.'}
    biller = _biller(cat, body.get('biller'))
    errors = {}
    if biller is None:
        errors['biller'] = f"Choose the {next((f['label'].lower() for f in cat['fields'] if f['type'] == 'biller'), 'biller')}."
    amount = parse_amount(body.get('amount')) if body.get('amount') not in (None, '') else None
    details, errs = validate_details(cat['code'], body.get('details'), biller, amount)
    errors.update(errs)
    return cat, biller, details, errors


def _invalid(errors, status=400):
    return fail(next(iter(errors.values())), status, code='VALIDATION_ERROR', errors=errors)


def _provider_error(e):
    return fail(e.user_message, e.http_status, code=e.code)


def _hash(cat, biller, details):
    value, label = account_of(cat['code'], details)
    return blind_index(f"bill:{cat['code']}:{biller.code if biller else ''}:{value.upper()}"), label


def _ds(d):
    return d.isoformat() if d else None


# ── fetched-bill tokens (the server's own record of what the biller said is due) ──

def _sign(payload):
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(',', ':')).encode()).decode().rstrip('=')
    mac = hmac.new(f"bill-token:{config['SECRET_KEY']}".encode(), raw.encode(), hashlib.sha256).hexdigest()[:40]
    return f'{raw}.{mac}'


def _unsign(token):
    try:
        raw, mac = str(token).rsplit('.', 1)
        good = hmac.new(f"bill-token:{config['SECRET_KEY']}".encode(), raw.encode(), hashlib.sha256).hexdigest()[:40]
        if not hmac.compare_digest(good, mac):
            return None
        data = json.loads(base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4)))
        return data if isinstance(data, dict) and data.get('exp', 0) > time.time() else None
    except (ValueError, TypeError):
        return None


# ── serialisers ─────────────────────────────────────────────────────────────

def serialize_category(cat):
    return {'code': cat['code'], 'group': cat['group'], 'name': cat['name'], 'emoji': cat['emoji'],
            'flow': cat['flow'], 'fields': cat['fields'], 'account_key': cat['account_key'],
            'min_amount': cat['amount'][0], 'max_amount': cat['amount'][1],
            'amount_entered': bool(cat.get('amount_entered')), 'recurring': bool(cat.get('recurring')),
            'presets': cat.get('presets'), 'payee': bool(cat.get('payee')),
            'tile': cat['tile'][0] if cat.get('tile') else None,
            'short_name': cat['tile'][1] if cat.get('tile') else cat['name'], **availability(cat['code'])}


def serialize_biller(b):
    return {'code': b.code, 'name': b.name, 'state': b.state, 'account_label': b.account_label,
            'account_pattern': b.account_pattern, 'account_hint': b.account_hint}


def _due_state(d, today=None):
    if d is None:
        return None
    days = (d - (today or today_ist())).days
    return 'OVERDUE' if days < 0 else 'DUE_TODAY' if days == 0 else 'DUE_SOON' if days <= 7 else 'UPCOMING'


def serialize_saved(s, details=False):
    cat = CATEGORY_BY_CODE.get(s.category_code, {})
    out = {
        'id': s.public_id, 'category': s.category_code, 'category_name': cat.get('name'), 'emoji': cat.get('emoji'),
        'group': cat.get('group'), 'payee': bool(cat.get('payee')), 'biller': s.biller_code, 'biller_name': s.biller_name, 'nickname': s.nickname,
        'account_label': s.account_label, 'is_favourite': bool(s.is_favourite), 'amount': money(s.amount),
        'frequency': s.frequency, 'next_due_date': _ds(s.next_due_date), 'due_state': _due_state(s.next_due_date),
        'last_paid_at': iso(s.last_paid_at), 'created_at': iso(s.created_at),
    }
    if details:
        try:
            out['details'] = upgrade_details(s.category_code, json.loads(decrypt(s.details_encrypted) or '{}'))
        except Exception:                                          # noqa: BLE001  (key rotated / corrupt)
            out['details'] = {}
    return out


def display_status(p):
    if p.status == PaymentStatus.CANCELLED:
        return 'CANCELLED'
    if p.status == PaymentStatus.FAILED or p.fulfilment_status == FulfilmentStatus.FAILED:
        return 'FAILED'
    if p.status == PaymentStatus.SUCCESS and p.fulfilment_status == FulfilmentStatus.SUCCESS:
        return 'PAID'
    if p.status == PaymentStatus.CREATED:
        return 'AWAITING_PAYMENT'
    return 'PROCESSING'


def _card_label(card):
    return f"{card.provider.short_name} •••• {card.last4}" if card is not None else None


def recipient_of(p):
    """Who receives the money, for receipts and history: the biller and account, or — for rent, fees and
    maintenance — the payee's name, bank, masked account number and IFSC (or masked UPI ID)."""
    cat = CATEGORY_BY_CODE.get(p.category_code, {})
    if not cat.get('payee'):
        return {'type': 'BILLER', 'name': p.biller_name, 'account': p.account_label}
    try:
        d = json.loads(decrypt(p.details_encrypted) or '{}') if p.details_encrypted else {}
    except Exception:
        d = {}
    to = d.get('landlord_name') or d.get('society_name') or d.get('institution_name')
    if d.get('payee_upi'):
        return {'type': 'UPI', 'name': to, 'upi': mask_handle(d['payee_upi']), 'account': p.account_label}
    acct = str(d.get('payee_account') or '')
    return {'type': 'BANK', 'name': to, 'account_holder': d.get('payee_name'), 'bank_name': d.get('payee_bank'),
            'account_number': f'••••{acct[-4:]}' if acct else None, 'ifsc': d.get('payee_ifsc'), 'account': p.account_label}


def serialize_payment(p):
    cat = CATEGORY_BY_CODE.get(p.category_code, {})
    return {
        'payment_id': p.public_id, 'transaction_id': p.receipt_number, 'receipt_number': p.receipt_number,
        'category': p.category_code, 'category_name': cat.get('name'), 'emoji': cat.get('emoji'),
        'biller_name': p.biller_name, 'account_label': p.account_label, 'saved_biller_id': p.saved_biller.public_id if p.saved_biller else None,
        'plan_description': p.plan_description, 'bill_ref': p.bill_ref,
        'amount': money(p.amount), 'fee': money(p.fee), 'tax': money(p.tax), 'provider_charge': money(p.provider_charge),
        'discount': money(p.discount), 'total': money(p.total), 'currency': p.currency,
        'state': display_status(p), 'status': p.status, 'fulfilment_status': p.fulfilment_status,
        'fulfilment_ref': p.fulfilment_ref, 'fulfilment_message': p.fulfilment_message,
        'refund_status': p.refund_status, 'refund_ref': p.refund_ref,
        'provider': p.provider, 'provider_mode': p.provider_mode, 'provider_order_id': p.provider_order_id,
        'provider_payment_id': p.provider_payment_id, 'payment_method': p.payment_method,
        'card': {'card_id': p.card.public_id, 'label': _card_label(p.card)} if p.card is not None else None,
        'pay_from': p.pay_from or 'CARD', 'pay_label': _pay_label(p.pay_from, p.card),
        'card_used': f'•••• {p.card_last4_used}' if p.card_last4_used else None,
        'recipient': recipient_of(p),
        'failure_reason': p.failure_reason, 'created_at': iso(p.created_at), 'completed_at': iso(p.completed_at),
        'fulfilled_at': iso(p.fulfilled_at),
        'basket_ref': p.basket_ref, 'charged_total': money(p.charged_total) if p.charged_total is not None else None,
    }


# ── catalogue ───────────────────────────────────────────────────────────────

@router.get('/catalogue', summary='Bill categories',
            description='Groups and their bill categories, each with its form fields, amount limits, flow '
                        '(PLANS | FETCH | AMOUNT) and whether live payment is available.')
def catalogue(auth: Auth = Depends(auth_required)):
    active = {c.code for c in BillCategories.query.filter_by(is_active=True)}
    groups = []
    for code, name, emoji, _ in sorted(GROUPS, key=lambda g: g[3]):
        cats = [serialize_category(c) for c in sorted(CATEGORIES, key=lambda c: c['sort'])
                if c['group'] == code and c['code'] in active]
        if cats:
            groups.append({'code': code, 'name': name, 'emoji': emoji, 'categories': cats})
    return ok({'groups': groups, 'gateway': gateway_config(), 'fee': money(fees.quote('OTHER', Decimal('0')).fee)})


@router.get('/billers', summary='Billers of a category', description='Query: category (required), state (optional).')
def billers(request: Request, auth: Auth = Depends(auth_required)):
    cat = _category(request.query_params.get('category'))
    if cat is None:
        return fail('Unknown bill category.', 404, code='NOT_FOUND')
    q = Billers.query.filter_by(category_code=cat['code'], is_active=True)
    state = clean(request.query_params.get('state'))[:60]
    if state:
        q = q.filter_by(state=state)
    rows = q.order_by(Billers.sort_order, Billers.name).all()
    out = {'billers': [serialize_biller(b) for b in rows]}
    if cat['code'] == 'ELECTRICITY' and not state:
        out['states'] = sorted({b.state for b in rows if b.state})
    return ok(out)


# ── fetch / plans ───────────────────────────────────────────────────────────

@router.post('/fetch', summary='Fetch a bill',
             description='Ask the biller (through the bill-payment provider) for the bill on an account. '
                         'Body: category, biller, details. Returns the amount due, due date and a bill_token '
                         'that the payment must carry. 503 BILLPAY_NOT_CONFIGURED when no provider is integrated.',
             dependencies=[rate_limit('20 per minute')])
def fetch_bill(payload: Optional[BillFetchIn] = None, auth: Auth = Depends(auth_required)):
    try:
        body = body_dict(payload)
        cat, biller, details, errors = _resolve(auth.user, body)
        if errors:
            return _invalid(errors)
        if cat['flow'] != 'FETCH':
            return fail('This bill type does not need a bill fetch.', 400, code='NOT_SUPPORTED')
        try:
            provider = registry.require_provider(cat['code'])
            if not _provider_biller_id(biller, provider):
                raise BillPayNotConfigured()
            bill = registry.valid_bill(provider.fetch_bill(category=cat['code'], biller_id=_provider_biller_id(biller, provider),
                                                           details=details))
        except BillProviderError as e:
            return _provider_error(e)
        acct_hash, label = _hash(cat, biller, details)
        if cat['code'] == 'CREDIT_CARD':
            _sync_card_bill(auth.user.user_id, biller.code, details.get('card_last4'), bill)
        token = _sign({'u': auth.user.public_id, 'c': cat['code'], 'b': biller.code, 'h': acct_hash,
                       'a': str(bill.amount), 'r': bill.bill_ref, 'p': bill.partial_allowed,
                       'm': str(bill.min_amount) if bill.min_amount is not None else None,
                       'd': _ds(bill.due_date), 'exp': int(time.time()) + TOKEN_TTL})
        return ok({'bill': {'amount': money(bill.amount), 'customer_name': bill.customer_name,
                            'due_date': _ds(bill.due_date), 'bill_date': _ds(bill.bill_date),
                            'bill_number': bill.bill_number, 'partial_allowed': bill.partial_allowed,
                            'min_amount': money(bill.min_amount), 'extra': bill.extra,
                            'biller_name': biller.name, 'account_label': label},
                   'bill_token': token})
    except Exception:
        return server_error(logger, 'bills/fetch')


@router.post('/plans', summary='Recharge plans',
             description='Plans for prepaid mobile / DTH from the bill-payment provider. Body: category, biller, details.',
             dependencies=[rate_limit('20 per minute')])
def plans(payload: Optional[BillFetchIn] = None, auth: Auth = Depends(auth_required)):
    try:
        body = body_dict(payload)
        cat, biller, details, errors = _resolve(auth.user, body)
        if errors:
            return _invalid(errors)
        if cat['flow'] != 'PLANS':
            return fail('This bill type has no plans.', 400, code='NOT_SUPPORTED')
        try:
            provider = registry.require_provider(cat['code'])
            if not _provider_biller_id(biller, provider):
                raise BillPayNotConfigured()
            items = registry.valid_plans(provider.list_plans(category=cat['code'], biller_id=_provider_biller_id(biller, provider),
                                                             details=details))
        except BillProviderError as e:
            return _provider_error(e)
        return ok({'plans': [{'plan_id': p.plan_id, 'amount': money(p.amount), 'validity': p.validity,
                              'description': p.description, 'category': p.category} for p in items]})
    except Exception:
        return server_error(logger, 'bills/plans')


# ── saved billers ───────────────────────────────────────────────────────────

def _reminder(cat, details, body, errors):
    """(amount, frequency, next_due_date) for a saved biller."""
    amount = None
    if body.get('amount') not in (None, ''):
        amount = parse_amount(body.get('amount'))
        lo, hi = cat['amount']
        if amount is None or not lo <= amount <= hi:
            errors['amount'] = f'Enter an amount between ₹{lo:,} and ₹{hi:,}.'
    if cat['code'] == 'RENT':
        return amount, 'MONTHLY', next_due_from_day(int(details['due_day'])) if details.get('due_day') else None
    if cat['code'] == 'SUBSCRIPTION':
        nd = date.fromisoformat(details['next_renewal']) if details.get('next_renewal') else None
        return amount, details.get('frequency'), nd
    freq = str(body.get('frequency') or '').upper() or None
    if freq and freq not in ('MONTHLY', 'QUARTERLY', 'HALF_YEARLY', 'YEARLY'):
        errors['frequency'] = 'Choose how often this bill repeats.'
    nd = None
    if body.get('next_due_date'):
        try:
            nd = date.fromisoformat(str(body['next_due_date'])[:10])
            if not today_ist() - timedelta(days=90) <= nd <= today_ist() + timedelta(days=731):
                raise ValueError
        except ValueError:
            errors['next_due_date'] = 'Choose a due date within the next 2 years.'
    return amount, freq, nd


def _nickname(body, errors):
    v = clean(body.get('nickname'))[:61]
    if len(v) > 60:
        errors['nickname'] = 'Keep the nickname under 60 characters.'
    return v or None


def _save_biller(user, cat, biller, details, body, errors):
    """Create or update the saved biller for this account. Caller commits."""
    acct_hash, label = _hash(cat, biller, details)
    amount, freq, nd = _reminder(cat, details, body, errors)
    nickname = _nickname(body, errors)
    if errors:
        return None
    s = SavedBillers.query.filter_by(user_id=user.user_id, category_code=cat['code'], account_hash=acct_hash).first()
    if s is None:
        if SavedBillers.query.filter_by(user_id=user.user_id).count() >= MAX_SAVED:
            errors['_'] = f'You can save up to {MAX_SAVED} billers. Delete one you no longer need.'
            return None
        s = SavedBillers(user_id=user.user_id, category_code=cat['code'], account_hash=acct_hash)
        db.session.add(s)
    s.biller_code, s.biller_name, s.account_label = biller.code, biller.name, label
    s.details_encrypted = encrypt(json.dumps(details, default=str))
    s.nickname = nickname or s.nickname
    s.amount = amount if amount is not None else s.amount
    s.frequency, s.next_due_date = freq or s.frequency, nd or s.next_due_date
    if 'is_favourite' in body:
        s.is_favourite = bool(body.get('is_favourite'))
    return s


@router.get('/saved', summary='Saved billers',
            description='Saved bills, favourites first. Query: q (search), category, due (OVERDUE | UPCOMING).')
def saved_list(request: Request, auth: Auth = Depends(auth_required)):
    q = SavedBillers.query.filter_by(user_id=auth.user.user_id)
    cat = (request.query_params.get('category') or '').upper()
    if cat:
        q = q.filter(SavedBillers.category_code == cat)
    rows = q.order_by(SavedBillers.is_favourite.desc(), SavedBillers.next_due_date.is_(None),
                      SavedBillers.next_due_date, SavedBillers.created_at.desc()).all()
    out = [serialize_saved(s) for s in rows]
    term = clean(request.query_params.get('q')).lower()
    if term:
        out = [s for s in out if term in ' '.join(str(s[k] or '') for k in
                                                  ('nickname', 'biller_name', 'account_label', 'category_name')).lower()]
    return ok({'billers': out})


@router.post('/saved', summary='Save a biller', status_code=201,
             description='Body: category, biller, details (the form), optional nickname, is_favourite, amount, '
                         'frequency, next_due_date (reminder).', dependencies=[rate_limit('30 per minute')])
def saved_create(payload: Optional[SavedBillerIn] = None, auth: Auth = Depends(auth_required)):
    try:
        body = body_dict(payload)
        cat, biller, details, errors = _resolve(auth.user, body)
        if errors:
            return _invalid(errors)
        if SavedBillers.query.filter_by(user_id=auth.user.user_id, category_code=cat['code'],
                                        account_hash=_hash(cat, biller, details)[0]).first():
            return fail('This biller is already saved.', 409, code='DUPLICATE')
        s = _save_biller(auth.user, cat, biller, details, body, errors)
        if errors:
            return fail(errors['_'], 400, code='LIMIT_REACHED') if '_' in errors else _invalid(errors)
        db.session.commit()
        audit('BILLER_SAVED', auth.user.user_id, 'SAVED_BILLER', s.public_id, details={'category': cat['code']})
        return ok({'biller': serialize_saved(s, details=True), 'message': 'Biller saved.'}, 201)
    except IntegrityError:
        db.session.rollback()
        return fail('This biller is already saved.', 409, code='DUPLICATE')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'bills/saved-create')


def _own_saved(auth, sid):
    return SavedBillers.query.filter_by(public_id=str(sid)[:32], user_id=auth.user.user_id).first()


@router.get('/saved/{saved_id}', summary='One saved biller', description='Including its form details.')
def saved_get(saved_id: str, auth: Auth = Depends(auth_required)):
    s = _own_saved(auth, saved_id)
    return ok({'biller': serialize_saved(s, details=True)}) if s else fail('Biller not found.', 404, code='NOT_FOUND')


@router.patch('/saved/{saved_id}', summary='Edit a saved biller',
              description='Any of: nickname, is_favourite, amount, frequency, next_due_date, biller + details.',
              dependencies=[rate_limit('30 per minute')])
def saved_patch(saved_id: str, payload: Optional[SavedBillerIn] = None, auth: Auth = Depends(auth_required)):
    try:
        s = _own_saved(auth, saved_id)
        if s is None:
            return fail('Biller not found.', 404, code='NOT_FOUND')
        body = body_dict(payload)
        cat = CATEGORY_BY_CODE[s.category_code]
        recurring_from_form = cat['code'] in ('RENT', 'SUBSCRIPTION')
        errors = {}
        if 'details' in body or 'biller' in body:
            current = upgrade_details(s.category_code, json.loads(decrypt(s.details_encrypted) or '{}'))
            merged = {**current, **(body.get('details') if isinstance(body.get('details'), dict) else {})}
            biller = _biller(cat, body.get('biller') or s.biller_code)
            if biller is None:
                return _invalid({'biller': 'Choose the biller.'})
            details, errs = validate_details(cat['code'], merged, biller)
            if errs:
                return _invalid(errs)
            acct_hash, label = _hash(cat, biller, details)
            clash = SavedBillers.query.filter(SavedBillers.user_id == auth.user.user_id,
                                              SavedBillers.category_code == cat['code'],
                                              SavedBillers.account_hash == acct_hash,
                                              SavedBillers.saved_biller_id != s.saved_biller_id).first()
            if clash:
                return fail('Another saved biller already has these details.', 409, code='DUPLICATE')
            s.biller_code, s.biller_name, s.account_label, s.account_hash = biller.code, biller.name, label, acct_hash
            s.details_encrypted = encrypt(json.dumps(details, default=str))
            if recurring_from_form:                          # rent day / renewal date live in the form
                _, s.frequency, s.next_due_date = _reminder(cat, details, {}, errors)
        if 'nickname' in body:
            s.nickname = _nickname(body, errors)
        if 'is_favourite' in body:
            s.is_favourite = bool(body.get('is_favourite'))
        if 'amount' in body:
            s.amount = _reminder(cat, {}, {'amount': body.get('amount')}, errors)[0]
        if not recurring_from_form and ('frequency' in body or 'next_due_date' in body):
            _, freq, nd = _reminder(cat, {}, body, errors)
            if 'frequency' in body:
                s.frequency = freq
            if 'next_due_date' in body:
                s.next_due_date = nd
        if errors:
            db.session.rollback()
            return _invalid(errors)
        db.session.commit()
        return ok({'biller': serialize_saved(s, details=True), 'message': 'Biller updated.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'bills/saved-patch')


@router.delete('/saved/{saved_id}', summary='Delete a saved biller',
               description='Past payments to it stay in your history.', dependencies=[rate_limit('30 per minute')])
def saved_delete(saved_id: str, auth: Auth = Depends(auth_required)):
    try:
        s = _own_saved(auth, saved_id)
        if s is None:
            return fail('Biller not found.', 404, code='NOT_FOUND')
        BillPayments.query.filter_by(saved_biller_id=s.saved_biller_id).update({'saved_biller_id': None})
        pid = s.public_id
        db.session.delete(s)
        db.session.commit()
        audit('BILLER_DELETED', auth.user.user_id, 'SAVED_BILLER', pid)
        return ok({'message': 'Biller deleted.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'bills/saved-delete')


def _advance(s, paid_on=None):
    """After a payment (or 'paid elsewhere'): move the reminder to the next cycle."""
    s.last_paid_at = utcnow()
    if s.next_due_date is None:
        return
    if not s.frequency:
        s.next_due_date = None
        return
    s.next_due_date = next_cycle(s.next_due_date, s.frequency)
    while s.next_due_date < (paid_on or today_ist()) - timedelta(days=31):
        s.next_due_date = next_cycle(s.next_due_date, s.frequency)


@router.post('/saved/{saved_id}/paid-elsewhere', summary='Paid outside Kredo',
             description='Marks the current due as handled elsewhere: the reminder moves to the next cycle '
                         '(or is cleared for a one-off bill). No payment is recorded.',
             dependencies=[rate_limit('30 per minute')])
def saved_paid_elsewhere(saved_id: str, auth: Auth = Depends(auth_required)):
    try:
        s = _own_saved(auth, saved_id)
        if s is None:
            return fail('Biller not found.', 404, code='NOT_FOUND')
        if s.next_due_date is None:
            return fail('This biller has no due date to move.', 400, code='NO_DUE_DATE')
        _advance(s)
        db.session.commit()
        return ok({'biller': serialize_saved(s), 'message': 'Reminder moved to the next due date.'
                   if s.next_due_date else 'Reminder cleared.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'bills/paid-elsewhere')


@router.get('/overview', summary='Bills overview',
            description='Pending (overdue / due today) and upcoming saved bills, payments in progress, '
                        'recent paid and failed payments, and counts for the dashboard.')
def overview(auth: Auth = Depends(auth_required)):
    uid = auth.user.user_id
    saved = [serialize_saved(s) for s in SavedBillers.query.filter_by(user_id=uid).all()]
    dated = sorted([s for s in saved if s['next_due_date']], key=lambda s: s['next_due_date'])
    pending = [s for s in dated if s['due_state'] in ('OVERDUE', 'DUE_TODAY')]
    upcoming = [s for s in dated if s['due_state'] in ('DUE_SOON', 'UPCOMING')]
    pays = BillPayments.query.filter(BillPayments.user_id == uid, BillPayments.status != PaymentStatus.CANCELLED) \
        .order_by(BillPayments.created_at.desc()).limit(100).all()
    ser = [serialize_payment(p) for p in pays]
    return ok({
        'pending': pending, 'upcoming': upcoming,
        'processing': [p for p in ser if p['state'] == 'PROCESSING'],
        'recent_paid': [p for p in ser if p['state'] == 'PAID'][:5],
        'recent_failed': [p for p in ser if p['state'] == 'FAILED'][:5],
        'counts': {'saved': len(saved), 'favourites': sum(1 for s in saved if s['is_favourite']),
                   'pending': len(pending), 'upcoming': len(upcoming),
                   'processing': sum(1 for p in ser if p['state'] == 'PROCESSING'),
                   'paid': sum(1 for p in ser if p['state'] == 'PAID'),
                   'failed': sum(1 for p in ser if p['state'] == 'FAILED')},
        'by_category': {c: sum(1 for s in saved if s['category'] == c) for c in {s['category'] for s in saved}},
    })


# ── payment validation ──────────────────────────────────────────────────────

def _validate_payment(user, body, provider=None):
    """Shared by /payments/review and /payments/session.
    Returns (ctx dict, error response)."""
    cat, biller, details, errors = _resolve(user, body)
    if errors:
        return None, _invalid(errors)
    lo, hi = (Decimal(x) for x in cat['amount'])
    amount = parse_amount(body.get('amount'))
    if amount is None or amount <= 0:
        return None, _invalid({'amount': 'Enter the amount to pay.'})
    acct_hash, label = _hash(cat, biller, details)
    bill_ref, plan_id, plan_desc, due = None, None, None, None

    if cat['flow'] == 'FETCH':
        t = _unsign(body.get('bill_token'))
        if not t or t.get('u') != user.public_id or t.get('c') != cat['code'] or t.get('b') != biller.code \
                or t.get('h') != acct_hash:
            return None, fail('Fetch the bill again before paying (bill details expired or changed).', 400,
                              code='BILL_FETCH_REQUIRED')
        bill_ref, due_amt = t['r'], Decimal(t['a'])
        due = t.get('d')
        if cat.get('amount_entered'):
            pass                                                   # FASTag: any recharge in range
        elif t.get('p'):
            min_amt = Decimal(t['m']) if t.get('m') else Decimal('1')
            if amount < min_amt:
                return None, _invalid({'amount': f'Pay at least ₹{min_amt:,.2f}.'})
        elif amount != due_amt:
            return None, _invalid({'amount': f'This biller accepts only the full amount due (₹{due_amt:,.2f}).'})
    if not lo <= amount <= hi:
        return None, _invalid({'amount': f'Enter an amount between ₹{lo:,.0f} and ₹{hi:,.0f}.'})
    if cat['flow'] == 'PLANS' and body.get('plan_id'):
        plan_id = clean(body.get('plan_id'))[:80]
        if provider is not None:
            try:
                plan = next((p for p in registry.valid_plans(provider.list_plans(
                    category=cat['code'], biller_id=_provider_biller_id(biller, provider), details=details)) if p.plan_id == plan_id), None)
            except BillProviderError as e:
                return None, _provider_error(e)
            if plan is None:
                return None, _invalid({'plan_id': 'That plan is no longer available. Choose another.'})
            if plan.amount != amount:
                return None, _invalid({'amount': f'This plan costs ₹{plan.amount:,.2f}.'})
            plan_desc = f'{plan.validity + " · " if plan.validity else ""}{plan.description}'[:255]
    pay_from = _pay_from(cat, body)
    if pay_from is None:
        return None, _invalid({'pay_from': 'Choose how to pay.'})
    card, card_err = _pay_card(user, body) if pay_from == 'CARD' else (None, None)
    if card_err:
        return None, _invalid({'card_id': card_err})
    return {'cat': cat, 'biller': biller, 'details': details, 'amount': amount, 'hash': acct_hash, 'label': label,
            'bill_ref': bill_ref, 'plan_id': plan_id, 'plan_desc': plan_desc, 'due': due, 'card': card,
            'pay_from': pay_from}, None


BANK_GROUPS = ('upi', 'net_banking', 'debit_card')                    # how the gateways report a bank payment
BANK_LABEL = 'UPI, net banking or debit card'


def _pay_from(cat, body):
    """CARD or BANK. A credit card bill is always paid from a bank account: a card cannot pay off a card."""
    if cat['code'] == 'CREDIT_CARD':
        return 'BANK'
    v = str(body.get('pay_from') or 'CARD').upper()
    return v if v in ('CARD', 'BANK') else None


def _pay_label(pay_from, card):
    return BANK_LABEL if pay_from == 'BANK' else _card_label(card)


def _pay_card(user, body):
    """The customer's own linked credit card chosen to pay with. Returns (card, error message)."""
    from portal.models.linked_cards import LinkedCards, LinkedCardStatus
    mine = LinkedCards.query.filter_by(user_id=user.user_id, status=LinkedCardStatus.LINKED)
    if mine.count() == 0:
        return None, 'Link a credit card first (Cards → Link a card), then choose it here.'
    card_id = str(body.get('card_id') or '').strip()[:32]
    card = mine.filter_by(public_id=card_id).first() if card_id else None
    if card is None:
        return None, 'Choose the credit card to pay with.'
    return card, None


@router.post('/payments/review', summary='Review a bill payment',
             description='Validates the payment and returns what will be charged. Creates nothing.',
             dependencies=[rate_limit('30 per minute')])
def payment_review(payload: Optional[BillPaymentIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    try:
        body = body_dict(payload)
        ctx, err = _validate_payment(auth.user, body)
        if err:
            return err
        q, applied, err = _price(auth.user, ctx, body)
        if err:
            return err
        return ok({'category': ctx['cat']['code'], 'category_name': ctx['cat']['name'], 'biller_name': ctx['biller'].name,
                   'account_label': ctx['label'], **q.payload(),
                   'rewards': {'offer_code': applied['offer'].code if applied['offer'] else None,
                               'offer_title': applied['offer'].title if applied['offer'] else None,
                               'offer_discount': money(applied['offer_discount']), 'bonus_points': applied['bonus_points'],
                               'points_used': applied['points'], 'points_value': money(applied['points_value']),
                               'points_available': applied['points_available'],
                               'points_available_value': money(applied['points_available_value'])},
                   'due_date': ctx['due'], 'currency': 'INR',
                   'pay_from': ctx['pay_from'], 'pay_label': _pay_label(ctx['pay_from'], ctx['card']),
                   'card': {'card_id': ctx['card'].public_id, 'label': _card_label(ctx['card'])} if ctx['card'] else None,
                   **availability(ctx['cat']['code']), 'mode': gateway_config()['mode'], 'gateway': gateway_config()['label']})
    except Exception:
        return server_error(logger, 'bills/review')


# ── gateway truth → bill state ──────────────────────────────────────────────

def charged(txn):
    """What the gateway was asked to collect for this payment: its own total, or its basket's total."""
    return Decimal(txn.charged_total if txn.charged_total is not None else txn.total).quantize(CENT)


def same_order(txn):
    """This payment and, in a basket, the other bills paid with it (oldest first)."""
    if not txn.basket_ref:
        return [txn]
    return BillPayments.query.filter_by(user_id=txn.user_id, basket_ref=txn.basket_ref,
                                        provider_order_id=txn.provider_order_id).order_by(BillPayments.bill_payment_id).all()


def _entity_amount(entity):
    try:
        return Decimal(str(entity.get('payment_amount'))).quantize(CENT)
    except (InvalidOperation, TypeError, ValueError):
        return None


def apply_gateway_payment(txn, entity, via):
    """Order id, amount and currency must match; SUCCESS is terminal."""
    if str(entity.get('order_id') or '') != txn.provider_order_id:
        raise ValueError('order mismatch')
    status = entity.get('payment_status')
    if status in (gb.SUCCESS, gb.PENDING):
        if _entity_amount(entity) != charged(txn) or (entity.get('payment_currency') or 'INR') != txn.currency:
            raise ValueError('amount mismatch')
    if txn.status == PaymentStatus.SUCCESS:
        return txn
    pid = str(entity.get('cf_payment_id') or '')[:64] or None
    method = (entity.get('payment_group') or '')[:30] or None
    used = _charged_last4(entity)
    if used and status in (gb.SUCCESS, gb.PENDING):
        txn.card_last4_used = used
    if status == gb.SUCCESS:
        # The bills of one basket share the payment; any other order using this payment id is refused.
        if pid and BillPayments.query.filter(BillPayments.provider_payment_id == pid,
                                             BillPayments.provider_order_id != txn.provider_order_id).first():
            raise ValueError('payment id already used')
        txn.status, txn.provider_payment_id, txn.payment_method = PaymentStatus.SUCCESS, pid, method
        txn.completed_at, txn.failure_reason = utcnow(), None
        if txn.card is not None and _same_card(txn) and txn.card.confirmed_at is None:
            txn.card.confirmed_at = utcnow()                # the customer really has this card
    elif status == gb.PENDING:
        txn.status = PaymentStatus.PENDING
        txn.provider_payment_id = txn.provider_payment_id or pid
        txn.payment_method = method or txn.payment_method
    elif status == gb.FAILED and txn.status in PaymentStatus.OPEN + [PaymentStatus.CANCELLED]:
        txn.status = PaymentStatus.FAILED
        txn.provider_payment_id = txn.provider_payment_id or pid
        txn.payment_method = method or txn.payment_method
        err = entity.get('error_details') or {}
        txn.failure_reason = (entity.get('payment_message') or err.get('error_description') or 'The payment was declined.')[:255]
    elif status in gb.NO_MONEY_TAKEN and txn.status == PaymentStatus.PENDING and txn.provider != 'CASHFREE':
        txn.status = PaymentStatus.CANCELLED                # it was under way, and the customer then stopped it
    txn.verified_via, txn.last_reconciled_at = via, utcnow()
    settlement.sync_bill(txn)
    return txn


def _charged_last4(entity):
    """Last 4 digits of the card the gateway charged (payment_method.card.card_number is masked, e.g.
    470613XXXXXX2123), or None when the payment was not made by card."""
    pm = entity.get('payment_method')
    card = pm.get('card') if isinstance(pm, dict) else None
    digits = ''.join(ch for ch in str((card or {}).get('card_number') or '') if ch.isdigit())
    return digits[-4:] if len(digits) >= 4 else None


def _same_card(txn):
    """The gateway charged a credit card ending in the same 4 digits as the card the customer chose."""
    return (txn.payment_method or '').startswith('credit_card') and txn.card is not None \
        and txn.card_last4_used == txn.card.last4


def _gateway_test_mode(txn):
    """Razorpay TEST mode: only rzp_test_ keys are accepted, no real money moves, and checkout only takes
    Razorpay's published test cards, whose last 4 digits can never be those of the customer's real card."""
    return txn.provider == 'RAZORPAY' and gateways.rz.mode() == 'test'


def _paid_with_chosen_card(txn):
    """The biller is paid only if the money came from the credit card the customer chose — and, for a credit
    card bill, from a bank account. In gateway test mode any credit card counts as the chosen one (see above);
    in live mode the last 4 digits must match."""
    if txn.pay_from == 'BANK':
        return txn.category_code != 'CREDIT_CARD' or (txn.payment_method or '') in BANK_GROUPS
    if txn.card_id is None:
        return True                                    # payments started before card choice existed
    if _same_card(txn):
        return True
    return _gateway_test_mode(txn) and (txn.payment_method or '').startswith('credit_card') and txn.card is not None


def _pick(items):
    real = [i for i in items if i.get('payment_status') != gb.NOT_ATTEMPTED]
    for wanted in (gb.SUCCESS, gb.PENDING):
        hit = next((i for i in real if i.get('payment_status') == wanted), None)
        if hit:
            return hit
    real.sort(key=lambda i: str(i.get('payment_completion_time') or i.get('payment_time') or ''), reverse=True)
    return real[0] if real else None


def reconcile_gateway(txn, source='RECONCILE'):
    pick = _pick(gateways.for_payment(txn).payments(txn))
    if pick:
        apply_gateway_payment(txn, pick, source)
    else:
        txn.last_reconciled_at = utcnow()
    return bool(pick) and pick.get('payment_status') in (gb.SUCCESS, gb.PENDING, gb.FAILED)


def _refund(txn, why='Bill payment failed at the biller'):
    """Return everything the customer paid."""
    r = settlement.start_refund(txn, txn.total, why)
    if r.provider_ref:
        txn.refund_ref = r.provider_ref


def _apply_result(txn, result):
    txn.fulfilment_status = result.status if result.status in ('SUCCESS', 'FAILED') else FulfilmentStatus.PENDING
    txn.fulfilment_ref = result.provider_ref or txn.fulfilment_ref
    txn.fulfilment_message = result.message
    if result.status == 'SUCCESS':
        txn.fulfilled_at = utcnow()
        if txn.saved_biller:
            _advance(txn.saved_biller)
        if txn.category_code == 'CREDIT_CARD':
            details = json.loads(decrypt(txn.details_encrypted) or '{}') if txn.details_encrypted else {}
            card = _linked_card(txn.user_id, txn.biller_code, details.get('card_last4'))
            bill = open_bill(card) if card else None
            if bill is not None:
                apply_payment(bill, min(Decimal(txn.amount), remaining(bill)))
    elif result.status == 'FAILED' and txn.refund_status == RefundStatus.NONE:
        _refund(txn)
    settlement.sync_bill(txn)


def _linked_card(user_id, biller_code, last4):
    """The customer's linked card for a credit-card biller (CREDIT_CARD:<issuer code>) and last 4 digits."""
    from portal.models.card_providers import CardProviders
    from portal.models.linked_cards import LinkedCards, LinkedCardStatus
    code = str(biller_code or '').split(':', 1)[-1]
    if not (code and last4):
        return None
    return (LinkedCards.query.join(CardProviders, LinkedCards.provider_id == CardProviders.provider_id)
            .filter(LinkedCards.user_id == user_id, LinkedCards.last4 == last4, CardProviders.code == code,
                    LinkedCards.status == LinkedCardStatus.LINKED).first())


def _sync_card_bill(user_id, biller_code, last4, fetched):
    """A fetched credit-card bill updates the matching linked card's open bill (source BBPS)."""
    from portal.models.card_bills import CardBills
    card = _linked_card(user_id, biller_code, last4)
    if card is None or fetched.due_date is None:
        return
    b = open_bill(card)
    if b is None:
        b = CardBills(user_id=user_id, linked_card_id=card.card_id, paid_amount=0)
        db.session.add(b)
    b.due_date, b.total_due, b.source = fetched.due_date, fetched.amount, 'BBPS'
    b.minimum_due = min(fetched.min_amount, fetched.amount) if fetched.min_amount is not None else Decimal('0')
    if fetched.bill_date:
        b.statement_date = fetched.bill_date
    db.session.commit()


def _paid_again(txn):
    """Did the customer start and pay the same bill again after this payment was cancelled or failed?"""
    same = BillPayments.amount == txn.amount
    if txn.bill_ref:
        same = or_(same, BillPayments.bill_ref == txn.bill_ref)
    return BillPayments.query.filter(
        BillPayments.user_id == txn.user_id, BillPayments.account_hash == txn.account_hash, same,
        BillPayments.bill_payment_id > txn.bill_payment_id, BillPayments.status == PaymentStatus.SUCCESS,
        BillPayments.fulfilment_status.in_([FulfilmentStatus.PENDING, FulfilmentStatus.SUCCESS])).first() is not None


def fulfil(txn):
    """Pay the biller once the gateway confirmed the money. Claims the payment atomically so the biller is
    never paid twice, even if verify, the webhook and a reconcile race."""
    if txn.status != PaymentStatus.SUCCESS or txn.fulfilment_status != FulfilmentStatus.NOT_STARTED:
        return
    claimed = BillPayments.query.filter_by(bill_payment_id=txn.bill_payment_id,
                                           fulfilment_status=FulfilmentStatus.NOT_STARTED) \
        .update({'fulfilment_status': FulfilmentStatus.PENDING}, synchronize_session=False)
    db.session.commit()
    if claimed != 1:
        db.session.refresh(txn)
        return
    db.session.refresh(txn)
    if not _paid_with_chosen_card(txn):
        # Another card (or a non-card method) was used in checkout: never pay the biller with it.
        txn.fulfilment_status = FulfilmentStatus.FAILED
        txn.fulfilment_message = ('A credit card bill has to be paid by UPI, net banking or debit card, so this one was '
                                  'not paid. The full amount is being refunded.') if txn.pay_from == 'BANK' else \
            (f"Paid with a different card than the one you chose ({_card_label(txn.card)}), so the "
             "bill was not paid. The full amount is being refunded to the card used.")[:255]
        _refund(txn, 'Paid with a method that is not allowed for this bill' if txn.pay_from == 'BANK'
                else 'Paid with a card other than the one chosen')
        settlement.sync_bill(txn)
        return
    if _paid_again(txn):
        # A payment the customer had given up on went through after they paid the same bill again.
        txn.fulfilment_status = FulfilmentStatus.FAILED
        txn.fulfilment_message = 'This bill was already paid by a newer payment. The full amount is being refunded.'
        _refund(txn, 'Duplicate payment of the same bill')
        settlement.sync_bill(txn)
        return
    provider = registry.get_provider(txn.category_code)
    biller = Billers.query.filter_by(code=txn.biller_code).first()
    if provider is None or biller is None or not _provider_biller_id(biller, provider):
        # Nothing was sent to a biller: release the claim so the next check retries.
        txn.fulfilment_status = FulfilmentStatus.NOT_STARTED
        txn.fulfilment_message = 'Waiting for the bill-payment provider — this is retried automatically.'
        return
    txn.fulfilment_provider = provider.name[:30]
    try:
        details = upgrade_details(txn.category_code, json.loads(decrypt(txn.details_encrypted) or '{}'))
        result = registry.valid_result(provider.pay(
            txn_ref=txn.receipt_number, category=txn.category_code, biller_id=_provider_biller_id(biller, provider),
            details=details, amount=Decimal(txn.amount), bill_ref=txn.bill_ref, plan_id=txn.plan_id))
    except BillProviderError as e:
        # Unknown outcome: stay PENDING and ask the provider by txn_ref later (pay() is idempotent).
        txn.fulfilment_message = e.user_message[:255]
        logger.warning(f'[bills/fulfil] {txn.receipt_number}: {e.__class__.__name__}')
        return
    _apply_result(txn, result)


def reconcile_fulfilment(txn):
    if txn.fulfilment_status != FulfilmentStatus.PENDING:
        return
    provider = registry.get_provider(txn.category_code)
    if provider is None:
        return
    try:
        _apply_result(txn, registry.valid_result(provider.status(txn_ref=txn.receipt_number)))
    except BillProviderError as e:
        logger.warning(f'[bills/status] {txn.receipt_number}: {e.__class__.__name__}')


def handle_gateway_webhook(order_id, payment, event, provider='CASHFREE'):
    """Called by the webhooks (already signature-verified) with every order notification of
    either gateway. `payment` is the signed attempt, or None to ask the gateway for the latest instead."""
    txns = BillPayments.query.filter_by(provider_order_id=order_id, provider=provider) \
        .order_by(BillPayments.bill_payment_id).all()                # several when a basket was paid
    if not txns:
        return False
    for txn in txns:
        try:
            if payment is None:
                reconcile_gateway(txn, 'WEBHOOK')
            else:
                apply_gateway_payment(txn, {**payment, 'order_id': order_id}, 'WEBHOOK')
            db.session.commit()
            fulfil(txn)
            db.session.commit()
            audit('BILL_PAYMENT_WEBHOOK', txn.user_id, 'BILL_PAYMENT', txn.public_id,
                  details={'event': event, 'state': display_status(txn)})
        except ValueError as ve:
            db.session.rollback()
            logger.error(f'[bills/webhook] rejected {event}: {ve}')
    return True


# ── payment session / verify ────────────────────────────────────────────────

def _blocking(user, acct_hash, bill_ref):
    """An unresolved payment for the same account (or the same fetched bill already paid)."""
    now = utcnow()
    for p in BillPayments.query.filter(BillPayments.user_id == user.user_id, BillPayments.account_hash == acct_hash,
                                       or_(BillPayments.status.in_(PaymentStatus.OPEN),
                                           (BillPayments.status == PaymentStatus.SUCCESS) &
                                           (BillPayments.fulfilment_status.in_([FulfilmentStatus.NOT_STARTED,
                                                                                FulfilmentStatus.PENDING])))).all():
        if p.status in PaymentStatus.OPEN and (p.last_reconciled_at is None or now - p.last_reconciled_at > RECONCILE_INTERVAL):
            try:
                reconcile_gateway(p)
            except (GatewayError, ValueError):
                return p, 'PAYMENT_IN_PROGRESS'          # cannot prove it is safe to start another
        if p.status == PaymentStatus.CREATED and now - p.created_at >= RESUME_WINDOW:
            p.status = PaymentStatus.CANCELLED              # abandoned checkout
            settlement.sync_bill(p)
            continue
        if p.status in PaymentStatus.OPEN or p.status == PaymentStatus.SUCCESS:
            return p, 'PAYMENT_IN_PROGRESS'                 # collecting, or paying the biller
    if bill_ref and BillPayments.query.filter_by(user_id=user.user_id, account_hash=acct_hash, bill_ref=bill_ref,
                                                 status=PaymentStatus.SUCCESS,
                                                 fulfilment_status=FulfilmentStatus.SUCCESS).first():
        return None, 'ALREADY_PAID'
    return None, None


def _checkout(txn, checkout):
    return {'payment': serialize_payment(txn), 'checkout': checkout, 'mode': txn.provider_mode}


def _note(category_name, biller_name, label, pay_from, card):
    return f'{category_name} · {biller_name} {label} · pay with {_pay_label(pay_from, card)}'


@router.post('/payments/session', summary='Start a bill payment', status_code=201,
             description='Creates the order at the gateway for a bill payment. Body: category, biller, details, amount, '
                         'mpin, idempotency_key; pay_from (CARD with card_id, or BANK); bill_token (FETCH bills), plan_id (PLANS), saved_biller_id, save, nickname. '
                         'Refused (503) when the bill-payment provider or the gateway is not configured.',
             dependencies=[rate_limit('10 per minute')])
def payment_session(payload: Optional[BillPaymentIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    try:
        user = auth.user
        body = body_dict(payload)
        cat = _category(body.get('category'))
        if cat is None:
            return _invalid({'category': 'Choose a bill type.'})
        provider = registry.get_provider(cat['code'])
        if provider is None:
            return fail(BillPayNotConfigured.user_message, 503, code='BILLPAY_NOT_CONFIGURED')
        cfg = gateway_config()
        if not cfg['configured']:
            return fail(f"The payment gateway ({cfg['label']}) is not configured yet.", 503, code='PAYMENT_NOT_CONFIGURED')
        key, e = validate_idempotency_key(body.get('idempotency_key'))
        if e:
            return _invalid({'idempotency_key': e})
        ctx, err = _validate_payment(user, body, provider)
        if err:
            return err
        if not _provider_biller_id(ctx['biller'], provider):
            return fail(BillPayNotConfigured.user_message, 503, code='BILLPAY_NOT_CONFIGURED')

        # From here on one payment at a time per customer, so two requests cannot both find "nothing in progress".
        err = payment_pin.lock_and_check(user.user_id, body.get('mpin'))
        if err:
            return err
        existing = BillPayments.query.filter_by(user_id=user.user_id, idempotency_key=key).first()
        if existing:
            if existing.account_hash != ctx['hash'] or Decimal(existing.amount) != ctx['amount'] \
                    or (existing.pay_from or 'CARD') != ctx['pay_from'] \
                    or (existing.card_id is not None and (ctx['card'] is None or existing.card_id != ctx['card'].card_id)):
                return fail('This request key was already used for a different payment.', 409, code='IDEMPOTENCY_CONFLICT')
            gw = gateways.for_payment(existing)
            checkout = gw.closed(existing)
            if existing.status == PaymentStatus.CREATED:
                try:
                    checkout = gw.resume(existing, user, _note(ctx['cat']['name'], ctx['biller'].name, ctx['label'],
                                                               ctx['pay_from'], ctx['card']))
                except GatewayError as ce:
                    return fail(str(ce), 502, code='PAYMENT_PROVIDER_ERROR')
            db.session.commit()
            return ok(_checkout(existing, checkout))

        blocking, why = _blocking(user, ctx['hash'], ctx['bill_ref'])
        if why == 'ALREADY_PAID':
            db.session.commit()
            return fail('This bill has already been paid.', 409, code='ALREADY_PAID')
        if blocking is not None:
            db.session.commit()
            return fail('A payment for this bill is still being processed. Wait for it to finish before paying again.',
                        409, code='PAYMENT_IN_PROGRESS', payment_id=blocking.public_id)

        saved = None
        # The due date the biller returned becomes the saved biller's reminder (repeating monthly for
        # bills that recur monthly); after this bill is paid the reminder moves to the next cycle.
        reminder = {'next_due_date': ctx['due'], 'frequency': 'MONTHLY' if ctx['cat']['code'] in MONTHLY_BILLS else None}             if ctx['due'] else {}
        if body.get('saved_biller_id'):
            saved = SavedBillers.query.filter_by(public_id=str(body['saved_biller_id'])[:32], user_id=user.user_id).first()
            if saved and ctx['due'] and saved.next_due_date is None:
                saved.next_due_date = date.fromisoformat(ctx['due'])
                saved.frequency = saved.frequency or reminder['frequency']
        if body.get('save') and saved is None:
            errs = {}
            saved = _save_biller(user, ctx['cat'], ctx['biller'], ctx['details'],
                                 {'nickname': body.get('nickname'), **reminder}, errs)
            if errs:
                saved = None                                       # saving is optional: never blocks paying
            else:
                db.session.flush()

        q, applied, err = _price(user, ctx, body)
        if err:
            db.session.rollback()
            return err
        order_id = f'BP{utcnow():%y%m%d%H%M%S}{secrets.token_hex(4).upper()}'   # also the transaction ID
        txn = BillPayments(
            user_id=user.user_id, saved_biller_id=saved.saved_biller_id if saved else None,
            category_code=ctx['cat']['code'], biller_code=ctx['biller'].code, biller_name=ctx['biller'].name,
            account_label=ctx['label'], details_encrypted=encrypt(json.dumps(ctx['details'], default=str)),
            account_hash=ctx['hash'], bill_ref=ctx['bill_ref'], plan_id=ctx['plan_id'], plan_description=ctx['plan_desc'],
            amount=ctx['amount'], fee=q.fee, tax=q.tax, provider_charge=q.provider_charge, discount=q.discount,
            total=q.total, fee_snapshot=q.snapshot, currency='INR', provider=cfg['provider'],
            provider_mode=cfg['mode'], provider_order_id=order_id, idempotency_key=key, receipt_number=order_id,
            card_id=ctx['card'].card_id if ctx['card'] else None, pay_from=ctx['pay_from'])
        db.session.add(txn)
        db.session.flush()
        rewards.hold(user.user_id, order_id, applied)
        try:
            checkout = gateways.active().create(
                txn, user, note=_note(ctx['cat']['name'], ctx['biller'].name, ctx['label'], ctx['pay_from'], ctx['card']),
                tags={'payment_ref': txn.public_id, 'purpose': 'BILL', 'category': ctx['cat']['code']}, key=key,
                return_path=RETURN_PATH)
        except GatewayError as ce:
            db.session.rollback()
            return fail(str(ce), 502, code='PAYMENT_PROVIDER_ERROR')
        db.session.commit()
        audit('BILL_PAYMENT_SESSION', user.user_id, 'BILL_PAYMENT', txn.public_id,
              details={'category': ctx['cat']['code'], 'amount': str(ctx['amount'])})
        return ok(_checkout(txn, checkout), 201)
    except IntegrityError:
        db.session.rollback()
        return fail('Duplicate payment request.', 409, code='IDEMPOTENCY_CONFLICT')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'bills/session')


@router.post('/payments/verify', summary='Verify a bill payment',
             description='After checkout: confirms the collection with the gateway (server-to-server), then pays the '
                         'biller through the bill-payment provider. Body: order_id; with Razorpay also razorpay_payment_id and '
                         'razorpay_signature, which must be valid.',
             dependencies=[rate_limit('20 per minute')])
def payment_verify(payload: Optional[BillVerifyIn] = None, auth: Auth = Depends(auth_required)):
    try:
        body = body_dict(payload)
        order_id = str(body.get('order_id') or '')[:64]
        txns = BillPayments.query.filter_by(provider_order_id=order_id, user_id=auth.user.user_id) \
            .order_by(BillPayments.bill_payment_id).all() if order_id else []
        if not txns:
            return fail('Payment not found.', 404, code='NOT_FOUND')
        txn = txns[0]
        if txn.provider == 'RAZORPAY' and (body.get('razorpay_payment_id') or body.get('razorpay_signature')) \
                and not gateways.rz.verify_payment_signature(txn.provider_order_id, body.get('razorpay_payment_id'),
                                                             body.get('razorpay_signature')):
            # What the browser handed us was not signed by Razorpay for this order. Nothing changes because of it.
            audit('BILL_PAYMENT_BAD_SIGNATURE', auth.user.user_id, 'BILL_PAYMENT', txn.public_id, status='FAILED')
            return fail('This payment could not be verified. Nothing was marked as paid.', 400, code='INVALID_SIGNATURE')
        for t in txns:                                               # one, or every bill of a basket
            if t.status != PaymentStatus.SUCCESS:
                try:
                    reconcile_gateway(t, 'API_FETCH')
                except GatewayError:
                    db.session.rollback()
                    return ok({'payment': serialize_payment(txn), 'payments': [serialize_payment(x) for x in txns],
                               'message': 'Confirmation is pending with the payment provider.'}, 202)
                except ValueError as ve:
                    db.session.rollback()
                    logger.error(f'[bills/verify] gateway data mismatch: {ve}')
                    return fail('Payment details did not match this order.', 400, code='PAYMENT_MISMATCH')
                db.session.commit()
            fulfil(t)
            reconcile_fulfilment(t)
            db.session.commit()
            audit('BILL_PAYMENT_VERIFY', auth.user.user_id, 'BILL_PAYMENT', t.public_id, details={'state': display_status(t)})
        states = {display_status(t) for t in txns}
        out = {'payment': serialize_payment(txn)}
        if txn.basket_ref:
            out['payments'] = [serialize_payment(t) for t in txns]
        return ok(out, 202 if states & {'PROCESSING', 'AWAITING_PAYMENT'} else 200)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'bills/verify')


@router.get('/payments', summary='Bill payment history',
            description='Newest first. Query: state (PAID | PROCESSING | FAILED | CANCELLED), category, q, page, per_page (≤ 50).')
def payment_history(request: Request, auth: Auth = Depends(auth_required)):
    def _int(name, default):
        try:
            return int(request.query_params.get(name, default))
        except (TypeError, ValueError):
            return default
    page, per_page = max(_int('page', 1), 1), min(max(_int('per_page', 20), 1), 50)
    q = BillPayments.query.filter(BillPayments.user_id == auth.user.user_id)
    state = (request.query_params.get('state') or '').upper()
    S, F = PaymentStatus, FulfilmentStatus
    if state == 'PAID':
        q = q.filter(BillPayments.status == S.SUCCESS, BillPayments.fulfilment_status == F.SUCCESS)
    elif state == 'FAILED':
        q = q.filter(or_(BillPayments.status == S.FAILED, BillPayments.fulfilment_status == F.FAILED))
    elif state == 'PROCESSING':
        q = q.filter(or_(BillPayments.status == S.PENDING,
                         (BillPayments.status == S.SUCCESS) & BillPayments.fulfilment_status.in_([F.NOT_STARTED, F.PENDING])))
    elif state == 'CANCELLED':
        q = q.filter(BillPayments.status == S.CANCELLED)
    else:
        q = q.filter(BillPayments.status != S.CANCELLED)
    cat = (request.query_params.get('category') or '').upper()
    if cat:
        q = q.filter(BillPayments.category_code == cat)
    term = clean(request.query_params.get('q'))[:60]
    if term:
        like = f'%{term}%'
        q = q.filter(or_(BillPayments.biller_name.ilike(like), BillPayments.account_label.ilike(like),
                         BillPayments.receipt_number.ilike(like)))
    items, total, pages = db.paginate(q.order_by(BillPayments.created_at.desc()), page, per_page)
    return ok({'payments': [serialize_payment(p) for p in items], 'page': page, 'pages': pages, 'total': total})


def _own_payment(auth, pid):
    return BillPayments.query.filter_by(public_id=str(pid)[:32], user_id=auth.user.user_id).first()


@router.get('/payments/{payment_id}', summary='Bill payment receipt',
            description='One bill payment. Open payments are reconciled with the gateway and the provider on read.',
            dependencies=[rate_limit('60 per minute')])
def payment_get(payment_id: str, auth: Auth = Depends(auth_required)):
    try:
        txn = _own_payment(auth, payment_id)
        if txn is None:
            return fail('Payment not found.', 404, code='NOT_FOUND')
        if (txn.status in PaymentStatus.OPEN and utcnow() - txn.created_at < timedelta(days=2)
                and (txn.last_reconciled_at is None or utcnow() - txn.last_reconciled_at > RECONCILE_INTERVAL)):
            try:
                reconcile_gateway(txn)
                db.session.commit()
            except (GatewayError, ValueError) as e:
                db.session.rollback()
                logger.warning(f'[bills/get] reconcile skipped: {e.__class__.__name__}')
        fulfil(txn)
        reconcile_fulfilment(txn)
        db.session.commit()
        return ok({'payment': serialize_payment(txn)})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'bills/get')


@router.post('/payments/{payment_id}/cancel', summary='Cancel a bill payment',
             description='Checkout was closed: cancelled only if the gateway saw no real attempt.',
             dependencies=[rate_limit('20 per minute')])
def payment_cancel(payment_id: str, auth: Auth = Depends(auth_required)):
    try:
        txn = _own_payment(auth, payment_id)
        if txn is None:
            return fail('Payment not found.', 404, code='NOT_FOUND')
        group = same_order(txn)                       # a basket is one checkout: closing it closes every bill in it
        for t in group:
            if t.status != PaymentStatus.CREATED:
                continue
            try:
                had_attempt = reconcile_gateway(t, 'CANCEL')
            except (GatewayError, ValueError):
                db.session.rollback()
                return fail('Could not confirm the payment status with the provider. Please check again shortly.',
                            503, code='PAYMENT_PROVIDER_ERROR', payment=serialize_payment(txn))
            if not had_attempt and t.status == PaymentStatus.CREATED:
                t.status = PaymentStatus.CANCELLED
                settlement.sync_bill(t)
            db.session.commit()
            fulfil(t)
            db.session.commit()
        out = {'payment': serialize_payment(txn)}
        if txn.basket_ref:
            out['payments'] = [serialize_payment(t) for t in group]
        return ok(out)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'bills/cancel')
