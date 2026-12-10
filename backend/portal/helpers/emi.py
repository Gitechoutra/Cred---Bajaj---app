"""EMI and amortisation maths for tracked loans (reducing-balance method, as Indian banks
and NBFCs use). Pure functions on Decimal — no database access — so they are unit-tested.

    EMI = P · r · (1 + r)^n / ((1 + r)^n − 1)      r = annual rate / 12 / 100
    EMI = P / n                                      when the rate is 0 (no-cost EMI)

The EMI is rounded up to the whole rupee (lenders round it); the last instalment is
smaller and closes the loan exactly. Each month's interest is charged on the opening
balance; the rest of the EMI repays principal.

Part-prepayments reduce the principal before the next instalment due after the payment
date and keep the EMI unchanged, so the tenure shortens (the default at most lenders).
"""

import calendar
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

TWO = Decimal('0.01')
ZERO = Decimal('0')
MAX_INSTALMENTS = 600          # hard stop for the schedule loop (50 years)
IST = timedelta(hours=5, minutes=30)


def today_ist():
    """Today's date in India — due dates are Indian calendar dates."""
    return (datetime.now(timezone.utc) + IST).date()


def d2(x):
    return Decimal(x).quantize(TWO, rounding=ROUND_HALF_UP)


def monthly_rate(annual_rate):
    return Decimal(annual_rate) / Decimal(1200)


def add_months(start: date, months: int) -> date:
    """start + months, keeping the day of month (clamped to the month's last day:
    31 Jan + 1 month = 28/29 Feb)."""
    m = start.month - 1 + months
    y, m = start.year + m // 12, m % 12 + 1
    return date(y, m, min(start.day, calendar.monthrange(y, m)[1]))


def calc_emi(principal, annual_rate, tenure_months) -> Decimal:
    """Monthly EMI, rounded up to the rupee."""
    p, n, r = Decimal(principal), int(tenure_months), monthly_rate(annual_rate)
    if n <= 0 or p <= 0:
        return ZERO
    if r == 0:
        emi = p / n
    else:
        f = (1 + r) ** n
        emi = p * r * f / (f - 1)
    return emi.quantize(Decimal('1'), rounding=ROUND_CEILING)


def min_emi(principal, annual_rate) -> Decimal:
    """The smallest EMI that still repays principal (it must exceed the first month's interest)."""
    return d2(Decimal(principal) * monthly_rate(annual_rate)) + TWO


def build_schedule(principal, annual_rate, emi, first_emi_date: date, emi_payments=(), prepayments=(),
                   today: date = None):
    """The full repayment schedule.

    emi_payments: paid_on dates of recorded EMI payments (the k-th one pays instalment k).
    prepayments:  (paid_on, amount) pairs.
    Returns (rows, unapplied_prepayment) — rows are dicts with n, due_date, opening,
    prepayment, payment, interest, principal, closing, status, paid_on."""
    today = today or today_ist()
    r = monthly_rate(annual_rate)
    emi = Decimal(emi)
    balance = Decimal(principal)
    paid_dates = sorted(emi_payments)
    pre = sorted(((d, Decimal(a)) for d, a in prepayments), key=lambda x: x[0])
    pi, rows, due_seen = 0, [], False

    for k in range(1, MAX_INSTALMENTS + 1):
        due = add_months(first_emi_date, k - 1)
        applied = ZERO
        # A prepayment comes before instalment k when it was made before k's due date —
        # unless EMI k was already paid on or before the prepayment (paying early is common).
        while pi < len(pre) and pre[pi][0] < due and not (k <= len(paid_dates) and paid_dates[k - 1] <= pre[pi][0]):
            take = min(pre[pi][1], balance)
            balance -= take
            applied += take
            pi += 1
        if balance <= ZERO:
            break
        opening = balance + applied
        interest = d2(balance * r)
        if balance + interest <= emi:                 # final instalment
            payment, princ = balance + interest, balance
        else:
            payment, princ = emi, emi - interest
        if princ <= 0:                                # EMI does not cover interest — never amortises
            raise ValueError('EMI_TOO_LOW')
        closing = balance - princ
        if k <= len(paid_dates):
            status, paid_on = 'PAID', paid_dates[k - 1]
        else:
            paid_on = None
            if due < today:
                status = 'OVERDUE'
            elif not due_seen:
                status, due_seen = 'DUE', True
            else:
                status = 'UPCOMING'
        rows.append({'n': k, 'due_date': due, 'opening': d2(opening), 'prepayment': d2(applied),
                     'payment': d2(payment), 'interest': interest, 'principal': d2(princ),
                     'closing': d2(closing), 'status': status, 'paid_on': paid_on})
        balance = closing

    # Prepayments dated after the last instalment (or more than what was left) are not applied.
    leftover = sum((a for _, a in pre[pi:]), ZERO)
    return rows, leftover


def summarize(principal, annual_rate, emi, first_emi_date, tenure_months, emi_payments=(), prepayments=(),
              today: date = None, closed=False):
    """Every figure the app shows for a tracked loan."""
    today = today or today_ist()
    principal = Decimal(principal)
    rows, _ = build_schedule(principal, annual_rate, emi, first_emi_date, emi_payments, prepayments, today)
    original, _ = build_schedule(principal, annual_rate, emi, first_emi_date, (), (), today)

    prepaid = sum((Decimal(a) for _, a in prepayments), ZERO)
    paid = [x for x in rows if x['status'] == 'PAID']
    unpaid = [x for x in rows if x['status'] != 'PAID']
    overdue = [x for x in unpaid if x['status'] == 'OVERDUE']
    principal_paid = min(principal, sum((x['principal'] for x in paid), ZERO) + prepaid)
    outstanding = max(ZERO, principal - principal_paid)
    total_interest = sum((x['interest'] for x in rows), ZERO)
    original_interest = sum((x['interest'] for x in original), ZERO)
    nxt = unpaid[0] if unpaid else None

    is_closed = closed or not unpaid
    status = 'CLOSED' if is_closed else 'OVERDUE' if overdue else 'ACTIVE'
    return {
        'rows': rows,
        'status': status,
        'emi_amount': d2(emi),
        'instalments_total': len(rows),
        'instalments_paid': len(paid),
        'instalments_left': 0 if is_closed else len(unpaid),
        'principal_paid': d2(principal_paid),
        'interest_paid': d2(sum((x['interest'] for x in paid), ZERO)),
        'prepaid_total': d2(prepaid),
        'outstanding_principal': ZERO if is_closed else d2(outstanding),
        'total_interest': d2(total_interest),
        'total_payable': d2(principal + total_interest),
        'interest_saved': d2(max(ZERO, original_interest - total_interest)),
        'months_saved': max(0, len(original) - len(rows)),
        'next_due_date': None if is_closed or not nxt else nxt['due_date'],
        'next_due_amount': None if is_closed or not nxt else nxt['payment'],
        'overdue_count': 0 if is_closed else len(overdue),
        'overdue_amount': ZERO if is_closed else d2(sum((x['payment'] for x in overdue), ZERO)),
        # Settling today: principal still owed plus the interest of instalments already past due.
        'foreclosure_amount': ZERO if is_closed else d2(outstanding + sum((x['interest'] for x in overdue), ZERO)),
        'ends_on': rows[-1]['due_date'] if rows else None,
        'tenure_months': int(tenure_months),
    }
