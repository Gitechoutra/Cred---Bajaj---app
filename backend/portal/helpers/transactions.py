"""One shape for every kind of transaction: bill payments, card-to-bank transfers, UPI hand-offs and
loan payments the customer recorded. Used by /transactions (list, detail, CSV, receipt).

Statuses: CREATED PENDING PROCESSING SUCCESSFUL FAILED CANCELLED REFUND_INITIATED PARTIALLY_REFUNDED
REFUNDED — plus HANDED_OFF (a UPI code opened in another app: its outcome is not known here) and
RECORDED (a loan payment the customer noted; no money moved through Kredo).
"""

from datetime import datetime, time, timedelta
from decimal import Decimal

from portal.helpers.bill_catalogue import CATEGORY_BY_CODE
from portal.helpers.dates import IST
from portal.helpers.validators import money
from portal.models.base import iso
from portal.models.bill_pay import BillPayments, FulfilmentStatus, PaymentStatus, RefundStatus
from portal.models.card_transfers import CardTransfers, TransferStatus
from portal.models.qr_payments import QrPayments
from portal.models.tracked_loans import TrackedLoanPayments, TrackedLoans

KINDS = {'BILL': 'Bill payment', 'TRANSFER': 'Card to bank transfer', 'UPI': 'UPI hand-off', 'LOAN': 'Loan payment recorded'}
STATUSES = {
    'CREATED': ('Created', 'neutral'), 'PENDING': ('Pending', 'warning'), 'PROCESSING': ('Processing', 'warning'),
    'SUCCESSFUL': ('Successful', 'success'), 'FAILED': ('Failed', 'danger'), 'CANCELLED': ('Cancelled', 'neutral'),
    'REFUND_INITIATED': ('Refund initiated', 'warning'), 'PARTIALLY_REFUNDED': ('Partially refunded', 'warning'),
    'REFUNDED': ('Refunded', 'neutral'), 'HANDED_OFF': ('Opened in UPI app', 'neutral'), 'RECORDED': ('Recorded', 'neutral'),
}
CAP = 2000                      # newest rows of each kind considered


def bill_status(p):
    if p.refund_status == RefundStatus.REFUNDED:
        return 'REFUNDED'
    if p.refund_status == RefundStatus.PARTIAL:
        return 'PARTIALLY_REFUNDED'
    if p.refund_status == RefundStatus.REQUESTED:
        return 'REFUND_INITIATED'
    if p.status == PaymentStatus.CANCELLED:
        return 'CANCELLED'
    if p.status == PaymentStatus.FAILED or p.fulfilment_status == FulfilmentStatus.FAILED:
        return 'FAILED'
    if p.status == PaymentStatus.SUCCESS:
        return 'SUCCESSFUL' if p.fulfilment_status == FulfilmentStatus.SUCCESS else 'PROCESSING'
    return 'PENDING' if p.status == PaymentStatus.PENDING else 'CREATED'


def transfer_status(t):
    return {TransferStatus.SUCCESS: 'SUCCESSFUL', TransferStatus.FAILED: 'FAILED', TransferStatus.CANCELLED: 'CANCELLED',
            TransferStatus.CREATED: 'CREATED'}.get(t.status, 'PROCESSING')


def _finish(x):
    label, tone = STATUSES[x['status']]
    return {**x, 'status_label': label, 'tone': tone, 'kind_label': KINDS[x['kind']]}


def from_bill(p):
    cat = CATEGORY_BY_CODE.get(p.category_code, {})
    return _finish({
        'id': f'bill-{p.public_id}', 'kind': 'BILL', 'transaction_id': p.receipt_number, 'category': p.category_code,
        'category_name': cat.get('name', p.category_code), 'emoji': cat.get('emoji'), 'title': p.biller_name or cat.get('name', 'Bill'),
        'subtitle': f"{cat.get('name', 'Bill')} · {p.account_label}", 'amount': money(p.amount), 'fee': money(p.fee), 'tax': money(p.tax),
        'provider_charge': money(p.provider_charge), 'discount': money(p.discount), 'total': money(p.total),
        'method': p.payment_method or 'credit_card', 'card_last4': p.card_last4_used or (p.card.last4 if p.card else None),
        'provider': p.provider, 'provider_ref': p.provider_payment_id, 'biller_ref': p.fulfilment_ref,
        'status': bill_status(p), 'failure_reason': p.failure_reason or (p.fulfilment_message if p.fulfilment_status == 'FAILED' else None),
        'refund_status': p.refund_status, 'refund_ref': p.refund_ref, '_at': p.created_at, '_done': p.fulfilled_at or p.completed_at,
        '_card': p.card_id, 'href': f'/dashboard/bill-pay/payments/{p.public_id}', 'receipt': p.status != PaymentStatus.CANCELLED,
    })


def from_transfer(t):
    bank, card = t.bank_account, t.card
    return _finish({
        'id': f'transfer-{t.public_id}', 'kind': 'TRANSFER', 'transaction_id': t.txn_ref, 'category': 'CARD_TRANSFER',
        'category_name': 'Card to bank transfer', 'emoji': '🏦',
        'title': f'To {bank.bank_name or bank.ifsc} •••• {bank.last4}' if bank else 'Transfer to self',
        'subtitle': f"{t.bill_name + ' · ' if t.bill_name else ''}Card •••• {card.last4}" if card else (t.bill_name or ''),
        'amount': money(t.amount), 'fee': money(t.fee), 'tax': money(t.tax), 'provider_charge': money(t.provider_charge),
        'discount': money(t.discount), 'total': money(t.total), 'method': 'credit_card', 'card_last4': card.last4 if card else None,
        'provider': t.provider, 'provider_ref': t.provider_ref, 'biller_ref': t.bank_ref, 'status': transfer_status(t),
        'failure_reason': t.failure_reason, 'refund_status': None, 'refund_ref': None, '_at': t.created_at, '_done': t.completed_at,
        '_card': t.card_id, 'href': f'/dashboard/bill-pay/transfers/{t.public_id}', 'receipt': t.status != TransferStatus.CANCELLED,
    })


