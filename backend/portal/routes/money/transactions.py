"""Every transaction of the customer: list, one, export (Excel or CSV), PDF receipt."""

import csv
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from fastapi import Depends, Request
from fastapi.responses import Response

from portal.helpers import receipt_pdf, settlement, xlsx
from portal.helpers.auth import Auth, auth_required
from portal.helpers.dates import IST, today_ist
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.transactions import KINDS, STATUSES, collect, find, matches, public
from portal.models.linked_cards import LinkedCards
from portal.models.platform import Refunds
from portal.ratelimit import rate_limit
from portal.settings import config

from . import logger, router


def _args(request, user):
    """Filters from the query string → (collect kwargs, match kwargs, error)."""
    p = request.query_params

    def day(name):
        v = p.get(name)
        if not v:
            return None
        return date.fromisoformat(v[:10])

    def amount(name):
        v = p.get(name)
        d = Decimal(v) if v else None
        if d is not None and not d.is_finite():
            raise InvalidOperation
        return d
    try:
        start, end, lo, hi = day('from'), day('to'), amount('min'), amount('max')
    except (ValueError, InvalidOperation):
        return None, None, fail('Check the dates and amounts in your filters.', 400, code='VALIDATION_ERROR')
    kinds = [k for k in (p.get('kind') or '').upper().split(',') if k in KINDS] or None
    status = [s for s in (p.get('status') or '').upper().split(',') if s in STATUSES] or None
    card = None
    if p.get('card_id'):
        c = LinkedCards.query.filter_by(public_id=p['card_id'][:32], user_id=user.user_id).first()
        card = c.card_id if c else -1
    return ({'kinds': kinds, 'start': start, 'end': end, 'card_id': card},
            {'status': status, 'category': (p.get('category') or '').upper()[:30] or None, 'text': (p.get('q') or '').strip()[:60] or None,
             'lo': lo, 'hi': hi}, None)


@router.get('/transactions', summary='My transactions',
            description='Newest first. Query: kind (BILL,TRANSFER,UPI,LOAN), status, category, q, from, to (YYYY-MM-DD), min, max, '
                        'card_id, page, per_page (≤ 50).')
