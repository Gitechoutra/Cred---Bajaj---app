"""
Autopay for card bills and saved bills.

  GET    /autopay                   your autopay rules, what each will pay next and when, and what can still be set up
  POST   /autopay                   set up autopay for a card or a saved bill
  PATCH  /autopay/{id}              change the amount, limit or days before the due date
  POST   /autopay/{id}/pause        pause (optionally until a date)
  POST   /autopay/{id}/resume
  POST   /autopay/{id}/cancel       cancel (kept as history; a new one can be set up later)
  GET    /autopay/{id}/runs         what happened in each cycle

Kredo takes money automatically only through a gateway mandate. Until the gateway turns that on (charging.available is
false), autopay tells the customer on the autopay date and opens the payment for them to approve. It never pays alone.
"""

from datetime import date
from decimal import Decimal
from typing import Any, Optional

from fastapi import Depends

from portal import db
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required
from portal.helpers.autopay import CHARGING_REASON, MAX_LIMIT, charging_available, cycle, next_date, pay_path, target_name
from portal.helpers.bill_forms import parse_amount
from portal.helpers.dates import today_ist
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import money
from portal.models.autopay import AutopayRules, AutopayRuns, AutopayStatus
from portal.models.base import iso, utcnow
from portal.models.bill_pay import SavedBillers
from portal.ratelimit import rate_limit
from portal.schemas import RequestBody, _f, body_dict

from . import logger, router

RULES = ('TOTAL', 'MINIMUM', 'FIXED')
RULE_LABEL = {'TOTAL': 'Full amount due', 'MINIMUM': 'Minimum due', 'FIXED': 'A fixed amount'}


class AutopayIn(RequestBody):
    card_id: Any = _f('A linked card (or use saved_biller_id)')
    saved_biller_id: Any = _f('A saved bill with a due date')
    amount_rule: Any = _f('TOTAL | MINIMUM (cards) | FIXED', 'TOTAL')
    fixed_amount: Any = _f('For FIXED', '5000')
    max_amount: Any = _f('Never pay more than this in one cycle (₹1 – ₹2,00,000)', '50000')
    days_before: Any = _f('Pay this many days before the due date (0–5)', 2)


class PauseIn(RequestBody):
    until: Any = _f('Resume by itself after this date (YYYY-MM-DD); empty = until you resume', None)


def _cards(user):
    from portal.models.linked_cards import LinkedCards, LinkedCardStatus
    return LinkedCards.query.filter_by(user_id=user.user_id, status=LinkedCardStatus.LINKED).all()


def _live(user):
    return AutopayRules.query.filter(AutopayRules.user_id == user.user_id, AutopayRules.status != AutopayStatus.CANCELLED)


def serialize_rule(r):
    due, amount, why = cycle(r)
    nxt = next_date(r) if r.status == AutopayStatus.ACTIVE else None
    last = AutopayRuns.query.filter_by(autopay_rule_id=r.autopay_rule_id).order_by(AutopayRuns.autopay_run_id.desc()).first()
    return {
        'id': r.public_id, 'target_type': r.target_type, 'name': target_name(r),
        'card_id': r.card.public_id if r.card is not None else None,
        'saved_biller_id': r.saved_biller.public_id if r.saved_biller is not None else None,
        'amount_rule': r.amount_rule, 'amount_rule_label': RULE_LABEL[r.amount_rule],
        'fixed_amount': money(r.fixed_amount) if r.fixed_amount is not None else None, 'max_amount': money(r.max_amount),
        'days_before': r.days_before, 'status': r.status, 'paused_until': r.paused_until.isoformat() if r.paused_until else None,
        'mandate_status': r.mandate_status,
        'bill_due_date': due.isoformat() if due else None, 'bill_amount': money(amount) if amount is not None else None,
        'note': why, 'next_on': nxt.isoformat() if nxt else None, 'pay_path': pay_path(r),
        'over_limit': amount is not None and amount > Decimal(r.max_amount),
        'last_run': _run(last) if last else None, 'created_at': iso(r.created_at), 'cancelled_at': iso(r.cancelled_at),
    }


def _run(x):
    return {'due_date': x.due_date.isoformat(), 'amount': money(x.amount) if x.amount is not None else None,
            'status': x.status, 'message': x.message, 'created_at': iso(x.created_at)}


def _charging():
    return {'available': charging_available(), 'reason': None if charging_available() else CHARGING_REASON}


