"""Several credit card bills in one payment: one gateway order, one row (receipt, biller payment, refund) per bill.

Uses the real Razorpay SDK over FakeRazorpay and the test-mode biller, like test_razorpay.py."""

from decimal import Decimal

from tests.conftest import auth, idem, onboarded, register
from tests.test_bills import _ok
from tests.test_razorpay import FakeRazorpay, hook, rzp, verify  # noqa: F401  (fixture)


def _setup(app, sent_otps):
    from portal import db
    from portal.models.card_providers import CardProviders
    from portal.models.linked_cards import LinkedCards
    c, token = onboarded(app, sent_otps)                                  # HDFC •••• 4321
    first = LinkedCards.query.one()                                       # a second card (the code cooldown blocks linking now)
    db.session.add(LinkedCards(user_id=first.user_id, provider_id=CardProviders.query.filter_by(code='ICICI').one().provider_id,
                               last4='8765', status='LINKED', verification_method=first.verification_method))
    db.session.commit()
    app.config['BILLPAY_PROVIDER'] = 'sandbox'                            # the rzp fixture puts every setting back
    return c, token


def _cards(c, token):
    return _ok(c.get('/v1/bills/baskets/cards', headers=auth(token)))


def _fetch(c, token, ids):
    return _ok(c.post('/v1/bills/baskets/cards/fetch', json={'card_ids': ids}, headers=auth(token)))['bills']


def _items(c, token, amounts):
    """{card_id: amount} → basket items carrying fresh bill tokens."""
    bills = {b['card_id']: b for b in _fetch(c, token, list(amounts))}
    return [{'card_id': k, 'amount': v, 'bill_token': bills[k]['bill_token']} for k, v in amounts.items()]


def _start(c, token, items, key=None, mpin='4826'):
    return c.post('/v1/bills/baskets/session', json={'items': items, 'idempotency_key': key or idem(), 'mpin': mpin},
                  headers=auth(token))


def _ids(c, token):
    return [x['card_id'] for x in _cards(c, token)['cards']]


def test_dashboard_review_and_one_payment_for_two_bills(app, sent_otps, rzp):  # noqa: F811
    from portal.models.bill_pay import BillPayments
    c, token = _setup(app, sent_otps)
    d = _cards(c, token)
    assert len(d['cards']) == 2 and all(x['payable'] for x in d['cards']) and d['live'] is True
    a, b = _ids(c, token)
    items = _items(c, token, {a: '500', b: '700'})
    rv = _ok(c.post('/v1/bills/baskets/review', json={'items': items}, headers=auth(token)))
    assert rv['count'] == 2 and Decimal(rv['total']) == sum(Decimal(x['total']) for x in rv['bills'])
    assert BillPayments.query.count() == 0                                # review creates nothing

    r = _ok(_start(c, token, items), 201)
    basket, co = r['basket'], r['checkout']
    assert basket['state'] == 'AWAITING_PAYMENT' and basket['total'] == rv['total'] and len(basket['payments']) == 2
    order = rzp.orders[co['order_id']]
    assert order['amount'] == int(Decimal(rv['total']) * 100) and len(rzp.orders) == 1    # one checkout for both
    assert [i['method'] for i in co['options']['config']['display']['blocks']['kredo']['instruments']] == ['upi', 'netbanking', 'card']
    ids = {p['transaction_id'] for p in basket['payments']}
    assert len(ids) == 2 and all(p['provider_order_id'] == co['order_id'] for p in basket['payments'])

    v = _ok(verify(c, token, co['order_id'], rzp.pay(co['order_id'])))
    assert [p['state'] for p in v['payments']] == ['PAID', 'PAID']
    got = _ok(c.get(f"/v1/bills/baskets/{basket['basket_ref']}", headers=auth(token)))['basket']
    assert got['state'] == 'PAID' and {p['amount'] for p in got['payments']} == {'500.00', '700.00'}


def test_one_biller_declines_and_only_that_bill_is_refunded(app, sent_otps, rzp):  # noqa: F811
    c, token = _setup(app, sent_otps)
    a, b = _ids(c, token)
    r = _ok(_start(c, token, _items(c, token, {a: '500', b: '600.11'})), 201)       # .11: the test biller declines
    o = r['checkout']['order_id']
    pays = _ok(verify(c, token, o, rzp.pay(o)))['payments']
    ok, bad = pays
    assert ok['state'] == 'PAID' and (bad['state'], bad['refund_status']) == ('FAILED', 'REFUNDED')
    [refund] = rzp.refunds.values()
    assert refund['amount'] == int(Decimal(bad['total']) * 100)          # that bill only, not the whole payment
    assert _ok(c.get(f"/v1/bills/baskets/{r['basket']['basket_ref']}", headers=auth(token)))['basket']['state'] == 'PARTLY_PAID'


