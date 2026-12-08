"""
One activity feed for History, Search and Home: bill payments, credit card → own bank transfers
and UPI codes handed to a UPI app — newest first.

    GET /activity?kind=BILL|TRANSFER|UPI&page=1&per_page=20
"""

from fastapi import Depends, Request

from portal.helpers.auth import Auth, auth_required
from portal.helpers.bill_catalogue import CATEGORY_BY_CODE
from portal.helpers.responses import ok, server_error
from portal.helpers.validators import money
from portal.models.base import iso
from portal.models.bill_pay import BillPayments, PaymentStatus
from portal.models.card_transfers import CardTransfers
from portal.models.qr_payments import QrPayments
from portal.routes.bills.routes import display_status

from . import logger, router

KINDS = ('BILL', 'TRANSFER', 'UPI')
BILL_STATUS = {'PAID': ('Paid', 'success'), 'FAILED': ('Failed', 'danger'), 'PROCESSING': ('Processing', 'warning'),
               'AWAITING_PAYMENT': ('Awaiting payment', 'neutral')}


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


def _upi(q):
    return {'id': f'upi:{q.public_id}', 'kind': 'UPI', 'at': q.created_at, 'title': q.payee_name or q.payee_vpa,
            'subtitle': f'Scan & pay · {q.payee_vpa}', 'amount': money(q.amount), 'status': q.status,
            'status_label': 'Opened in UPI app', 'tone': 'neutral', 'href': '/dashboard/history?tab=scan', 'ref': None}


@router.get('', summary='Activity feed',
            description='Every payment and transaction, newest first. Query: kind (BILL | TRANSFER | UPI), '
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
            'BILL': (BillPayments.query.filter(BillPayments.user_id == uid, BillPayments.status != PaymentStatus.CANCELLED),
                     BillPayments.created_at, lambda rows: [_bill(p) for p in rows]),
            'TRANSFER': (CardTransfers.query.filter(CardTransfers.user_id == uid, CardTransfers.status != 'CANCELLED'),
                         CardTransfers.created_at, lambda rows: [_transfer(t) for t in rows]),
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
