"""
Credit-card linking.

    GET  /providers    banks / NBFCs from the card_providers master data
    POST /link/start   chosen provider + required identifiers (e.g. last 4 digits)
                       → an OTP is sent to the user's verified mobile number
    POST /link/verify  the OTP → the card is linked

Verification is an OTP to the mobile number the user already verified, so the
linked card is labelled "not confirmed" — the bank has no part in this OTP. It becomes
confirmed when a payment is really charged to a card with those last 4 digits. Only display-safe identifiers are accepted and stored: never a full
card number or CVV.
"""

import re
import secrets
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from typing import Optional

from fastapi import Depends
from werkzeug.security import check_password_hash, generate_password_hash

from portal import db
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required, step_required
from portal.helpers.card_bills import apply_payment, current_bill, open_bill, remaining, serialize_bill
from portal.helpers.dates import today_ist
from portal.helpers.mobile import mark_verified, release_unverified
from portal.helpers.onboarding import mark_complete_if_done
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.sms import send_otp_sms, sms_configured
from portal.helpers.validators import clean_text, money, validate_name, validate_otp
from portal.models.base import iso, utcnow
from portal.models.card_bills import CardBills, CardBillStatus
from portal.models.card_link_attempts import CardLinkAttempts, CardLinkStatus
from portal.models.card_providers import CardProviders, ProviderStatus
from portal.models.linked_cards import LinkedCards, LinkedCardStatus
from portal.ratelimit import rate_limit
from portal.schemas import CardBillIn, CardBillPaymentIn, CardDetailsIn, CardLinkStartIn, CardLinkVerifyIn, body_dict
from portal.settings import config

from . import logger, router

CONFIRMED_LABEL = 'Confirmed by a payment you made with this card'
UNCONFIRMED_LABEL = 'Added by you · not confirmed by the bank yet'


def serialize_provider(p):
    return {
        'code': p.code, 'name': p.name, 'short_name': p.short_name, 'provider_type': p.provider_type,
        'logo_url': p.logo_url, 'brand_color': p.brand_color, 'offers_credit_card': p.offers_credit_card,
        'card_product_name': p.card_product_name, 'status': p.status, 'is_popular': p.is_popular,
        'verification_method': p.verification_method, 'required_identifiers': p.required_identifiers,
    }


def card_outstanding(bill):
    """What is owed on the card now: the unpaid part of its open bill; 0 once the latest bill is paid;
    None when no bill has been added (no issuer feed gives us a live balance)."""
    if bill is None:
        return None
    return Decimal('0') if bill.status == CardBillStatus.PAID else remaining(bill)


def card_usage(c, owed):
    """Available credit and utilization, from the limit the customer entered and what is owed."""
    limit = Decimal(c.credit_limit) if c.credit_limit else None
    if limit is None or owed is None:
        return {'available_credit': None, 'utilization': None}
    return {'available_credit': money(max(Decimal('0'), limit - owed)), 'utilization': round(float(owed / limit * 100), 1)}


def cards_summary(cards):
    """Totals across cards, from the same per-card figures the cards show."""
    owed = [card_outstanding(current_bill(c)) for c in cards]
    known = [o for o in owed if o is not None]
    return {'total_outstanding': money(sum(known, Decimal('0'))), 'cards': len(cards),
            'cards_with_dues': sum(1 for o in known if o > 0), 'cards_without_bill': sum(1 for o in owed if o is None)}


def serialize_card(c):
    p = c.provider
    bill = current_bill(c)
    owed = card_outstanding(bill)
    return {
        'card_id': c.public_id,
        'provider': {'code': p.code, 'name': p.name, 'short_name': p.short_name, 'logo_url': p.logo_url,
                     'brand_color': p.brand_color, 'card_product_name': p.card_product_name},
        'last4': c.last4, 'masked_number': f'•••• {c.last4}',
        'verification_method': c.verification_method,
        'verification_label': CONFIRMED_LABEL if c.confirmed_at else UNCONFIRMED_LABEL,
        'confirmed': c.confirmed_at is not None,
        'is_primary': c.is_primary, 'status': c.status, 'verified_at': iso(c.verified_at),
        'bill': serialize_bill(bill),
        'outstanding': money(owed) if owed is not None else None,
        'nickname': c.nickname, 'network': c.network, 'holder_name': c.holder_name,
        'expiry_month': c.expiry_month, 'expiry_year': c.expiry_year, 'credit_limit': money(c.credit_limit),
        'statement_day': c.statement_day, 'due_day': c.due_day, **card_usage(c, owed),
    }


