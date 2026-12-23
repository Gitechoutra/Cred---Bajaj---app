"""What follows from a payment's state: ledger entries, rewards, refunds and customer notifications.

`sync_bill(txn)` / `sync_transfer(t)` can be called any number of times, from the webhook, a status
check, the app or a reconciliation run: everything they write has a unique key. The caller commits.

Ledger accounts (double entry, per txn_ref and event):
    COLLECTION   debit GATEWAY (what the customer paid) + PROMO_EXPENSE (discount)
                 credit BILLER_PAYABLE + FEE_REVENUE + TAX_PAYABLE + PROVIDER_CHARGES
    SETTLEMENT   debit BILLER_PAYABLE, credit BILLER_SETTLED
    REFUND:<id>  debit REFUNDS, credit GATEWAY
"""

from decimal import Decimal

from sqlalchemy.exc import IntegrityError

from portal import db
from portal.helpers import gateways, rewards, scratch
from portal.helpers.bill_catalogue import CATEGORY_BY_CODE
from portal.helpers.gateway_base import GatewayError
from portal.helpers.validators import money
from portal.models.base import utcnow
from portal.models.bill_pay import FulfilmentStatus, PaymentStatus, RefundStatus
from portal.models.card_transfers import TransferStatus
from portal.models.platform import AppNotifications, LedgerEntries, Refunds, RefundState
from portal.settings import app_logger

CENT = Decimal('0.01')
ZERO = Decimal('0')


# ── ledger ──────────────────────────────────────────────────────────────────

def _post(txn_ref, event, user_id, lines):
    """lines: [(account, 'DEBIT'|'CREDIT', amount)]. Balanced, and posted once."""
    lines = [(a, d, Decimal(x).quantize(CENT)) for a, d, x in lines if Decimal(x or 0) > 0]
    if sum(x for _, d, x in lines if d == 'DEBIT') != sum(x for _, d, x in lines if d == 'CREDIT'):
        app_logger.error(f'[ledger] {txn_ref} {event} does not balance — not posted')
        return False
    if not lines or LedgerEntries.query.filter_by(txn_ref=txn_ref, event=event).first():
        return False
    try:
        with db.session.begin_nested():
            db.session.add_all([LedgerEntries(txn_ref=txn_ref, event=event, account=a, direction=d, amount=x, user_id=user_id)
                                for a, d, x in lines])
        return True
    except IntegrityError:
        return False


def _post_collection(ref, t, via):
    _post(ref, 'COLLECTION', t.user_id, [
        (via, 'DEBIT', t.total), ('PROMO_EXPENSE', 'DEBIT', t.discount),
        ('BILLER_PAYABLE', 'CREDIT', t.amount), ('FEE_REVENUE', 'CREDIT', t.fee), ('TAX_PAYABLE', 'CREDIT', t.tax),
        ('PROVIDER_CHARGES', 'CREDIT', t.provider_charge)])


def _post_settlement(ref, t):
    _post(ref, 'SETTLEMENT', t.user_id, [('BILLER_PAYABLE', 'DEBIT', t.amount), ('BILLER_SETTLED', 'CREDIT', t.amount)])


# ── customer notifications ──────────────────────────────────────────────────

def notify(user_id, kind, ref_key, title, body=None, path=None):
    """One in-app notification per ref_key. The caller commits."""
    if AppNotifications.query.filter_by(user_id=user_id, ref_key=ref_key[:80]).first():
        return False
    try:
        with db.session.begin_nested():
            db.session.add(AppNotifications(user_id=user_id, kind=kind, ref_key=ref_key[:80], title=title[:120],
                                            body=(body or None) and body[:400], path=path))
        return True
    except IntegrityError:
        return False


def _inr(v):
    return f'₹{Decimal(v):,.2f}'


# ── bill payments ───────────────────────────────────────────────────────────

