"""Home totals, spending insights and the credit scores a customer records.

Every figure comes from the customer's own records. What is not known is None, never a guess.
"""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import Depends
from sqlalchemy import func

from portal import db
from portal.helpers import coin_store, rewards
from portal.helpers.auth import Auth, auth_required
from portal.helpers.card_bills import current_bill
from portal.helpers.dates import IST, add_months, today_ist
from portal.helpers.reminders import due_items
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.transactions import collect
from portal.helpers.validators import money
from portal.models.bill_pay import BillPayments, FulfilmentStatus, PaymentStatus
from portal.models.card_bills import CardBills, CardBillStatus
from portal.models.linked_cards import LinkedCards, LinkedCardStatus
from portal.models.platform import AppNotifications, CreditScores, Refunds, RefundState
from portal.models.tracked_loans import TrackedLoans, TrackedLoanStatus
from portal.ratelimit import rate_limit
from portal.schemas import CreditScoreIn, body_dict

from . import logger, router

ZERO = Decimal('0')
BUREAUS = ('CIBIL', 'EXPERIAN', 'EQUIFAX', 'CRIF')
HIGH_UTILIZATION = 30


def _cards(user):
    from portal.routes.cards.routes import card_outstanding
    rows = LinkedCards.query.filter_by(user_id=user.user_id, status=LinkedCardStatus.LINKED).all()
    return [(c, card_outstanding(current_bill(c)), Decimal(c.credit_limit) if c.credit_limit else None) for c in rows]


def _card_totals(cards):
    owed = [o for _, o, _ in cards if o is not None]
    both = [(o, lim) for _, o, lim in cards if o is not None and lim is not None]
    limit = sum((lim for _, lim in both), ZERO)
    used = sum((o for o, _ in both), ZERO)
    return {'count': len(cards), 'outstanding': money(sum(owed, ZERO)) if owed else None,
            'without_bill': sum(1 for _, o, _ in cards if o is None),
            'without_limit': sum(1 for *_, lim in cards if lim is None),
            'credit_limit': money(sum((lim for *_, lim in cards if lim is not None), ZERO)) if any(x[2] for x in cards) else None,
            'available_credit': money(sum((max(ZERO, lim - o) for o, lim in both), ZERO)) if both else None,
            'utilization': round(float(used / limit * 100), 1) if limit else None}


def _loans(user):
    from portal.routes.tracked.routes import serialize_loan
    return [serialize_loan(x) for x in TrackedLoans.query.filter(TrackedLoans.user_id == user.user_id,
                                                                 TrackedLoans.status != TrackedLoanStatus.CLOSED)]


def _dues(user, today):
    out = [{'type': i['type'], 'title': i['title'], 'kind': i['kind'], 'due_date': i['due'].isoformat(), 'days_left': (i['due'] - today).days,
            'amount': money(i['amount']) if i['amount'] else None, 'path': i['path']}
           for i in due_items(user, today, everything=True) if not (i['type'] == 'CARD_BILL' and not i['amount'])]
    return sorted(out, key=lambda d: d['due_date'])


def _spend(txns):
    """Money that really left: payments through Kredo that went through, less anything refunded."""
    rows = [x for x in txns if x['kind'] in ('BILL', 'TRANSFER') and x['status'] in ('SUCCESSFUL', 'PARTIALLY_REFUNDED', 'REFUND_INITIATED')]
    back = [x['transaction_id'] for x in rows if x['status'] != 'SUCCESSFUL']
    if not back:
        return rows
    refunded = dict(db.session.query(BillPayments.receipt_number, func.sum(Refunds.amount))
                    .join(Refunds, Refunds.bill_payment_id == BillPayments.bill_payment_id)
                    .filter(BillPayments.receipt_number.in_(back), Refunds.status.in_((RefundState.PENDING, RefundState.SUCCESS)))
                    .group_by(BillPayments.receipt_number).all())
    rows = [{**x, 'total': Decimal(x['total']) - Decimal(str(refunded.get(x['transaction_id'], 0)))} for x in rows]
    return [x for x in rows if x['total'] > 0]


def _total(rows):
    return sum((Decimal(x['total']) for x in rows), ZERO)


def _latest_score(user):
    s = CreditScores.query.filter_by(user_id=user.user_id).order_by(CreditScores.checked_on.desc(), CreditScores.score_id.desc()).first()
    return _score(s) if s else None


