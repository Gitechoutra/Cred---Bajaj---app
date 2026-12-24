"""Admin APIs for the money platform (ADMIN only), added to the /admin router:

    fees            GET /fees · POST /fees/rules · PUT /fees/rules/{id} · POST /fees/rules/{id}/end · POST /fees/preview
                    POST /fees/benchmarks · DELETE /fees/benchmarks/{id}
    offers          GET, POST /offers · PATCH /offers/{id} · GET /offers/{id}/redemptions
    rewards         GET, PUT /rewards · POST /customers/{id}/points
    scratch cards   GET, POST /scratch-campaigns · PATCH /scratch-campaigns/{id}
    refunds         GET /refunds · POST /payments/{id}/refund · POST /refunds/{id}/retry · POST /refunds/{id}/check
    reconciliation  GET /reconciliation · POST /reconciliation/run
    webhooks        GET /webhooks
    ledger          GET /ledger
    reports         GET /reports/revenue?days=
    catalogue       GET /catalogue · PATCH /catalogue/categories/{code} · PATCH /catalogue/billers/{code}
    broadcasts      GET, POST /broadcasts
    integrations    GET /integrations
"""

import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional

from fastapi import Depends, Request
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from portal import db
from portal.database import paginate
from portal.helpers import fees, rewards, scratch, settlement
from portal.helpers import gateways
from portal.helpers.gateway_base import GatewayError
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, staff_required
from portal.helpers.bill_catalogue import CATEGORIES, CATEGORY_BY_CODE
from portal.helpers.dates import IST, add_months, today_ist
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import clean_text, money, validate_idempotency_key
from portal.models.base import iso, new_public_id, utcnow
from portal.models.bill_pay import BillCategories, Billers, BillPayments, PaymentStatus
from portal.models.card_transfers import CardTransfers, TransferStatus
from portal.models.platform import (
    Broadcasts, FeeBenchmarks, FeeRules, LedgerEntries, OfferRedemptions, Offers, PlatformSettings,
    ReconciliationRuns, Referrals, Refunds, RefundState, RewardLedger, WebhookEvents,
)
from portal.models.scratch import ScratchCampaigns, ScratchCards, ScratchCardStatus
from portal.models.users import UserRole, Users, UserStatus
from portal.ratelimit import rate_limit
from portal.seeders.seed_bill_catalogue import set_switch
from portal.schemas import (
    BenchmarkIn, BroadcastIn, FeePreviewIn, FeeRuleIn, OfferIn, PointsAdjustIn, RefundIn, RewardSettingsIn, ScratchCampaignIn, ToggleIn,
    body_dict,
)

from . import logger
from .common import find_customer, int_arg

ZERO = Decimal('0')
OFFER_KINDS = ('FEE_PERCENT', 'FEE_FLAT', 'BONUS_POINTS', 'INFO')


# ── field parsing ───────────────────────────────────────────────────────────

class Form:
    """Typed fields with their errors: f = Form(body); x = f.number('percent', 0, 100); f.errors."""

    def __init__(self, body):
        self.body, self.errors = body, {}

    def number(self, key, lo=0, hi=10_000_000, places=2, default=None, msg=None):
        v = self.body.get(key)
        if v in (None, ''):
            return default
        try:
            d = Decimal(str(v).replace(',', '').strip())
            if not d.is_finite() or not lo <= d <= hi or d != d.quantize(Decimal(1).scaleb(-places)):
                raise InvalidOperation
            return d
        except InvalidOperation:
            self.errors[key] = msg or f'Enter a number from {lo} to {hi:,}' + (f' with up to {places} decimals.' if places else '.')
            return default

    def whole(self, key, lo, hi, default=None):
        d = self.number(key, lo, hi, places=0)
        return default if d is None else int(d)

    def text(self, key, limit, required=False, msg=None):
        v = clean_text(self.body.get(key))[:limit]
        if required and not v:
            self.errors[key] = msg or 'This is required.'
        return v or None

    def choice(self, key, options, default=None):
        v = str(self.body.get(key) or default or '').upper()
        if v not in options:
            self.errors[key] = 'Choose one of the options.'
        return v

    def when(self, key):
        """ISO date-time → naive UTC. A value without a timezone is India time; a plain date starts at midnight."""
        v = self.body.get(key)
        if v in (None, ''):
            return None
        try:
            d = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
        except ValueError:
            self.errors[key] = 'Enter a valid date and time.'
            return None
        d = d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d - IST
        return d.replace(microsecond=0)

    def response(self):
        return fail(next(iter(self.errors.values())), 400, code='VALIDATION_ERROR', errors=self.errors)


def _midnight(d):
    return datetime.combine(d, time.min) - IST


# ── fees ────────────────────────────────────────────────────────────────────

def _rule_row(r, names):
    now = utcnow()
    state = ('ENDED' if not r.is_active or (r.effective_to and r.effective_to <= now)
             else 'SCHEDULED' if r.effective_from > now else 'ACTIVE')
    return {'id': r.public_id, 'name': r.name, 'fee_category': r.fee_category,
            'fee_category_label': 'All payments' if r.fee_category == fees.ALL else fees.FEE_CATEGORIES.get(r.fee_category),
            'bill_category': r.bill_category, 'bill_category_label': CATEGORY_BY_CODE.get(r.bill_category, {}).get('name'),
            'payment_method': r.payment_method, 'kind': r.kind, 'percent': str(r.percent), 'flat': money(r.flat), 'slabs': r.slabs,
            'min_fee': money(r.min_fee), 'max_fee': money(r.max_fee), 'exempt_upto': money(r.exempt_upto),
            'tax_percent': str(r.tax_percent), 'provider_percent': str(r.provider_percent), 'effective_from': iso(r.effective_from),
            'effective_to': iso(r.effective_to), 'state': state, 'summary': fees.describe(r), 'override_reason': r.override_reason,
            'created_by': names.get(r.created_by), 'created_at': iso(r.created_at), 'replaced': r.replaced_by is not None}


