"""
Credit card → own bank account transfers (below every bill category, Bills → Other Bills → Pay / Transfer,
and Home → Transfer to self).

Availability
  GET    /config                       is a provider configured? limits, fee, what is used today / this month
Bank accounts (the customer's own, verified by the provider)
  GET    /bank-accounts
  POST   /bank-accounts                verify (penny drop + holder name) and save
  PUT    /bank-accounts/{id}           replace with new details (verified again; the old record is retired)
  DELETE /bank-accounts/{id}
Transfers
  POST   /review                       validate and price a transfer (nothing is created)
  POST   ''                            create the transfer at the provider → checkout_url
  GET    ''                            history (status, saved_biller_id)
  GET    /{id}                         one transfer (open transfers are reconciled with the provider on read)
  POST   /webhook                      the provider's signed server-to-server status notification

A transfer is SUCCESS only after the provider confirmed it server-to-server (webhook or status call),
with the amount and the card matching our record. Without an authorised provider nothing is created
or charged: every call that would move money returns 503 CARD_TRANSFER_NOT_SUPPORTED.
"""

import re
import secrets
from datetime import datetime, time as dtime, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import Depends, Request
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from portal import db
from portal.helpers import fees, payment_pin, settlement
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required, step_required
from portal.helpers.bill_catalogue import CATEGORY_BY_CODE
from portal.helpers.bill_forms import parse_amount
from portal.helpers.dates import today_ist
from portal.helpers.encryption import blind_index, decrypt, encrypt
from portal.helpers.ifsc import bank_from_ifsc
from portal.helpers.onboarding import STEPS
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import clean_text, money, validate_idempotency_key, validate_name
from portal.models.base import iso, utcnow
from portal.models.bill_pay import SavedBillers
from portal.models.card_transfers import BankAccountStatus, BankAccounts, CardTransfers, TransferStatus
from portal.models.linked_cards import LinkedCards, LinkedCardStatus
from portal.providers.card_transfer import InvalidWebhook, TransferNotSupported, TransferProviderError
from portal.providers.card_transfer import registry, sandbox
from portal.ratelimit import rate_limit
from portal.schemas import BankAccountIn, CardTransferIn, body_dict
from portal.settings import config

from . import logger, router

CENT = Decimal('0.01')
IST = timedelta(hours=5, minutes=30)
RECONCILE_INTERVAL = timedelta(seconds=10)
MAX_BANK_ACCOUNTS = 5
RETURN_PATH = '/dashboard/bill-pay/transfers/return'
IFSC_RE = re.compile(r'^[A-Z]{4}0[A-Z0-9]{6}$')
ACCOUNT_RE = re.compile(r'^\d{9,18}$')
HONORIFICS = {'MR', 'MRS', 'MS', 'MISS', 'DR', 'SHRI', 'SMT', 'KUM', 'KUMARI', 'SRI', 'M/S'}


# ── configuration ───────────────────────────────────────────────────────────

def _dec(key, default):
    try:
        return Decimal(str(config.get(key) or default))
    except Exception:                                              # noqa: BLE001
        return Decimal(default)


def limits():
    return {'min': _dec('CARD_TRANSFER_MIN_INR', '100'), 'max': _dec('CARD_TRANSFER_MAX_INR', '100000'),
            'daily': _dec('CARD_TRANSFER_DAILY_LIMIT_INR', '100000'),
            'monthly': _dec('CARD_TRANSFER_MONTHLY_LIMIT_INR', '200000'),
            'daily_count': int(_dec('CARD_TRANSFER_DAILY_COUNT', '5'))}


def _fee_percent():
    """The percentage shown before an amount is entered: the active rule's, or the default."""
    rule = fees.find_rule('CARD_TRANSFER')
    if rule is None:
        return str(_dec('CARD_TRANSFER_FEE_PERCENT', '0'))
    return str(rule.percent.normalize()) if rule.kind == 'PERCENT' else '0'


PRACTICE = 'sandbox'
PRACTICE_NOTE = ('Test mode – no money is sent. No card is charged, no bank is credited and bank accounts are not '
                 'checked with a real bank. Real transfers need an authorised provider.')