_NONE = {'fee': None, 'tax': None, 'provider_charge': None, 'discount': None, 'card_last4': None, 'provider': None, 'provider_ref': None,
         'biller_ref': None, 'failure_reason': None, 'refund_status': None, 'refund_ref': None, '_done': None, '_card': None, 'receipt': False}


def from_upi(q):
    return _finish({**_NONE, 'id': f'upi-{q.public_id}', 'kind': 'UPI', 'transaction_id': None, 'category': 'UPI', 'category_name': 'UPI',
                    'emoji': '📷', 'title': q.payee_name or q.payee_vpa, 'subtitle': q.payee_vpa, 'amount': money(q.amount),
                    'total': money(q.amount), 'method': 'upi_app', 'status': 'HANDED_OFF', '_at': q.created_at,
                    'href': '/dashboard/history?tab=scan'})


def from_loan(p, loan):
    from portal.routes.tracked.routes import PRODUCTS
    name = loan.nickname or PRODUCTS[loan.category].get(loan.product_key, 'Loan')
    return _finish({**_NONE, 'id': f'loan-{p.public_id}', 'kind': 'LOAN', 'transaction_id': None, 'category': 'LOAN',
                    'category_name': 'Loan EMI' if p.kind == 'EMI' else 'Loan prepayment', 'emoji': '🏦', 'title': name,
                    'subtitle': loan.lender_name, 'amount': money(p.amount), 'total': money(p.amount), 'method': 'paid_to_lender',
                    'status': 'RECORDED', '_at': datetime.combine(p.paid_on, time(6, 30)), 'href': f'/dashboard/tracked/{loan.public_id}'})


def collect(user_id, kinds=None, start=None, end=None, card_id=None):
    """Every transaction of a customer, newest first (dates are India calendar days)."""
    lo = datetime.combine(start, time.min) - IST if start else None
    hi = datetime.combine(end + timedelta(days=1), time.min) - IST if end else None

    def rows(model, col=None):
        col = col if col is not None else model.created_at
        q = model.query.filter(model.user_id == user_id)
        if lo is not None:
            q = q.filter(col >= lo)
        if hi is not None:
            q = q.filter(col < hi)
        if card_id is not None:
            q = q.filter(model.card_id == card_id)
        return q.order_by(col.desc()).limit(CAP)

    want = kinds or list(KINDS)
    out = []
    if 'BILL' in want:
        out += [from_bill(p) for p in rows(BillPayments)]
    if 'TRANSFER' in want:
        out += [from_transfer(t) for t in rows(CardTransfers)]
    if card_id is None:
        if 'UPI' in want:
            out += [from_upi(q) for q in rows(QrPayments)]
        if 'LOAN' in want:
            q = TrackedLoanPayments.query.join(TrackedLoans).filter(TrackedLoanPayments.user_id == user_id).add_entity(TrackedLoans)
            if start:
                q = q.filter(TrackedLoanPayments.paid_on >= start)
            if end:
                q = q.filter(TrackedLoanPayments.paid_on <= end)
            out += [from_loan(p, loan) for p, loan in q.order_by(TrackedLoanPayments.paid_on.desc()).limit(CAP)]
    out.sort(key=lambda x: x['_at'], reverse=True)
    return out


def matches(x, status=None, category=None, text=None, lo: Decimal = None, hi: Decimal = None):
    if status and x['status'] not in status:
        return False
    if category and x['category'] != category:
        return False
    total = Decimal(x['total'] or 0)
    if (lo is not None and total < lo) or (hi is not None and total > hi):
        return False
    if text:
        hay = ' '.join(str(x.get(k) or '') for k in ('title', 'subtitle', 'transaction_id', 'category_name', 'provider_ref', 'biller_ref')).lower()
        if text.lower() in hay:
            return True
        # An amount: "1234", "1,234", "₹1,234.50" find a payment of that amount (or total).
        typed = text.replace(',', '').replace('₹', '').replace('rs', '').strip()
        if typed and all(ch.isdigit() or ch == '.' for ch in typed) and typed.count('.') <= 1:
            return any(str(x.get(k) or '').startswith(typed) for k in ('amount', 'total'))
        return False
    return True


def public(x):
    return {**{k: v for k, v in x.items() if not k.startswith('_')}, 'created_at': iso(x['_at']), 'completed_at': iso(x['_done'])}


def find(user_id, txn_id):
    """One transaction by its list id (kind-publicid). (public dict, record) or (None, None)."""
    kind, _, pid = str(txn_id).partition('-')
    pid = pid[:32]
    if kind == 'bill':
        p = BillPayments.query.filter_by(public_id=pid, user_id=user_id).first()
        return (from_bill(p), p) if p else (None, None)
    if kind == 'transfer':
        t = CardTransfers.query.filter_by(public_id=pid, user_id=user_id).first()
        return (from_transfer(t), t) if t else (None, None)
    if kind == 'upi':
        q = QrPayments.query.filter_by(public_id=pid, user_id=user_id).first()
        return (from_upi(q), q) if q else (None, None)
    if kind == 'loan':
        r = TrackedLoanPayments.query.filter_by(public_id=pid, user_id=user_id).first()
        return (from_loan(r, r.loan), r) if r else (None, None)
    return None, None