def _settings(body, rule, errors):
    """Validate amount rule, fixed amount, limit and days. Updates `rule` in place."""
    ar = str(body.get('amount_rule', rule.amount_rule or 'TOTAL') or '').upper()
    if ar not in RULES or (ar == 'MINIMUM' and rule.target_type != 'CARD'):
        errors['amount_rule'] = 'Choose how much to pay.'
    elif rule.target_type == 'SAVED_BILL' and ar == 'TOTAL' and not (rule.saved_biller and rule.saved_biller.amount):
        errors['amount_rule'] = 'This saved bill has no usual amount. Choose a fixed amount.'
    rule.amount_rule = ar if ar in RULES else rule.amount_rule
    if ar == 'FIXED':
        fx = parse_amount(body.get('fixed_amount', rule.fixed_amount))
        if fx is None or fx <= 0 or fx > MAX_LIMIT:
            errors['fixed_amount'] = 'Enter an amount between ₹1 and ₹2,00,000.'
        else:
            rule.fixed_amount = fx
    else:
        rule.fixed_amount = None
    mx = parse_amount(body.get('max_amount', rule.max_amount if rule.max_amount is not None else MAX_LIMIT))
    if mx is None or mx <= 0 or mx > MAX_LIMIT:
        errors['max_amount'] = 'Set a limit between ₹1 and ₹2,00,000.'
    else:
        rule.max_amount = mx
        if ar == 'FIXED' and rule.fixed_amount is not None and rule.fixed_amount > mx:
            errors['fixed_amount'] = 'The fixed amount is more than your limit.'
    try:
        d = int(body.get('days_before', rule.days_before if rule.days_before is not None else 2))
        if not 0 <= d <= 5:
            raise ValueError
        rule.days_before = d
    except (TypeError, ValueError):
        errors['days_before'] = 'Choose 0 to 5 days before the due date.'


def _invalid(errors):
    return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)


def _own(auth, rid):
    return AutopayRules.query.filter_by(public_id=str(rid)[:32], user_id=auth.user.user_id).first()


@router.get('', summary='Autopay', description='Your autopay rules (not cancelled first), and the cards and saved bills '
                                                'that can still get autopay.')