def availability():
    p = registry.get_provider()
    if p is None:
        return {'available': False, 'reason': TransferNotSupported.user_message, 'code': TransferNotSupported.code, 'practice': False}
    practice = p.name == PRACTICE
    return {'available': True, 'reason': None, 'code': None, 'practice': practice, 'practice_note': PRACTICE_NOTE if practice else None}


def _not_supported():
    return fail(TransferNotSupported.user_message, 503, code=TransferNotSupported.code)


def _provider_error(e):
    return fail(e.user_message, e.http_status, code=e.code)


def _window_start_utc(days_back=0, month=False):
    """Start of today (or of this month) in India, as a naive UTC datetime like created_at."""
    d = today_ist()
    d = d.replace(day=1) if month else d - timedelta(days=days_back)
    return datetime.combine(d, dtime.min) - IST


def _usage(user_id):
    """Transfers counting towards the limits: confirmed or still open (never failed / cancelled)."""
    counted = [TransferStatus.SUCCESS] + TransferStatus.OPEN
    q = db.session.query(func.coalesce(func.sum(CardTransfers.amount), 0), func.count(CardTransfers.transfer_id)) \
        .filter(CardTransfers.user_id == user_id, CardTransfers.status.in_(counted))
    day_amt, day_n = q.filter(CardTransfers.created_at >= _window_start_utc()).one()
    month_amt, _ = q.filter(CardTransfers.created_at >= _window_start_utc(month=True)).one()
    return Decimal(day_amt or 0), int(day_n or 0), Decimal(month_amt or 0)


# ── serialisers ─────────────────────────────────────────────────────────────

def bank_name(b):
    """The account's bank. Practice accounts saved before the IFSC was read show the bank from their IFSC."""
    if b.provider == PRACTICE and b.bank_name == sandbox.TEST_BANK:
        return bank_from_ifsc(b.ifsc) or sandbox.UNKNOWN_BANK
    return b.bank_name


def serialize_bank(b):
    return {'id': b.public_id, 'holder_name': b.name_at_bank or b.holder_name, 'bank_name': bank_name(b),
            'masked_number': f'•••• {b.last4}', 'last4': b.last4, 'ifsc': b.ifsc, 'status': b.status,
            'verified_at': iso(b.verified_at), 'test': b.provider == PRACTICE}


def serialize_transfer(t, checkout_url=None):
    card, bank = t.card, t.bank_account
    return {
        'transfer_id': t.public_id, 'transaction_id': t.txn_ref, 'status': t.status,
        'amount': money(t.amount), 'fee': money(t.fee), 'tax': money(t.tax), 'provider_charge': money(t.provider_charge),
        'total': money(t.total), 'currency': t.currency,
        'bill': {'saved_biller_id': t.saved_biller.public_id if t.saved_biller else None,
                 'name': t.bill_name, 'category': t.bill_category},
        'card': {'card_id': card.public_id, 'masked_number': f'•••• {card.last4}',
                 'provider_name': (card.provider.short_name or card.provider.name) if card.provider else None},
        'bank_account': {'id': bank.public_id, 'masked_number': f'•••• {bank.last4}', 'ifsc': bank.ifsc,
                         'bank_name': bank_name(bank)},
        'test': t.provider == PRACTICE,
        'provider': t.provider, 'provider_mode': t.provider_mode, 'provider_ref': t.provider_ref,
        'bank_ref': t.bank_ref, 'failure_reason': t.failure_reason, 'verified_via': t.verified_via,
        'created_at': iso(t.created_at), 'completed_at': iso(t.completed_at),
        **({'checkout_url': checkout_url} if checkout_url else {}),
    }


# ── own-account check ───────────────────────────────────────────────────────

def _name_tokens(name):
    words = re.sub(r'[^A-Z ]', ' ', str(name or '').upper()).split()
    return {w for w in words if w not in HONORIFICS and len(w) > 1}


def names_match(registered, at_bank):
    """The bank's account holder must be the customer: same name words (any order), or one name contained
    in the other with at least two words in common (e.g. a middle name the app does not have)."""
    a, b = _name_tokens(registered), _name_tokens(at_bank)
    if not a or not b:
        return False
    return a == b or (len(a & b) >= 2 and (a <= b or b <= a))