def _validate_identifiers(provider, raw):
    """Check every identifier the provider requires against its pattern (from master data)."""
    raw = raw if isinstance(raw, dict) else {}
    values, errors = {}, {}
    for spec in provider.required_identifiers or []:
        v = re.sub(r'\s', '', str(raw.get(spec['key']) or ''))
        if not v:
            errors[spec['key']] = f"{spec['label']} is required."
        elif len(v) > 40 or not re.fullmatch(spec['pattern'], v):
            errors[spec['key']] = f"Enter a valid value for: {spec['label'].lower()}."
        else:
            values[spec['key']] = v
    if 'last4' not in values and 'last4' not in errors:
        errors['last4'] = 'Last 4 digits of your card are required.'
    return values, errors


# ── Providers (master data) ─────────────────────────────────────────────────

@router.get('/providers', summary='Card providers',
            description='Banks and card providers users can link, read from the card_providers master data.',
            dependencies=[Depends(auth_required)])
def card_providers():
    rows = (CardProviders.query
            .filter(CardProviders.offers_credit_card.is_(True),
                    CardProviders.status.in_([ProviderStatus.ACTIVE, ProviderStatus.COMING_SOON]))
            .order_by(CardProviders.sort_order, CardProviders.name).all())
    return ok({'providers': [serialize_provider(p) for p in rows], 'otp_available': sms_configured()})


# ── Link: start ─────────────────────────────────────────────────────────────

@router.post('/link/start', status_code=201, summary='Start linking a card',
             description='Start linking a card: body provider_code + identifiers {last4, …}. Sends an OTP '
                         "to the user's verified mobile number.",
             dependencies=[rate_limit('5 per minute')])