def _rule_from(body):
    """Validate a fee rule. Returns (FeeRules not yet added, error response)."""
    f = Form(body)
    r = FeeRules(public_id=new_public_id(), is_active=True)
    r.name = f.text('name', 80, required=True, msg='Give the rule a name.')
    r.fee_category = f.choice('fee_category', [*fees.FEE_CATEGORIES, fees.ALL])
    bc = str(body.get('bill_category') or '').upper() or None
    if bc and bc not in CATEGORY_BY_CODE:
        f.errors['bill_category'] = 'Unknown bill type.'
    elif bc and 'fee_category' not in f.errors and fees.fee_category(bc) != r.fee_category:
        f.errors['bill_category'] = 'This bill type belongs to another category.'
    r.bill_category = bc
    r.payment_method = f.choice('payment_method', fees.METHODS, 'ANY')
    r.kind = f.choice('kind', fees.KINDS)
    r.percent = f.number('percent', 0, 100, 3, ZERO)
    r.flat = f.number('flat', 0, 100_000, 2, ZERO)
    r.min_fee, r.max_fee = f.number('min_fee', 0, 100_000), f.number('max_fee', 0, 100_000)
    r.exempt_upto = f.number('exempt_upto')
    r.tax_percent = f.number('tax_percent', 0, 100, 2, ZERO)
    r.provider_percent = f.number('provider_percent', 0, 100, 3, ZERO)
    if r.min_fee is not None and r.max_fee is not None and r.min_fee > r.max_fee:
        f.errors['max_fee'] = 'The maximum must not be less than the minimum.'
    r.slabs = None
    if r.kind == 'SLAB':
        out, last = [], ZERO
        raw = body.get('slabs') if isinstance(body.get('slabs'), list) else []
        for i, s in enumerate(raw[:20]):
            g = Form(s if isinstance(s, dict) else {})
            upto = g.number('upto', 0, 100_000_000)
            pct, flat = g.number('percent', 0, 100, 3, ZERO), g.number('flat', 0, 100_000, 2, ZERO)
            if g.errors or (upto is None and i != len(raw) - 1) or (upto is not None and upto <= last):
                f.errors['slabs'] = 'Each slab must end higher than the one before; only the last may have no end.'
                break
            last = upto if upto is not None else last
            out.append({'upto': str(upto) if upto is not None else None, 'percent': str(pct), 'flat': str(flat)})
        if not out and 'slabs' not in f.errors:
            f.errors['slabs'] = 'Add at least one amount slab.'
        elif out and out[-1]['upto'] is not None and 'slabs' not in f.errors:
            f.errors['slabs'] = 'The last slab must have no upper limit, so every amount is covered.'
        r.slabs = out
    r.effective_from = f.when('effective_from') or utcnow().replace(microsecond=0)
    r.effective_to = f.when('effective_to')
    if r.effective_to and r.effective_to <= r.effective_from:
        f.errors['effective_to'] = 'The end must be after the start.'
    if r.effective_from < utcnow() - timedelta(minutes=5):
        r.effective_from = utcnow().replace(microsecond=0)         # rules never apply to the past
    r.override_reason = f.text('override_reason', 255)
    return (None, f.response()) if f.errors else (r, None)


def _benchmark_check(r):
    """A fee that is not below the verified benchmark needs a written reason."""
    over = fees.not_below(r)
    if over and not r.override_reason:
        x = over[0]
        return fail(f"At ₹{Decimal(x['amount']):,.0f} this fee (₹{x['fee']}) is not below the verified benchmark (₹{x['benchmark']}). "
                    'Lower it, or write a reason to save it anyway.', 409, code='ABOVE_BENCHMARK', over=over,
                    errors={'override_reason': 'A reason is needed because this fee is not below the benchmark.'})
    return None


def _staff_names(ids):
    ids = {i for i in ids if i}
    return {u.user_id: u.full_name or u.email for u in Users.query.filter(Users.user_id.in_(ids))} if ids else {}


# ── offers ──────────────────────────────────────────────────────────────────

def _offer_row(o, used=0):
    now = utcnow()
    state = 'OFF' if not o.is_active else 'ENDED' if o.ends_at and o.ends_at <= now else 'SCHEDULED' if o.starts_at > now else 'LIVE'
    return {'id': o.public_id, 'title': o.title, 'description': o.description, 'merchant': o.merchant, 'terms': o.terms, 'url': o.url,
            'kind': o.kind, 'code': o.code, 'value': money(o.value), 'max_discount': money(o.max_discount), 'min_amount': money(o.min_amount),
            'fee_category': o.fee_category, 'audience': o.audience, 'starts_at': iso(o.starts_at), 'ends_at': iso(o.ends_at),
            'total_limit': o.total_limit, 'per_user_limit': o.per_user_limit, 'is_active': o.is_active, 'state': state, 'used': used}


def _fill_offer(o, body):
    f = Form(body)
    o.title = f.text('title', 100, required=True, msg='Enter a title.')
    o.description, o.merchant = f.text('description', 400), f.text('merchant', 80)
    o.terms = str(body.get('terms') or '').strip()[:4000] or None
    o.kind = f.choice('kind', OFFER_KINDS)
    url = f.text('url', 300)
    if url and not re.fullmatch(r'https://[^\s"<>]+', url):
        f.errors['url'] = 'Enter a link that starts with https://'
    o.url = url
    code = (f.text('code', 20) or '').upper() or None
    if code and not re.fullmatch(r'[A-Z0-9]{4,20}', code):
        f.errors['code'] = 'Use 4 to 20 letters and numbers.'
    if o.kind == 'INFO':
        code = None
    elif not code and 'code' not in f.errors:
        f.errors['code'] = 'Enter a coupon code for customers to use.'
    o.code = code
    o.value = f.number('value', 0, 100 if o.kind == 'FEE_PERCENT' else 100_000, 0 if o.kind == 'BONUS_POINTS' else 2, ZERO)
    if o.kind != 'INFO' and not o.value and 'value' not in f.errors:
        f.errors['value'] = 'Enter a value above zero.'
    o.max_discount, o.min_amount = f.number('max_discount', 0, 100_000), f.number('min_amount')
    o.fee_category = f.choice('fee_category', [*fees.FEE_CATEGORIES, fees.ALL], fees.ALL)
    o.audience = f.choice('audience', ('ALL', 'NEW'), 'ALL')
    o.starts_at = f.when('starts_at') or o.starts_at or utcnow().replace(microsecond=0)
    o.ends_at = f.when('ends_at')
    if o.ends_at and o.ends_at <= o.starts_at:
        f.errors['ends_at'] = 'The end must be after the start.'
    o.total_limit = f.whole('total_limit', 1, 10_000_000)
    o.per_user_limit = f.whole('per_user_limit', 1, 1000, 1)
    if isinstance(body.get('is_active'), bool):
        o.is_active = body['is_active']
    return f.response() if f.errors else None


def _used_counts():
    return dict(db.session.query(OfferRedemptions.offer_id, func.count()).filter(OfferRedemptions.status != 'RELEASED')
                .group_by(OfferRedemptions.offer_id).all())


# ── scratch card campaigns ──────────────────────────────────────────────────

def _campaign_row(c, stats):
    now = utcnow()
    state = 'OFF' if not c.is_active else 'ENDED' if c.ends_at and c.ends_at <= now else 'SCHEDULED' if c.starts_at > now else 'LIVE'
    st = stats.get(c.campaign_id, {})
    held = st.get('held', 0)
    return {'id': c.public_id, 'title': c.title, 'description': c.description, 'fee_category': c.fee_category,
            'min_amount': money(c.min_amount), 'min_points': c.min_points, 'max_points': c.max_points, 'win_percent': c.win_percent,
            'points_budget': c.points_budget, 'budget_left': None if c.points_budget is None else max(0, c.points_budget - held),
            'per_user_limit': c.per_user_limit, 'card_valid_days': c.card_valid_days, 'starts_at': iso(c.starts_at), 'ends_at': iso(c.ends_at),
            'is_active': c.is_active, 'state': state, 'cards': st.get('cards', 0), 'scratched': st.get('scratched', 0),
            'points_given': st.get('given', 0), 'points_waiting': st.get('waiting', 0)}


