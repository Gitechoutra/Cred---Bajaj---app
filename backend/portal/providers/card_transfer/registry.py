"""Resolves the configured card-to-bank transfer adapter (CARD_TRANSFER_PROVIDER) and validates every
response before it can touch the database or reach the customer."""

import re
from decimal import Decimal, InvalidOperation

from portal.settings import config

from .base import BankVerification, InvalidTransferResponse, TransferInit, TransferNotSupported, TransferResult

_ADAPTERS = {}
_override = None              # tests only — see set_test_provider()
MAX_AMOUNT = Decimal('10000000')
STATUSES = ('CREATED', 'PROCESSING', 'SUCCESS', 'FAILED', 'CANCELLED')


def register(cls):
    _ADAPTERS[cls.name] = cls
    return cls


def _load_builtin():
    """Register real adapters here (see README.md). None is integrated: no provider available to this
    app is authorised for consumer credit-card-funded transfers to the customer's own bank account,
    so the feature reports 'not available' and refuses every transfer — unless CARD_TRANSFER_PROVIDER=sandbox,
    a practice mode that works only in payment test mode and moves no money."""
    from .sandbox import SandboxCardTransfer
    _ADAPTERS.setdefault(SandboxCardTransfer.name, SandboxCardTransfer)


def get_provider():
    """The configured adapter, or None."""
    if _override is not None:
        return _override
    _load_builtin()
    cls = _ADAPTERS.get(config.get('CARD_TRANSFER_PROVIDER') or '')
    p = cls() if cls else None
    return p if p is not None and p.is_configured() else None


def require_provider():
    p = get_provider()
    if p is None:
        raise TransferNotSupported()
    return p


def set_test_provider(provider):
    """Inject a fake adapter. Refused outside TESTING so a fake can never move or 'confirm' money."""
    global _override
    if provider is not None and not config.get('TESTING'):
        raise RuntimeError('Test providers are only allowed when TESTING is enabled.')
    _override = provider


# ── response validation ─────────────────────────────────────────────────────

def _text(v, n):
    return re.sub(r'[\x00-\x1f]', '', str(v))[:n] if v not in (None, '') else None


def _money(v):
    try:
        d = Decimal(str(v)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        raise InvalidTransferResponse('amount is not a number')
    if not d.is_finite() or d <= 0 or d > MAX_AMOUNT:
        raise InvalidTransferResponse('amount out of range')
    return d


def valid_verification(v):
    if not isinstance(v, BankVerification) or v.status not in ('VERIFIED', 'FAILED'):
        raise InvalidTransferResponse('bad bank verification')
    if v.status == 'VERIFIED' and not _text(v.name_at_bank, 100):
        raise InvalidTransferResponse('verified without the account holder name')
    return BankVerification(status=v.status, name_at_bank=_text(v.name_at_bank, 100), bank_name=_text(v.bank_name, 100),
                            provider_ref=_text(v.provider_ref, 80), message=_text(v.message, 255))


def valid_init(i):
    if not isinstance(i, TransferInit) or i.status not in ('CREATED', 'PROCESSING', 'FAILED'):
        raise InvalidTransferResponse('bad transfer init')
    ref, url = _text(i.provider_ref, 80), _text(i.checkout_url, 2000)
    if not ref:
        raise InvalidTransferResponse('missing provider_ref')
    if i.status == 'CREATED' and not (url and url.startswith('https://')):
        raise InvalidTransferResponse('checkout_url must be https')
    if url and not url.startswith('https://'):
        raise InvalidTransferResponse('checkout_url must be https')
    return TransferInit(provider_ref=ref, checkout_url=url or '', status=i.status)


def valid_result(r):
    if not isinstance(r, TransferResult) or r.status not in STATUSES or not _text(r.txn_ref, 40):
        raise InvalidTransferResponse('bad transfer result')
    last4 = _text(r.card_last4, 4)
    if last4 is not None and not re.fullmatch(r'\d{4}', last4):
        raise InvalidTransferResponse('bad card_last4')
    return TransferResult(txn_ref=_text(r.txn_ref, 40), status=r.status, provider_ref=_text(r.provider_ref, 80),
                          amount=_money(r.amount) if r.amount is not None else None, card_last4=last4,
                          bank_ref=_text(r.bank_ref, 80), message=_text(r.message, 255))