def sync_bill(txn):
    ref, uid = txn.receipt_number, txn.user_id
    S, F = PaymentStatus, FulfilmentStatus
    name = CATEGORY_BY_CODE.get(txn.category_code, {}).get('name', 'Bill')
    who = txn.biller_name or name
    path = f'/dashboard/bill-pay/payments/{txn.public_id}'
    if txn.status in (S.FAILED, S.CANCELLED):
        rewards.release(uid, ref)
        if txn.status == S.FAILED:
            notify(uid, 'PAYMENT', f'FAILED:{ref}', f'{who}: payment failed',
                   f'{_inr(txn.total)} was not collected. {txn.failure_reason or ""}'.strip(), path)
        return
    if txn.status != S.SUCCESS:
        return
    rewards.collected(uid, ref)
    _post_collection(ref, txn, 'GATEWAY')
    if txn.fulfilment_status == F.SUCCESS:
        _post_settlement(ref, txn)
        if txn.refund_status != RefundStatus.REFUNDED:
            pts = rewards.paid(uid, ref, txn.amount, name)
            scratch.issue(uid, ref, txn.amount, txn.category_code)
            notify(uid, 'PAYMENT', f'PAID:{ref}', f'{who}: paid',
                   f'{_inr(txn.amount)} paid.' + (f' You earned {pts} points.' if pts else ''), path)
    elif txn.fulfilment_status == F.FAILED:
        notify(uid, 'REFUND', f'REFUND:{ref}', f'{who}: not paid, refund started' if txn.refund_status != RefundStatus.FAILED
               else f'{who}: not paid', f'{txn.fulfilment_message or "The biller could not be paid."} '
               f'{_inr(txn.total)} goes back to the way you paid.', path)


def sync_transfer(t):
    if t.provider == 'sandbox':
        # Practice mode moved no money: nothing goes in the ledger, and the notice says so.
        if t.status == TransferStatus.SUCCESS:
            notify(t.user_id, 'PAYMENT', f'PAID:{t.txn_ref}', 'Test transfer finished – no money sent',
                   f'This was a practice transfer of {_inr(t.amount)}. No card was charged and no bank was credited.',
                   f'/dashboard/bill-pay/transfers/{t.public_id}')
        elif t.status == TransferStatus.FAILED:
            notify(t.user_id, 'PAYMENT', f'FAILED:{t.txn_ref}', 'Test transfer declined', t.failure_reason,
                   f'/dashboard/bill-pay/transfers/{t.public_id}')
        return
    if t.status == TransferStatus.SUCCESS:
        _post_collection(t.txn_ref, t, 'TRANSFER_PROVIDER')
        _post_settlement(t.txn_ref, t)
        notify(t.user_id, 'PAYMENT', f'PAID:{t.txn_ref}', 'Money sent to your bank account',
               f'{_inr(t.amount)} was credited.', f'/dashboard/bill-pay/transfers/{t.public_id}')
    elif t.status == TransferStatus.FAILED:
        notify(t.user_id, 'PAYMENT', f'FAILED:{t.txn_ref}', 'Transfer failed', t.failure_reason,
               f'/dashboard/bill-pay/transfers/{t.public_id}')


# ── refunds ─────────────────────────────────────────────────────────────────

def refundable(txn):
    """What can still be refunded on a collected payment."""
    if txn.status != PaymentStatus.SUCCESS:
        return ZERO
    done = sum((Decimal(r.amount) for r in Refunds.query.filter(Refunds.bill_payment_id == txn.bill_payment_id,
                                                              Refunds.status.in_(RefundState.COUNTED))), ZERO)
    return max(ZERO, Decimal(txn.total) - done)


def _refund_totals(txn):
    """Keep bill_payments.refund_status in step with its refunds."""
    rows = Refunds.query.filter_by(bill_payment_id=txn.bill_payment_id).order_by(Refunds.refund_pk).all()
    if not rows:
        return
    done = sum((Decimal(r.amount) for r in rows if r.status == RefundState.SUCCESS), ZERO)
    if done >= Decimal(txn.total):
        txn.refund_status = RefundStatus.REFUNDED
    elif any(r.status == RefundState.PENDING for r in rows):
        txn.refund_status = RefundStatus.REQUESTED
    elif done > 0:
        txn.refund_status = RefundStatus.PARTIAL
    else:
        txn.refund_status = RefundStatus.FAILED
    ref = next((r.provider_ref for r in reversed(rows) if r.provider_ref), None)
    txn.refund_ref = ref or txn.refund_ref


def _send(r, txn):
    try:
        ref, state = gateways.for_payment(txn).refund(txn, refund_id=r.refund_id, amount=Decimal(r.amount),
                                                      note=f'{r.reason or "Refund"} ({txn.receipt_number})')
        r.provider_ref = str(ref or r.refund_id)[:64]
        r.status, r.error = RefundState.PENDING, None
        apply_refund_state(r, txn, state)
    except GatewayError as e:
        r.status, r.error = RefundState.FAILED, str(e)[:255]
        app_logger.error(f'[refund] {r.refund_id} failed: {e}')
    _refund_totals(txn)


