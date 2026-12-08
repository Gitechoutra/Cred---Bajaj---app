"""
Loans and EMIs the customer tracks themselves.

    POST   /calculate                 EMI calculator (nothing stored)
    GET    ''                         every tracked loan with its live figures
    POST   ''                         start tracking a loan / EMI purchase
    GET    /{id}                      one loan: figures, full amortisation schedule, payments
    PATCH  /{id}                      rename / correct terms (terms only before any payment)
    POST   /{id}/payments             record EMI instalment(s) or a part-prepayment
    DELETE /{id}/payments/{pid}       undo a recorded payment
    POST   /{id}/foreclose            settle the loan in full and close it
    DELETE /{id}                      stop tracking (deletes the loan and its payments)

All figures (EMI, schedule, outstanding, next due, overdue) are computed on the server
from the loan's terms and recorded payments — see portal/helpers/emi.py. No money moves:
the customer pays the lender directly and records the payment here.
"""

import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

from fastapi import Depends

from portal import db
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required
from portal.helpers.emi import add_months, build_schedule, calc_emi, min_emi, summarize, today_ist
from portal.helpers.loan_products import details_view, evaluate, limit_errors, products_payload, rule_for, RULE_FOR
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import money
from portal.models.base import iso
from portal.models.tracked_loans import (
    TrackedLoanCategory, TrackedLoanPayments, TrackedLoans, TrackedLoanStatus, TrackedPaymentKind,
)
from portal.ratelimit import rate_limit
from portal.schemas import (
    EmiCalculateIn, TrackedLoanIn, TrackedLoanPatchIn, TrackedPaymentIn, body_dict,
)

from . import logger, router

# Same catalogue as the Home grids (frontend/src/app/utils/products.js).
PRODUCTS = {
    TrackedLoanCategory.LOAN: {
        'personal': 'Personal Loan', 'home': 'Home Loan', 'business': 'Business Loan', 'gold': 'Gold Loan',
        'durable': 'Consumer Durable Loan', 'two_wheeler': 'Two-Wheeler Loan', 'car': 'Car Loan',
        'lap': 'Loan Against Property', 'education': 'Education Loan', 'las': 'Loan Against Securities',
        'other': 'Loan',
    },
    TrackedLoanCategory.EMI: {
        'mobile': 'Mobile Phone EMI', 'electronics': 'Consumer Electronics EMI', 'appliances': 'Home Appliances EMI',
        'laptop': 'Laptop & Computer EMI', 'personal': 'Personal Loan EMI', 'two_wheeler': 'Two-Wheeler Loan EMI',
        'furniture': 'Furniture EMI', 'home': 'Home Loan EMI', 'car': 'Car Loan EMI', 'education': 'Education Loan EMI',
        'other': 'EMI purchase',
    },
}

MAX_TRACKED_LOANS = 50
MIN_PRINCIPAL, MAX_PRINCIPAL = Decimal('500'), Decimal('100000000')      # ₹500 … ₹10 crore
MAX_RATE = Decimal('60')
MAX_TENURE = 360                                                          # 30 years
MAX_EMIS_PER_REQUEST = 24
NAME_RE = re.compile(r"^[\w &.,'()/+-]{2,80}$", re.UNICODE)


# ── validation ──────────────────────────────────────────────────────────────

def _decimal(v):
    if isinstance(v, bool) or v is None or v == '':
        return None
    try:
        d = Decimal(str(v).replace(',', '').strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _date(v):
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v or '').strip()[:10])
    except ValueError:
        return None