@router.get('/dashboard', summary='Home totals', description='Cards, dues, loans, spending, rewards and unread notifications.')
def dashboard(auth: Auth = Depends(auth_required)):
    try:
        user, today = auth.user, today_ist()
        month = today.replace(day=1)
        prev = add_months(month, -1)
        spend = _spend(collect(user.user_id, ['BILL', 'TRANSFER'], start=prev))
        loans = _loans(user)
        dues = _dues(user, today)
        s = rewards.settings()
        bal = rewards.balance(user.user_id)
        return ok({
            'cards': _card_totals(_cards(user)),
            'dues': [d for d in dues if d['days_left'] <= 45][:8], 'dues_total': len([d for d in dues if d['days_left'] <= 45]),
            'overdue': sum(1 for d in dues if d['days_left'] < 0), 'next_due': dues[0] if dues else None,
            'loans': {'count': len(loans), 'outstanding': money(sum((Decimal(x['outstanding_principal']) for x in loans), ZERO)) if loans else None,
                      'monthly_emi': money(sum((Decimal(x['emi_amount']) for x in loans), ZERO)) if loans else None,
                      'overdue': sum(1 for x in loans if x['overdue_count'])},
            'spend': {'month': money(_total([x for x in spend if (x['_at'] + IST).date() >= month])),
                      'previous': money(_total([x for x in spend if (x['_at'] + IST).date() < month]))},
            'rewards': {'points': bal, 'worth': money(max(0, bal) * Decimal(str(s['point_value_inr']))), 'enabled': bool(s['enabled']),
                        'offers': len(coin_store.visible_offers(user.user_id)), 'this_month': rewards.earned_this_month(user.user_id)},
            'credit_score': _latest_score(user),
            'unread': AppNotifications.query.filter_by(user_id=user.user_id, read_at=None).count(),
        })
    except Exception:
        return server_error(logger, 'dashboard')


# ── insights ────────────────────────────────────────────────────────────────

@router.get('/insights', summary='Insights', description='Six months of spending, card utilization, bill punctuality, obligations, alerts and suggestions.')
def insights(auth: Auth = Depends(auth_required)):
    try:
        user, today = auth.user, today_ist()
        first = add_months(today.replace(day=1), -5)
        months = [add_months(first, i) for i in range(6)]
        rows = _spend(collect(user.user_id, ['BILL', 'TRANSFER'], start=first))
        by_month, by_cat, cat_month = defaultdict(lambda: ZERO), defaultdict(lambda: [ZERO, 0, '']), defaultdict(lambda: ZERO)
        fees = ZERO
        for x in rows:
            m = (x['_at'] + IST).date().replace(day=1)
            total = Decimal(x['total'])
            by_month[m] += total
            c = by_cat[(x['category'], x['category_name'])]
            c[0], c[1], c[2] = c[0] + total, c[1] + 1, x['emoji']
            cat_month[(x['category_name'], m)] += total
            fees += Decimal(x['fee'] or 0) + Decimal(x['tax'] or 0) + Decimal(x['provider_charge'] or 0) - Decimal(x['discount'] or 0)

        cards = _cards(user)
        bills = CardBills.query.filter_by(user_id=user.user_id, status=CardBillStatus.PAID).all()
        paid = [b for b in bills if b.paid_at]
        on_time = sum(1 for b in paid if (b.paid_at + IST).date() <= b.due_date)
        dues = _dues(user, today)
        upcoming = [d for d in dues if d['days_left'] <= 30]
        loans = _loans(user)

        alerts = []
        for d in (d for d in dues if d['days_left'] < 0):
            alerts.append({'kind': 'OVERDUE', 'tone': 'danger', 'title': f"{d['title']} is overdue",
                           'text': f"It was due on {date.fromisoformat(d['due_date']):%d %b}.", 'path': d['path']})
        for c, o, lim in cards:
            if o is not None and lim and o / lim * 100 > HIGH_UTILIZATION:
                alerts.append({'kind': 'UTILIZATION', 'tone': 'warning', 'title': f'{c.nickname or c.provider.short_name or c.provider.name} •••• {c.last4} is {o / lim * 100:.0f}% used',
                               'text': f'Lenders usually prefer under {HIGH_UTILIZATION}%. Paying before the statement date lowers it.', 'path': '/dashboard/cards'})
        for a, b in _duplicates(user.user_id):
            alerts.append({'kind': 'DUPLICATE', 'tone': 'warning', 'title': f'Possible duplicate: {b.biller_name}',
                           'text': f'₹{Decimal(b.amount):,.2f} was paid for the same account on {a.created_at + IST:%d %b} and {b.created_at + IST:%d %b}.',
                           'path': f'/dashboard/bill-pay/payments/{b.public_id}'})
        this = today.replace(day=1)
        for (name, m), amt in list(cat_month.items()):
            if m != this:
                continue
            past = [cat_month.get((name, add_months(this, -i)), ZERO) for i in (1, 2, 3)]
            past = [p for p in past if p > 0]
            if len(past) >= 2 and amt > sum(past) / len(past) * Decimal('1.5'):
                alerts.append({'kind': 'SPIKE', 'tone': 'info', 'title': f'{name} is higher than usual',
                               'text': f'₹{amt:,.0f} this month; you usually spend about ₹{sum(past) / len(past):,.0f}.', 'path': '/dashboard/history'})

        tips = []
        if any(lim is None for *_, lim in cards):
            tips.append({'title': 'Add your credit limits', 'text': 'Kredo can then show your available credit and utilization.', 'path': '/dashboard/cards'})
        if any(o is None for _, o, _ in cards):
            tips.append({'title': 'Add your card bills', 'text': 'Enter the total and due date from your statement to get reminders.', 'path': '/dashboard/cards'})
        if not user.reminders_enabled:
            tips.append({'title': 'Turn on due-date reminders', 'text': 'Get an email before a bill or EMI is due.', 'path': '/dashboard/settings'})
        if sum(1 for x in loans if x['overdue_count']):
            tips.append({'title': 'Mark paid EMIs', 'text': 'A loan shows an overdue EMI. Pay it, or record it if you already have.', 'path': '/dashboard/loans'})
        if not CreditScores.query.filter_by(user_id=user.user_id).first():
            tips.append({'title': 'Record your credit score', 'text': 'Check it free with a credit bureau once a year, and note it here to see the trend.', 'path': '/dashboard/insights'})

        return ok({
            'months': [{'month': m.isoformat()[:7], 'label': f'{m:%b}', 'total': money(by_month[m])} for m in months],
            'categories': [{'code': k[0], 'name': k[1], 'emoji': v[2], 'total': money(v[0]), 'count': v[1]}
                           for k, v in sorted(by_cat.items(), key=lambda kv: kv[1][0], reverse=True)],
            'total': money(_total(rows)), 'payments': len(rows), 'charges_paid': money(fees),
            'cards': {**_card_totals(cards), 'items': [
                {'card_id': c.public_id, 'name': c.nickname or c.provider.short_name or c.provider.name, 'last4': c.last4,
                 'outstanding': money(o), 'credit_limit': money(lim),
                 'utilization': round(float(o / lim * 100), 1) if o is not None and lim else None} for c, o, lim in cards]},
            'punctuality': {'paid': len(paid), 'on_time': on_time, 'percent': round(on_time / len(paid) * 100) if paid else None},
            'obligations': {'items': upcoming, 'total': money(sum((Decimal(d['amount']) for d in upcoming if d['amount']), ZERO)),
                            'unknown': sum(1 for d in upcoming if not d['amount'])},
            'alerts': alerts, 'tips': tips, 'credit_score': _latest_score(user),
        })
    except Exception:
        return server_error(logger, 'insights')


