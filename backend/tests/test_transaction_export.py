"""Transaction history export: Excel (.xlsx) and CSV, from real records, with the history's filters, for the owner only."""

import csv
import io
import re
import zipfile
from datetime import datetime
from xml.etree import ElementTree as ET

from portal.routes.money.transactions import EXPORT_COLUMNS
from tests.conftest import auth, onboarded, register
from tests.test_bills import _ok, cashfree, provider  # noqa: F401
from tests.test_platform import _pay

NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
HEADERS = [h for h, _, _ in EXPORT_COLUMNS]


def _sheet(content):
    """An .xlsx → (rows as lists of (value, style, type)), the sheet XML root)."""
    z = zipfile.ZipFile(io.BytesIO(content))
    assert z.testzip() is None
    names = set(z.namelist())
    assert {'[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml', 'xl/styles.xml', 'xl/worksheets/sheet1.xml'} <= names
    for n in names:
        ET.fromstring(z.read(n))  # every part is well-formed XML
    root = ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
    rows = []
    for r in root.iterfind('.//m:sheetData/m:row', NS):
        cells = []
        for c in r.iterfind('m:c', NS):
            t = c.find('m:is/m:t', NS)
            v = c.find('m:v', NS)
            cells.append((t.text if t is not None else v.text, c.get('s'), c.get('t'), re.sub(r'\d', '', c.get('r'))))
        rows.append(cells)
    return rows, root


def _csv(text):
    assert text.startswith('\ufeff')
    return list(csv.reader(io.StringIO(text[1:])))


def _list(c, h, q=''):
    return _ok(c.get('/v1/transactions?per_page=50' + (f'&{q}' if q else ''), headers=h))