def link_start(payload: Optional[CardLinkStartIn] = None, auth: Auth = Depends(step_required('account'))):
    try:
        user = auth.user
        cfg = config
        body = body_dict(payload)
        provider = CardProviders.query.filter_by(code=str(body.get('provider_code') or '').upper()[:30]).first()
        if provider is None or not provider.offers_credit_card or provider.status == ProviderStatus.INACTIVE:
            return fail('Select your bank or card provider.', 400, code='VALIDATION_ERROR',
                        errors={'provider_code': 'Select your bank or card provider.'})
        if provider.status != ProviderStatus.ACTIVE:
            return fail(f'Linking {provider.name} cards is not available yet.', 409, code='PROVIDER_NOT_AVAILABLE')
        values, errors = _validate_identifiers(provider, body.get('identifiers'))
        if errors:
            return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)
        if not sms_configured():
            return fail('OTP verification is not available: no SMS provider is configured.', 503,
                        code='OTP_PROVIDER_NOT_CONFIGURED')
        if not user.mobile_number:
            return fail('Add your mobile number in Settings first — the OTP is sent to it.', 400, code='MOBILE_REQUIRED')
        if user.mobile_verified_at is None:
            # Taking over a number someone else registered but never verified (helpers/mobile.py).
            if release_unverified(user.mobile_number, user.user_id) is not None:
                return fail('This mobile number is verified on another account. Change it in Settings.', 409,
                            code='MOBILE_TAKEN')

        if LinkedCards.query.filter_by(user_id=user.user_id, provider_id=provider.provider_id,
                                       last4=values['last4'], status=LinkedCardStatus.LINKED).first():
            return fail('This card is already linked to your account.', 409, code='ALREADY_LINKED')

        now = utcnow()
        last = (CardLinkAttempts.query.filter_by(user_id=user.user_id)
                .order_by(CardLinkAttempts.created_on.desc()).first())
        if last and (now - last.created_on).total_seconds() < cfg['OTP_RESEND_COOLDOWN_SECONDS']:
            wait = cfg['OTP_RESEND_COOLDOWN_SECONDS'] - int((now - last.created_on).total_seconds())
            return fail(f'Please wait {wait}s before requesting another OTP.', 429,
                        code='OTP_COOLDOWN', retry_after=wait)
        if CardLinkAttempts.query.filter(CardLinkAttempts.user_id == user.user_id,
                                         CardLinkAttempts.created_on >= now - timedelta(hours=1)
                                         ).count() >= cfg['CARD_LINK_MAX_STARTS_PER_HOUR']:
            return fail('Too many card-linking attempts. Please try again in an hour.', 429, code='LINK_LIMIT')

        CardLinkAttempts.query.filter_by(user_id=user.user_id, status=CardLinkStatus.OTP_SENT) \
            .update({'status': CardLinkStatus.SUPERSEDED})
        code = f'{secrets.randbelow(10 ** cfg["OTP_LENGTH"]):0{cfg["OTP_LENGTH"]}d}'
        extra = {k: v for k, v in values.items() if k != 'last4'}
        attempt = CardLinkAttempts(
            user_id=user.user_id, provider_id=provider.provider_id, last4=values['last4'],
            identifiers=extra or None, otp_hash=generate_password_hash(code), max_attempts=cfg['OTP_MAX_ATTEMPTS'],
            expires_at=now + timedelta(seconds=cfg['CARD_LINK_OTP_TTL_SECONDS']))
        db.session.add(attempt)
        db.session.commit()

        result = send_otp_sms(user.mobile_number, code)
        if not result['success']:
            attempt.status = CardLinkStatus.FAILED
            db.session.commit()
            return fail('Could not send the OTP. Please try again.', 502, code='OTP_SEND_FAILED')
        audit('CARD_LINK_START', user.user_id, 'CARD_LINK', attempt.public_id, details={'provider': provider.code})

        out = {'attempt_id': attempt.public_id, 'provider': serialize_provider(provider),
               'masked_number': f'•••• {attempt.last4}', 'destination': user.masked_mobile,
               'expires_in': cfg['CARD_LINK_OTP_TTL_SECONDS'], 'resend_after': cfg['OTP_RESEND_COOLDOWN_SECONDS'],
               'dev_console_otp': result['provider'] == 'console'}
        # Development only (console SMS provider, refused in PROD): show the code on screen.
        if result['provider'] == 'console' and cfg['APP_ENV'] != 'PROD':
            out['dev_otp'] = code
        return ok(out, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'cards/link/start')


# ── Link: verify ────────────────────────────────────────────────────────────

@router.post('/link/verify', status_code=201, summary='Verify the card OTP',
             description='Submit the OTP: body attempt_id + otp. On success the card is linked.',
             dependencies=[rate_limit('10 per minute')])
