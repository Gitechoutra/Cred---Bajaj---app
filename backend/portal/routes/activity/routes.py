"""
One activity feed for History, Search and Home: EMI payments (Cashfree), bill payments, credit card →
own bank transfers,
payments recorded on tracked loans and UPI codes handed to a UPI app — newest first.

    GET /activity?kind=EMI|BILL|TRANSFER|RECORDED|UPI&page=1&per_page=20
"""

from datetime import datetime, time

from fastapi import Depends, Request

from portal.helpers.auth import Auth, auth_required
from portal.helpers.bill_catalogue import CATEGORY_BY_CODE
from portal.helpers.responses import ok, server_error
from portal.helpers.validators import money
from portal.models.base import iso
from portal.models.bill_pay import BillPayments
from portal.models.card_transfers import CardTransfers
from portal.models.loan_payments import LoanPayments, PaymentStatus
from portal.models.qr_payments import QrPayments
from portal.models.tracked_loans import TrackedLoanPayments, TrackedLoans
from portal.routes.bills.routes import display_status
from portal.routes.tracked.routes import PRODUCTS

from . import logger, router

KINDS = ('EMI', 'BILL', 'TRANSFER', 'RECORDED', 'UPI')
EMI_STATUS = {'SUCCESS': ('Successful', 'success'), 'FAILED': ('Failed', 'danger'), 'PENDING': ('Pending', 'warning'),
              'CREATED': ('Awaiting payment', 'neutral')}
BILL_STATUS = {'PAID': ('Paid', 'success'), 'FAILED': ('Failed', 'danger'), 'PROCESSING': ('Processing', 'warning'),
               'AWAITING_PAYMENT': ('Awaiting payment', 'neutral')}


def _emi(p):
    loan = p.loan
    label, tone = EMI_STATUS.get(p.status, ('Pending', 'warning'))
    return {'id': f'emi:{p.public_id}', 'kind': 'EMI', 'at': p.created_at,
            'title': f'{loan.product_name or "Loan"} {loan.masked_number}' if loan else 'Loan payment',
            'subtitle': f'EMI payment · {p.receipt_number}', 'amount': money(p.total),
            'status': p.status, 'status_label': label, 'tone': tone,
            'href': f'/dashboard/loans/{loan.public_id}' if loan else None, 'ref': p.receipt_number}


def _bill(p):
    state = display_status(p)
    label, tone = BILL_STATUS.get(state, ('Processing', 'warning'))
    cat = CATEGORY_BY_CODE.get(p.category_code, {})
    return {'id': f'bill:{p.public_id}', 'kind': 'BILL', 'at': p.created_at, 'emoji': cat.get('emoji'),
            'title': p.biller_name or cat.get('name', 'Bill'), 'subtitle': f"{cat.get('name', 'Bill')} · {p.account_label}",
            'amount': money(p.total), 'status': state, 'status_label': label, 'tone': tone,
            'href': f'/dashboard/bill-pay/payments/{p.public_id}', 'ref': p.receipt_number}


TRANSFER_STATUS = {'SUCCESS': ('Transferred', 'success'), 'FAILED': ('Failed', 'danger'),
                   'PROCESSING': ('Processing', 'warning'), 'CREATED': ('Awaiting authorisation', 'neutral')}


def _transfer(t):
    label, tone = TRANSFER_STATUS.get(t.status, ('Processing', 'warning'))
    bank = t.bank_account
    return {'id': f'xfer:{t.public_id}', 'kind': 'TRANSFER', 'at': t.created_at, 'emoji': '🏦',
            'title': f"To {bank.bank_name or bank.ifsc} •••• {bank.last4}" if bank else 'Transfer to self',
            'subtitle': f"Card •••• {t.card.last4} → your bank · {t.txn_ref}" if t.card else f'Transfer to self · {t.txn_ref}',
            'amount': money(t.total), 'status': t.status, 'status_label': label, 'tone': tone,
            'href': f'/dashboard/bill-pay/transfers/{t.public_id}', 'ref': t.txn_ref}


def _recorded(p, loan):
    name = loan.nickname or PRODUCTS[loan.category].get(loan.product_key, 'Loan')
    return {'id': f'rec:{p.public_id}', 'kind': 'RECORDED', 'at': datetime.combine(p.paid_on, time.min),
            'title': name, 'subtitle': f"{'EMI' if p.kind == 'EMI' else 'Prepayment'} recorded · {loan.lender_name}",
            'amount': money(p.amount), 'status': 'RECORDED', 'status_label': 'Paid to lender', 'tone': 'neutral',
            'href': f'/dashboard/tracked/{loan.public_id}', 'ref': None}


def _upi(q):
    return {'id': f'upi:{q.public_id}', 'kind': 'UPI', 'at': q.created_at, 'title': q.payee_name or q.payee_vpa,
            'subtitle': f'Scan & pay · {q.payee_vpa}', 'amount': money(q.amount), 'status': q.status,
            'status_label': 'Opened in UPI app', 'tone': 'neutral', 'href': '/dashboard/history?tab=scan', 'ref': None}


@router.get('', summary='Activity feed',
            description='Every payment and transaction, newest first. Query: kind (EMI | BILL | RECORDED | UPI), '
                        'page, per_page (≤ 50).')
def activity(request: Request, auth: Auth = Depends(auth_required)):
    try:
        uid = auth.user.user_id

        def _int(name, default):
            try:
                return int(request.query_params.get(name, default))
            except (TypeError, ValueError):
                return default
        page, per_page = max(_int('page', 1), 1), min(max(_int('per_page', 20), 1), 50)
        kind = (request.query_params.get('kind') or '').upper()
        want = [kind] if kind in KINDS else list(KINDS)
        need = page * per_page                      # newest `need` of each source is enough to build this page

        sources = {
            'EMI': (LoanPayments.query.filter(LoanPayments.user_id == uid, LoanPayments.status != PaymentStatus.CANCELLED),
                    LoanPayments.created_at, lambda rows: [_emi(p) for p in rows]),
            'BILL': (BillPayments.query.filter(BillPayments.user_id == uid, BillPayments.status != PaymentStatus.CANCELLED),
                     BillPayments.created_at, lambda rows: [_bill(p) for p in rows]),
            'TRANSFER': (CardTransfers.query.filter(CardTransfers.user_id == uid, CardTransfers.status != 'CANCELLED'),
                         CardTransfers.created_at, lambda rows: [_transfer(t) for t in rows]),
            'RECORDED': (TrackedLoanPayments.query.join(TrackedLoans).filter(TrackedLoanPayments.user_id == uid)
                         .add_entity(TrackedLoans), TrackedLoanPayments.paid_on,
                         lambda rows: [_recorded(p, loan) for p, loan in rows]),
            'UPI': (QrPayments.query.filter(QrPayments.user_id == uid), QrPayments.created_at,
                    lambda rows: [_upi(q) for q in rows]),
        }
        items, total = [], 0
        for k in want:
            q, col, conv = sources[k]
            total += q.order_by(None).count()
            items += conv(q.order_by(col.desc()).limit(need).all())
        items.sort(key=lambda x: x['at'], reverse=True)
        chunk = items[(page - 1) * per_page: page * per_page]
        for x in chunk:
            x['at'] = iso(x['at'])
        return ok({'items': chunk, 'page': page, 'per_page': per_page, 'total': total,
                   'pages': max(1, -(-total // per_page))})
    except Exception:
        return server_error(logger, 'activity')
