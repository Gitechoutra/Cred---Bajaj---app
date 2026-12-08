"""Credit-card bill state shared by the Cards API, Bills & Payments (BBPS) and the reminder job."""

from datetime import date
from decimal import Decimal

from portal.helpers.dates import today_ist
from portal.helpers.validators import money
from portal.models.base import iso, utcnow
from portal.models.card_bills import CardBills, CardBillStatus

ZERO = Decimal('0')


def open_bill(card):
    return (CardBills.query.filter_by(linked_card_id=card.card_id, status=CardBillStatus.OPEN)
            .order_by(CardBills.due_date.desc()).first())


def current_bill(card):
    """The open bill, else the most recent paid one (shown as "Paid" until the next statement)."""
    return open_bill(card) or (CardBills.query.filter_by(linked_card_id=card.card_id)
                               .order_by(CardBills.due_date.desc(), CardBills.card_bill_id.desc()).first())


def remaining(b):
    return max(ZERO, Decimal(b.total_due) - Decimal(b.paid_amount or 0))


def due_state(b, today: date = None):
    if b.status == CardBillStatus.PAID:
        return 'PAID'
    days = (b.due_date - (today or today_ist())).days
    return 'OVERDUE' if days < 0 else 'DUE_TODAY' if days == 0 else 'DUE_SOON' if days <= 5 else 'UPCOMING'


def serialize_bill(b, today: date = None):
    if b is None:
        return None
    today = today or today_ist()
    left = remaining(b)
    min_left = max(ZERO, Decimal(b.minimum_due) - Decimal(b.paid_amount or 0))
    return {
        'id': b.public_id, 'statement_date': b.statement_date.isoformat() if b.statement_date else None,
        'due_date': b.due_date.isoformat(), 'days_left': (b.due_date - today).days,
        'total_due': money(b.total_due), 'minimum_due': money(b.minimum_due), 'paid_amount': money(b.paid_amount or 0),
        'remaining': money(left), 'minimum_remaining': money(min_left),
        'status': b.status if b.status == CardBillStatus.PAID or not b.paid_amount else 'PARTIALLY_PAID',
        'due_state': due_state(b, today), 'source': b.source,
        'paid_at': iso(b.paid_at), 'updated_at': iso(b.updated_at),
    }


def apply_payment(b, amount: Decimal):
    """Record `amount` paid towards bill `b` (caller commits). Closes it when nothing is left."""
    b.paid_amount = Decimal(b.paid_amount or 0) + Decimal(amount)
    if remaining(b) <= 0:
        b.status, b.paid_at = CardBillStatus.PAID, utcnow()