def transactions(request: Request, auth: Auth = Depends(auth_required)):
    try:
        what, how, err = _args(request, auth.user)
        if err:
            return err
        every = collect(auth.user.user_id, **what)
        rows = [x for x in every if matches(x, **how)]

        def num(name, default):
            try:
                return int(request.query_params.get(name, default))
            except ValueError:
                return default
        per = min(max(num('per_page', 20), 1), 50)
        page = max(num('page', 1), 1)
        spent = sum((Decimal(x['total'] or 0) for x in rows if x['status'] == 'SUCCESSFUL'), Decimal('0'))
        cats = sorted({(x['category'], x['category_name']) for x in every if x['kind'] != 'LOAN'}, key=lambda c: c[1])
        return ok({'transactions': [public(x) for x in rows[(page - 1) * per: page * per]], 'total': len(rows), 'page': page,
                   'pages': max(1, -(-len(rows) // per)), 'successful_total': f'{spent:.2f}',
                   'categories': [{'code': c, 'name': n} for c, n in cats] + ([{'code': 'LOAN', 'name': 'Loans'}]
                                                                             if any(x['kind'] == 'LOAN' for x in every) else []),
                   'statuses': [{'code': k, 'label': v[0]} for k, v in STATUSES.items()]})
    except Exception:
        return server_error(logger, 'transactions')


def _cell(v):
    """A cell a spreadsheet will not run as a formula."""
    v = '' if v is None else str(v)
    return "'" + v if v[:1] in ('=', '+', '-', '@', '\t', '\r') else v


METHODS = {'credit_card': 'Credit card', 'debit_card': 'Debit card', 'card': 'Card', 'upi': 'UPI', 'upi_app': 'UPI app',
           'net_banking': 'Net banking', 'netbanking': 'Net banking', 'wallet': 'Wallet', 'paid_to_lender': 'Paid to lender',
           'emi': 'Card EMI', 'cardless_emi': 'Cardless EMI', 'pay_later': 'Pay later', 'paylater': 'Pay later'}
CARD_METHODS = ('credit_card', 'debit_card', 'card', 'emi')


def method_label(x):
    """How it was paid, in words. A card shows only its last 4 digits."""
    code = (x.get('method') or '').lower()
    name = METHODS.get(code) or code.replace('_', ' ').capitalize() or '—'
    return f"{name} •••• {x['card_last4']}" if x.get('card_last4') and code in CARD_METHODS else name


# The export's columns, the same in Excel and CSV: (header, Excel kind, Excel width)
EXPORT_COLUMNS = [
    ('Transaction ID', xlsx.TEXT, 22), ('Date & time (IST)', xlsx.DATETIME, 20), ('Description', xlsx.TEXT, 42),
    ('Category', xlsx.TEXT, 18), ('Type', xlsx.TEXT, 20), ('Payment method', xlsx.TEXT, 22),
    ('Amount (₹)', xlsx.MONEY, 14), ('Platform fee (₹)', xlsx.MONEY, 15), ('Provider charge (₹)', xlsx.MONEY, 17),
    ('Tax on fee (₹)', xlsx.MONEY, 14), ('Discount (₹)', xlsx.MONEY, 13), ('Total amount (₹)', xlsx.MONEY, 16),
    ('Status', xlsx.TEXT, 18), ('Payment reference', xlsx.TEXT, 26), ('Biller / bank reference', xlsx.TEXT, 24),
    ('Refund', xlsx.TEXT, 16), ('Failure reason', xlsx.TEXT, 36)]


def export_row(x):
    """One transaction as export values, in EXPORT_COLUMNS order. Never a full card number or any secret."""
    # UPI hand-offs and recorded loan payments have no payment ID: their Kredo reference (upi-…, loan-…) stands in.
    return [x['transaction_id'] or x['id'], (x['_at'] + IST).replace(microsecond=0), ' · '.join(p for p in (x['title'], x['subtitle']) if p),
            x['category_name'], x['kind_label'], method_label(x), x['amount'], x['fee'], x['provider_charge'], x['tax'], x['discount'],
            x['total'], x['status_label'], x['provider_ref'], x['biller_ref'],
            x['refund_status'].replace('_', ' ').capitalize() if x['refund_status'] not in (None, 'NONE') else '', x['failure_reason']]


def _csv_value(v):
    if isinstance(v, datetime):
        return f'{v:%Y-%m-%d %H:%M}'
    return _cell(v)


@router.get('/transactions/export', summary='Download my transactions (Excel or CSV)',
            description='Same filters as GET /transactions. format=csv (default) or xlsx.', dependencies=[rate_limit('10 per minute')])
def export(request: Request, auth: Auth = Depends(auth_required)):
    try:
        what, how, err = _args(request, auth.user)
        if err:
            return err
        fmt = (request.query_params.get('format') or 'csv').lower()
        if fmt not in ('csv', 'xlsx'):
            return fail('Choose Excel or CSV.', 400, code='VALIDATION_ERROR')
        rows = [export_row(x) for x in collect(auth.user.user_id, **what) if matches(x, **how)]
        if not rows:
            return fail('There are no transactions to download.', 404, code='NO_TRANSACTIONS')
        name = f'kredo-transactions-{today_ist():%Y-%m-%d}.{fmt}'
        headers = {'Content-Disposition': f'attachment; filename="{name}"', 'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'}
        if fmt == 'xlsx':
            body = xlsx.build(EXPORT_COLUMNS, rows, sheet='Transactions', title=f"{config['APP_NAME']} transactions",
                              strong=('Total amount (₹)',))
            return Response(content=body, headers=headers,
                            media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([h for h, _, _ in EXPORT_COLUMNS])
        w.writerows([_csv_value(v) for v in row] for row in rows)
        # The byte-order mark makes Excel read ₹ and • correctly; Google Sheets ignores it.
        return Response(content='\ufeff' + buf.getvalue(), media_type='text/csv; charset=utf-8', headers=headers)
    except Exception:
        return server_error(logger, 'transactions/export')


@router.get('/transactions/{txn_id}', summary='One transaction')
def transaction(txn_id: str, auth: Auth = Depends(auth_required)):
    x, row = find(auth.user.user_id, txn_id)
    if x is None:
        return fail('Transaction not found.', 404, code='NOT_FOUND')
    refunds = Refunds.query.filter_by(bill_payment_id=row.bill_payment_id).all() if x['kind'] == 'BILL' else []
    # What a customer sees of a refund: not the gateway's internal error.
    return ok({'transaction': public(x), 'refunds': [{k: v for k, v in settlement.serialize_refund(r).items() if k not in ('error', 'reason')}
                                                    for r in refunds]})


@router.get('/transactions/{txn_id}/receipt', summary='Receipt (PDF)', dependencies=[rate_limit('20 per minute')])
def receipt(txn_id: str, auth: Auth = Depends(auth_required)):
    try:
        x, row = find(auth.user.user_id, txn_id)
        if x is None or not x['receipt']:
            return fail('There is no receipt for this transaction.', 404, code='NOT_FOUND')
        rows = [(None, None), ('Transaction ID', x['transaction_id']), ('Date', f"{x['_at'] + IST:%d %b %Y, %I:%M %p} IST"),
                ('Type', x['kind_label']), ('Category', x['category_name']), ('Paid to', x['title'])]
        if x['kind'] == 'BILL':
            rows.append(('Account', row.account_label))
        if x['card_last4']:
            rows.append(('Paid with', f"Credit card •••• {x['card_last4']}"))
        if x['provider_ref']:
            rows.append(('Payment reference', x['provider_ref']))
        if x['biller_ref']:
            rows.append(('Biller reference' if x['kind'] == 'BILL' else 'Bank reference (UTR)', x['biller_ref']))
        if x['failure_reason']:
            rows.append(('Reason', x['failure_reason']))
        rows += [(None, None), ('Amount', f"₹{x['amount']}"), ('Kredo platform fee', f"₹{x['fee']}")]
        if Decimal(x['provider_charge'] or 0):
            rows.append(('Payment provider charge', f"₹{x['provider_charge']}"))
        rows.append(('Tax on fee', f"₹{x['tax']}"))
        if Decimal(x['discount'] or 0):
            rows.append(('Discount', f"- ₹{x['discount']}"))
        rows += [(None, None), ('Total', f"₹{x['total']}", True)]
        if x['refund_status'] not in (None, 'NONE'):
            rows.append(('Refund', x['status_label'] if 'REFUND' in x['status'] else 'Being looked into by support'))
        paid = x['status'] == 'SUCCESSFUL'
        pdf = receipt_pdf.build(config['APP_NAME'], x['title'], x['status_label'], f"₹{x['total']}", rows, [
            'This receipt is generated by a computer and does not need a signature.' if paid
            else f"This is a record of the transaction. Its status is: {x['status_label'].lower()}. It is not proof of payment.",
            f"Questions? Open {config['APP_NAME']} > Help and quote the transaction ID."])
        return Response(content=pdf, media_type='application/pdf', headers={
            'Content-Disposition': f'attachment; filename="kredo-{x["transaction_id"]}.pdf"', 'Cache-Control': 'private, no-store',
            'X-Content-Type-Options': 'nosniff'})
    except Exception:
        return server_error(logger, 'transactions/receipt')
