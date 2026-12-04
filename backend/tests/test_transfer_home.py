"""Home → Transfer to self uses the same /card-transfers service as Bills → Other Bills (no bill attached),
and transfers appear in the activity feed (History, Home recent activity, Search)."""

from tests.conftest import auth
from tests.test_card_transfers import _create, _ok, _setup, _webhook, provider  # noqa: F401  (fixture)


def test_transfer_without_a_bill_and_in_activity(app, sent_otps, provider):  # noqa: F811
    c, token, card, _bill, bank = _setup(app, sent_otps)
    t = _ok(_create(c, token, card, bank, bill=None, amount='4000.00'), 201)['transfer']
    assert t['bill'] == {'saved_biller_id': None, 'name': None, 'category': None} and t['status'] == 'CREATED'

    feed = _ok(c.get('/v1/activity?kind=TRANSFER', headers=auth(token)))['items']
    assert [i['kind'] for i in feed] == ['TRANSFER'] and feed[0]['status_label'] == 'Awaiting authorisation'

    _ok(_webhook(c, {'txn_ref': t['transaction_id'], 'status': 'SUCCESS', 'amount': '4000.00',
                     'card_last4': card['last4'], 'bank_ref': 'UTR9'}))
    item = _ok(c.get('/v1/activity', headers=auth(token)))['items'][0]
    assert item['kind'] == 'TRANSFER' and item['status_label'] == 'Transferred' and item['amount'] == '4000.00'
    assert item['href'] == f"/dashboard/bill-pay/transfers/{t['transfer_id']}" and bank['last4'] in item['title']
    assert _ok(c.get('/v1/activity?kind=BILL', headers=auth(token)))['items'] == []   # not a bill payment


def test_transfer_activity_is_private(app, sent_otps, provider):  # noqa: F811
    from tests.conftest import register
    c, token, card, _bill, bank = _setup(app, sent_otps)
    _ok(_create(c, token, card, bank), 201)
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert _ok(c2.get('/v1/activity?kind=TRANSFER', headers=auth(t2)))['items'] == []