def autopay_list(auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        rules = AutopayRules.query.filter_by(user_id=user.user_id).order_by(AutopayRules.autopay_rule_id.desc()).all()
        live = [r for r in rules if r.status != AutopayStatus.CANCELLED]
        taken_cards = {r.card_id for r in live if r.card_id}
        taken_bills = {r.saved_biller_id for r in live if r.saved_biller_id}
        cards = [{'card_id': c.public_id, 'name': f'{c.provider.short_name} •••• {c.last4}'} for c in _cards(user)
                 if c.card_id not in taken_cards]
        bills = [{'saved_biller_id': s.public_id, 'name': s.nickname or s.biller_name or 'Saved bill', 'category': s.category_code,
                  'amount': money(s.amount) if s.amount else None, 'next_due_date': s.next_due_date.isoformat() if s.next_due_date else None}
                 for s in SavedBillers.query.filter_by(user_id=user.user_id).all()
                 if s.saved_biller_id not in taken_bills and s.next_due_date is not None]
        return ok({'rules': [serialize_rule(r) for r in live],
                   'cancelled': [serialize_rule(r) for r in rules if r.status == AutopayStatus.CANCELLED][:10],
                   'available': {'cards': cards, 'saved_bills': bills}, 'charging': _charging(),
                   'limits': {'max_amount': money(MAX_LIMIT), 'days_before': [0, 5]}})
    except Exception:
        return server_error(logger, 'autopay/list')


@router.post('', summary='Set up autopay', status_code=201, dependencies=[rate_limit('20 per minute')])
def autopay_create(payload: Optional[AutopayIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user, body = auth.user, body_dict(payload)
        rule = AutopayRules(user_id=user.user_id, status=AutopayStatus.ACTIVE, mandate_status='NOT_AVAILABLE')
        if body.get('card_id'):
            card = next((c for c in _cards(user) if c.public_id == str(body['card_id'])[:32]), None)
            if card is None:
                return fail('Card not found.', 404, code='NOT_FOUND')
            if _live(user).filter_by(card_id=card.card_id).first():
                return fail('This card already has autopay.', 409, code='ALREADY_SET_UP')
            rule.target_type, rule.card_id, rule.card = 'CARD', card.card_id, card
        elif body.get('saved_biller_id'):
            s = SavedBillers.query.filter_by(public_id=str(body['saved_biller_id'])[:32], user_id=user.user_id).first()
            if s is None:
                return fail('Saved bill not found.', 404, code='NOT_FOUND')
            if s.next_due_date is None:
                return fail('Add a due date to this saved bill first.', 400, code='VALIDATION_ERROR')
            if _live(user).filter_by(saved_biller_id=s.saved_biller_id).first():
                return fail('This bill already has autopay.', 409, code='ALREADY_SET_UP')
            rule.target_type, rule.saved_biller_id, rule.saved_biller = 'SAVED_BILL', s.saved_biller_id, s
        else:
            return fail('Choose a card or a saved bill.', 400, code='VALIDATION_ERROR')
        errors = {}
        _settings(body, rule, errors)
        if errors:
            db.session.rollback()
            return _invalid(errors)
        db.session.add(rule)
        db.session.commit()
        audit('AUTOPAY_CREATE', user.user_id, 'AUTOPAY', rule.public_id,
              details={'target': rule.target_type, 'rule': rule.amount_rule, 'max': str(rule.max_amount)})
        return ok({'rule': serialize_rule(rule), 'charging': _charging(), 'message': 'Autopay is on.'}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'autopay/create')


@router.patch('/{rule_id}', summary='Change autopay', dependencies=[rate_limit('30 per minute')])
def autopay_update(rule_id: str, payload: Optional[AutopayIn] = None, auth: Auth = Depends(auth_required)):
    try:
        rule = _own(auth, rule_id)
        if rule is None or rule.status == AutopayStatus.CANCELLED:
            return fail('Autopay not found.', 404, code='NOT_FOUND')
        errors = {}
        _settings(body_dict(payload), rule, errors)
        if errors:
            db.session.rollback()
            return _invalid(errors)
        db.session.commit()
        audit('AUTOPAY_UPDATE', auth.user.user_id, 'AUTOPAY', rule.public_id)
        return ok({'rule': serialize_rule(rule), 'message': 'Autopay updated.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'autopay/update')


def _status(auth, rule_id, action, change):
    try:
        rule = _own(auth, rule_id)
        if rule is None or rule.status == AutopayStatus.CANCELLED:
            return fail('Autopay not found.', 404, code='NOT_FOUND')
        err = change(rule)
        if err:
            db.session.rollback()
            return err
        db.session.commit()
        audit(f'AUTOPAY_{action}', auth.user.user_id, 'AUTOPAY', rule.public_id)
        return ok({'rule': serialize_rule(rule)})
    except Exception:
        db.session.rollback()
        return server_error(logger, f'autopay/{action.lower()}')


@router.post('/{rule_id}/pause', summary='Pause autopay', dependencies=[rate_limit('30 per minute')])
def autopay_pause(rule_id: str, payload: Optional[PauseIn] = None, auth: Auth = Depends(auth_required)):
    until = body_dict(payload).get('until')

    def change(rule):
        d = None
        if until:
            try:
                d = date.fromisoformat(str(until)[:10])
            except ValueError:
                return fail('Enter a valid date.', 400, code='VALIDATION_ERROR')
            if d < today_ist():
                return fail('Choose a date from today on.', 400, code='VALIDATION_ERROR')
        rule.status, rule.paused_until = AutopayStatus.PAUSED, d
    return _status(auth, rule_id, 'PAUSE', change)


@router.post('/{rule_id}/resume', summary='Resume autopay', dependencies=[rate_limit('30 per minute')])
def autopay_resume(rule_id: str, auth: Auth = Depends(auth_required)):
    def change(rule):
        rule.status, rule.paused_until = AutopayStatus.ACTIVE, None
    return _status(auth, rule_id, 'RESUME', change)


@router.post('/{rule_id}/cancel', summary='Cancel autopay', description='Kept as history.',
             dependencies=[rate_limit('30 per minute')])
def autopay_cancel(rule_id: str, auth: Auth = Depends(auth_required)):
    def change(rule):
        rule.status, rule.paused_until, rule.cancelled_at = AutopayStatus.CANCELLED, None, utcnow()
    return _status(auth, rule_id, 'CANCEL', change)


@router.get('/{rule_id}/runs', summary='Autopay history')
def autopay_runs(rule_id: str, auth: Auth = Depends(auth_required)):
    rule = _own(auth, rule_id)
    if rule is None:
        return fail('Autopay not found.', 404, code='NOT_FOUND')
    rows = AutopayRuns.query.filter_by(autopay_rule_id=rule.autopay_rule_id).order_by(AutopayRuns.due_date.desc()).limit(24).all()
    return ok({'runs': [_run(x) for x in rows]})
