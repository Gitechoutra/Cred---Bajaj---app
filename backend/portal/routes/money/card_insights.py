"""One card's details and insights: what is owed and the credit used (from the bill and limit the customer
entered), and what was paid with the card through Kredo, month by month and by category.

Every figure comes from the customer's own records and the same list of transactions, so the chart, the
month total, the change and the category split always agree. Kredo has no feed of the card's statement
lines, so spending elsewhere is not included and the page says so.
"""

import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from fastapi import Depends, Request

from portal.helpers.auth import Auth, auth_required
from portal.helpers.dates import IST, add_months, today_ist
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.transactions import collect
from portal.models.linked_cards import LinkedCards, LinkedCardStatus
from portal.routes.cards.routes import serialize_card

from . import logger, router

SPENT = ('SUCCESSFUL',)          # money that left the card and reached the payee
MONTHS = 6
MONTH_RE = re.compile(r'^\d{4}-(0[1-9]|1[0-2])$')
ZERO = Decimal('0')


def _month_of(x):
    d = (x['_at'] + IST).date()
    return date(d.year, d.month, 1)


def _pct(part, whole):
    return round(float(part / whole * 100), 1) if whole else None


def insights_for(user_id, card, month):
    """The insights payload for one card and the month asked for (the first day of that month)."""
    first = add_months(month, -(MONTHS - 1))
    last_day = add_months(month, 1) - timedelta(days=1)
    rows = collect(user_id, kinds=['BILL', 'TRANSFER'], start=first, end=last_day, card_id=card.card_id)
    spent = [x for x in rows if x['status'] in SPENT]

    by_month = defaultdict(lambda: ZERO)
    for x in spent:
        by_month[_month_of(x)] += Decimal(x['total'] or 0)
    months = [add_months(first, i) for i in range(MONTHS)]
    series = [{'month': m.strftime('%Y-%m'), 'label': m.strftime('%b'), 'total': f'{by_month[m]:.2f}', 'current': m == month} for m in months]

    this, prev = by_month[month], by_month[add_months(month, -1)]
    change = None if not prev else round(float((this - prev) / prev * 100), 1)

    cats = defaultdict(lambda: {'total': ZERO, 'count': 0})
    for x in spent:
        if _month_of(x) == month:
            c = cats[(x['category'], x['category_name'], x.get('emoji'))]
            c['total'] += Decimal(x['total'] or 0)
            c['count'] += 1
    categories = sorted(({'code': k[0], 'name': k[1], 'emoji': k[2], 'total': f"{v['total']:.2f}", 'count': v['count'],
                          'percent': _pct(v['total'], this)} for k, v in cats.items()), key=lambda c: Decimal(c['total']), reverse=True)
    return {
        'card': serialize_card(card),
        'month': month.strftime('%Y-%m'),
        'months': series,
        'spent': f'{this:.2f}', 'previous': f'{prev:.2f}', 'change_percent': change,
        'payments': sum(1 for x in spent if _month_of(x) == month),
        'categories': categories,
        'source': 'Payments made with this card through Kredo. Spending elsewhere on the card is not included.',
    }


@router.get('/cards/{card_id}/insights', summary='One card: details and insights',
            description='Bill, limit and credit used, plus six months of payments made with this card through Kredo. Query: month (YYYY-MM).')
def card_insights(card_id: str, request: Request, auth: Auth = Depends(auth_required)):
    try:
        card = LinkedCards.query.filter_by(public_id=card_id[:32], user_id=auth.user.user_id, status=LinkedCardStatus.LINKED).first()
        if not card:
            return fail('Card not found.', 404, code='NOT_FOUND')
        today = today_ist()
        current = date(today.year, today.month, 1)
        raw = (request.query_params.get('month') or '').strip()
        if raw and not MONTH_RE.match(raw):
            return fail('Choose a month as YYYY-MM.', 400, code='VALIDATION_ERROR')
        month = date(int(raw[:4]), int(raw[5:7]), 1) if raw else current
        if month > current or month < add_months(current, -23):
            return fail('Choose a month in the last two years.', 400, code='VALIDATION_ERROR')
        return ok(insights_for(auth.user.user_id, card, month))
    except Exception:
        return server_error(logger, 'card insights')