def _terms(body, errors, current=None):
    """principal / annual_rate / tenure_months / first_emi_date / emi_amount from body,
    falling back to `current` (a TrackedLoans) for fields not sent."""
    def pick(k):
        return body[k] if k in body else (getattr(current, k) if current is not None else None)

    principal = _decimal(pick('principal'))
    if principal is None or not MIN_PRINCIPAL <= principal <= MAX_PRINCIPAL:
        errors['principal'] = 'Enter the loan amount (₹500 to ₹10 crore).'
    elif principal != principal.quantize(Decimal('0.01')):
        errors['principal'] = 'Use at most 2 decimal places.'

    rate = _decimal(pick('annual_rate'))
    if rate is None or not Decimal(0) <= rate <= MAX_RATE:
        errors['annual_rate'] = 'Enter the interest rate per year (0% to 60%).'
    elif rate != rate.quantize(Decimal('0.01')):
        errors['annual_rate'] = 'Use at most 2 decimal places.'

    tenure = pick('tenure_months')
    try:
        tenure = int(str(tenure).strip()) if not isinstance(tenure, bool) else None
    except (TypeError, ValueError):
        tenure = None
    if tenure is None or not 1 <= tenure <= MAX_TENURE:
        errors['tenure_months'] = 'Enter the tenure in months (1 to 360).'

    first = _date(pick('first_emi_date'))
    today = today_ist()
    if first is None:
        errors['first_emi_date'] = 'Enter the date of the first EMI.'
    elif not date(today.year - 30, 1, 1) <= first <= add_months(today, 12):
        errors['first_emi_date'] = 'The first EMI date must be within the last 30 years or the next 12 months.'

    emi, custom = None, False
    raw_emi = body.get('emi_amount') if 'emi_amount' in body else None
    keep_custom = current is not None and current.emi_is_custom and 'emi_amount' not in body \
        and not any(k in body for k in ('principal', 'annual_rate', 'tenure_months'))
    if not errors:
        if raw_emi not in (None, ''):
            emi, custom = _decimal(raw_emi), True
            if emi is None or emi <= 0:
                errors['emi_amount'] = 'Enter a valid EMI amount, or leave it empty to calculate it.'
            elif emi < min_emi(principal, rate):
                errors['emi_amount'] = f'An EMI of at least ₹{min_emi(principal, rate):,.2f} is needed to repay this loan.'
            elif emi > principal * 2:
                errors['emi_amount'] = 'That EMI is larger than the loan — check the amount.'
            elif emi != emi.quantize(Decimal('0.01')):
                errors['emi_amount'] = 'Use at most 2 decimal places.'
        elif keep_custom:
            emi, custom = current.emi_amount, True
        else:
            emi = calc_emi(principal, rate, tenure)
    return principal, rate, tenure, first, emi, custom


def _text(body, key, errors, required, label, max_len, current=None):
    if key not in body:
        return current
    v = body.get(key)
    v = re.sub(r'\s+', ' ', v).strip() if isinstance(v, str) else ''
    if not v:
        if required:
            errors[key] = f'Enter the {label}.'
        return None
    if len(v) > max_len or not NAME_RE.match(v):
        errors[key] = f'Enter a valid {label} (letters, numbers and . , & \' ( ) / + - only).'
        return None
    return v


def _last4(body, errors, current=None):
    if 'account_last4' not in body:
        return current
    v = str(body.get('account_last4') or '').strip()
    if v and not re.fullmatch(r'[A-Za-z0-9]{4}', v):
        errors['account_last4'] = 'Enter the last 4 characters of the loan account number.'
        return None
    return v.upper() or None


def _stored_details(loan):
    try:
        return json.loads(loan.details_json) if loan is not None and loan.details_json else {}
    except ValueError:
        return {}


def _apply_product(category, product_key, raw_details, principal, rate, tenure, emi, custom, errors, check=('principal', 'tenure')):
    """The loan type's own fields: validate them, derive the amount where the type works it out (price − down
    payment, moratorium interest), apply the type's limits. Returns (principal, emi, details_json)."""
    res = evaluate(category, product_key, raw_details, principal, rate, tenure)
    errors.update(res['errors'])
    if res['errors']:
        return principal, emi, None
    derived = res['principal']
    if derived is not None and derived != principal:
        principal = derived
        if not custom:
            emi = calc_emi(principal, rate, tenure)
        elif emi < min_emi(principal, rate):
            errors['emi_amount'] = f'An EMI of at least ₹{min_emi(principal, rate):,.2f} is needed to repay this loan.'
    lim = limit_errors(category, product_key, principal, tenure)
    errors.update({k: v for k, v in lim.items() if (k == 'principal' and 'principal' in check)
                   or (k == 'tenure_months' and 'tenure' in check)})
    return principal, emi, (json.dumps(res['details'], separators=(',', ':')) if res['details'] else None)