def start_refund(txn, amount, reason, staff_id=None):
    """Create a refund row and ask the gateway for it. The caller commits."""
    n = Refunds.query.filter_by(bill_payment_id=txn.bill_payment_id).count()
    rid = f'RF{txn.receipt_number}' + (f'-{n}' if n else '')
    r = Refunds(bill_payment_id=txn.bill_payment_id, user_id=txn.user_id, refund_id=rid[:40], amount=Decimal(amount).quantize(CENT),
                reason=(reason or '')[:255] or None, initiated_by=staff_id)
    db.session.add(r)
    db.session.flush()
    _send(r, txn)
    return r


def retry_refund(r):
    """Ask again for a refund that could not be created. Same refund id, so the gateway cannot pay it twice."""
    if r.status == RefundState.FAILED:
        _send(r, r.payment)
    return r


def apply_refund_state(r, txn, gateway_status):
    """Gateway truth → refund row."""
    st = str(gateway_status or '').upper()
    if r.status == RefundState.SUCCESS:
        return
    if st == 'SUCCESS':
        r.status, r.completed_at, r.error = RefundState.SUCCESS, utcnow(), None
        _post(txn.receipt_number, f'REFUND:{r.refund_id}'[:48], txn.user_id, [('REFUNDS', 'DEBIT', r.amount), ('GATEWAY', 'CREDIT', r.amount)])
        notify(txn.user_id, 'REFUND', f'REFUNDED:{r.refund_id}', 'Refund completed', f'{_inr(r.amount)} was returned to the way you paid.',
               f'/dashboard/bill-pay/payments/{txn.public_id}')
    elif st in ('FAILED', 'CANCELLED'):
        r.status, r.error = RefundState.FAILED, f'Gateway status: {st}'
    _refund_totals(txn)
    if txn.refund_status == RefundStatus.REFUNDED:
        rewards.refunded(txn.user_id, txn.receipt_number)
        scratch.refunded(txn.receipt_number)
        if txn.fulfilment_status != FulfilmentStatus.SUCCESS:
            rewards.release(txn.user_id, txn.receipt_number)


def check_refund(r):
    """Ask the gateway how a refund is going."""
    if r.status == RefundState.PENDING:
        apply_refund_state(r, r.payment, gateways.for_payment(r.payment).refund_status(r))
    return r


def refund_webhook(data):
    """Cashfree's REFUND_STATUS_WEBHOOK. True when it was about one of our refunds."""
    d = data.get('refund') if isinstance(data.get('refund'), dict) else {}
    r = Refunds.query.filter_by(refund_id=str(d.get('refund_id') or '')[:40]).first()
    if r is None or r.payment.provider != 'CASHFREE' or str(d.get('order_id') or '') != r.payment.provider_order_id:
        return False
    try:
        if d.get('refund_amount') is not None and Decimal(str(d['refund_amount'])).quantize(CENT) != Decimal(r.amount):
            app_logger.error(f'[refund] webhook amount does not match {r.refund_id}')
            return False
    except ArithmeticError:
        return False
    apply_refund_state(r, r.payment, d.get('refund_status'))
    return True


def razorpay_refund_webhook(entity):
    """refund.created / refund.processed / refund.failed. True when it was about one of our refunds."""
    notes = entity.get('notes') if isinstance(entity.get('notes'), dict) else {}
    r = Refunds.query.filter_by(refund_id=str(notes.get('refund_id') or '')[:40]).first()
    if r is None or r.payment.provider != 'RAZORPAY' or entity.get('payment_id') != r.payment.provider_payment_id:
        return False
    if entity.get('amount') != int(Decimal(r.amount) * 100):
        app_logger.error(f'[refund] webhook amount does not match {r.refund_id}')
        return False
    if entity.get('status') == 'failed' and entity.get('id') != r.provider_ref:
        return True                                          # an earlier try; a retry replaced it
    if r.status == RefundState.FAILED and entity.get('status') != 'failed':
        r.status, r.error = RefundState.PENDING, None        # our request timed out, but Razorpay did create it
    r.provider_ref = str(entity.get('id') or r.provider_ref)[:64]
    apply_refund_state(r, r.payment, gateways.rz.REFUND_STATUS.get(entity.get('status')))
    return True


def serialize_refund(r):
    from portal.models.base import iso
    return {'id': r.public_id, 'refund_id': r.refund_id, 'amount': money(r.amount), 'status': r.status, 'reason': r.reason,
            'provider_ref': r.provider_ref, 'error': r.error, 'created_at': iso(r.created_at), 'completed_at': iso(r.completed_at)}