def test_excel_and_csv_hold_the_real_transactions(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    h = auth(token)
    p = _pay(c, token, cashfree)
    c.post('/v1/scan/payments', json={'payee_vpa': 'shop@okhdfc', 'payee_name': '=HYPERLINK("x")', 'amount': '50'}, headers=h)
    listed = _list(c, h)
    bill = next(x for x in listed['transactions'] if x['kind'] == 'BILL')

    r = c.get('/v1/transactions/export?format=xlsx', headers=h)
    assert r.status_code == 200
    assert r.headers['content-type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    assert re.search(r'attachment; filename="kredo-transactions-\d{4}-\d{2}-\d{2}\.xlsx"', r.headers['content-disposition'])
    assert 'no-store' in r.headers['cache-control']
    rows, root = _sheet(r.content)
    assert [v for v, *_ in rows[0]] == HEADERS and all(s == '1' for _, s, *_ in rows[0])
    assert len(rows) - 1 == listed['total'] == 2
    assert root.find('m:autoFilter', NS) is not None and root.find('.//m:pane', NS).get('state') == 'frozen'
    assert len(root.findall('m:cols/m:col', NS)) == len(HEADERS)

    by_col = {col: (v, s, t) for v, s, t, col in next(row for row in rows[1:] if row[0][0] == p['transaction_id'])}
    assert by_col['A'][2] == 'inlineStr'
    # Date & time is a real Excel date in IST, shown with the date format
    v, s, t = by_col['B']
    assert s == '2' and t is None
    utc = datetime.fromisoformat(bill['created_at'].replace('Z', '+00:00')).replace(tzinfo=None)
    assert abs(float(v) - ((utc - datetime(1899, 12, 30)).total_seconds() + 5.5 * 3600) / 86400) < 1 / 1440
    # Amounts are numbers with the rupee format; the total is bold
    assert by_col['G'][1:] == ('3', None)
    assert float(by_col['G'][0]) == float(bill['amount']) and float(by_col['H'][0]) == float(bill['fee'])
    assert float(by_col['L'][0]) == float(bill['total']) and by_col['L'][1] == '4'
    assert by_col['M'][0] == bill['status_label'] and by_col['D'][0] == bill['category_name']
    assert bill['title'] in by_col['C'][0]
    if bill['card_last4']:
        assert by_col['F'][0].endswith(f"•••• {bill['card_last4']}")
    styles = zipfile.ZipFile(io.BytesIO(r.content)).read('xl/styles.xml').decode()
    assert 'dd mmm yyyy, hh:mm' in styles and '#,##0.00' in styles
    # A name that looks like a formula stays text
    upi = next(row for row in rows[1:] if row[0][0] != p['transaction_id'])
    assert any(v and v.startswith('=HYPERLINK') and t == 'inlineStr' for v, _, t, _ in upi)
    assert b'<f>' not in zipfile.ZipFile(io.BytesIO(r.content)).read('xl/worksheets/sheet1.xml')

    r = c.get('/v1/transactions/export?format=csv', headers=h)
    assert r.status_code == 200 and r.headers['content-type'].startswith('text/csv')
    assert re.search(r'filename="kredo-transactions-\d{4}-\d{2}-\d{2}\.csv"', r.headers['content-disposition'])
    table = _csv(r.text)
    assert table[0] == HEADERS and len(table) - 1 == 2
    row = dict(zip(HEADERS, next(x for x in table if x[0] == p['transaction_id'])))
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}', row['Date & time (IST)'])
    assert row['Amount (₹)'] == bill['amount'] and row['Total amount (₹)'] == bill['total'] and row['Platform fee (₹)'] == bill['fee']
    assert row['Status'] == bill['status_label'] and row['Category'] == bill['category_name']
    assert not any(cell.startswith('=') for line in table for cell in line)
    # The default format is CSV, as before
    assert c.get('/v1/transactions/export', headers=h).text == r.text


def test_export_follows_the_history_filters(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    h = auth(token)
    p = _pay(c, token, cashfree)
    c.post('/v1/scan/payments', json={'payee_vpa': 'shop@okhdfc', 'payee_name': 'Shop', 'amount': '50'}, headers=h)
    for q in ('kind=BILL', 'status=SUCCESSFUL', 'category=UPI', 'q=bescom', 'max=100', 'min=1000&kind=BILL,UPI'):
        shown = [x['transaction_id'] or x['id'] for x in _list(c, h, q)['transactions']]
        table = _csv(c.get(f'/v1/transactions/export?format=csv&{q}', headers=h).text)
        assert [x[0] for x in table[1:]] == shown, q
        rows, _ = _sheet(c.get(f'/v1/transactions/export?format=xlsx&{q}', headers=h).content)
        assert [x[0][0] for x in rows[1:]] == shown, q
    assert [x[0] for x in _csv(c.get('/v1/transactions/export?kind=BILL', headers=h).text)[1:]] == [p['transaction_id']]
    # A filter that matches nothing, and bad input, give a clear message, not an empty file
    for q in ('to=2020-01-01', 'q=nothing-like-this'):
        for fmt in ('csv', 'xlsx'):
            r = c.get(f'/v1/transactions/export?format={fmt}&{q}', headers=h)
            assert r.status_code == 404 and r.json()['response']['code'] == 'NO_TRANSACTIONS'
    assert c.get('/v1/transactions/export?from=x', headers=h).status_code == 400
    assert c.get('/v1/transactions/export?format=pdf', headers=h).status_code == 400


def test_export_is_private_and_handles_an_empty_history(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    p = _pay(c, token, cashfree)
    assert c.get('/v1/transactions/export?format=xlsx').status_code == 401
    assert c.get('/v1/transactions/export?format=csv', headers={'Authorization': 'Bearer nope'}).status_code == 401
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    for fmt in ('csv', 'xlsx'):
        r = c2.get(f'/v1/transactions/export?format={fmt}', headers=auth(t2))
        assert r.status_code == 404 and r.json()['response']['code'] == 'NO_TRANSACTIONS'
        assert p['transaction_id'] not in r.text
    # Never a full card number
    for fmt in ('csv', 'xlsx'):
        raw = c.get(f'/v1/transactions/export?format={fmt}', headers=auth(token)).content
        body = raw if fmt == 'csv' else b''.join(zipfile.ZipFile(io.BytesIO(raw)).read(n) for n in zipfile.ZipFile(io.BytesIO(raw)).namelist())
        assert b'470613' not in body and b'cvv' not in body.lower()