# ── computation / serialisation ─────────────────────────────────────────────

def _inputs(loan, extra_emi=(), extra_pre=()):
    emis = [p.paid_on for p in loan.payments if p.kind == TrackedPaymentKind.EMI] + list(extra_emi)
    pres = [(p.paid_on, p.amount) for p in loan.payments if p.kind == TrackedPaymentKind.PREPAYMENT] + list(extra_pre)
    return emis, pres


def _summary(loan, extra_emi=(), extra_pre=()):
    emis, pres = _inputs(loan, extra_emi, extra_pre)
    return summarize(loan.principal, loan.annual_rate, loan.emi_amount, loan.first_emi_date, loan.tenure_months,
                     emis, pres, closed=loan.status == TrackedLoanStatus.CLOSED)


def _ds(d):
    return d.isoformat() if d else None


def serialize_loan(loan, s=None, schedule=False):
    s = s or _summary(loan)
    out = {
        'id': loan.public_id,
        'category': loan.category,
        'product_key': loan.product_key,
        'product_name': PRODUCTS[loan.category].get(loan.product_key, 'Loan'),
        'lender_name': loan.lender_name,
        'nickname': loan.nickname,
        'account_last4': loan.account_last4,
        'principal': money(loan.principal),
        'annual_rate': money(loan.annual_rate),
        'tenure_months': loan.tenure_months,
        'first_emi_date': _ds(loan.first_emi_date),
        'emi_amount': money(s['emi_amount']),
        'emi_is_custom': bool(loan.emi_is_custom),
        'rule': RULE_FOR.get(loan.category, {}).get(loan.product_key, 'other'),
        'details': _stored_details(loan),
        'details_view': details_view(loan.category, loan.product_key, _stored_details(loan)),
        'status': s['status'],
        'closed_on': _ds(loan.closed_on),
        'instalments_total': s['instalments_total'],
        'instalments_paid': s['instalments_paid'],
        'instalments_left': s['instalments_left'],
        'principal_paid': money(s['principal_paid']),
        'interest_paid': money(s['interest_paid']),
        'prepaid_total': money(s['prepaid_total']),
        'outstanding_principal': money(s['outstanding_principal']),
        'total_interest': money(s['total_interest']),
        'total_payable': money(s['total_payable']),
        'interest_saved': money(s['interest_saved']),
        'months_saved': s['months_saved'],
        'next_due_date': _ds(s['next_due_date']),
        'next_due_amount': money(s['next_due_amount']),
        'overdue_count': s['overdue_count'],
        'overdue_amount': money(s['overdue_amount']),
        'foreclosure_amount': money(s['foreclosure_amount']),
        'ends_on': _ds(s['ends_on']),
        'created_at': iso(loan.created_at),
    }
    if schedule:
        out['schedule'] = [{**{k: money(v) for k, v in r.items() if k in ('opening', 'prepayment', 'payment',
                                                                           'interest', 'principal', 'closing')},
                            'n': r['n'], 'due_date': _ds(r['due_date']), 'status': r['status'],
                            'paid_on': _ds(r['paid_on'])} for r in s['rows']]
        out['payments'] = [serialize_payment(p) for p in sorted(loan.payments, key=lambda p: (p.paid_on, p.tracked_payment_id),
                                                                reverse=True)]
    return out


def serialize_payment(p):
    return {'id': p.public_id, 'kind': p.kind, 'amount': money(p.amount), 'paid_on': _ds(p.paid_on),
            'note': p.note, 'created_at': iso(p.created_at)}


def _own(auth, loan_id):
    return TrackedLoans.query.filter_by(public_id=str(loan_id)[:32], user_id=auth.user.user_id).first()


def _not_found():
    return fail('Loan not found.', 404, code='NOT_FOUND')


