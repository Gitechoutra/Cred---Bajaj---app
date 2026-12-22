"""Reconciliation: compare our records with the providers and repair what can be proven.

Checks open bill payments, collected payments whose biller is not confirmed, pending refunds and open
card transfers against the provider; re-posts missing ledger entries; and reports anything that does
not add up. It never marks a payment successful without the provider saying so.

Run by the scheduler, from the Admin panel, or `python manage.py reconcile`.
"""

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import and_, func, or_

from portal import db
from portal.helpers import gateways, settlement
from portal.helpers.gateway_base import GatewayError
from portal.models.base import utcnow
from portal.models.bill_pay import BillPayments, FulfilmentStatus, PaymentStatus
from portal.models.card_transfers import CardTransfers, TransferStatus
from portal.models.platform import LedgerEntries, ReconciliationRuns, Refunds, RefundState
from portal.providers.card_transfer import TransferProviderError
from portal.settings import app_logger

LIMIT = 100                              # per kind, per run
MAX_AGE = timedelta(days=30)
SETTLE_AFTER = timedelta(minutes=5)      # younger payments are still being handled by the app itself
EXPIRE_AFTER = timedelta(hours=24)
# A checkout the customer closed can still be paid afterwards (e.g. a UPI request approved on the phone a minute
# later). Webhooks report that; until they are set up, recently cancelled payments are asked about again.
RECHECK_CANCELLED = timedelta(hours=3)


def run(staff_id=None):
    from portal.routes.bills.routes import fulfil, reconcile_fulfilment, reconcile_gateway
    from portal.routes.card_transfers.routes import reconcile as reconcile_transfer
    rec = ReconciliationRuns(started_by=staff_id)
    db.session.add(rec)
    db.session.commit()
    rid, problems, n = rec.run_id, [], {'checked': 0, 'updated': 0, 'errors': 0}
    now = utcnow()

    def each(model, pk, ids, ref, fn, state):
        for i in ids:
            n['checked'] += 1
            row = db.session.get(model, i)
            before, label = state(row), ref(row)
            try:
                fn(row)
                db.session.commit()
                if state(row) != before:
                    n['updated'] += 1
            except (GatewayError, TransferProviderError, ValueError) as e:
                db.session.rollback()
                n['errors'] += 1
                problems.append({'ref': label, 'problem': f'Could not be checked: {str(e)[:120] or e.__class__.__name__}'})
            except Exception:                                # noqa: BLE001  one record never stops the run
                db.session.rollback()
                n['errors'] += 1
                app_logger.exception(f'[reconcile] {label}')
                problems.append({'ref': label, 'problem': 'Unexpected error (see the server log).'})

    B, S, F = BillPayments, PaymentStatus, FulfilmentStatus

    def bill(p):
        if gateways.for_payment(p).configured() and (p.status in S.OPEN or p.status == S.CANCELLED):
            reconcile_gateway(p)
            if p.status == S.CREATED and now - p.created_at > EXPIRE_AFTER:
                p.status, p.failure_reason = S.CANCELLED, 'The payment window expired.'
                settlement.sync_bill(p)
            db.session.commit()
        fulfil(p)
        reconcile_fulfilment(p)
        settlement.sync_bill(p)

    ids = [x for (x,) in db.session.query(B.bill_payment_id).filter(
        B.created_at < now - SETTLE_AFTER, B.created_at > now - MAX_AGE,
        or_(B.status.in_(S.OPEN), and_(B.status == S.SUCCESS, B.fulfilment_status.in_([F.NOT_STARTED, F.PENDING])),
            and_(B.status == S.CANCELLED, B.created_at > now - RECHECK_CANCELLED)))
        .order_by(B.created_at).limit(LIMIT)]
    each(B, 'bill_payment_id', ids, lambda p: p.receipt_number, bill, lambda p: (p.status, p.fulfilment_status, p.refund_status))

    ids = [x for (x,) in db.session.query(Refunds.refund_pk).filter(Refunds.status == RefundState.PENDING).limit(LIMIT)]
    each(Refunds, 'refund_pk', ids, lambda r: r.refund_id, settlement.check_refund, lambda r: r.status)

    ids = [x for (x,) in db.session.query(CardTransfers.transfer_id).filter(
        CardTransfers.status.in_(TransferStatus.OPEN), CardTransfers.created_at < now - SETTLE_AFTER).limit(LIMIT)]
    each(CardTransfers, 'transfer_id', ids, lambda t: t.txn_ref, reconcile_transfer, lambda t: t.status)

    # Settled payments without ledger entries (e.g. paid before the ledger existed).
    posted = db.session.query(LedgerEntries.txn_ref).filter(LedgerEntries.event == 'COLLECTION')
    for p in B.query.filter(B.status == S.SUCCESS, B.receipt_number.notin_(posted)).limit(LIMIT * 5):
        settlement._post_collection(p.receipt_number, p, 'GATEWAY')
        if p.fulfilment_status == F.SUCCESS:
            settlement._post_settlement(p.receipt_number, p)
        n['updated'] += 1
    for t in CardTransfers.query.filter(CardTransfers.status == TransferStatus.SUCCESS, CardTransfers.txn_ref.notin_(posted)).limit(LIMIT):
        settlement.sync_transfer(t)
        n['updated'] += 1
    db.session.commit()
    problems += mismatches()

    rec = db.session.get(ReconciliationRuns, rid)
    rec.finished_at, rec.checked, rec.updated, rec.errors = utcnow(), n['checked'], n['updated'], n['errors']
    rec.mismatches = problems[:200] or None
    db.session.commit()
    return rec


def mismatches():
    """Records that do not add up and need a person."""
    out = []
    B, S, F = BillPayments, PaymentStatus, FulfilmentStatus
    zero = Decimal('0')
    total = B.amount + B.fee + B.provider_charge + B.tax - B.discount
    for p in B.query.filter(func.abs(B.total - total) >= 0.005).limit(50):
        out.append({'ref': p.receipt_number, 'problem': 'The total does not equal amount + charges − discount.'})
    sums = {}
    for ref, ev, d, x in db.session.query(LedgerEntries.txn_ref, LedgerEntries.event, LedgerEntries.direction,
                                          func.sum(LedgerEntries.amount)).group_by(
            LedgerEntries.txn_ref, LedgerEntries.event, LedgerEntries.direction):
        sums.setdefault((ref, ev), {})[d] = Decimal(str(x))
    for (ref, ev), v in sums.items():
        if abs(v.get('DEBIT', zero) - v.get('CREDIT', zero)) >= Decimal('0.005'):
            out.append({'ref': ref, 'problem': f'Ledger {ev} does not balance.'})
    stuck = utcnow() - timedelta(hours=24)
    for p in B.query.filter(B.status == S.SUCCESS, B.fulfilment_status.in_([F.NOT_STARTED, F.PENDING]), B.completed_at < stuck).limit(50):
        out.append({'ref': p.receipt_number, 'problem': 'Collected over 24 hours ago; the biller is still not confirmed.'})
    for r in Refunds.query.filter(Refunds.status == RefundState.FAILED).limit(50):
        out.append({'ref': r.payment.receipt_number, 'problem': f'Refund of ₹{r.amount} failed and needs a retry.'})
    return out
