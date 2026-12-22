"""Autopay: works out what each rule should pay this cycle, and handles each cycle once.

run_autopay() runs with the payment checks (every 15 minutes) and is safe to run any number of times: a cycle is a
rule and a due date, and autopay_runs has one row per cycle.

Charging without the customer needs a gateway mandate (UPI Autopay / e-mandate, "recurring payments"). That has to be
turned on by the gateway for Kredo's account, so `charging_available()` is False today and a run never takes money:
it records ACTION_NEEDED and sends the customer a notification that opens the payment, with the amount and due date.
"""

from datetime import timedelta
from decimal import Decimal

from portal import db
from portal.helpers.card_bills import open_bill, remaining
from portal.helpers.dates import today_ist
from portal.helpers.settlement import notify
from portal.models.autopay import AutopayRules, AutopayRun, AutopayRuns, AutopayStatus
from portal.models.base import utcnow
from portal.settings import app_logger

ZERO = Decimal('0.00')
MAX_LIMIT = Decimal('200000')                     # the most one autopay may pay in a cycle
CHARGING_REASON = ('Automatic charging needs recurring payments (UPI Autopay or e-mandate) to be turned on by the payment '
                   "gateway for Kredo's account. Until then Kredo reminds you on your autopay date and opens the payment "
                   'for you to approve. Nothing is taken without you.')


def charging_available():
    return False


def _inr(v):
    return f'₹{Decimal(v):,.2f}'


def target_name(rule):
    if rule.target_type == 'CARD' and rule.card is not None:
        return f'{rule.card.provider.short_name} •••• {rule.card.last4}'
    s = rule.saved_biller
    return (s.nickname or s.biller_name or 'Saved bill') if s is not None else 'Saved bill'


def pay_path(rule):
    """Where the customer pays this bill, on the website and in the app."""
    if rule.target_type == 'CARD' and rule.card is not None:
        return f'/dashboard/bill-pay/credit_card?issuer={rule.card.provider.code}&last4={rule.card.last4}'
    s = rule.saved_biller
    return f'/dashboard/bill-pay/{s.category_code.lower()}?saved={s.public_id}' if s is not None else '/dashboard/bill-pay'


def cycle(rule):
    """(due date, amount to pay, what that amount is) for the bill this rule is about now, or (None, None, why)."""
    if rule.target_type == 'CARD':
        b = open_bill(rule.card) if rule.card is not None and rule.card.status == 'LINKED' else None
        if b is None:
            return None, None, 'No bill added for this card yet.'
        left = remaining(b)
        if rule.amount_rule == 'MINIMUM':
            amt = max(ZERO, Decimal(b.minimum_due) - Decimal(b.paid_amount or 0))
        elif rule.amount_rule == 'FIXED':
            amt = min(Decimal(rule.fixed_amount or 0), left)
        else:
            amt = left
        return b.due_date, amt.quantize(Decimal('0.01')), None
    s = rule.saved_biller
    if s is None or s.next_due_date is None:
        return None, None, 'Add a due date to this saved bill to use autopay.'
    amt = Decimal(rule.fixed_amount if rule.amount_rule == 'FIXED' else (s.amount or 0))
    return s.next_due_date, amt.quantize(Decimal('0.01')), None


def next_date(rule, today=None):
    """When autopay acts next for the current bill, or None."""
    due, _, _ = cycle(rule)
    if due is None:
        return None
    today = today or today_ist()
    return max(due - timedelta(days=rule.days_before), today) if due >= today else None


def _resume_if_due(rule, today):
    if rule.status == AutopayStatus.PAUSED and rule.paused_until is not None and rule.paused_until < today:
        rule.status, rule.paused_until = AutopayStatus.ACTIVE, None


def handle(rule, today=None):
    """Handle this rule's current cycle if its autopay date has come. Returns the AutopayRuns row, or None. Caller commits."""
    today = today or today_ist()
    _resume_if_due(rule, today)
    if rule.status != AutopayStatus.ACTIVE:
        return None
    due, amount, _ = cycle(rule)
    if due is None or today < due - timedelta(days=rule.days_before) or today > due:
        return None
    if AutopayRuns.query.filter_by(autopay_rule_id=rule.autopay_rule_id, due_date=due).first():
        return None
    name, path = target_name(rule), pay_path(rule)
    ref = f'AUTOPAY:{rule.public_id}:{due.isoformat()}'
    if amount <= 0:
        status, msg = AutopayRun.ALREADY_PAID if rule.target_type == 'CARD' else AutopayRun.NOTHING_DUE, 'Nothing left to pay this cycle.'
    elif amount > Decimal(rule.max_amount):
        status = AutopayRun.OVER_LIMIT
        msg = f'{_inr(amount)} is more than your autopay limit of {_inr(rule.max_amount)}, so it was not paid.'
        notify(rule.user_id, 'PAYMENT', ref, f'{name}: autopay limit reached',
               f'{msg} Pay it yourself before {due:%d %b}.', path)
    else:
        # charging_available() is False: the mandate charge would go here. Never pretend it happened.
        status = AutopayRun.ACTION_NEEDED
        msg = f'{_inr(amount)} is due on {due:%d %b}. Approve the payment to finish autopay.'
        notify(rule.user_id, 'PAYMENT', ref, f'{name}: autopay needs your approval', msg, path)
    run = AutopayRuns(autopay_rule_id=rule.autopay_rule_id, user_id=rule.user_id, due_date=due,
                      amount=amount, status=status, message=msg[:255])
    db.session.add(run)
    rule.last_run_at = utcnow()
    return run


def run_autopay(today=None):
    """One pass over every active or paused rule. Returns counts."""
    stats = {'checked': 0, 'handled': 0, 'errors': 0}
    for rid in [x for (x,) in db.session.query(AutopayRules.autopay_rule_id)
                .filter(AutopayRules.status.in_([AutopayStatus.ACTIVE, AutopayStatus.PAUSED])).all()]:
        stats['checked'] += 1
        try:
            rule = db.session.get(AutopayRules, rid)
            if handle(rule, today):
                stats['handled'] += 1
            db.session.commit()
        except Exception:                                    # noqa: BLE001  one rule never stops the run
            db.session.rollback()
            stats['errors'] += 1
            app_logger.exception('[autopay] failed for one rule')
    return stats