def link_verify(payload: Optional[CardLinkVerifyIn] = None, auth: Auth = Depends(step_required('account'))):
    try:
        user = auth.user
        body = body_dict(payload)
        otp, err = validate_otp(body.get('otp'))
        if err:
            return fail(err, 400, code='VALIDATION_ERROR', errors={'otp': err})
        attempt = CardLinkAttempts.query.filter_by(public_id=str(body.get('attempt_id') or '')[:32],
                                                   user_id=user.user_id).first()
        if attempt is None or attempt.status != CardLinkStatus.OTP_SENT:
            return fail('This verification is no longer active. Please start again.', 400, code='LINK_NOT_ACTIVE')
        if utcnow() > attempt.expires_at:
            attempt.status = CardLinkStatus.EXPIRED
            db.session.commit()
            return fail('The OTP expired. Please request a new one.', 400, code='OTP_EXPIRED')

        attempt.attempts += 1
        if not check_password_hash(attempt.otp_hash, otp):
            remaining = attempt.max_attempts - attempt.attempts
            if remaining <= 0:
                attempt.status = CardLinkStatus.FAILED
            db.session.commit()
            return fail('Incorrect OTP.' if remaining > 0 else 'Too many wrong attempts. Please start again.',
                        400, code='OTP_INVALID' if remaining > 0 else 'LINK_ATTEMPTS_EXCEEDED',
                        attempts_remaining=max(remaining, 0))

        attempt.status = CardLinkStatus.VERIFIED
        mark_verified(user)                      # the OTP reached this mobile number
        first = LinkedCards.query.filter_by(user_id=user.user_id, status=LinkedCardStatus.LINKED).count() == 0
        card = LinkedCards(user_id=user.user_id, provider_id=attempt.provider_id, last4=attempt.last4,
                           identifiers=attempt.identifiers, verification_method=attempt.provider.verification_method,
                           status=LinkedCardStatus.LINKED, is_primary=first, verified_at=utcnow())
        db.session.add(card)
        db.session.flush()
        mark_complete_if_done(user)
        db.session.commit()
        audit('CARD_LINKED', user.user_id, 'CARD', card.public_id, details={'provider': attempt.provider.code})
        return ok({'card': serialize_card(card)}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'cards/link/verify')


# ── Linked cards ────────────────────────────────────────────────────────────

@router.get('', summary='Linked cards', description="The user's linked credit cards.")
def linked_cards(auth: Auth = Depends(auth_required)):
    cards = (LinkedCards.query.filter_by(user_id=auth.user.user_id, status=LinkedCardStatus.LINKED)
             .order_by(LinkedCards.is_primary.desc(), LinkedCards.created_on.asc()).all())
    return ok({'cards': [serialize_card(c) for c in cards], 'summary': cards_summary(cards)})