def _invalid(errors):
    return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)


def _sync_status(loan, s):
    """Close the loan once every instalment is paid; reopen it if an undo leaves dues."""
    if s['instalments_left'] == 0 and s['instalments_total'] and loan.status != TrackedLoanStatus.CLOSED:
        loan.status = TrackedLoanStatus.CLOSED
        loan.closed_on = max([p.paid_on for p in loan.payments] or [today_ist()])
    elif loan.status == TrackedLoanStatus.CLOSED and s['instalments_left'] > 0:
        loan.status, loan.closed_on = TrackedLoanStatus.ACTIVE, None


# ── endpoints ───────────────────────────────────────────────────────────────

@router.post('/calculate', summary='EMI calculator',
             description='EMI, total interest, total payable and the amortisation schedule for an amount, '
                         'yearly interest rate (reducing balance) and tenure in months. Nothing is stored.',
             dependencies=[rate_limit('60 per minute')])
def calculate(payload: Optional[EmiCalculateIn] = None, auth: Auth = Depends(auth_required)):
    body = body_dict(payload)
    body.setdefault('first_emi_date', add_months(today_ist(), 1).isoformat())
    errors = {}
    principal, rate, tenure, first, emi, _ = _terms(body, errors)
    if errors:
        return _invalid(errors)
    rows, _ = build_schedule(principal, rate, emi, first, today=date.min)
    interest = sum((r['interest'] for r in rows), Decimal(0))
    return ok({'emi_amount': money(emi), 'total_interest': money(interest), 'total_payable': money(principal + interest),
               'instalments': len(rows), 'ends_on': _ds(rows[-1]['due_date']),
               'schedule': [{'n': r['n'], 'due_date': _ds(r['due_date']), 'payment': money(r['payment']),
                             'interest': money(r['interest']), 'principal': money(r['principal']),
                             'closing': money(r['closing'])} for r in rows]})


@router.get('', summary='Tracked loans', description='Every loan and EMI the user tracks, with live figures.')
def list_tracked(auth: Auth = Depends(auth_required)):
    try:
        loans = (TrackedLoans.query.filter_by(user_id=auth.user.user_id)
                 .order_by(TrackedLoans.status.asc(), TrackedLoans.created_at.desc()).all())
        return ok({'loans': [serialize_loan(x) for x in loans]})
    except Exception:
        return server_error(logger, 'tracked/list')


@router.get('/products', summary='Loan and EMI types',
            description="Each loan / EMI type's own fields, typical rates, amount and tenure limits, eligibility "
                        'criteria and notes. The app builds each form from this.')
def products(auth: Auth = Depends(auth_required)):
    return ok({'products': products_payload(PRODUCTS)})


@router.post('', summary='Track a loan', status_code=201,
             description='Start tracking a loan or EMI purchase. Body: category (LOAN | EMI), product_key, '
                         'lender_name, principal, annual_rate, tenure_months, first_emi_date (YYYY-MM-DD); '
                         'optional emi_amount (the EMI on your loan statement — calculated when omitted), '
                         'nickname, account_last4, emis_paid (EMIs already paid before tracking).',
             dependencies=[rate_limit('20 per minute')])
