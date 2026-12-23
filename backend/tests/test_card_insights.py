"""One card's insights: every figure comes from the payments made with that card, and agrees with itself."""

from datetime import datetime, timedelta
from decimal import Decimal

from tests.conftest import auth, link_card, register


def _ok(r, code=200):
    assert r.status_code == code, r.json()
    return r.json()['response']


def _month_start(months_back=0):
    """Noon UTC on the 10th of a month, `months_back` months ago (safely inside that India calendar month)."""
    now = datetime.utcnow()
    y, m = now.year, now.month - months_back
    while m < 1:
        y, m = y - 1, m + 12
    return datetime(y, m, 10, 6, 0)


def _bill(user_id, card_id, n, total, category='ELECTRICITY', at=None, status='SUCCESS', fulfil='SUCCESS', refund=None):
    from portal import db
    from portal.models.bill_pay import BillPayments
    p = BillPayments(user_id=user_id, card_id=card_id, category_code=category, account_label='••7890', account_hash=f'h{n}', biller_name='Biller',
                     amount=Decimal(total), fee=Decimal('0'), total=Decimal(total), provider_order_id=f'ord{n}', status=status,
                     fulfilment_status=fulfil, idempotency_key=f'k{n}', receipt_number=f'BPCI{n:04d}', created_at=at or datetime.utcnow(),
                     refund_status=refund)
    db.session.add(p)
    db.session.commit()
    return p


def _setup(app, sent_otps):
    c, token = register(app, sent_otps)
    card = link_card(c, token, sent_otps)
    from portal.models.linked_cards import LinkedCards
    from portal.models.users import Users
    u = Users.query.filter_by(email='asha@example.com').one()
    lc = LinkedCards.query.filter_by(public_id=card['card_id']).one()
    return c, token, u, lc, card


def test_card_insights_add_up(app, sent_otps):
    c, token, u, lc, card = _setup(app, sent_otps)
    now = _month_start(0)
    _bill(u.user_id, lc.card_id, 1, '1000.00', 'ELECTRICITY', at=now)
    _bill(u.user_id, lc.card_id, 2, '500.00', 'MOBILE_PREPAID', at=now + timedelta(hours=1))
    _bill(u.user_id, lc.card_id, 3, '750.00', 'ELECTRICITY', at=_month_start(1))
    _bill(u.user_id, lc.card_id, 4, '999.00', 'ELECTRICITY', at=now, status='FAILED', fulfil='PENDING')          # not spent
    _bill(u.user_id, None, 5, '4000.00', 'ELECTRICITY', at=now)                                                  # another card

    d = _ok(c.get(f"/v1/cards/{card['card_id']}/insights", headers=auth(token)))
    assert d['spent'] == '1500.00' and d['previous'] == '750.00' and d['change_percent'] == 100.0
    assert d['payments'] == 2
    assert len(d['months']) == 6 and d['months'][-1]['current'] and d['months'][-1]['total'] == '1500.00'
    assert sum(Decimal(m['total']) for m in d['months']) == Decimal('2250.00')
    assert [c_['code'] for c_ in d['categories']] == ['ELECTRICITY', 'MOBILE_PREPAID']
    assert sum(Decimal(x['total']) for x in d['categories']) == Decimal(d['spent'])
    assert d['categories'][0]['percent'] == 66.7
    assert d['card']['card_id'] == card['card_id']

    # An earlier month can be chosen; the chart then ends there.
    prev = _month_start(1).strftime('%Y-%m')
    d2 = _ok(c.get(f"/v1/cards/{card['card_id']}/insights?month={prev}", headers=auth(token)))
    assert d2['month'] == prev and d2['spent'] == '750.00' and d2['change_percent'] is None


def test_card_insights_are_private_and_validated(app, sent_otps):
    c, token, u, lc, card = _setup(app, sent_otps)
    assert c.get(f"/v1/cards/{card['card_id']}/insights").status_code == 401
    assert c.get(f"/v1/cards/{card['card_id']}/insights?month=2026-13", headers=auth(token)).status_code == 400
    assert c.get(f"/v1/cards/{card['card_id']}/insights?month=2099-01", headers=auth(token)).status_code == 400
    assert c.get('/v1/cards/' + 'x' * 32 + '/insights', headers=auth(token)).status_code == 404

    # Someone else's card is not found.
    c2, token2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert c2.get(f"/v1/cards/{card['card_id']}/insights", headers=auth(token2)).status_code == 404


def test_transactions_search_by_amount_and_refunds(app, sent_otps):
    c, token, u, lc, card = _setup(app, sent_otps)
    _bill(u.user_id, lc.card_id, 1, '1234.50')
    _bill(u.user_id, lc.card_id, 2, '80.00')
    _bill(u.user_id, lc.card_id, 3, '300.00', refund='REFUNDED')
    for q in ('1234', '1,234', '₹1,234.50'):
        rows = _ok(c.get(f'/v1/transactions?q={q}', headers=auth(token)))['transactions']
        assert [r['total'] for r in rows] == ['1234.50'], q
    refunds = _ok(c.get('/v1/transactions?status=REFUND_INITIATED,PARTIALLY_REFUNDED,REFUNDED', headers=auth(token)))['transactions']
    assert [r['total'] for r in refunds] == ['300.00']
    spent = _ok(c.get('/v1/transactions?status=SUCCESSFUL', headers=auth(token)))['transactions']
    assert sorted(r['total'] for r in spent) == ['1234.50', '80.00']