def _duplicates(user_id):
    """Pairs of successful payments for the same account and amount within 3 days (last 90 days)."""
    B = BillPayments
    rows = (B.query.filter(B.user_id == user_id, B.status == PaymentStatus.SUCCESS, B.fulfilment_status == FulfilmentStatus.SUCCESS,
                           B.created_at >= utc_days_ago(90)).order_by(B.created_at).all())
    seen, out = {}, []
    for p in rows:
        key = (p.category_code, p.account_hash, p.amount)
        if key in seen and p.created_at - seen[key].created_at <= timedelta(days=3):
            out.append((seen[key], p))
        seen[key] = p
    return out


def utc_days_ago(n):
    from portal.models.base import utcnow
    return utcnow() - timedelta(days=n)


# ── credit scores (manual) ──────────────────────────────────────────────────

def _score(s):
    return {'id': s.public_id, 'score': s.score, 'bureau': s.bureau, 'checked_on': s.checked_on.isoformat(), 'source': s.source, 'verified': False}


@router.get('/credit-scores', summary='My recorded credit scores', description='Typed in by the customer; never fetched or estimated.')
def scores(auth: Auth = Depends(auth_required)):
    rows = CreditScores.query.filter_by(user_id=auth.user.user_id).order_by(CreditScores.checked_on.desc(), CreditScores.score_id.desc()).limit(60)
    return ok({'scores': [_score(s) for s in rows]})


@router.post('/credit-scores', summary='Record a credit score', status_code=201, dependencies=[rate_limit('20 per minute')])
def add_score(payload: Optional[CreditScoreIn] = None, auth: Auth = Depends(auth_required)):
    try:
        body, errors = body_dict(payload), {}
        raw = str(body.get('score') or '').strip()
        score = int(raw) if raw.isascii() and raw.isdigit() and len(raw) <= 4 else 0
        if not 300 <= score <= 900:
            errors['score'] = 'Enter a score between 300 and 900.'
        bureau = str(body.get('bureau') or '').upper()
        if bureau not in BUREAUS:
            errors['bureau'] = 'Choose the credit bureau.'
        try:
            on = date.fromisoformat(str(body.get('checked_on') or '')[:10])
            if on > today_ist() or on < date(2000, 1, 1):
                raise ValueError
        except ValueError:
            errors['checked_on'] = 'Enter the date on the report (not in the future).'
        if errors:
            return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)
        if CreditScores.query.filter_by(user_id=auth.user.user_id).count() >= 200:
            return fail('You have recorded the maximum number of scores. Delete an old one first.', 409, code='LIMIT_REACHED')
        s = CreditScores(user_id=auth.user.user_id, score=score, bureau=bureau, checked_on=on)
        db.session.add(s)
        db.session.commit()
        return ok({'score': _score(s)}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'credit-scores')


@router.delete('/credit-scores/{score_id}', summary='Delete a recorded score')
def delete_score(score_id: str, auth: Auth = Depends(auth_required)):
    n = CreditScores.query.filter_by(public_id=score_id[:32], user_id=auth.user.user_id).delete(synchronize_session=False)
    db.session.commit()
    return ok({'message': 'Deleted.'}) if n else fail('Not found.', 404, code='NOT_FOUND')