def create_tracked(payload: Optional[TrackedLoanIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        body = body_dict(payload)
        errors = {}
        category = str(body.get('category') or '').upper()
        if category not in TrackedLoanCategory.CHOICES:
            errors['category'] = 'Choose loan or EMI.'
        product_key = str(body.get('product_key') or 'other').lower()
        if category in PRODUCTS and product_key not in PRODUCTS[category]:
            errors['product_key'] = 'Choose a loan type.'
        lender = _text(body, 'lender_name', errors, True, 'lender name', 80)
        if 'lender_name' not in body:
            errors['lender_name'] = 'Enter the lender name.'
        nickname = _text(body, 'nickname', errors, False, 'nickname', 60)
        last4 = _last4(body, errors)
        principal, rate, tenure, first, emi, custom = _terms(body, errors)

        emis_paid = body.get('emis_paid', 0) or 0
        try:
            emis_paid = int(emis_paid) if not isinstance(emis_paid, bool) else -1
        except (TypeError, ValueError):
            emis_paid = -1
        if not 0 <= emis_paid <= MAX_TENURE:
            errors['emis_paid'] = 'Enter how many EMIs you have already paid.'
        details_json = None
        if not errors and 'details' in body:
            principal, emi, details_json = _apply_product(category, product_key, body.get('details'), principal, rate,
                                                          tenure, emi, custom, errors)
        elif not errors:                       # an app from before per-type forms: the type's limits still apply
            errors.update(limit_errors(category, product_key, principal, tenure))
        if errors:
            return _invalid(errors)

        rows, _ = build_schedule(principal, rate, emi, first, today=date.min)
        if emis_paid > len(rows):
            return _invalid({'emis_paid': f'This loan has only {len(rows)} EMIs.'})
        # Advance EMIs (paid before their due date) are allowed: they pay the next instalments in order.
        # The same loan twice (a double click, or adding it again) would survive a Remove of the other copy.
        twin = TrackedLoans.query.filter_by(user_id=user.user_id, category=category, product_key=product_key,
                                            principal=principal, annual_rate=rate, tenure_months=tenure,
                                            first_emi_date=first, account_last4=last4).all()
        twin = next((t for t in twin if (t.lender_name or '').lower() == (lender or '').lower()), None)
        if twin is not None:
            return fail(f'You are already tracking this loan ({twin.nickname or twin.lender_name}).', 409,
                        code='DUPLICATE', loan_id=twin.public_id)
        if TrackedLoans.query.filter_by(user_id=user.user_id).count() >= MAX_TRACKED_LOANS:
            return fail(f'You can track up to {MAX_TRACKED_LOANS} loans. Remove one you no longer need.', 400,
                        code='LIMIT_REACHED')

        loan = TrackedLoans(user_id=user.user_id, category=category, product_key=product_key, lender_name=lender,
                            nickname=nickname, account_last4=last4, principal=principal, annual_rate=rate,
                            tenure_months=tenure, first_emi_date=first, emi_amount=emi, emi_is_custom=custom,
                            details_json=details_json)
        db.session.add(loan)
        db.session.flush()
        today = today_ist()
        for r in rows[:emis_paid]:             # EMIs paid before tracking started: on their due date, or today if paid in advance
            advance = r['due_date'] > today
            db.session.add(TrackedLoanPayments(tracked_loan_id=loan.tracked_loan_id, user_id=user.user_id,
                                               kind=TrackedPaymentKind.EMI, amount=r['payment'],
                                               paid_on=today if advance else r['due_date'],
                                               note='Paid in advance' if advance else 'Paid before tracking'))
        db.session.flush()
        db.session.refresh(loan)
        s = _summary(loan)
        _sync_status(loan, s)
        db.session.commit()
        audit('TRACKED_LOAN_ADDED', user.user_id, 'TRACKED_LOAN', loan.public_id,
              details={'category': category, 'product': product_key})
        return ok({'loan': serialize_loan(loan, schedule=True), 'message': 'Loan added. We will track its EMIs.'}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'tracked/create')


@router.get('/payments', summary='Recorded payments',
            description='Payments recorded on all tracked loans, newest first (limit, default 50, max 200).')
def recent_payments(limit: int = 50, auth: Auth = Depends(auth_required)):
    try:
        limit = max(1, min(int(limit), 200))
        rows = (db.session.query(TrackedLoanPayments, TrackedLoans)
                .join(TrackedLoans, TrackedLoans.tracked_loan_id == TrackedLoanPayments.tracked_loan_id)
                .filter(TrackedLoanPayments.user_id == auth.user.user_id)
                .order_by(TrackedLoanPayments.paid_on.desc(), TrackedLoanPayments.tracked_payment_id.desc())
                .limit(limit).all())
        return ok({'payments': [{**serialize_payment(p), 'loan_id': l.public_id, 'category': l.category,
                                 'loan_label': l.nickname or PRODUCTS[l.category].get(l.product_key, 'Loan'),
                                 'lender_name': l.lender_name} for p, l in rows]})
    except Exception:
        return server_error(logger, 'tracked/payments')


@router.get('/{loan_id}', summary='Tracked loan detail',
            description='Figures, the full amortisation schedule and the recorded payments of one tracked loan.')
def get_tracked(loan_id: str, auth: Auth = Depends(auth_required)):
    try:
        loan = _own(auth, loan_id)
        return ok({'loan': serialize_loan(loan, schedule=True)}) if loan else _not_found()
    except Exception:
        return server_error(logger, 'tracked/get')


@router.patch('/{loan_id}', summary='Edit a tracked loan',
              description='Change lender_name, nickname, account_last4 any time; the loan terms (principal, '
                          'annual_rate, tenure_months, first_emi_date, emi_amount) only while no payment is recorded.',
              dependencies=[rate_limit('30 per minute')])
def patch_tracked(loan_id: str, payload: Optional[TrackedLoanPatchIn] = None, auth: Auth = Depends(auth_required)):
    try:
        loan = _own(auth, loan_id)
        if loan is None:
            return _not_found()
        body = body_dict(payload)
        errors = {}
        lender = _text(body, 'lender_name', errors, True, 'lender name', 80, loan.lender_name)
        nickname = _text(body, 'nickname', errors, False, 'nickname', 60, loan.nickname)
        last4 = _last4(body, errors, loan.account_last4)
        term_keys = ('principal', 'annual_rate', 'tenure_months', 'first_emi_date', 'emi_amount', 'details')
        changing_terms = any(k in body for k in term_keys)
        if changing_terms and loan.payments:
            return fail('Loan terms can only be changed before any payment is recorded. Undo the payments first, '
                        'or remove this loan and add it again.', 409, code='HAS_PAYMENTS')
        if changing_terms:
            stored = _stored_details(loan)
            terms_body = dict(body)
            # Education: the stored amount already includes moratorium interest — start again from the amount disbursed.
            if 'principal' not in body and rule_for(loan.category, loan.product_key)['funding'] == 'moratorium' \
                    and stored.get('disbursed'):
                terms_body['principal'] = stored['disbursed']
            principal, rate, tenure, first, emi, custom = _terms(terms_body, errors, loan)
            if not errors and ('details' in body or stored):
                check = tuple(c for c, k in (('principal', 'principal'), ('tenure', 'tenure_months')) if k in body)
                principal, emi, details_json = _apply_product(loan.category, loan.product_key,
                                                              body['details'] if 'details' in body else stored,
                                                              principal, rate, tenure, emi, custom, errors, check)
            else:
                details_json = loan.details_json
                if not errors:
                    lim = limit_errors(loan.category, loan.product_key, principal if 'principal' in body else None,
                                       tenure if 'tenure_months' in body else None)
                    errors.update(lim)
        if errors:
            return _invalid(errors)
        loan.lender_name, loan.nickname, loan.account_last4 = lender, nickname, last4
        if changing_terms:
            loan.principal, loan.annual_rate, loan.tenure_months = principal, rate, tenure
            loan.first_emi_date, loan.emi_amount, loan.emi_is_custom = first, emi, custom
            loan.details_json = details_json
        db.session.commit()
        audit('TRACKED_LOAN_UPDATED', auth.user.user_id, 'TRACKED_LOAN', loan.public_id)
        return ok({'loan': serialize_loan(loan, schedule=True), 'message': 'Loan updated.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'tracked/patch')


@router.post('/{loan_id}/payments', summary='Record a payment', status_code=201,
             description='kind = EMI records the next unpaid instalment(s) (count, default 1) at their scheduled '
                         'amount; kind = PREPAYMENT records a part-prepayment of `amount` that reduces the principal '
                         '(EMI unchanged, tenure shortens). paid_on defaults to today; note is optional.',
             dependencies=[rate_limit('30 per minute')])
def add_payment(loan_id: str, payload: Optional[TrackedPaymentIn] = None, auth: Auth = Depends(auth_required)):
    try:
        loan = _own(auth, loan_id)
        if loan is None:
            return _not_found()
        if loan.status == TrackedLoanStatus.CLOSED:
            return fail('This loan is closed.', 409, code='LOAN_CLOSED')
        body = body_dict(payload)
        errors = {}
        kind = str(body.get('kind') or TrackedPaymentKind.EMI).upper()
        if kind not in TrackedPaymentKind.CHOICES:
            errors['kind'] = 'Choose EMI or prepayment.'
        today = today_ist()
        paid_on = _date(body['paid_on']) if body.get('paid_on') else today
        if paid_on is None or paid_on > today:
            errors['paid_on'] = 'Enter the payment date (today or earlier).'
        elif paid_on < loan.first_emi_date - timedelta(days=366):
            errors['paid_on'] = 'That date is before this loan started.'
        note = _text(body, 'note', errors, False, 'note', 120)
        if errors:
            return _invalid(errors)

        s = _summary(loan)
        new = []
        if kind == TrackedPaymentKind.EMI:
            try:
                count = int(body.get('count') or 1) if not isinstance(body.get('count'), bool) else 0
            except (TypeError, ValueError):
                count = 0
            if not 1 <= count <= MAX_EMIS_PER_REQUEST:
                return _invalid({'count': f'Record 1 to {MAX_EMIS_PER_REQUEST} EMIs at a time.'})
            unpaid = [r for r in s['rows'] if r['status'] != 'PAID']
            if count > len(unpaid):
                return _invalid({'count': f'Only {len(unpaid)} EMI{"" if len(unpaid) == 1 else "s"} left on this loan.'})
            for r in unpaid[:count]:
                new.append(TrackedLoanPayments(tracked_loan_id=loan.tracked_loan_id, user_id=auth.user.user_id,
                                               kind=kind, amount=r['payment'], paid_on=paid_on, note=note))
        else:
            amount = _decimal(body.get('amount'))
            outstanding = s['outstanding_principal']
            if amount is None or amount <= 0 or amount != amount.quantize(Decimal('0.01')):
                return _invalid({'amount': 'Enter the prepayment amount.'})
            if s['overdue_count']:
                return _invalid({'amount': 'Record the overdue EMIs first — lenders apply payments to dues before '
                                           'principal.'})
            if amount > outstanding:
                return _invalid({'amount': f'That is more than the outstanding principal (₹{outstanding:,.2f}). '
                                           'Use Close loan to settle it in full.'})
            new.append(TrackedLoanPayments(tracked_loan_id=loan.tracked_loan_id, user_id=auth.user.user_id,
                                           kind=kind, amount=amount, paid_on=paid_on, note=note))

        for p in new:
            loan.payments.append(p)
        db.session.flush()
        s2 = _summary(loan)
        _sync_status(loan, s2)
        db.session.commit()
        audit('TRACKED_LOAN_PAYMENT', auth.user.user_id, 'TRACKED_LOAN', loan.public_id,
              details={'kind': kind, 'count': len(new)})
        if loan.status == TrackedLoanStatus.CLOSED:
            msg = 'All EMIs paid — loan closed. Congratulations!'
        elif kind == TrackedPaymentKind.EMI:
            msg = f'{len(new)} EMI{"" if len(new) == 1 else "s"} marked as paid.'
        else:
            msg = 'Prepayment recorded.' + (f' You save ₹{s2["interest_saved"] - s["interest_saved"]:,.2f} in interest.'
                                            if s2['interest_saved'] > s['interest_saved'] else '')
        return ok({'loan': serialize_loan(loan, s2, schedule=True), 'message': msg}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'tracked/payment')


@router.delete('/{loan_id}/payments/{payment_id}', summary='Undo a payment',
               description='Remove a recorded payment. EMI payments are undone latest first.',
               dependencies=[rate_limit('30 per minute')])
def delete_payment(loan_id: str, payment_id: str, auth: Auth = Depends(auth_required)):
    try:
        loan = _own(auth, loan_id)
        if loan is None:
            return _not_found()
        p = next((x for x in loan.payments if x.public_id == str(payment_id)[:32]), None)
        if p is None:
            return fail('Payment not found.', 404, code='NOT_FOUND')
        if p.kind == TrackedPaymentKind.EMI:
            # EMI k is paid by the k-th EMI payment, so only the latest one can be undone.
            latest = max((x for x in loan.payments if x.kind == TrackedPaymentKind.EMI),
                         key=lambda x: (x.paid_on, x.tracked_payment_id))
            if latest is not p:
                return fail('Undo the most recent EMI payment first.', 409, code='NOT_LATEST')
        loan.payments.remove(p)
        db.session.delete(p)
        db.session.flush()
        if loan.status == TrackedLoanStatus.CLOSED:
            loan.status, loan.closed_on = TrackedLoanStatus.ACTIVE, None
        s = _summary(loan)
        _sync_status(loan, s)
        db.session.commit()
        audit('TRACKED_LOAN_PAYMENT_UNDONE', auth.user.user_id, 'TRACKED_LOAN', loan.public_id)
        return ok({'loan': serialize_loan(loan, s, schedule=True), 'message': 'Payment removed.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'tracked/payment-delete')


@router.post('/{loan_id}/foreclose', summary='Close the loan',
             description='Settle the loan in full: any overdue EMIs are recorded as paid and the outstanding '
                         'principal as a final prepayment, then the loan is closed. paid_on defaults to today.',
             dependencies=[rate_limit('10 per minute')])
def foreclose(loan_id: str, payload: Optional[TrackedPaymentIn] = None, auth: Auth = Depends(auth_required)):
    try:
        loan = _own(auth, loan_id)
        if loan is None:
            return _not_found()
        if loan.status == TrackedLoanStatus.CLOSED:
            return fail('This loan is already closed.', 409, code='LOAN_CLOSED')
        body = body_dict(payload)
        today = today_ist()
        paid_on = _date(body['paid_on']) if body.get('paid_on') else today
        if paid_on is None or paid_on > today:
            return _invalid({'paid_on': 'Enter the payment date (today or earlier).'})
        s = _summary(loan)
        last_paid = max([p.paid_on for p in loan.payments] or [date.min])
        if paid_on < last_paid:
            return _invalid({'paid_on': f'Use a date on or after your last recorded payment ({last_paid:%d %b %Y}).'})
        for r in s['rows']:
            if r['status'] == 'OVERDUE':
                loan.payments.append(TrackedLoanPayments(tracked_loan_id=loan.tracked_loan_id, user_id=auth.user.user_id,
                                                         kind=TrackedPaymentKind.EMI, amount=r['payment'],
                                                         paid_on=paid_on, note='Cleared at closure'))
        db.session.flush()
        remaining = _summary(loan)['outstanding_principal']
        if remaining > 0:
            loan.payments.append(TrackedLoanPayments(tracked_loan_id=loan.tracked_loan_id, user_id=auth.user.user_id,
                                                     kind=TrackedPaymentKind.PREPAYMENT, amount=remaining,
                                                     paid_on=paid_on, note='Foreclosure'))
        loan.status, loan.closed_on = TrackedLoanStatus.CLOSED, paid_on
        db.session.commit()
        audit('TRACKED_LOAN_CLOSED', auth.user.user_id, 'TRACKED_LOAN', loan.public_id)
        return ok({'loan': serialize_loan(loan, schedule=True), 'message': 'Loan closed.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'tracked/foreclose')


@router.delete('/{loan_id}', summary='Stop tracking a loan',
               description='Deletes the tracked loan and every payment recorded on it.',
               dependencies=[rate_limit('20 per minute')])
def delete_tracked(loan_id: str, auth: Auth = Depends(auth_required)):
    try:
        loan = _own(auth, loan_id)
        if loan is None:
            return _not_found()
        pid = loan.public_id
        db.session.delete(loan)
        db.session.commit()
        audit('TRACKED_LOAN_REMOVED', auth.user.user_id, 'TRACKED_LOAN', pid)
        return ok({'message': 'Loan removed.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'tracked/delete')
