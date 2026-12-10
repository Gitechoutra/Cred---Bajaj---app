"""The fee engine: one place that decides what Kredo charges.

    quote(...)  →  Quote(amount, fee, provider_charge, tax, discount, total, snapshot)

Rules are rows in fee_rules, managed by the Admin. The most specific active rule wins: one bill type
before a whole category, a category before ALL, a payment method before ANY, then the newest. When no
rule matches, the fee set in .env applies (BILL_PAYMENT_FEE_INR / CARD_TRANSFER_FEE_PERCENT).

The result is stored on the transaction (fee_snapshot), so a later rule change never alters it.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from portal.helpers.bill_catalogue import CATEGORY_BY_CODE
from portal.helpers.validators import money
from portal.models.base import iso, utcnow
from portal.models.platform import FeeBenchmarks, FeeRules
from portal.settings import config

CENT = Decimal('0.01')
ZERO = Decimal('0.00')
HUNDRED = Decimal(100)

FEE_CATEGORIES = {
    'CARD_BILL': 'Credit card bills', 'UTILITY': 'Utility bills', 'RECHARGE': 'Recharges and TV', 'RENT': 'Rent and maintenance',
    'EDUCATION': 'Education fees', 'LOAN': 'Loan EMIs', 'BENEFICIARY': 'Card to bank transfers', 'OTHER': 'Other payments',
}
ALL = 'ALL'
METHODS = ('ANY', 'CREDIT_CARD')
KINDS = ('PERCENT', 'FLAT', 'SLAB')
SAMPLE_AMOUNTS = [Decimal(x) for x in (100, 500, 1000, 5000, 10000, 25000, 50000, 100000)]

_BY_CODE = {'CREDIT_CARD': 'CARD_BILL', 'LOAN_REPAYMENT': 'LOAN', 'RENT': 'RENT', 'MAINTENANCE': 'RENT'}
_BY_GROUP = {'UTILITIES': 'UTILITY', 'TELECOM': 'RECHARGE', 'ENTERTAINMENT': 'RECHARGE', 'EDUCATION': 'EDUCATION'}


def fee_category(bill_code):
    """Fee category of a bill type (CARD_TRANSFER → BENEFICIARY)."""
    if bill_code == 'CARD_TRANSFER':
        return 'BENEFICIARY'
    return _BY_CODE.get(bill_code) or _BY_GROUP.get(CATEGORY_BY_CODE.get(bill_code, {}).get('group'), 'OTHER')


def _d(v):
    return Decimal(str(v)) if v not in (None, '') else ZERO


def _q(v):
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Quote:
    amount: Decimal
    fee: Decimal = ZERO
    provider_charge: Decimal = ZERO
    tax: Decimal = ZERO
    tax_percent: Decimal = ZERO
    discount: Decimal = ZERO
    snapshot: dict = field(default_factory=dict)

    @property
    def charges(self):
        """What a discount may reduce: Kredo's own fee and the tax on it (never the bill or the provider's charge)."""
        return self.fee + self.tax

    @property
    def total(self):
        return self.amount + self.fee + self.provider_charge + self.tax - self.discount

    def with_discount(self, discount):
        self.discount = _q(min(max(discount, ZERO), self.charges))
        return self

    def payload(self):
        return {'amount': money(self.amount), 'fee': money(self.fee), 'provider_charge': money(self.provider_charge),
                'tax': money(self.tax), 'tax_percent': str(self.tax_percent.normalize() + 0) if self.tax_percent else '0',
                'discount': money(self.discount), 'total': money(self.total)}


# ── rules ───────────────────────────────────────────────────────────────────

def find_rule(bill_code, method='CREDIT_CARD', at: datetime = None):
    at = at or utcnow()
    cat = fee_category(bill_code)
    rows = (FeeRules.query.filter(FeeRules.is_active.is_(True), FeeRules.fee_category.in_([cat, ALL]),
                                  FeeRules.effective_from <= at).all())
    best, best_rank = None, None
    for r in rows:
        if (r.effective_to and r.effective_to <= at) or r.payment_method not in ('ANY', method) \
                or (r.bill_category and r.bill_category != bill_code):
            continue
        rank = (bool(r.bill_category), r.fee_category != ALL, r.payment_method != 'ANY', r.effective_from, r.fee_rule_id)
        if best_rank is None or rank > best_rank:
            best, best_rank = r, rank
    return best


def rule_fee(rule, amount):
    """Kredo's fee under `rule` (no tax)."""
    if rule.exempt_upto is not None and amount <= _d(rule.exempt_upto):
        return ZERO
    percent, flat = _d(rule.percent), _d(rule.flat)
    if rule.kind == 'FLAT':
        fee = flat
    elif rule.kind == 'SLAB':
        slab = next((s for s in (rule.slabs or []) if s.get('upto') in (None, '') or amount <= _d(s['upto'])), None)
        fee = (amount * _d(slab.get('percent')) / HUNDRED + _d(slab.get('flat'))) if slab else ZERO
    else:
        fee = amount * percent / HUNDRED + flat
    if rule.min_fee is not None:
        fee = max(fee, _d(rule.min_fee))
    if rule.max_fee is not None:
        fee = min(fee, _d(rule.max_fee))
    return _q(max(fee, ZERO))