# ── availability ────────────────────────────────────────────────────────────

@router.get('/config', summary='Card transfer availability',
            description='Whether an authorised card-to-bank transfer provider is configured, the limits, the fee '
                        'and how much of the daily / monthly limit is used.')
def transfer_config(auth: Auth = Depends(auth_required)):
    lim = limits()
    day_amt, day_n, month_amt = _usage(auth.user.user_id)
    provider = registry.get_provider()
    return ok({**availability(), 'mode': provider.mode() if provider else None,
               'fee_percent': _fee_percent(),
               'limits': {'min': money(lim['min']), 'max': money(lim['max']), 'daily': money(lim['daily']),
                          'monthly': money(lim['monthly']), 'daily_count': lim['daily_count']},
               'used': {'today': money(day_amt), 'today_count': day_n, 'month': money(month_amt)},
               'requirements': {'mobile_verified': bool(auth.user.mobile_verified_at),
                                'email_verified': bool(auth.user.email_verified_at)}})


# ── bank accounts ───────────────────────────────────────────────────────────

@router.get('/bank-accounts', summary='My bank accounts', description='Verified bank accounts of the signed-in customer.')
def bank_list(auth: Auth = Depends(auth_required)):
    rows = BankAccounts.query.filter_by(user_id=auth.user.user_id, status=BankAccountStatus.VERIFIED) \
        .order_by(BankAccounts.created_at.desc()).all()
    use = dict((r[0], (r[1], r[2])) for r in db.session.query(
        CardTransfers.bank_account_id, func.count(CardTransfers.transfer_id), func.max(CardTransfers.created_at))
        .filter(CardTransfers.bank_account_id.in_([b.bank_account_id for b in rows] or [-1]),
                CardTransfers.status == TransferStatus.SUCCESS).group_by(CardTransfers.bank_account_id).all())
    return ok({'bank_accounts': [{**serialize_bank(b), 'transfers': int(use.get(b.bank_account_id, (0, None))[0]),
                                  'last_used_at': iso(use.get(b.bank_account_id, (0, None))[1])} for b in rows],
               'max': MAX_BANK_ACCOUNTS})


@router.post('/bank-accounts', summary='Add and verify a bank account', status_code=201,
             description="Verifies the account with the provider (penny drop) and checks that the bank's account "
                         'holder name is yours. Only a verified account is saved. 503 CARD_TRANSFER_NOT_SUPPORTED '
                         'when no provider is configured (nothing is stored).',
             dependencies=[rate_limit('5 per minute'), rate_limit('20 per day')])