def _campaign_stats():
    out = defaultdict(lambda: {'cards': 0, 'scratched': 0, 'given': 0, 'waiting': 0, 'held': 0})
    for cid, status, n, pts in (db.session.query(ScratchCards.campaign_id, ScratchCards.status, func.count(), func.coalesce(func.sum(ScratchCards.points), 0))
                                .group_by(ScratchCards.campaign_id, ScratchCards.status)):
        o, pts = out[cid], int(pts)
        o['cards'] += n
        if status == ScratchCardStatus.SCRATCHED:
            o['scratched'] += n
            o['given'] += pts
        if status == ScratchCardStatus.NEW:
            o['waiting'] += pts
        if status in ScratchCardStatus.HOLDING:
            o['held'] += pts
    return out


def _fill_campaign(c, body):
    f = Form(body)
    c.title = f.text('title', 100, required=True, msg='Enter a title.')
    c.description = f.text('description', 400)
    c.fee_category = f.choice('fee_category', [*fees.FEE_CATEGORIES, fees.ALL], fees.ALL)
    if c.fee_category == 'BENEFICIARY':
        f.errors['fee_category'] = 'Scratch cards are for bill payments.'
    c.min_amount = f.number('min_amount', 0, 10_000_000)
    c.min_points = f.whole('min_points', 1, 100_000, None)
    c.max_points = f.whole('max_points', 1, 100_000, None)
    if c.min_points is None and 'min_points' not in f.errors:
        f.errors['min_points'] = 'Enter the fewest points.'
    if c.max_points is None and 'max_points' not in f.errors:
        f.errors['max_points'] = 'Enter the most points.'
    if c.min_points and c.max_points and c.max_points < c.min_points:
        f.errors['max_points'] = 'This must be at least the fewest points.'
    c.win_percent = f.whole('win_percent', 1, 100, 100)
    c.points_budget = f.whole('points_budget', 1, 100_000_000)
    c.per_user_limit = f.whole('per_user_limit', 1, 10_000)
    c.card_valid_days = f.whole('card_valid_days', 1, 365, 30)
    c.starts_at = f.when('starts_at') or c.starts_at or utcnow().replace(microsecond=0)
    c.ends_at = f.when('ends_at')
    if c.ends_at and c.ends_at <= c.starts_at:
        f.errors['ends_at'] = 'The end must be after the start.'
    if isinstance(body.get('is_active'), bool):
        c.is_active = body['is_active']
    return f.response() if f.errors else None


# ── refunds / reports ───────────────────────────────────────────────────────