def quote(bill_code, amount, method='CREDIT_CARD', at=None):
    amount = _q(Decimal(amount))
    rule = find_rule(bill_code, method, at)
    if rule is None:
        if bill_code == 'CARD_TRANSFER':
            pct = _d(config.get('CARD_TRANSFER_FEE_PERCENT') or '0')
            fee = _q(amount * pct / HUNDRED) if pct > 0 else ZERO
        else:
            fee = _q(_d(config.get('BILL_PAYMENT_FEE_INR') or '0'))
        return Quote(amount, fee=fee, snapshot={'rule': None, 'source': 'DEFAULT', 'category': fee_category(bill_code)})
    fee = rule_fee(rule, amount)
    taxp = _d(rule.tax_percent)
    charge = _q(amount * _d(rule.provider_percent) / HUNDRED)
    return Quote(amount, fee=fee, provider_charge=charge, tax=_q(fee * taxp / HUNDRED), tax_percent=taxp,
                 snapshot={'rule': rule.public_id, 'source': 'RULE', 'name': rule.name, 'category': fee_category(bill_code),
                           'kind': rule.kind, 'percent': str(rule.percent), 'flat': str(rule.flat), 'slabs': rule.slabs,
                           'min_fee': money(rule.min_fee), 'max_fee': money(rule.max_fee), 'tax_percent': str(rule.tax_percent),
                           'provider_percent': str(rule.provider_percent), 'effective_from': iso(rule.effective_from)})


def describe(rule):
    """Short human description of a rule, e.g. "1.5% (min ₹5, max ₹100) + 18% GST"."""
    def n(v):
        return f'{Decimal(v):f}'.rstrip('0').rstrip('.') if '.' in f'{Decimal(v):f}' else f'{Decimal(v):f}'
    if rule.kind == 'SLAB':
        head = f"{len(rule.slabs or [])} amount slabs"
    else:
        bits = [f'{n(rule.percent)}%'] if rule.kind == 'PERCENT' else []
        if _d(rule.flat) > 0 or rule.kind == 'FLAT':
            bits.append(f'₹{n(rule.flat)}')
        head = ' + '.join(bits)
    limits = [f'min ₹{n(rule.min_fee)}' if rule.min_fee is not None else None,
              f'max ₹{n(rule.max_fee)}' if rule.max_fee is not None else None]
    limits = [x for x in limits if x]
    out = head + (f" ({', '.join(limits)})" if limits else '')
    if rule.exempt_upto is not None:
        out += f', free up to ₹{n(rule.exempt_upto)}'
    if _d(rule.tax_percent):
        out += f' + {n(rule.tax_percent)}% tax'
    return out


# ── benchmark comparison ────────────────────────────────────────────────────

def benchmark_for(category):
    return (FeeBenchmarks.query.filter_by(fee_category=category, is_active=True)
            .order_by(FeeBenchmarks.verified_on.desc(), FeeBenchmarks.benchmark_id.desc()).first())


def benchmark_fee(b, amount):
    return _q(amount * _d(b.percent) / HUNDRED + _d(b.flat))


def not_below(rule):
    """Sample amounts at which `rule` is not cheaper than the verified benchmark: [{amount, fee, benchmark}].
    Empty when there is no benchmark, or Kredo is cheaper everywhere."""
    cats = list(FEE_CATEGORIES) if rule.fee_category == ALL else [rule.fee_category]
    out = []
    for c in cats:
        b = benchmark_for(c)
        if b is None:
            continue
        for a in SAMPLE_AMOUNTS:
            fee, bench = rule_fee(rule, a), benchmark_fee(b, a)
            if fee >= bench:
                out.append({'category': c, 'amount': money(a), 'fee': money(fee), 'benchmark': money(bench)})
    return out


def comparison(amount=Decimal('10000')):
    """Every fee category: benchmark, Kredo's fee, the difference, for one amount."""
    rows = []
    sample = {'CARD_BILL': 'CREDIT_CARD', 'UTILITY': 'ELECTRICITY', 'RECHARGE': 'MOBILE_PREPAID', 'RENT': 'RENT',
              'EDUCATION': 'SCHOOL_FEES', 'LOAN': 'LOAN_REPAYMENT', 'BENEFICIARY': 'CARD_TRANSFER', 'OTHER': 'DONATION'}
    for c, label in FEE_CATEGORIES.items():
        q = quote(sample[c], amount)
        rule = find_rule(sample[c])
        b = benchmark_for(c)
        bench = benchmark_fee(b, amount) if b else None
        rows.append({
            'category': c, 'label': label, 'amount': money(amount), 'kredo_fee': money(q.fee), 'tax': money(q.tax),
            'kredo_rule': describe(rule) if rule else ('Default (.env)' if q.fee else 'Free'),
            'effective_from': iso(rule.effective_from) if rule else None,
            'benchmark': None if b is None else {
                'id': b.public_id, 'competitor': b.competitor, 'percent': str(b.percent), 'flat': money(b.flat),
                'fee': money(bench), 'source': b.source, 'verified_on': b.verified_on.isoformat(), 'note': b.note},
            'difference': money(bench - q.fee) if bench is not None else None,
            'below': None if bench is None else q.fee < bench,
        })
    return rows