def bank_add(payload: Optional[BankAccountIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    return _verify_and_save(auth.user, body_dict(payload))


@router.put('/bank-accounts/{account_id}', summary='Edit a saved bank account',
            description='Replaces the account with new details. The new details are verified with the bank exactly like '
                        'a new account (penny drop + your name); only then is the old record retired, so past transfers '
                        'keep showing the account they went to. 503 CARD_TRANSFER_NOT_SUPPORTED when no provider is '
                        'configured (nothing changes).',
            dependencies=[rate_limit('5 per minute'), rate_limit('20 per day')])
def bank_edit(account_id: str, payload: Optional[BankAccountIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    old = BankAccounts.query.filter_by(public_id=str(account_id)[:32], user_id=auth.user.user_id,
                                       status=BankAccountStatus.VERIFIED).first()
    if old is None:
        return fail('Bank account not found.', 404, code='NOT_FOUND')
    if CardTransfers.query.filter(CardTransfers.bank_account_id == old.bank_account_id,
                                  CardTransfers.status.in_(TransferStatus.OPEN)).count():
        return fail('A transfer to this account is still being processed. Try again when it has finished.',
                    409, code='TRANSFER_IN_PROGRESS')
    return _verify_and_save(auth.user, body_dict(payload), replacing=old)


def _verify_and_save(user, body, replacing=None):
    try:
        provider = registry.get_provider()
        if provider is None:
            return _not_supported()
        errors = {}
        holder, err = validate_name(body.get('holder_name'), required=True)
        if err:
            errors['holder_name'] = err
        number = re.sub(r'[\s-]', '', str(body.get('account_number') or ''))
        if not ACCOUNT_RE.match(number):
            errors['account_number'] = 'Enter a valid account number (9–18 digits).'
        elif re.sub(r'[\s-]', '', str(body.get('confirm_account_number') or '')) != number:
            errors['confirm_account_number'] = "Account numbers don't match."
        ifsc = str(body.get('ifsc') or '').strip().upper()
        if not IFSC_RE.match(ifsc):
            errors['ifsc'] = 'Enter a valid 11-character IFSC (e.g. HDFC0001234).'
        if errors:
            return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)
        if not names_match(user.full_name, holder):
            return fail('You can only add a bank account in your own name.', 400, code='VALIDATION_ERROR',
                        errors={'holder_name': 'Enter the name on your bank account — it must match your profile name.'})

        acct_hash = blind_index(f'bank:{ifsc[:4]}:{number}')
        row = BankAccounts.query.filter_by(user_id=user.user_id, account_hash=acct_hash).first()
        practice_only = row is not None and row.provider == PRACTICE and provider.name != PRACTICE   # re-check it for real
        if row is not None and row.status == BankAccountStatus.VERIFIED and row is not replacing and not practice_only:
            return fail('This bank account is already added.', 409, code='DUPLICATE')
        if row is not None and row is replacing and holder == (replacing.holder_name or '') and ifsc == replacing.ifsc:
            return fail('Nothing changed — these are the saved details.', 400, code='NO_CHANGE')
        if replacing is None and BankAccounts.query.filter_by(user_id=user.user_id, status=BankAccountStatus.VERIFIED).count() >= MAX_BANK_ACCOUNTS:
            return fail(f'You can add up to {MAX_BANK_ACCOUNTS} bank accounts. Remove one first.', 400, code='LIMIT_REACHED')

        try:
            v = registry.valid_verification(provider.verify_bank_account(
                ref=f'BV{utcnow():%y%m%d%H%M%S}{secrets.token_hex(4).upper()}', account_number=number, ifsc=ifsc,
                holder_name=holder))
        except TransferProviderError as e:
            return _provider_error(e)
        if v.status != 'VERIFIED':
            audit('BANK_ACCOUNT_VERIFY', user.user_id, 'BANK_ACCOUNT', None, status='FAILED', details={'reason': 'bank'})
            return fail(v.message or "The bank couldn't verify this account. Check the account number and IFSC.",
                        422, code='BANK_ACCOUNT_NOT_VERIFIED')
        if not names_match(user.full_name, v.name_at_bank):
            audit('BANK_ACCOUNT_VERIFY', user.user_id, 'BANK_ACCOUNT', None, status='FAILED', details={'reason': 'name'})
            return fail("This account is held in another name. You can only transfer to your own bank account.",
                        422, code='BANK_ACCOUNT_NAME_MISMATCH')

        if row is None:
            row = BankAccounts(user_id=user.user_id, account_hash=acct_hash)
            db.session.add(row)
        row.holder_name, row.name_at_bank, row.bank_name = holder, v.name_at_bank, v.bank_name
        row.account_number_encrypted, row.last4, row.ifsc = encrypt(number), number[-4:], ifsc
        row.status, row.provider, row.verification_ref = BankAccountStatus.VERIFIED, provider.name[:30], v.provider_ref
        row.failure_reason, row.verified_at = None, utcnow()
        if replacing is not None and replacing is not row:
            replacing.status, replacing.account_number_encrypted = BankAccountStatus.REMOVED, None
        db.session.commit()
        if replacing is not None:
            audit('BANK_ACCOUNT_UPDATED', user.user_id, 'BANK_ACCOUNT', row.public_id, details={'replaced': replacing.public_id})
            return ok({'bank_account': serialize_bank(row), 'message': 'Bank account verified and updated.'})
        audit('BANK_ACCOUNT_ADDED', user.user_id, 'BANK_ACCOUNT', row.public_id)
        return ok({'bank_account': serialize_bank(row), 'message': 'Bank account verified and added.'}, 201)
    except IntegrityError:
        db.session.rollback()
        return fail('This bank account is already added.', 409, code='DUPLICATE')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'card-transfers/bank-save')


@router.delete('/bank-accounts/{account_id}', summary='Remove a bank account',
               description='Past transfers keep showing its last 4 digits.', dependencies=[rate_limit('20 per minute')])
def bank_remove(account_id: str, auth: Auth = Depends(auth_required)):
    try:
        b = BankAccounts.query.filter_by(public_id=str(account_id)[:32], user_id=auth.user.user_id,
                                         status=BankAccountStatus.VERIFIED).first()
        if b is None:
            return fail('Bank account not found.', 404, code='NOT_FOUND')
        if CardTransfers.query.filter(CardTransfers.bank_account_id == b.bank_account_id,
                                      CardTransfers.status.in_(TransferStatus.OPEN)).count():
            return fail('A transfer to this account is still being processed. Try again when it has finished.',
                        409, code='TRANSFER_IN_PROGRESS')
        b.status, b.account_number_encrypted = BankAccountStatus.REMOVED, None
        db.session.commit()
        audit('BANK_ACCOUNT_REMOVED', auth.user.user_id, 'BANK_ACCOUNT', b.public_id)
        return ok({'message': 'Bank account removed.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'card-transfers/bank-remove')


# ── validation ──────────────────────────────────────────────────────────────

def _validate(user, body):
    """Shared by /review and create. Returns (ctx, error response)."""
    errors = {}
    card = LinkedCards.query.filter_by(public_id=str(body.get('card_id') or '')[:32], user_id=user.user_id,
                                       status=LinkedCardStatus.LINKED).first()
    if card is None:
        errors['card_id'] = 'Choose one of your linked credit cards.'
    bank = BankAccounts.query.filter_by(public_id=str(body.get('bank_account_id') or '')[:32], user_id=user.user_id,
                                        status=BankAccountStatus.VERIFIED).first()
    if bank is None:
        errors['bank_account_id'] = 'Choose one of your verified bank accounts.'
    elif bank.provider == PRACTICE and getattr(registry.get_provider(), 'name', None) != PRACTICE:
        # Added in test mode, where no bank checked it: never usable for a real transfer.
        errors['bank_account_id'] = 'This account was added in test mode and was never checked by a bank. Remove it and add it again.'
    saved = None
    if body.get('saved_biller_id'):
        saved = SavedBillers.query.filter_by(public_id=str(body['saved_biller_id'])[:32], user_id=user.user_id).first()
        if saved is None:
            errors['saved_biller_id'] = 'That bill was not found.'
    category = None
    if not saved and body.get('category'):
        category = CATEGORY_BY_CODE.get(str(body['category']).upper()[:40])
        if category is None:
            errors['category'] = 'Unknown bill category.'
    lim = limits()
    amount = parse_amount(body.get('amount')) if body.get('amount') not in (None, '') else None
    if amount is None or amount <= 0:
        errors['amount'] = 'Enter the amount to transfer.'
    elif not lim['min'] <= amount <= lim['max']:
        errors['amount'] = f"Enter an amount between ₹{lim['min']:,.0f} and ₹{lim['max']:,.0f}."
    if errors:
        return None, fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)
    if not user.mobile_verified_at or not user.email_verified_at:
        return None, fail('Verify your mobile number and email address before transferring money.', 403,
                          code='VERIFICATION_REQUIRED')
    day_amt, day_n, month_amt = _usage(user.user_id)
    if day_n >= lim['daily_count']:
        return None, fail(f"You can make up to {lim['daily_count']} transfers a day. Try again tomorrow.", 429,
                          code='TRANSFER_LIMIT')
    if day_amt + amount > lim['daily']:
        left = max(lim['daily'] - day_amt, Decimal(0))
        return None, fail(f"This exceeds your daily transfer limit (₹{left:,.2f} left today).", 400,
                          code='TRANSFER_LIMIT', errors={'amount': f'At most ₹{left:,.2f} today.'})
    if month_amt + amount > lim['monthly']:
        left = max(lim['monthly'] - month_amt, Decimal(0))
        return None, fail(f"This exceeds your monthly transfer limit (₹{left:,.2f} left this month).", 400,
                          code='TRANSFER_LIMIT', errors={'amount': f'At most ₹{left:,.2f} this month.'})
    q = fees.quote('CARD_TRANSFER', amount)
    return {'card': card, 'bank': bank, 'saved': saved, 'category': category, 'amount': amount, 'quote': q,
            'total': q.total}, None


@router.post('/review', summary='Review a transfer', description='Validates and prices a transfer. Creates nothing.',
             dependencies=[rate_limit('30 per minute')])
def review(payload: Optional[CardTransferIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    try:
        ctx, err = _validate(auth.user, body_dict(payload))
        if err:
            return err
        return ok({**ctx['quote'].payload(),
                   'fee_percent': _fee_percent(),
                   'for': (ctx['saved'].nickname or ctx['saved'].biller_name) if ctx['saved']
                   else (ctx['category']['name'] if ctx['category'] else None),
                   'currency': 'INR', 'card': {'card_id': ctx['card'].public_id, 'masked_number': f"•••• {ctx['card'].last4}"},
                   'bank_account': serialize_bank(ctx['bank']), **availability()})
    except Exception:
        return server_error(logger, 'card-transfers/review')


# ── provider truth → transfer state ─────────────────────────────────────────

def apply_result(t, r, via):
    """Apply a validated provider result. Rejects (ValueError) a result for another transfer, a different
    amount, or a different card. SUCCESS / FAILED / CANCELLED are terminal."""
    if r.txn_ref != t.txn_ref:
        raise ValueError('transfer mismatch')
    if r.provider_ref and t.provider_ref and r.provider_ref != t.provider_ref:
        raise ValueError('provider reference mismatch')
    if r.status in ('PROCESSING', 'SUCCESS'):
        if r.amount is not None and r.amount != Decimal(t.total).quantize(CENT):
            raise ValueError('amount mismatch')
        if r.card_last4 and r.card_last4 != t.card.last4:
            raise ValueError('charged card does not match the selected card')
    t.last_reconciled_at = utcnow()
    if t.status not in TransferStatus.OPEN:
        return t
    t.provider_ref = t.provider_ref or r.provider_ref
    t.charged_card_last4 = r.card_last4 or t.charged_card_last4
    if r.status == 'SUCCESS':
        t.status, t.bank_ref, t.completed_at, t.failure_reason = TransferStatus.SUCCESS, r.bank_ref, utcnow(), None
    elif r.status == 'PROCESSING':
        t.status = TransferStatus.PROCESSING
    elif r.status in ('FAILED', 'CANCELLED'):
        t.status = TransferStatus.FAILED if r.status == 'FAILED' else TransferStatus.CANCELLED
        t.failure_reason = (r.message or ('The transfer was declined.' if r.status == 'FAILED' else None))
        t.completed_at = utcnow()
    t.verified_via = via
    settlement.sync_transfer(t)
    return t


def reconcile(t, via='STATUS_CHECK'):
    provider = registry.get_provider()
    if provider is None:
        return
    apply_result(t, registry.valid_result(provider.status(txn_ref=t.txn_ref)), via)


def _open_transfer(user):
    """An unfinished transfer of this user (after asking the provider), or None."""
    for t in CardTransfers.query.filter(CardTransfers.user_id == user.user_id,
                                        CardTransfers.status.in_(TransferStatus.OPEN)).all():
        try:
            reconcile(t)
        except (TransferProviderError, ValueError):
            return t                                          # cannot prove it is finished
        if t.status in TransferStatus.OPEN:
            return t
    return None


# ── create ──────────────────────────────────────────────────────────────────

@router.post('', summary='Start a credit card → bank transfer', status_code=201,
             description='Creates the transfer at the authorised provider and returns its checkout_url, where the '
                         'customer authorises the charge on the selected card (3-D Secure). Body: card_id, '
                         'bank_account_id, amount, idempotency_key, saved_biller_id. 503 CARD_TRANSFER_NOT_SUPPORTED '
                         'when no provider is configured (nothing is created or charged).',
             dependencies=[rate_limit('5 per minute'), rate_limit('30 per day')])
def create_transfer(payload: Optional[CardTransferIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    try:
        user, body = auth.user, body_dict(payload)
        provider = registry.get_provider()
        if provider is None:
            return _not_supported()
        key, e = validate_idempotency_key(body.get('idempotency_key'))
        if e:
            return fail(e, 400, code='VALIDATION_ERROR', errors={'idempotency_key': e})
        err = payment_pin.lock_and_check(user.user_id, body.get('mpin'))      # one transfer at a time per customer
        if err:
            return err

        existing = CardTransfers.query.filter_by(user_id=user.user_id, idempotency_key=key).first()
        if existing:
            same = (existing.card.public_id == str(body.get('card_id') or '')
                    and existing.bank_account.public_id == str(body.get('bank_account_id') or '')
                    and parse_amount(body.get('amount')) == Decimal(existing.amount))
            if not same:
                return fail('This request key was already used for a different transfer.', 409, code='IDEMPOTENCY_CONFLICT')
            return ok({'transfer': serialize_transfer(existing)})

        ctx, err = _validate(user, body)
        if err:
            return err
        blocking = _open_transfer(user)
        if blocking is not None:
            db.session.commit()
            return fail('A transfer is still being processed. Wait for it to finish before starting another.', 409,
                        code='TRANSFER_IN_PROGRESS', transfer_id=blocking.public_id)

        txn_ref = f'CT{utcnow():%y%m%d%H%M%S}{secrets.token_hex(4).upper()}'
        saved = ctx['saved']
        t = CardTransfers(user_id=user.user_id, card_id=ctx['card'].card_id, bank_account_id=ctx['bank'].bank_account_id,
                          saved_biller_id=saved.saved_biller_id if saved else None,
                          bill_name=(saved.nickname or saved.biller_name)[:120] if saved
                          else (ctx['category']['name'][:120] if ctx['category'] else None),
                          bill_category=saved.category_code if saved else (ctx['category']['code'] if ctx['category'] else None),
                          amount=ctx['amount'], fee=ctx['quote'].fee, tax=ctx['quote'].tax,
                          provider_charge=ctx['quote'].provider_charge, total=ctx['total'],
                          fee_snapshot=ctx['quote'].snapshot, currency='INR',
                          provider=provider.name[:30], provider_mode=provider.mode(), txn_ref=txn_ref,
                          idempotency_key=key, status=TransferStatus.CREATED)
        db.session.add(t)
        db.session.flush()
        try:
            account_number = decrypt(ctx['bank'].account_number_encrypted)
            init = registry.valid_init(provider.create_transfer(
                txn_ref=txn_ref, amount=ctx['amount'], total=ctx['total'],
                card_network_hint=None, card_last4=ctx['card'].last4,
                beneficiary={'account_number': account_number, 'ifsc': ctx['bank'].ifsc,
                             'name': ctx['bank'].name_at_bank, 'verification_ref': ctx['bank'].verification_ref},
                customer={'id': user.public_id, 'name': user.full_name, 'email': user.email,
                          'phone': (user.mobile_number or '')[-10:]},
                return_url=f"{config['FRONTEND_URL']}{RETURN_PATH}?transfer={t.public_id}"))
        except TransferProviderError as pe:
            db.session.rollback()                                  # nothing was created at the provider
            return _provider_error(pe)
        t.provider_ref = init.provider_ref
        if init.status == 'FAILED':
            t.status, t.failure_reason, t.completed_at = TransferStatus.FAILED, 'The provider declined this transfer.', utcnow()
        elif init.status == 'PROCESSING':
            t.status = TransferStatus.PROCESSING
        db.session.commit()
        audit('CARD_TRANSFER_CREATED', user.user_id, 'CARD_TRANSFER', t.public_id,
              details={'amount': str(t.amount), 'status': t.status})
        return ok({'transfer': serialize_transfer(t, init.checkout_url if t.status == TransferStatus.CREATED else None)}, 201)
    except IntegrityError:
        db.session.rollback()
        return fail('Duplicate transfer request.', 409, code='IDEMPOTENCY_CONFLICT')
    except Exception:
        db.session.rollback()
        return server_error(logger, 'card-transfers/create')


# ── webhook ─────────────────────────────────────────────────────────────────

async def _raw_body(request: Request) -> bytes:
    return await request.body()


@router.post('/webhook', summary='Transfer provider webhook',
             description="The provider's signed status notification. The signature is verified by the provider "
                         'adapter; unsigned or tampered requests are rejected (401).',
             dependencies=[rate_limit('300 per minute')])
def webhook(request: Request, raw: bytes = Depends(_raw_body)):
    provider = registry.get_provider()
    if provider is None:
        return fail('No card transfer provider is configured.', 404, code='NOT_FOUND')
    try:
        r = registry.valid_result(provider.parse_webhook(headers={k.lower(): v for k, v in request.headers.items()},
                                                         raw_body=raw))
    except InvalidWebhook:
        return fail('Invalid signature.', 401, code='INVALID_SIGNATURE')
    except TransferProviderError as e:
        logger.error(f'[card-transfers/webhook] unusable payload: {e.__class__.__name__}')
        return fail('Unusable payload.', 400, code='BAD_PAYLOAD')
    try:
        t = CardTransfers.query.filter_by(txn_ref=r.txn_ref).first()
        if t is not None:
            try:
                apply_result(t, r, 'WEBHOOK')
                db.session.commit()
                audit('CARD_TRANSFER_WEBHOOK', t.user_id, 'CARD_TRANSFER', t.public_id, details={'status': t.status})
            except ValueError as ve:
                db.session.rollback()
                logger.error(f'[card-transfers/webhook] rejected for {r.txn_ref}: {ve}')
        # Always 200 for a correctly signed webhook, so the provider does not retry what we handled.
        return ok({'received': True})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'card-transfers/webhook')


# ── history / one transfer ──────────────────────────────────────────────────

@router.get('', summary='Transfer history',
            description='Newest first. Query: status (CREATED | PROCESSING | SUCCESS | FAILED | CANCELLED), '
                        'saved_biller_id, limit (≤ 100).')
def history(request: Request, auth: Auth = Depends(auth_required)):
    q = CardTransfers.query.filter(CardTransfers.user_id == auth.user.user_id)
    status = (request.query_params.get('status') or '').upper()
    if status in TransferStatus.ALL:
        q = q.filter(CardTransfers.status == status)
    cat = (request.query_params.get('category') or '').upper()[:40]
    if cat:
        q = q.filter(CardTransfers.bill_category == cat)
    sid = clean_text(request.query_params.get('saved_biller_id'))[:32]
    if sid:
        s = SavedBillers.query.filter_by(public_id=sid, user_id=auth.user.user_id).first()
        q = q.filter(CardTransfers.saved_biller_id == (s.saved_biller_id if s else -1))
    try:
        n = min(max(int(request.query_params.get('limit', 50)), 1), 100)
    except (TypeError, ValueError):
        n = 50
    return ok({'transfers': [serialize_transfer(t) for t in q.order_by(CardTransfers.created_at.desc()).limit(n)]})


@router.get('/{transfer_id}', summary='One transfer',
            description='Open transfers are reconciled with the provider on read.', dependencies=[rate_limit('60 per minute')])
def get_transfer(transfer_id: str, auth: Auth = Depends(auth_required)):
    try:
        t = CardTransfers.query.filter_by(public_id=str(transfer_id)[:32], user_id=auth.user.user_id).first()
        if t is None:
            return fail('Transfer not found.', 404, code='NOT_FOUND')
        if t.status in TransferStatus.OPEN and (t.last_reconciled_at is None
                                                or utcnow() - t.last_reconciled_at > RECONCILE_INTERVAL):
            try:
                reconcile(t)
                db.session.commit()
            except (TransferProviderError, ValueError) as e:
                db.session.rollback()
                logger.warning(f'[card-transfers/get] reconcile skipped: {e.__class__.__name__}')
        return ok({'transfer': serialize_transfer(t)})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'card-transfers/get')