def _refund_row(r, users, staff):
    p, u = r.payment, users.get(r.user_id)
    return {**settlement.serialize_refund(r), 'payment_id': p.public_id, 'transaction_id': p.receipt_number, 'biller_name': p.biller_name,
            'payment_total': money(p.total), 'automatic': r.initiated_by is None, 'initiated_by': staff.get(r.initiated_by),
            'customer': {'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email} if u else None}


def _revenue(days):
    """Fee revenue from settled transactions: money actually collected, less discounts, per India day."""
    today = today_ist()
    first = today - timedelta(days=days - 1)
    month = today.replace(day=1)
    since = _midnight(min(first, add_months(month, -1), today - timedelta(days=13)))
    rows = []
    for p in BillPayments.query.filter(BillPayments.status == PaymentStatus.SUCCESS, BillPayments.created_at >= since,
                                       BillPayments.refund_status != 'REFUNDED', BillPayments.fulfilment_status != 'FAILED'):
        rows.append((p, fees.fee_category(p.category_code), p.payment_method or 'credit_card'))
    for t in CardTransfers.query.filter(CardTransfers.status == TransferStatus.SUCCESS, CardTransfers.created_at >= since):
        rows.append((t, 'BENEFICIARY', 'credit_card'))

    def blank():
        return {'fee': ZERO, 'tax': ZERO, 'discount': ZERO, 'amount': ZERO, 'count': 0}
    day, cat, method = defaultdict(blank), defaultdict(blank), defaultdict(blank)
    for x, c, m in rows:
        d = (x.created_at + IST).date()
        for bucket in ([day[d]] + ([cat[c], method[m]] if d >= first else [])):
            bucket['fee'] += Decimal(x.fee)
            bucket['tax'] += Decimal(x.tax)
            bucket['discount'] += Decimal(x.discount)
            bucket['amount'] += Decimal(x.amount)
            bucket['count'] += 1

    def total(a, b):
        hit = [v for d, v in day.items() if a <= d <= b]
        fee, disc = sum((v['fee'] for v in hit), ZERO), sum((v['discount'] for v in hit), ZERO)
        return {'fee': money(fee), 'net': money(fee - disc), 'discount': money(disc), 'tax': money(sum((v['tax'] for v in hit), ZERO)),
                'count': sum(v['count'] for v in hit), 'amount': money(sum((v['amount'] for v in hit), ZERO))}

    def show(v):
        return {**{k: money(v[k]) for k in ('fee', 'tax', 'discount', 'amount')}, 'net': money(v['fee'] - v['discount']), 'count': v['count']}
    return {
        'days': days, 'today': total(today, today), 'week': total(today - timedelta(days=6), today),
        'previous_week': total(today - timedelta(days=13), today - timedelta(days=7)), 'month': total(month, today),
        'previous_month': total(add_months(month, -1), month - timedelta(days=1)), 'period': total(first, today),
        'series': [{'date': (first + timedelta(days=i)).isoformat(), **show(day[first + timedelta(days=i)])} for i in range(days)],
        'categories': sorted(({'code': c, 'name': fees.FEE_CATEGORIES.get(c, c), **show(v)} for c, v in cat.items()),
                             key=lambda r: Decimal(r['fee']), reverse=True),
        'methods': [{'method': m, **show(v)} for m, v in sorted(method.items())],
    }


# ── routes ──────────────────────────────────────────────────────────────────

def add_platform_routes(router):
    admin = staff_required(UserRole.ADMIN)
    write = [rate_limit('60 per minute')]

    # fees

    @router.get('/fees', summary='Fee rules, benchmarks and comparison', description='Query: amount (for the comparison; default 10000).')
    def fee_overview(request: Request):
        try:
            amount = Decimal(request.query_params.get('amount') or '10000')
            if not amount.is_finite() or not 1 <= amount <= 10_000_000:
                raise InvalidOperation
        except InvalidOperation:
            amount = Decimal('10000')
        rows = FeeRules.query.order_by(FeeRules.effective_from.desc(), FeeRules.fee_rule_id.desc()).limit(200).all()
        marks = FeeBenchmarks.query.filter_by(is_active=True).order_by(FeeBenchmarks.verified_on.desc()).all()
        names = _staff_names([r.created_by for r in rows] + [b.created_by for b in marks])
        return ok({
            'rules': [_rule_row(r, names) for r in rows], 'comparison': fees.comparison(amount),
            'benchmarks': [{'id': b.public_id, 'fee_category': b.fee_category, 'label': fees.FEE_CATEGORIES.get(b.fee_category),
                            'competitor': b.competitor, 'percent': str(b.percent), 'flat': money(b.flat), 'source': b.source,
                            'verified_on': b.verified_on.isoformat(), 'note': b.note, 'created_by': names.get(b.created_by)} for b in marks],
            'categories': [{'code': c, 'label': n} for c, n in fees.FEE_CATEGORIES.items()],
            'bill_types': [{'code': c['code'], 'name': c['name'], 'fee_category': fees.fee_category(c['code'])} for c in CATEGORIES],
            'default': {'bill': money(fees._d(fees.config.get('BILL_PAYMENT_FEE_INR') or '0')),
                        'transfer_percent': str(fees.config.get('CARD_TRANSFER_FEE_PERCENT') or '0')},
        })

    @router.post('/fees/preview', summary='Try a fee rule', description='Prices an amount with the rule in the body. Saves nothing.', dependencies=write)
    def fee_preview(payload: Optional[FeePreviewIn] = None):
        body = body_dict(payload)
        r, err = _rule_from(body)
        if err:
            return err
        f = Form(body)
        one = f.number('amount', 1)
        if f.errors:
            return f.response()
        out = []
        for a in ([one] if one else fees.SAMPLE_AMOUNTS):
            fee = fees.rule_fee(r, a)
            tax = fees._q(fee * r.tax_percent / 100)
            charge = fees._q(a * r.provider_percent / 100)
            out.append({'amount': money(a), 'fee': money(fee), 'tax': money(tax), 'provider_charge': money(charge), 'total': money(a + fee + tax + charge)})
        return ok({'rows': out, 'summary': fees.describe(r), 'over_benchmark': fees.not_below(r)})

    @router.post('/fees/rules', summary='Add a fee rule', status_code=201, dependencies=write)
    def add_rule(payload: Optional[FeeRuleIn] = None, auth: Auth = Depends(admin)):
        try:
            r, err = _rule_from(body_dict(payload))
            if err:
                return err
            err = _benchmark_check(r)
            if err:
                return err
            r.created_by = auth.user.user_id
            db.session.add(r)
            db.session.commit()
            audit('FEE_RULE_ADDED', auth.user.user_id, 'FEE_RULE', r.public_id, details={'rule': fees.describe(r), 'category': r.fee_category,
                                                                                         'override_reason': r.override_reason})
            return ok({'rule': _rule_row(r, {})}, 201)
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/fees')

    @router.put('/fees/rules/{rule_id}', summary='Change a fee rule',
                description='Creates a new version and closes the old one, so past payments keep the rule they were priced with.', dependencies=write)
    def change_rule(rule_id: str, payload: Optional[FeeRuleIn] = None, auth: Auth = Depends(admin)):
        try:
            old = FeeRules.query.filter_by(public_id=rule_id[:32]).with_for_update().first()
            if old is None:
                return fail('Rule not found.', 404, code='NOT_FOUND')
            if not old.is_active or old.replaced_by or (old.effective_to and old.effective_to <= utcnow()):
                return fail('This rule has ended. Add a new one instead.', 409, code='RULE_ENDED')
            r, err = _rule_from(body_dict(payload))
            if err:
                return err
            err = _benchmark_check(r)
            if err:
                return err
            r.created_by = auth.user.user_id
            db.session.add(r)
            db.session.flush()
            old.replaced_by = r.fee_rule_id
            if old.effective_from > utcnow():
                old.is_active = False                              # it never applied
            else:
                old.effective_to = min(old.effective_to or r.effective_from, r.effective_from)
            db.session.commit()
            audit('FEE_RULE_CHANGED', auth.user.user_id, 'FEE_RULE', r.public_id,
                  details={'was': fees.describe(old), 'now': fees.describe(r), 'category': r.fee_category, 'override_reason': r.override_reason})
            return ok({'rule': _rule_row(r, {})})
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/fees')

    @router.post('/fees/rules/{rule_id}/end', summary='End a fee rule now', dependencies=write)
    def end_rule(rule_id: str, auth: Auth = Depends(admin)):
        r = FeeRules.query.filter_by(public_id=rule_id[:32]).first()
        if r is None:
            return fail('Rule not found.', 404, code='NOT_FOUND')
        now = utcnow().replace(microsecond=0)
        if r.effective_from > now:
            r.is_active = False
        elif not r.effective_to or r.effective_to > now:
            r.effective_to = now
        db.session.commit()
        audit('FEE_RULE_ENDED', auth.user.user_id, 'FEE_RULE', r.public_id, details={'rule': fees.describe(r)})
        return ok({'rule': _rule_row(r, {})})

    @router.post('/fees/benchmarks', summary='Record a verified competitor fee', status_code=201, dependencies=write)
    def add_benchmark(payload: Optional[BenchmarkIn] = None, auth: Auth = Depends(admin)):
        try:
            body = body_dict(payload)
            f = Form(body)
            b = FeeBenchmarks(public_id=new_public_id(), is_active=True, created_by=auth.user.user_id)
            b.fee_category = f.choice('fee_category', list(fees.FEE_CATEGORIES))
            b.competitor = f.text('competitor', 60) or 'CRED'
            b.percent, b.flat = f.number('percent', 0, 100, 3, ZERO), f.number('flat', 0, 100_000, 2, ZERO)
            b.source = f.text('source', 255, required=True, msg='Say where you saw this fee (a link or a description).')
            b.note = f.text('note', 255)
            try:
                b.verified_on = date.fromisoformat(str(body.get('verified_on') or '')[:10])
                if b.verified_on > today_ist():
                    raise ValueError
            except ValueError:
                f.errors['verified_on'] = 'Enter the date you checked it (not in the future).'
            if f.errors:
                return f.response()
            FeeBenchmarks.query.filter_by(fee_category=b.fee_category, is_active=True).update({'is_active': False})
            db.session.add(b)
            db.session.commit()
            audit('FEE_BENCHMARK_ADDED', auth.user.user_id, 'FEE_BENCHMARK', b.public_id,
                  details={'category': b.fee_category, 'percent': str(b.percent), 'flat': str(b.flat), 'source': b.source})
            return ok({'id': b.public_id}, 201)
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/benchmarks')

    @router.delete('/fees/benchmarks/{benchmark_id}', summary='Retire a benchmark', dependencies=write)
    def drop_benchmark(benchmark_id: str, auth: Auth = Depends(admin)):
        b = FeeBenchmarks.query.filter_by(public_id=benchmark_id[:32], is_active=True).first()
        if b is None:
            return fail('Benchmark not found.', 404, code='NOT_FOUND')
        b.is_active = False
        db.session.commit()
        audit('FEE_BENCHMARK_RETIRED', auth.user.user_id, 'FEE_BENCHMARK', b.public_id)
        return ok({'message': 'Benchmark retired.'})

    # offers and rewards

    @router.get('/offers', summary='Offers and coupons')
    def offers():
        used = _used_counts()
        rows = Offers.query.order_by(Offers.created_at.desc()).limit(200).all()
        return ok({'offers': [_offer_row(o, used.get(o.offer_id, 0)) for o in rows],
                   'categories': [{'code': c, 'label': n} for c, n in fees.FEE_CATEGORIES.items()]})

    def _save_offer(o, body, auth, action, status=200):
        try:
            err = _fill_offer(o, body)
            if err:
                db.session.rollback()
                return err
            db.session.add(o)
            db.session.commit()
            audit(action, auth.user.user_id, 'OFFER', o.public_id, details={'title': o.title, 'code': o.code, 'active': o.is_active})
            return ok({'offer': _offer_row(o, _used_counts().get(o.offer_id, 0))}, status)
        except IntegrityError:
            db.session.rollback()
            return fail('Another offer already uses this code.', 409, code='CODE_TAKEN', errors={'code': 'Another offer already uses this code.'})
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/offers')

    @router.post('/offers', summary='Add an offer', status_code=201, dependencies=write)
    def add_offer(payload: Optional[OfferIn] = None, auth: Auth = Depends(admin)):
        return _save_offer(Offers(public_id=new_public_id(), is_active=True, created_by=auth.user.user_id), body_dict(payload), auth, 'OFFER_ADDED', 201)

    @router.patch('/offers/{offer_id}', summary='Edit an offer, or turn it on / off', dependencies=write)
    def edit_offer(offer_id: str, payload: Optional[OfferIn] = None, auth: Auth = Depends(admin)):
        o = Offers.query.filter_by(public_id=offer_id[:32]).first()
        if o is None:
            return fail('Offer not found.', 404, code='NOT_FOUND')
        body = body_dict(payload)
        if set(body) == {'is_active'} and isinstance(body['is_active'], bool):
            o.is_active = body['is_active']
            db.session.commit()
            audit('OFFER_ON' if o.is_active else 'OFFER_OFF', auth.user.user_id, 'OFFER', o.public_id)
            return ok({'offer': _offer_row(o, _used_counts().get(o.offer_id, 0))})
        return _save_offer(o, body, auth, 'OFFER_CHANGED')

    @router.get('/offers/{offer_id}/redemptions', summary='Who used an offer')
    def redemptions(offer_id: str, request: Request):
        o = Offers.query.filter_by(public_id=offer_id[:32]).first()
        if o is None:
            return fail('Offer not found.', 404, code='NOT_FOUND')
        items, total, pages = paginate(db.session.query(OfferRedemptions, Users).join(Users, Users.user_id == OfferRedemptions.user_id)
                                       .filter(OfferRedemptions.offer_id == o.offer_id).order_by(OfferRedemptions.redemption_id.desc()),
                                       max(int_arg(request, 'page', 1), 1), 20)
        return ok({'offer': _offer_row(o, _used_counts().get(o.offer_id, 0)), 'total': total, 'pages': pages, 'redemptions': [
            {'customer': {'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email}, 'transaction_id': r.txn_ref, 'status': r.status,
             'discount': money(r.discount), 'points': r.points, 'used_at': iso(r.created_at)} for r, u in items]})

    @router.get('/rewards', summary='Reward settings and totals')
    def reward_overview():
        def pts(*kinds):
            return int(db.session.query(func.coalesce(func.sum(RewardLedger.points), 0)).filter(RewardLedger.kind.in_(kinds)).scalar() or 0)
        s = rewards.settings()
        live = int(db.session.query(func.coalesce(func.sum(RewardLedger.points), 0)).scalar() or 0)
        given = db.session.query(func.coalesce(func.sum(OfferRedemptions.discount), 0)).filter(OfferRedemptions.status == 'REDEEMED').scalar()
        since = rewards.month_start()
        this_month = int(db.session.query(func.coalesce(func.sum(RewardLedger.points), 0))
                         .filter(RewardLedger.kind.in_(('EARN', 'CLAWBACK')), RewardLedger.created_at >= since).scalar() or 0)
        holders = db.session.query(func.count(func.distinct(RewardLedger.user_id))).scalar() or 0
        return ok({'settings': s, 'categories': [{'code': c, 'label': fees.FEE_CATEGORIES[c]} for c in rewards.EARN_CATEGORIES],
                   'never_earn': [fees.FEE_CATEGORIES[c] for c in rewards.NEVER_EARN], 'redemption_types': rewards.REDEMPTION_TYPES,
                   'totals': {
            'outstanding_points': live, 'outstanding_value': money(max(0, live) * Decimal(str(s['point_value_inr']))),
            'earned': pts('EARN', 'PROMO', 'REFERRAL', 'SCRATCH'), 'used': -(pts('REDEEM') + pts('RETURN')), 'expired': -pts('EXPIRE'),
            'issued': pts('EARN', 'PROMO', 'REFERRAL', 'SCRATCH', 'ADJUST'), 'from_payments': pts('EARN'), 'taken_back': -pts('CLAWBACK'),
            'issued_this_month': this_month, 'customers': holders,
            'coupon_discounts': money(given or 0),
            'referrals': Referrals.query.count(), 'referrals_rewarded': Referrals.query.filter_by(status='REWARDED').count()}})

    @router.put('/rewards', summary='Change reward settings', dependencies=write)
    def reward_settings(payload: Optional[RewardSettingsIn] = None, auth: Auth = Depends(admin)):
        try:
            body, f = body_dict(payload), None
            f = Form(body)
            cur = rewards.settings()
            new = dict(cur)
            for k in ('enabled', 'referral_enabled', 'redemption_enabled'):
                if k in body:
                    if isinstance(body[k], bool):
                        new[k] = body[k]
                    else:
                        f.errors[k] = 'Use true or false.'
            if 'eligible_categories' in body:
                cats = body['eligible_categories']
                if not isinstance(cats, list) or any(c not in rewards.EARN_CATEGORIES for c in cats):
                    f.errors['eligible_categories'] = 'Pick from the listed payment types.'
                else:
                    new['eligible_categories'] = [c for c in rewards.EARN_CATEGORIES if c in cats]
            for k, lo, hi in (('max_points_per_payment', 0, 1_000_000), ('max_points_per_month', 0, 10_000_000),
                              ('min_redeem_points', 0, 1_000_000), ('expiry_days', 0, 3650),
                              ('referrer_points', 0, 1_000_000), ('referee_points', 0, 1_000_000), ('referral_window_days', 1, 365)):
                new[k] = f.whole(k, lo, hi, cur[k])
            new['points_per_100'] = float(f.number('points_per_100', 0, 100, 2, Decimal(str(cur['points_per_100']))))
            for k, hi in (('point_value_inr', 100), ('referral_min_amount', 1_000_000)):
                new[k] = str(f.number(k, 0, hi, 2, Decimal(str(cur[k]))))
            if f.errors:
                return f.response()
            row = db.session.get(PlatformSettings, 'rewards')
            if row is None:
                row = PlatformSettings(key='rewards', value=new)
                db.session.add(row)
            row.value, row.updated_by = new, auth.user.user_id
            db.session.commit()
            audit('REWARD_SETTINGS', auth.user.user_id, 'SETTINGS', 'rewards',
                  details={k: [cur.get(k), new[k]] for k in new if cur.get(k) != new[k]})
            return ok({'settings': new})
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/rewards')

    @router.get('/scratch-campaigns', summary='Scratch card campaigns')
    def scratch_campaigns():
        stats = _campaign_stats()
        rows = ScratchCampaigns.query.order_by(ScratchCampaigns.campaign_id.desc()).limit(200).all()
        return ok({'campaigns': [_campaign_row(c, stats) for c in rows],
                   'categories': [{'code': k, 'label': n} for k, n in fees.FEE_CATEGORIES.items() if k != 'BENEFICIARY']})

    def _save_campaign(c, body, auth, action, status=200):
        try:
            err = _fill_campaign(c, body)
            if err:
                db.session.rollback()
                return err
            db.session.add(c)
            db.session.commit()
            audit(action, auth.user.user_id, 'SCRATCH_CAMPAIGN', c.public_id, details={'title': c.title, 'active': c.is_active})
            return ok({'campaign': _campaign_row(c, _campaign_stats())}, status)
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/scratch-campaigns')

    @router.post('/scratch-campaigns', summary='Start a scratch card campaign', status_code=201, dependencies=write)
    def add_campaign(payload: Optional[ScratchCampaignIn] = None, auth: Auth = Depends(admin)):
        return _save_campaign(ScratchCampaigns(public_id=new_public_id(), is_active=True, created_by=auth.user.user_id),
                              body_dict(payload), auth, 'SCRATCH_CAMPAIGN_ADDED', 201)

    @router.patch('/scratch-campaigns/{campaign_id}', summary='Edit a campaign, or turn it on / off', dependencies=write)
    def edit_campaign(campaign_id: str, payload: Optional[ScratchCampaignIn] = None, auth: Auth = Depends(admin)):
        c = ScratchCampaigns.query.filter_by(public_id=campaign_id[:32]).first()
        if c is None:
            return fail('Campaign not found.', 404, code='NOT_FOUND')
        body = body_dict(payload)
        if set(body) == {'is_active'} and isinstance(body['is_active'], bool):
            c.is_active = body['is_active']
            db.session.commit()
            audit('SCRATCH_CAMPAIGN_ON' if c.is_active else 'SCRATCH_CAMPAIGN_OFF', auth.user.user_id, 'SCRATCH_CAMPAIGN', c.public_id)
            return ok({'campaign': _campaign_row(c, _campaign_stats())})
        return _save_campaign(c, body, auth, 'SCRATCH_CAMPAIGN_CHANGED')

    @router.get('/customers/{user_id}/coins', summary="A customer's Kredo Coins", description='Balance, totals and the ledger, newest first. Query: page.')
    def customer_coins(user_id: str, request: Request):
        u = find_customer(user_id)
        if u is None:
            return fail('Customer not found.', 404, code='NOT_FOUND')
        from portal.routes.money.rewards import payments_for, serialize_entry

        def total(*cond):
            return int(db.session.query(func.coalesce(func.sum(RewardLedger.points), 0)).filter(RewardLedger.user_id == u.user_id, *cond).scalar() or 0)
        items, count, pages = paginate(RewardLedger.query.filter_by(user_id=u.user_id).order_by(RewardLedger.reward_id.desc()),
                                       max(int_arg(request, 'page', 1), 1), 20)
        pays = payments_for(items, u.user_id)
        return ok({'customer': {'user_id': u.public_id, 'full_name': u.full_name}, 'balance': total(),
                   'earned': total(RewardLedger.points > 0, RewardLedger.kind != 'RETURN'), 'used': -total(RewardLedger.kind.in_(('REDEEM', 'RETURN'))),
                   'taken_back': -total(RewardLedger.kind == 'CLAWBACK'), 'this_month': rewards.earned_this_month(u.user_id),
                   'total': count, 'pages': pages, 'items': [serialize_entry(r, pays) for r in items]})

    @router.post('/customers/{user_id}/points', summary='Give or take back points', status_code=201, dependencies=write)
    def adjust(user_id: str, payload: Optional[PointsAdjustIn] = None, auth: Auth = Depends(admin)):
        try:
            u = find_customer(user_id)
            if u is None:
                return fail('Customer not found.', 404, code='NOT_FOUND')
            f = Form(body_dict(payload))
            pts = f.whole('points', -100_000, 100_000)
            why = f.text('reason', 120, required=True, msg='Say why.')
            if not pts and 'points' not in f.errors:
                f.errors['points'] = 'Enter how many points to add or take back.'
            key, e = validate_idempotency_key(f.body.get('idempotency_key'))
            if e:
                f.errors['idempotency_key'] = e
            if f.errors:
                return f.response()
            rewards.lock_user(u.user_id)
            if pts < 0 and rewards.balance(u.user_id) + pts < 0 and not RewardLedger.query.filter_by(ref_key=f'ADJUST:{key}').first():
                db.session.rollback()
                return fail('The customer does not have that many points.', 409, code='NOT_ENOUGH_POINTS',
                            errors={'points': 'The customer does not have that many points.'})
            done = rewards.post(u.user_id, 'ADJUST', pts, f'ADJUST:{key}', why, expires_at=rewards._expiry() if pts > 0 else None)
            if done:
                settlement.notify(u.user_id, 'REWARD', f'ADJUST:{key}', f"{rewards.coins_label(pts)} {'added' if pts > 0 else 'taken back'}", why,
                                  '/dashboard/rewards?tab=history')
            db.session.commit()
            if done:
                audit('POINTS_ADJUSTED', auth.user.user_id, 'USER', u.public_id, details={'points': pts, 'reason': why})
            return ok({'balance': rewards.balance(u.user_id)}, 201)
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/points')

    # refunds

    @router.get('/refunds', summary='Refunds', description='Query: status (PENDING | SUCCESS | FAILED), page.')
    def refunds(request: Request):
        q = Refunds.query
        st = (request.query_params.get('status') or '').upper()
        if st in ('PENDING', 'SUCCESS', 'FAILED'):
            q = q.filter(Refunds.status == st)
        items, total, pages = paginate(q.order_by(Refunds.refund_pk.desc()), max(int_arg(request, 'page', 1), 1), 20)
        users = {u.user_id: u for u in Users.query.filter(Users.user_id.in_({r.user_id for r in items}))} if items else {}
        sums = {s: (n, a) for s, n, a in db.session.query(Refunds.status, func.count(), func.sum(Refunds.amount)).group_by(Refunds.status)}
        return ok({'refunds': [_refund_row(r, users, _staff_names([x.initiated_by for x in items])) for r in items], 'total': total, 'pages': pages,
                   'summary': {s: {'count': sums.get(s, (0, 0))[0], 'amount': money(sums.get(s, (0, 0))[1] or 0)}
                               for s in ('PENDING', 'SUCCESS', 'FAILED')}})

    @router.get('/payments/{payment_id}/refundable', summary='What can still be refunded on a payment')
    def can_refund(payment_id: str):
        p = BillPayments.query.filter(or_(BillPayments.public_id == payment_id[:40], BillPayments.receipt_number == payment_id[:40])).first()
        if p is None:
            return fail('Payment not found.', 404, code='NOT_FOUND')
        rows = Refunds.query.filter_by(bill_payment_id=p.bill_payment_id).order_by(Refunds.refund_pk).all()
        ledger = LedgerEntries.query.filter_by(txn_ref=p.receipt_number).order_by(LedgerEntries.entry_id).all()
        return ok({'refundable': money(settlement.refundable(p)), 'refunds': [settlement.serialize_refund(r) for r in rows],
                   'ledger': [{'event': e.event, 'account': e.account, 'direction': e.direction, 'amount': money(e.amount),
                               'created_at': iso(e.created_at)} for e in ledger],
                   'price': {'amount': money(p.amount), 'fee': money(p.fee), 'tax': money(p.tax), 'provider_charge': money(p.provider_charge),
                             'discount': money(p.discount), 'total': money(p.total), 'rule': p.fee_snapshot}})

    @router.post('/payments/{payment_id}/refund', summary='Refund a payment',
                 description='Full (no amount) or partial, through the gateway that collected it. Body: amount, reason.', status_code=201, dependencies=[rate_limit('10 per minute')])
    def refund(payment_id: str, payload: Optional[RefundIn] = None, auth: Auth = Depends(admin)):
        try:
            p = BillPayments.query.filter(or_(BillPayments.public_id == payment_id[:40], BillPayments.receipt_number == payment_id[:40])) \
                .with_for_update().first()
            if p is None:
                return fail('Payment not found.', 404, code='NOT_FOUND')
            left = settlement.refundable(p)
            if left <= 0:
                return fail('There is nothing left to refund on this payment.', 409, code='NOTHING_TO_REFUND')
            if Refunds.query.filter_by(bill_payment_id=p.bill_payment_id, status=RefundState.FAILED).first():
                return fail('An earlier refund on this payment failed. Retry that one, so the customer is never refunded twice.', 409,
                            code='REFUND_FAILED_EXISTS')
            f = Form(body_dict(payload))
            amount = f.number('amount', Decimal('1'), left, 2, left, msg=f'Enter an amount from ₹1 to ₹{left:,.2f}.')
            why = f.text('reason', 200, required=True, msg='Say why this payment is being refunded.')
            if f.errors:
                return f.response()
            if Refunds.query.filter(Refunds.bill_payment_id == p.bill_payment_id, Refunds.amount == amount,
                                    Refunds.created_at > utcnow() - timedelta(minutes=1)).first():
                return fail('You just refunded this amount. Wait a minute if you really mean to refund it again.', 409, code='DUPLICATE_REFUND')
            r = settlement.start_refund(p, amount, why, auth.user.user_id)
            db.session.commit()
            audit('REFUND_STARTED', auth.user.user_id, 'BILL_PAYMENT', p.public_id, status='SUCCESS' if r.status != 'FAILED' else 'FAILED',
                  details={'amount': str(amount), 'reason': why, 'refund': r.refund_id})
            if r.status == RefundState.FAILED:
                return fail(f'{gateways.for_payment(p).label} did not accept the refund: {r.error} It is listed under Refunds so you can retry it.', 502, code='REFUND_FAILED',
                            refund=settlement.serialize_refund(r))
            return ok({'refund': settlement.serialize_refund(r)}, 201)
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/refund')

    def _one_refund(refund_id, fn, action, auth):
        try:
            r = Refunds.query.filter_by(public_id=refund_id[:32]).with_for_update().first()
            if r is None:
                return fail('Refund not found.', 404, code='NOT_FOUND')
            fn(r)
            db.session.commit()
            audit(action, auth.user.user_id, 'BILL_PAYMENT', r.payment.public_id, details={'refund': r.refund_id, 'status': r.status})
            if action == 'REFUND_RETRIED' and r.status == RefundState.FAILED:
                return fail(f'It failed again: {r.error}', 502, code='REFUND_FAILED')
            return ok({'refund': settlement.serialize_refund(r)})
        except GatewayError as e:
            db.session.rollback()
            return fail(str(e), 502, code='PAYMENT_PROVIDER_ERROR')
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/refund')

    @router.post('/refunds/{refund_id}/retry', summary='Retry a failed refund', dependencies=[rate_limit('20 per minute')])
    def retry(refund_id: str, auth: Auth = Depends(admin)):
        return _one_refund(refund_id, settlement.retry_refund, 'REFUND_RETRIED', auth)

    @router.post('/refunds/{refund_id}/check', summary='Ask the gateway how a refund is going', dependencies=[rate_limit('30 per minute')])
    def check(refund_id: str, auth: Auth = Depends(admin)):
        return _one_refund(refund_id, settlement.check_refund, 'REFUND_CHECKED', auth)

    # reconciliation, webhooks, ledger, reports

    def _run_row(r, names):
        return {'id': r.public_id, 'started_at': iso(r.started_at), 'finished_at': iso(r.finished_at), 'checked': r.checked, 'updated': r.updated,
                'errors': r.errors, 'mismatches': r.mismatches or [], 'started_by': names.get(r.started_by) or ('Scheduled' if not r.started_by else None)}

    @router.get('/reconciliation', summary='Reconciliation runs', description='The last 20 runs and what needs attention now.')
    def recon():
        from portal.helpers.reconcile import mismatches
        rows = ReconciliationRuns.query.order_by(ReconciliationRuns.run_id.desc()).limit(20).all()
        names = _staff_names([r.started_by for r in rows])
        return ok({'runs': [_run_row(r, names) for r in rows], 'attention': mismatches()})

    @router.post('/reconciliation/run', summary='Reconcile now', dependencies=[rate_limit('4 per minute')])
    def recon_run(auth: Auth = Depends(admin)):
        try:
            from portal.helpers.reconcile import run
            r = run(auth.user.user_id)
            audit('RECONCILIATION_RUN', auth.user.user_id, 'RECONCILIATION', r.public_id, details={'checked': r.checked, 'updated': r.updated, 'errors': r.errors})
            return ok({'run': _run_row(r, _staff_names([r.started_by]))})
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/reconciliation')

    @router.get('/webhooks', summary='Gateway notifications received', description='Newest first. Query: status, page.')
    def webhooks(request: Request):
        q = WebhookEvents.query
        st = (request.query_params.get('status') or '').upper()
        if st:
            q = q.filter(WebhookEvents.status == st[:12])
        items, total, pages = paginate(q.order_by(WebhookEvents.webhook_event_id.desc()), max(int_arg(request, 'page', 1), 1), 25)
        return ok({'events': [{'id': e.webhook_event_id, 'provider': e.provider, 'event': e.event_type, 'order_ref': e.order_ref, 'status': e.status,
                               'deliveries': e.deliveries, 'received_at': iso(e.received_at), 'processed_at': iso(e.processed_at)} for e in items],
                   'total': total, 'pages': pages})

    @router.get('/ledger', summary='Ledger balances', description='Debits and credits per account. Query: from, to (YYYY-MM-DD).')
    def ledger(request: Request):
        q = db.session.query(LedgerEntries.account, LedgerEntries.direction, func.sum(LedgerEntries.amount), func.count()) \
            .group_by(LedgerEntries.account, LedgerEntries.direction)
        try:
            if request.query_params.get('from'):
                q = q.filter(LedgerEntries.created_at >= _midnight(date.fromisoformat(request.query_params['from'][:10])))
            if request.query_params.get('to'):
                q = q.filter(LedgerEntries.created_at < _midnight(date.fromisoformat(request.query_params['to'][:10])) + timedelta(days=1))
        except ValueError:
            return fail('Enter valid dates.', 400, code='VALIDATION_ERROR')
        acc = defaultdict(lambda: {'DEBIT': ZERO, 'CREDIT': ZERO, 'n': 0})
        for a, d, x, n in q:
            acc[a][d] += Decimal(str(x))
            acc[a]['n'] += n
        label = {'GATEWAY': 'Collected at the payment gateway (net of refunds)', 'TRANSFER_PROVIDER': 'Collected by the transfer provider',
                 'BILLER_PAYABLE': 'Owed to billers', 'BILLER_SETTLED': 'Paid to billers and banks', 'FEE_REVENUE': 'Platform fees',
                 'TAX_PAYABLE': 'Tax collected on fees', 'PROVIDER_CHARGES': 'Provider charges collected', 'PROMO_EXPENSE': 'Discounts given',
                 'REFUNDS': 'Refunded to customers'}
        debit, credit = sum((v['DEBIT'] for v in acc.values()), ZERO), sum((v['CREDIT'] for v in acc.values()), ZERO)
        return ok({'accounts': [{'account': a, 'label': label.get(a, a), 'debit': money(v['DEBIT']), 'credit': money(v['CREDIT']),
                                 'balance': money(abs(v['DEBIT'] - v['CREDIT'])), 'side': 'DEBIT' if v['DEBIT'] > v['CREDIT'] else 'CREDIT', 'entries': v['n']}
                                for a, v in sorted(acc.items())],
                   'total_debit': money(debit), 'total_credit': money(credit), 'balanced': abs(debit - credit) < Decimal('0.005')})

    @router.get('/reports/revenue', summary='Fee revenue', description='Today, this week, this month, a daily series, by category and by method. Query: days (7 | 30 | 90).')
    def revenue(request: Request):
        days = int_arg(request, 'days', 30)
        return ok(_revenue(days if days in (7, 30, 90) else 30))

    # catalogue

    @router.get('/catalogue', summary='Bill types and billers', description='Query: category (its billers), q.')
    def catalogue(request: Request):
        from portal.providers.bill_pay import registry
        counts = defaultdict(lambda: [0, 0, 0])
        for c, active, mapped, n in db.session.query(Billers.category_code, Billers.is_active, Billers.provider_biller_id.isnot(None), func.count()) \
                .group_by(Billers.category_code, Billers.is_active, Billers.provider_biller_id.isnot(None)):
            counts[c][0] += n
            counts[c][1] += n if active else 0
            counts[c][2] += n if mapped else 0
        rows = {r.code: r for r in BillCategories.query.all()}
        out = {'categories': [{'code': c['code'], 'name': c['name'], 'emoji': c['emoji'], 'group': c['group'],
                               'is_active': bool(rows[c['code']].is_active) if c['code'] in rows else False,
                               'provider': registry.get_provider(c['code']) is not None, 'fee_category': fees.FEE_CATEGORIES[fees.fee_category(c['code'])],
                               'billers': counts[c['code']][0], 'billers_active': counts[c['code']][1], 'billers_mapped': counts[c['code']][2]}
                              for c in CATEGORIES]}
        code = (request.query_params.get('category') or '').upper()
        if code in CATEGORY_BY_CODE:
            q = Billers.query.filter_by(category_code=code)
            text = (request.query_params.get('q') or '').strip()[:60].lower()
            if text:
                q = q.filter(func.lower(Billers.name).like(f'%{text}%'))
            out['billers'] = [{'code': b.code, 'name': b.name, 'state': b.state, 'is_active': b.is_active, 'provider_biller_id': b.provider_biller_id}
                              for b in q.order_by(Billers.name).limit(300)]
        return ok(out)

    @router.patch('/catalogue/categories/{code}', summary='Turn a bill type on or off', dependencies=write)
    def toggle_category(code: str, payload: Optional[ToggleIn] = None, auth: Auth = Depends(admin)):
        r = BillCategories.query.filter_by(code=code.upper()[:30]).first()
        on = body_dict(payload).get('is_active')
        if r is None or not isinstance(on, bool):
            return fail('Bill type not found.', 404, code='NOT_FOUND') if r is None else fail('Use true or false.', 400, code='VALIDATION_ERROR')
        r.is_active = on
        set_switch('categories', r.code, on)
        db.session.commit()
        audit('BILL_TYPE_ON' if on else 'BILL_TYPE_OFF', auth.user.user_id, 'BILL_CATEGORY', r.code)
        return ok({'code': r.code, 'is_active': on})

    @router.patch('/catalogue/billers/{code}', summary='Turn a biller on or off, or map it to the provider', dependencies=write)
    def toggle_biller(code: str, payload: Optional[ToggleIn] = None, auth: Auth = Depends(admin)):
        b = Billers.query.filter_by(code=code[:60]).first()
        if b is None:
            return fail('Biller not found.', 404, code='NOT_FOUND')
        body = body_dict(payload)
        if isinstance(body.get('is_active'), bool):
            b.is_active = body['is_active']
            set_switch('billers', b.code, b.is_active)
        if 'provider_biller_id' in body:
            b.provider_biller_id = clean_text(body['provider_biller_id'])[:80] or None
        db.session.commit()
        audit('BILLER_CHANGED', auth.user.user_id, 'BILLER', b.code, details={'active': b.is_active, 'mapped': bool(b.provider_biller_id)})
        return ok({'code': b.code, 'is_active': b.is_active, 'provider_biller_id': b.provider_biller_id})

    # notices and integrations

    @router.get('/broadcasts', summary='Notices sent to customers')
    def broadcasts():
        rows = Broadcasts.query.order_by(Broadcasts.broadcast_id.desc()).limit(50).all()
        names = _staff_names([b.created_by for b in rows])
        base = Users.query.filter(Users.role == UserRole.USER, Users.status == UserStatus.ACTIVE)
        return ok({'broadcasts': [{'id': b.public_id, 'title': b.title, 'body': b.body, 'path': b.path, 'audience': b.audience,
                                   'recipients': b.recipients, 'sent_by': names.get(b.created_by), 'sent_at': iso(b.created_at)} for b in rows],
                   'audiences': {'ALL': base.count(), 'ONBOARDED': base.filter(Users.onboarded_at.isnot(None)).count()}})

    @router.post('/broadcasts', summary='Send a notice', description='Appears under the bell in the app; no email or SMS.', status_code=201,
                 dependencies=[rate_limit('5 per minute')])
    def broadcast(payload: Optional[BroadcastIn] = None, auth: Auth = Depends(admin)):
        try:
            body = body_dict(payload)
            f = Form(body)
            title, text = f.text('title', 120, True, 'Enter a title.'), f.text('body', 400, True, 'Enter a message.')
            path = f.text('path', 160)
            if path and not re.fullmatch(r'/dashboard[/\w?=&.-]*', path):
                f.errors['path'] = 'Start with /dashboard'
            audience = f.choice('audience', ('ALL', 'ONBOARDED'), 'ALL')
            if f.errors:
                return f.response()
            q = db.session.query(Users.user_id).filter(Users.role == UserRole.USER, Users.status == UserStatus.ACTIVE)
            if audience == 'ONBOARDED':
                q = q.filter(Users.onboarded_at.isnot(None))
            b = Broadcasts(public_id=new_public_id(), title=title, body=text, path=path, audience=audience, created_by=auth.user.user_id)
            db.session.add(b)
            db.session.flush()
            from portal.models.platform import AppNotifications
            ids = [x for (x,) in q]
            db.session.add_all([AppNotifications(user_id=i, kind='NOTICE', ref_key=f'NOTICE:{b.public_id}', title=title, body=text, path=path)
                                for i in ids])
            b.recipients = len(ids)
            db.session.commit()
            audit('NOTICE_SENT', auth.user.user_id, 'BROADCAST', b.public_id, details={'title': title, 'recipients': len(ids)})
            return ok({'recipients': len(ids)}, 201)
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/broadcast')

    @router.get('/integrations', summary='Integration status')
    def integrations():
        from portal.integrations import catalogue as rows
        return ok({'integrations': rows()})