def test_closing_checkout_cancels_every_bill_and_a_repeat_is_the_same_basket(app, sent_otps, rzp):  # noqa: F811
    c, token = _setup(app, sent_otps)
    a, b = _ids(c, token)
    items, key = _items(c, token, {a: '500', b: '700'}), idem()
    first = _ok(_start(c, token, items, key=key), 201)
    again = _ok(_start(c, token, items, key=key))
    assert again['basket']['basket_ref'] == first['basket']['basket_ref'] and len(rzp.orders) == 1
    # While it is open, neither card's bill can be paid again.
    blocked = _start(c, token, _items(c, token, {a: '500'})).json()['response']
    assert blocked['code'] == 'PAYMENT_IN_PROGRESS' and 'HDFC' in blocked['message']
    pid = first['basket']['payments'][1]['payment_id']
    out = _ok(c.post(f'/v1/bills/payments/{pid}/cancel', headers=auth(token)))
    assert [p['state'] for p in out['payments']] == ['CANCELLED', 'CANCELLED']
    assert _ok(_start(c, token, _items(c, token, {a: '500'})), 201)        # free to pay again


def test_credit_card_used_in_checkout_refunds_every_bill(app, sent_otps, rzp):  # noqa: F811
    c, token = _setup(app, sent_otps)
    a, b = _ids(c, token)
    o = _ok(_start(c, token, _items(c, token, {a: '500', b: '700'})), 201)['checkout']['order_id']
    pays = _ok(verify(c, token, o, rzp.pay(o, method='card', kind='credit')))['payments']
    assert all((p['state'], p['refund_status']) == ('FAILED', 'REFUNDED') for p in pays)
    assert sorted(r['amount'] for r in rzp.refunds.values()) == sorted(int(Decimal(p['total']) * 100) for p in pays)


def test_wrong_amount_is_refused_and_webhook_completes_the_basket(app, sent_otps, rzp):  # noqa: F811
    c, token = _setup(app, sent_otps)
    a, b = _ids(c, token)
    r = _ok(_start(c, token, _items(c, token, {a: '500', b: '700'})), 201)
    o = r['checkout']['order_id']
    short = rzp.pay(o, amount=50000)                                      # only the first bill's amount
    assert verify(c, token, o, short).status_code == 400
    assert {p['status'] for p in r['basket']['payments']} == {'CREATED'}
    rzp.payments[short]['status'] = 'failed'
    pid = rzp.pay(o)
    _ok(hook(c, 'payment.captured', payment=rzp.payments[pid]))
    got = _ok(c.get(f"/v1/bills/baskets/{r['basket']['basket_ref']}", headers=auth(token)))['basket']
    assert got['state'] == 'PAID'


def test_checks_before_any_order_is_made(app, sent_otps, rzp):  # noqa: F811
    c, token = _setup(app, sent_otps)
    a, b = _ids(c, token)
    items = _items(c, token, {a: '500', b: '700'})
    assert _start(c, token, items, mpin='0000').json()['response']['code'] == 'MPIN_INVALID' or \
        _start(c, token, items, mpin='0000').status_code in (400, 401, 403)
    assert _start(c, token, [items[0], items[0]]).status_code == 400                 # same card twice
    assert _start(c, token, [{**items[0], 'bill_token': 'forged'}]).json()['response']['code'] == 'BILL_FETCH_REQUIRED'
    assert 'ICICI' in _start(c, token, [items[0], {**items[1], 'amount': '0'}]).json()['response']['message']
    assert _start(c, token, [{'card_id': 'nope', 'amount': '1'}]).status_code == 404
    assert not rzp.orders
    # Another customer can't see the basket or pay with these cards.
    r = _ok(_start(c, token, items), 201)
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert c2.get(f"/v1/bills/baskets/{r['basket']['basket_ref']}", headers=auth(t2)).status_code == 404
    assert verify(c2, t2, r['checkout']['order_id']).status_code == 404
