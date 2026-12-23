"""Records the server's real answers for a made-up customer, for the app's screen tests (test/fixtures/server.json).
Uses the backend's in-memory test mode: no real database, bank or payment is touched. From the backend folder:

    venv/Scripts/python -m pytest -q -s ../kredomobile/test/record_server.py --rootdir . -c /dev/null
"""
import json
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.getcwd())
from tests.conftest import *  # noqa: E402,F403
from tests.conftest import _db, auth, idem, link_card, onboarded  # noqa: E402,F401
from tests.test_bills import ELEC, _ok, _session, _verify, cashfree, provider as biller  # noqa: E402,F401
from tests.test_card_transfers import BANK, RENT, provider as transfers  # noqa: E402,F401

from portal.helpers.dates import today_ist  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'server.json')


def test_record(app, sent_otps, cashfree, biller, transfers):  # noqa: F811
    for k in 'LOGIN_OTP_RESEND_COOLDOWN_SECONDS OTP_RESEND_COOLDOWN_SECONDS PASSWORD_RESET_RESEND_COOLDOWN_SECONDS SIGNUP_OTP_RESEND_COOLDOWN_SECONDS '.split():
        app.config[k] = 0  # no waiting between the codes
    c, token = onboarded(app, sent_otps)
    h, rec, day = auth(token), {}, lambda n: (today_ist() + timedelta(days=n)).isoformat()

    def keep(name, r):
        rec[name] = {'status': r.status_code, 'body': r.json()}
        return r.json()['response']

    def get(path):
        return keep('GET ' + path, c.get('/v1' + path, headers=h))

    def post(path, body, name=None):
        r = c.post('/v1' + path, json=body, headers=h)
        assert r.status_code < 300, (path, r.json())
        return keep(name, r) if name else r.json()['response']

    link_card(c, token, sent_otps, provider='ICICI', last4='8765')
    link_card(c, token, sent_otps, provider='SBI', last4='1122')
    cards = _ok(c.get('/v1/cards', headers=h))['cards']
    one, two = cards[0]['card_id'], cards[1]['card_id']
    _ok(c.put(f'/v1/cards/{one}/bill', json={'total_due': '25400', 'minimum_due': '1270', 'due_date': day(4)}, headers=h))
    _ok(c.put(f'/v1/cards/{two}/bill', json={'total_due': '8250.50', 'minimum_due': '500', 'due_date': day(-2)}, headers=h))
    _ok(c.patch(f'/v1/cards/{one}', json={'credit_limit': '200000', 'network': 'VISA', 'nickname': 'Travel', 'expiry_month': '8', 'expiry_year': '2030'}, headers=h))
    _ok(c.patch(f'/v1/cards/{two}', json={'credit_limit': '10000'}, headers=h))

    saved = _ok(c.post('/v1/bills/saved', json=RENT, headers=h), 201)['biller']
    power = _ok(c.post('/v1/bills/saved', json={**ELEC, 'nickname': 'Home power', 'next_due_date': day(3), 'frequency': 'MONTHLY'}, headers=h), 201)['biller']

    def pay(body, status='SUCCESS', settle=True):
        s = _ok(_session(c, token, body), 201)
        order = s['checkout']['order_id']
        cashfree.pay(order, status=status)
        return _ok(_verify(c, token, order))['payment'] if settle else s['payment']

    fetched = post('/bills/fetch', ELEC, 'POST /bills/fetch')
    bill = {**ELEC, 'amount': '1450.00', 'bill_token': fetched['bill_token']}
    keep('POST /bills/payments/review', c.post('/v1/bills/payments/review', json={**bill, 'pay_from': 'CARD', 'card_id': one}, headers=h))
    paid = pay(bill)
    recharge = {'category': 'MOBILE_PREPAID', 'biller': 'MOBILE_PREPAID:JIO', 'details': {'mobile': '9876543210', 'circle': 'Karnataka'}}
    post('/bills/plans', recharge, 'POST /bills/plans')
    failed = pay({**recharge, 'amount': '299', 'plan_id': 'P299'}, status='FAILED')

    loan = post('/tracked-loans', {'category': 'LOAN', 'product_key': 'personal', 'lender_name': 'HDFC Bank', 'principal': '500000', 'annual_rate': '10.5',
                                   'tenure_months': 36, 'first_emi_date': day(-75), 'emis_paid': 3, 'nickname': 'Home renovation'})['loan']
    post(f"/tracked-loans/{loan['id']}/payments", {'kind': 'PREPAYMENT', 'amount': '20000', 'paid_on': day(0), 'note': 'Bonus'})
    phone = post('/tracked-loans', {'category': 'EMI', 'product_key': 'mobile', 'lender_name': 'Bajaj Finserv', 'principal': '60000', 'annual_rate': '0',
                                    'tenure_months': 12, 'first_emi_date': day(12), 'details': {'price': '70000', 'down_payment': '10000'}})['loan']

    for score, on in ((742, -200), (768, -10)):
        post('/credit-scores', {'score': score, 'bureau': 'CIBIL', 'checked_on': day(on)})
    post('/scan/payments', {'payee_vpa': 'shop@okaxis', 'payee_name': 'Corner Shop', 'amount': '120.50'})
    post('/scan/payments', {'payee_vpa': 'very.long.merchant.name.store@okhdfcbank', 'amount': None})
    ticket = post('/help/tickets', {'subject': 'Electricity bill paid but still showing due', 'category': 'PAYMENT', 'message': 'Please check this payment for me.', 'payment_ref': paid['transaction_id']})['ticket']

    bank = _ok(c.post('/v1/card-transfers/bank-accounts', json=BANK, headers=h), 201)['bank_account']
    move = {'card_id': one, 'bank_account_id': bank['id'], 'amount': '2500.00'}
    post('/card-transfers/review', move, 'POST /card-transfers/review')
    sent = post('/card-transfers', {**move, 'mpin': '4826', 'idempotency_key': idem()})['transfer']

    # Scratch cards: a campaign, a card from the paid bill (to scratch) and one already scratched.
    from portal import db
    from portal.helpers import scratch
    from portal.models.scratch import ScratchCampaigns
    from portal.models.users import Users
    db.session.add(ScratchCampaigns(title='Bill day', description='A card for every bill paid this week', min_points=25, max_points=25))
    db.session.commit()
    uid = Users.query.filter_by(email='asha@example.com').one().user_id
    fresh, old = scratch.issue(uid, paid['transaction_id'], 1450, 'ELECTRICITY'), scratch.issue(uid, 'KRDEMOSCRATCH1', 1450, 'ELECTRICITY')
    db.session.commit()
    fresh_id = fresh.public_id
    post(f'/rewards/cards/{old.public_id}/scratch', {})
    get('/rewards/cards')
    post(f'/rewards/cards/{fresh_id}/scratch', {}, f'POST /rewards/cards/{fresh_id}/scratch')

    get('/authentication/me')
    keep('GET /authentication/session', c.get('/v1/authentication/session'))
    for path in ('/dashboard', '/cards', '/activity', '/card-transfers/config', '/card-transfers', '/card-transfers/bank-accounts', '/bills/overview', '/bills/saved', '/bills/catalogue',
                 '/bills/payments', '/transactions', '/scan/payments', '/tracked-loans', '/tracked-loans/products', '/insights', '/credit-scores', '/rewards',
                 '/offers', '/rewards/history', '/help/tickets', '/security/settings', '/security/activity'):
        get(path)
    for cat in ('ELECTRICITY', 'RENT', 'MOBILE_PREPAID', 'CREDIT_CARD', 'FASTAG', 'ECHALLAN'):
        get('/bills/billers?category=' + cat)
    for x in (saved, power):
        get(f"/bills/saved/{x['id']}")
    for x in (paid, failed):
        get(f"/bills/payments/{x['payment_id']}")
    for x in (loan, phone):
        get(f"/tracked-loans/{x['id']}")
    get(f"/help/tickets/{ticket['id']}")
    get(f"/card-transfers/{sent['transfer_id']}")
    get(f'/cards/{one}/bills')
    get('/bills/baskets/cards')
    _ok(c.post('/v1/autopay', json={'card_id': one, 'amount_rule': 'TOTAL', 'max_amount': '50000', 'days_before': 2}, headers=h), 201)
    get('/autopay')
    get('/notifications')
    post('/scan/favourites', {'payee_vpa': 'shop@okaxis', 'payee_name': 'Corner Shop'})
    for path in ('/rewards/store', '/scan/favourites', f'/cards/{one}/insights'):
        get(path)
    for path in ('/card-providers', '/cards/providers', '/authentication/onboarding'):
        r = c.get('/v1' + path, headers=h)
        if r.status_code == 200:
            keep('GET ' + path, r)
    rec['ids'] = {'loan': loan['id'], 'phone': phone['id'], 'paid': paid['payment_id'], 'failed': failed['payment_id'], 'rent': saved['id'], 'power': power['id'],
                  'ticket': ticket['id'], 'transfer': sent['transfer_id'], 'card': one}
    bad = {k: v['status'] for k, v in rec.items() if k != 'ids' and v['status'] >= 300}
    assert not bad, bad
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    print(len(rec), 'answers recorded')