@router.delete('/{card_id}', summary='Remove a card', description='Remove a linked card.')
def remove_card(card_id: str, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        card = LinkedCards.query.filter_by(public_id=card_id[:32], user_id=user.user_id,
                                           status=LinkedCardStatus.LINKED).first()
        if card is None:
            return fail('Card not found.', 404, code='NOT_FOUND')
        was_primary = card.is_primary
        card.status, card.is_primary = LinkedCardStatus.REMOVED, False
        if was_primary:
            nxt = (LinkedCards.query.filter(LinkedCards.user_id == user.user_id,
                                            LinkedCards.status == LinkedCardStatus.LINKED,
                                            LinkedCards.card_id != card.card_id)
                   .order_by(LinkedCards.created_on.asc()).first())
            if nxt:
                nxt.is_primary = True
        db.session.commit()
        audit('CARD_REMOVED', user.user_id, 'CARD', card.public_id)
        return ok({'message': 'Card removed.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'cards/delete')


@router.post('/{card_id}/primary', summary='Make a card primary',
             description='Make a linked card the primary card (preselected for payments).')
def make_card_primary(card_id: str, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        card = LinkedCards.query.filter_by(public_id=card_id[:32], user_id=user.user_id,
                                           status=LinkedCardStatus.LINKED).first()
        if card is None:
            return fail('Card not found.', 404, code='NOT_FOUND')
        LinkedCards.query.filter_by(user_id=user.user_id, status=LinkedCardStatus.LINKED) \
            .update({'is_primary': False})
        card.is_primary = True
        db.session.commit()
        audit('CARD_PRIMARY_SET', user.user_id, 'CARD', card.public_id)
        return ok({'card': serialize_card(card)})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'cards/primary')


# ── Card bills (statements) ─────────────────────────────────────────────────

MAX_BILL = Decimal('10000000')


def _own_card(user, card_id):
    return LinkedCards.query.filter_by(public_id=str(card_id)[:32], user_id=user.user_id,
                                       status=LinkedCardStatus.LINKED).first()


def _amount(v, label, errors, key, allow_zero=True):
    try:
        d = Decimal(str(v).replace(',', '').strip())
        if not d.is_finite() or d != d.quantize(Decimal('0.01')) or d < 0 or (d == 0 and not allow_zero) or d > MAX_BILL:
            raise InvalidOperation
        return d
    except (InvalidOperation, ValueError, TypeError):
        errors[key] = f'Enter a valid {label}.'
        return None


def _date(v, label, errors, key, required=True):
    if v in (None, ''):
        if required:
            errors[key] = f'Enter the {label}.'
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        errors[key] = f'Enter a valid {label}.'
        return None


@router.get('/{card_id}/bills', summary='Card bill history', description='Statements of a linked card, newest first.')
def card_bills(card_id: str, auth: Auth = Depends(auth_required)):
    card = _own_card(auth.user, card_id)
    if card is None:
        return fail('Card not found.', 404, code='NOT_FOUND')
    rows = CardBills.query.filter_by(linked_card_id=card.card_id).order_by(CardBills.due_date.desc()).limit(24).all()
    return ok({'bills': [serialize_bill(b) for b in rows]})


@router.put('/{card_id}/bill', summary='Enter the card bill',
            description='Total due, minimum due and due date from the card statement (statement_date optional). '
                        'Updates the open bill, or starts a new one when the last bill is paid.',
            dependencies=[rate_limit('30 per minute')])
def put_card_bill(card_id: str, payload: Optional[CardBillIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        card = _own_card(user, card_id)
        if card is None:
            return fail('Card not found.', 404, code='NOT_FOUND')
        body = body_dict(payload)
        errors = {}
        total = _amount(body.get('total_due'), 'total amount due', errors, 'total_due')
        minimum = _amount(body.get('minimum_due') if body.get('minimum_due') not in (None, '') else '0',
                          'minimum amount due', errors, 'minimum_due')
        due = _date(body.get('due_date'), 'due date', errors, 'due_date')
        stmt = _date(body.get('statement_date'), 'statement date', errors, 'statement_date', required=False)
        today = today_ist()
        if total is not None and minimum is not None and minimum > total:
            errors['minimum_due'] = 'The minimum due cannot be more than the total due.'
        if due and not today - timedelta(days=60) <= due <= today + timedelta(days=60):
            errors['due_date'] = 'The due date must be within 60 days of today.'
        if stmt and (stmt > today or (due and stmt > due)):
            errors['statement_date'] = 'The statement date must be on or before today and the due date.'
        if errors:
            return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)
        b = open_bill(card)
        if b is None:
            b = CardBills(user_id=user.user_id, linked_card_id=card.card_id, paid_amount=0)
            db.session.add(b)
        b.statement_date, b.due_date, b.total_due, b.minimum_due, b.source = stmt, due, total, minimum, 'MANUAL'
        db.session.flush()
        if b.paid_amount and Decimal(b.paid_amount) >= total:
            apply_payment(b, Decimal('0'))
        db.session.commit()
        audit('CARD_BILL_SAVED', user.user_id, 'CARD', card.public_id)
        return ok({'card': serialize_card(card), 'message': 'Card bill saved.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'cards/bill')


@router.post('/{card_id}/bill/payments', summary='Record a card bill payment',
             description='A payment made outside Kredo (net banking, the bank app …). Body: amount (default: what is left).',
             dependencies=[rate_limit('30 per minute')])
def pay_card_bill(card_id: str, payload: Optional[CardBillPaymentIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        card = _own_card(user, card_id)
        if card is None:
            return fail('Card not found.', 404, code='NOT_FOUND')
        b = open_bill(card)
        if b is None:
            return fail('There is no unpaid bill on this card.', 409, code='NO_OPEN_BILL')
        body = body_dict(payload)
        errors = {}
        left = Decimal(serialize_bill(b)['remaining'])
        amount = _amount(body['amount'], 'amount', errors, 'amount', allow_zero=False) \
            if body.get('amount') not in (None, '') else left
        if amount is not None and amount > left:
            errors['amount'] = f'Only ₹{left:,.2f} is left on this bill.'
        if errors:
            return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)
        apply_payment(b, amount)
        db.session.commit()
        audit('CARD_BILL_PAID_ELSEWHERE', user.user_id, 'CARD', card.public_id, details={'amount': str(amount)})
        return ok({'card': serialize_card(card),
                   'message': 'Bill marked as paid.' if b.status == 'PAID' else f'₹{amount:,.2f} recorded.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'cards/bill-pay')


@router.delete('/{card_id}/bill', summary='Delete the open card bill', description='For a bill entered by mistake.',
               dependencies=[rate_limit('30 per minute')])
def delete_card_bill(card_id: str, auth: Auth = Depends(auth_required)):
    try:
        card = _own_card(auth.user, card_id)
        if card is None:
            return fail('Card not found.', 404, code='NOT_FOUND')
        b = open_bill(card)
        if b is None:
            return fail('There is no unpaid bill on this card.', 409, code='NO_OPEN_BILL')
        db.session.delete(b)
        db.session.commit()
        return ok({'card': serialize_card(card), 'message': 'Card bill removed.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'cards/bill-delete')


# ── Card details (entered by the customer) ──────────────────────────────────

NETWORKS = ('VISA', 'MASTERCARD', 'RUPAY', 'AMEX', 'DINERS')


@router.patch('/{card_id}', summary='Edit card details',
              description='Nickname, network, name on the card, expiry, credit limit, statement day and due day. Only the '
                          'fields sent are changed; empty clears one. A full card number or CVV is never accepted.',
              dependencies=[rate_limit('30 per minute')])
def edit_card(card_id: str, payload: Optional[CardDetailsIn] = None, auth: Auth = Depends(auth_required)):
    try:
        card = _own_card(auth.user, card_id)
        if card is None:
            return fail('Card not found.', 404, code='NOT_FOUND')
        body, errors, out = body_dict(payload), {}, {}

        def whole(key, lo, hi, msg):
            v = body[key]
            if v in (None, ''):
                out[key] = None
            elif re.fullmatch(r'\d{1,4}', str(v).strip()) and lo <= int(v) <= hi:
                out[key] = int(v)
            else:
                errors[key] = msg
        today = today_ist()
        if 'nickname' in body:
            out['nickname'] = clean_text(body['nickname'])[:40] or None
            if re.search(r'\d[\d -]{10,}\d', out['nickname'] or ''):
                errors['nickname'] = 'Do not enter a card number here.'
        if 'network' in body:
            out['network'] = str(body['network'] or '').upper() or None
            if out['network'] and out['network'] not in NETWORKS:
                errors['network'] = 'Choose a card network.'
        if 'holder_name' in body:
            out['holder_name'], e = validate_name(body['holder_name'])
            if e:
                errors['holder_name'] = e
        if 'expiry_month' in body:
            whole('expiry_month', 1, 12, 'Enter a month from 1 to 12.')
        if 'expiry_year' in body:
            whole('expiry_year', today.year, today.year + 20, 'Enter a valid expiry year.')
        for key in ('statement_day', 'due_day'):
            if key in body:
                whole(key, 1, 31, 'Enter a day from 1 to 31.')
        if 'credit_limit' in body:
            out['credit_limit'] = None if body['credit_limit'] in (None, '') \
                else _amount(body['credit_limit'], 'credit limit', errors, 'credit_limit', allow_zero=False)
        month, year = out.get('expiry_month', card.expiry_month), out.get('expiry_year', card.expiry_year)
        if not errors and bool(month) != bool(year):
            errors['expiry_month' if year else 'expiry_year'] = 'Enter both the expiry month and year.'
        if not errors and month and year and (year, month) < (today.year, today.month):
            errors['expiry_month'] = 'This card has expired.'
        if errors:
            return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)
        for k, v in out.items():
            setattr(card, k, v)
        db.session.commit()
        audit('CARD_DETAILS_SAVED', auth.user.user_id, 'CARD', card.public_id, details={'fields': sorted(out)})
        return ok({'card': serialize_card(card), 'message': 'Card details saved.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'cards/details')
