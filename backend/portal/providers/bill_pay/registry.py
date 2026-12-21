"""Resolves the configured bill-payment adapter (BILLPAY_PROVIDER) and validates every response
before it can touch the database or reach the customer."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from portal.settings import config

from .base import BillPayNotConfigured, FetchedBill, InvalidBillResponse, PayResult, Plan

_ADAPTERS = {}
_override = None              # tests only — see set_test_provider()
MAX_AMOUNT = Decimal('10000000')


def register(cls):
    _ADAPTERS[cls.name] = cls
    return cls


def _load_builtin():
    """Register real adapters here (see README.md). None is integrated yet, so every bill category reports
    'live payment unavailable', unless BILLPAY_PROVIDER=sandbox (test mode only: it pays nobody)."""
    from .sandbox import SandboxBillPay
    _ADAPTERS.setdefault(SandboxBillPay.name, SandboxBillPay)


def get_provider(category=None):
    """The configured adapter (supporting `category` when given), or None."""
    if _override is not None:
        p = _override
    else:
        _load_builtin()
        cls = _ADAPTERS.get(config.get('BILLPAY_PROVIDER') or '')
        p = cls() if cls else None
        if p is not None and not p.is_configured():
            p = None
    if p is None or (category and category not in p.categories):
        return None
    return p


def require_provider(category):
    p = get_provider(category)
    if p is None:
        raise BillPayNotConfigured()
    return p


def set_test_provider(provider):
    """Inject a fake adapter. Refused outside TESTING so fake bills can never reach users."""
    global _override
    if provider is not None and not config.get('TESTING'):
        raise RuntimeError('Test providers are only allowed when TESTING is enabled.')
    _override = provider


# ── response validation ─────────────────────────────────────────────────────

def _money(v, what):
    try:
        d = Decimal(str(v)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        raise InvalidBillResponse(f'{what} is not a number')
    if not d.is_finite() or d < 0 or d > MAX_AMOUNT:
        raise InvalidBillResponse(f'{what} out of range')
    return d


def _text(v, n):
    return re.sub(r'[\x00-\x1f]', '', str(v))[:n] if v not in (None, '') else None


def valid_bill(b):
    if not isinstance(b, FetchedBill):
        raise InvalidBillResponse('not a FetchedBill')
    ref = _text(b.bill_ref, 80)
    if not ref:
        raise InvalidBillResponse('missing bill_ref')
    for d in (b.due_date, b.bill_date):
        if d is not None and not isinstance(d, date):
            raise InvalidBillResponse('bad date')
    return FetchedBill(amount=_money(b.amount, 'amount'), bill_ref=ref, customer_name=_text(b.customer_name, 100),
                       due_date=b.due_date, bill_date=b.bill_date, bill_number=_text(b.bill_number, 60),
                       partial_allowed=bool(b.partial_allowed),
                       min_amount=_money(b.min_amount, 'min_amount') if b.min_amount is not None else None,
                       extra={str(k)[:30]: _text(v, 80) for k, v in (b.extra or {}).items()})


def valid_plans(items):
    out = []
    for p in (items or [])[:300]:
        if not isinstance(p, Plan) or not _text(p.plan_id, 80):
            raise InvalidBillResponse('bad plan')
        amt = _money(p.amount, 'plan amount')
        if amt <= 0:
            continue
        out.append(Plan(plan_id=_text(p.plan_id, 80), amount=amt, validity=_text(p.validity, 40),
                        description=_text(p.description, 255) or '', category=_text(p.category, 40) or 'Popular'))
    return out


def valid_result(r):
    if not isinstance(r, PayResult) or r.status not in ('SUCCESS', 'PENDING', 'FAILED'):
        raise InvalidBillResponse('bad pay result')
    return PayResult(status=r.status, provider_ref=_text(r.provider_ref, 80), message=_text(r.message, 255))
