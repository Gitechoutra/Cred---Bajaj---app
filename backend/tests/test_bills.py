"""Bills & Payments: catalogue, per-category validation, saved billers, and the payment lifecycle
(Cashfree collection → biller payment → refund on failure) with in-process fakes of Cashfree and
of a bill-payment provider. No network is touched."""

import base64
import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal

import pytest

from portal.helpers.dates import today_ist
from portal.providers.bill_pay.base import (
    BillPayProvider, BillProviderError, FetchedBill, PayResult, Plan,
)
from tests.conftest import PASSWORD, auth, idem, onboarded, register

SECRET = 'test_cashfree_secret'
ELEC = {'category': 'ELECTRICITY', 'biller': 'ELECTRICITY:BESCOM',
        'details': {'state': 'Karnataka', 'account': '1234567890'}}


# ── fakes ───────────────────────────────────────────────────────────────────

class FakeBillProvider(BillPayProvider):
    name = 'fakebbps'
    categories = ('MOBILE_PREPAID', 'MOBILE_POSTPAID', 'DTH', 'ELECTRICITY', 'FASTAG', 'CREDIT_CARD', 'RENT', 'ECHALLAN',
                  'SCHOOL_FEES')

    def __init__(self):
        self.paid, self.outcome, self.raise_on_pay, self.later = [], 'SUCCESS', False, 'SUCCESS'

    def fetch_bill(self, *, category, biller_id, details):
        self.fetched = details
        if details.get('account') == '0000000000':
            from portal.providers.bill_pay.base import BillNotFound
            raise BillNotFound()
        if category == 'CREDIT_CARD':
            return FetchedBill(amount=Decimal('25400.00'), bill_ref='CC-REF-1', partial_allowed=True,
                               min_amount=Decimal('1270.00'), due_date=today_ist() + timedelta(days=9))
        if category == 'FASTAG':
            return FetchedBill(amount=Decimal('0'), bill_ref='FT-1', extra={'balance': '312.50'}, customer_name='A RAO')
        return FetchedBill(amount=Decimal('1450.00'), bill_ref=f'BILL-{details.get("account", "x")}',
                           customer_name='ASHA RAO', due_date=today_ist() + timedelta(days=5))

    def list_plans(self, *, category, biller_id, details):
        return [Plan(plan_id='P299', amount=Decimal('299'), validity='28 days', description='1.5 GB/day, unlimited calls'),
                Plan(plan_id='P719', amount=Decimal('719'), validity='84 days', description='2 GB/day')]

    def pay(self, *, txn_ref, category, biller_id, details, amount, bill_ref, plan_id):
        if self.raise_on_pay:
            raise BillProviderError()
        self.paid.append({'txn_ref': txn_ref, 'amount': amount, 'bill_ref': bill_ref, 'plan_id': plan_id})
        return PayResult(status=self.outcome, provider_ref=f'BBPS{len(self.paid):06d}',
                         message='Biller declined' if self.outcome == 'FAILED' else None)

    def status(self, *, txn_ref):
        return PayResult(status=self.later, provider_ref='BBPS-LATE')


class FakeCashfree:
    def __init__(self):
        self.orders, self.payments, self.refunds, self.n = {}, {}, [], 0

    def create_order(self, *, order_id, amount, customer_id, phone, email, name, note, tags, idempotency_key,
                     return_path=None, payment_methods=None):
        self.orders[order_id] = {'order_id': order_id, 'order_amount': float(amount), 'order_currency': 'INR',
                                 'order_status': 'ACTIVE', 'payment_session_id': f'session_{order_id}',
                                 'return_path': return_path, 'tags': tags, 'methods': payment_methods}
        return dict(self.orders[order_id])

    def fetch_order(self, order_id):
        return dict(self.orders[order_id])

    def fetch_order_payments(self, order_id):
        return [dict(p) for p in self.payments.values() if p['order_id'] == order_id]

    def create_refund(self, order_id, *, refund_id, amount, note):
        self.refunds.append({'order_id': order_id, 'refund_id': refund_id, 'amount': amount})
        return {'cf_refund_id': 'R' + refund_id}

    def pay(self, order_id, status='SUCCESS', amount=None, last4='4321', group='credit_card'):
        """The customer pays in checkout, by default with the linked HDFC card •••• 4321."""
        self.n += 1
        pid = str(7000000 + self.n)
        o = self.orders[order_id]
        method = {'card': {'card_number': f'470613XXXXXX{last4}', 'card_type': 'credit_card'}} if group.startswith('credit') \
            else {'upi': {'upi_id': 'x@okhdfc'}}
        self.payments[pid] = {'cf_payment_id': pid, 'order_id': order_id, 'payment_status': status,
                              'payment_amount': amount if amount is not None else o['order_amount'],
                              'payment_currency': 'INR', 'payment_group': group, 'payment_method': method,
                              'payment_message': 'Declined by bank' if status == 'FAILED' else 'ok',
                              'payment_time': f'2026-12-03T10:00:{self.n:02d}+05:30'}
        return pid


@pytest.fixture
def cashfree(monkeypatch):
    fake = FakeCashfree()
    for name in ('create_order', 'fetch_order', 'fetch_order_payments', 'create_refund'):
        monkeypatch.setattr(f'portal.helpers.cashfree.{name}', getattr(fake, name))
    return fake


@pytest.fixture
def provider():
    from portal import db
    from portal.models.bill_pay import Billers
    from portal.providers.bill_pay import registry
    fake = FakeBillProvider()
    registry.set_test_provider(fake)
    for b in Billers.query.all():
        b.provider_biller_id = 'PB-' + b.code
    db.session.commit()
    yield fake
    registry.set_test_provider(None)


def _ok(r, code=200):
    assert r.status_code == code, r.json()
    return r.json()['response']


def _fetch(c, token, body=ELEC):
    return c.post('/v1/bills/fetch', json=body, headers=auth(token))


def _card_id(c, token):
    """The customer's first linked card (the one they choose to pay with)."""
    return c.get('/v1/cards', headers=auth(token)).json()['response']['cards'][0]['card_id']


def _session(c, token, body, **kw):
    if 'card_id' not in kw and 'card_id' not in body:
        kw['card_id'] = _card_id(c, token)
    return c.post('/v1/bills/payments/session', json={**body, 'idempotency_key': kw.pop('key', None) or idem(),
                                                         'mpin': '4826', **kw},
                  headers=auth(token))


def _verify(c, token, order_id):
    return c.post('/v1/bills/payments/verify', json={'order_id': order_id}, headers=auth(token))


def _elec_session(c, token, **kw):
    f = _ok(_fetch(c, token))
    return _session(c, token, ELEC, amount=f['bill']['amount'], bill_token=f['bill_token'], **kw)


# ── catalogue ───────────────────────────────────────────────────────────────

def test_catalogue_lists_every_group_and_category(app, sent_otps):
    c, token = register(app, sent_otps)
    body = _ok(c.get('/v1/bills/catalogue', headers=auth(token)))
    groups = {g['code']: [x['code'] for x in g['categories']] for g in body['groups']}
    assert list(groups) == ['UTILITIES', 'EDUCATION', 'TELECOM', 'ENTERTAINMENT', 'HOUSING', 'INSURANCE', 'FINANCIAL', 'OTHER']
    assert groups == {
        'UTILITIES': ['ELECTRICITY', 'WATER', 'LPG', 'PIPED_GAS'],
        'EDUCATION': ['SCHOOL_FEES', 'COLLEGE_FEES', 'EDUCATION', 'EXAM_FEES'],
        'TELECOM': ['MOBILE_PREPAID', 'MOBILE_POSTPAID', 'BROADBAND', 'LANDLINE'],
        'ENTERTAINMENT': ['DTH', 'SUBSCRIPTION', 'CABLE_TV', 'APPLE_STORE'],
        'HOUSING': ['RENT', 'MAINTENANCE'],
        'INSURANCE': ['HEALTH_INSURANCE', 'INSURANCE', 'VEHICLE_INSURANCE'],
        'FINANCIAL': ['CREDIT_CARD', 'LOAN_REPAYMENT'],
        'OTHER': ['PROPERTY_TAX', 'FASTAG', 'ECHALLAN', 'DONATION']}
    cats = [x for g in body['groups'] for x in g['categories']]
    # Grid: every category has its own place and short name (Home shows the first 9, More lists all);
    # payee categories pay a bank account / UPI ID
    assert sorted(x['tile'] for x in cats) == list(range(1, 28))
    first = [x['code'] for x in sorted(cats, key=lambda x: x['tile'])][:9]
    assert first == ['ELECTRICITY', 'MOBILE_PREPAID', 'WATER', 'LPG', 'BROADBAND', 'DTH', 'RENT', 'CREDIT_CARD', 'PIPED_GAS']
    assert {x['code'] for x in cats if x['payee']} == {'RENT', 'EDUCATION', 'MAINTENANCE', 'SCHOOL_FEES', 'COLLEGE_FEES', 'EXAM_FEES'}
    assert next(x for x in cats if x['code'] == 'LOAN_REPAYMENT')['short_name'] == 'Loan EMI'
    assert all(x['live'] is False and 'not available' in x['reason'] for x in cats)     # no provider integrated
    rent = next(x for x in cats if x['code'] == 'RENT')
    assert [f['key'] for f in rent['fields']][:2] == ['landlord_name', 'payee_type']
    assert 'secret' not in json.dumps(body).lower()


def test_billers_and_states(app, sent_otps):
    c, token = register(app, sent_otps)
    r = _ok(c.get('/v1/bills/billers?category=ELECTRICITY', headers=auth(token)))
    assert 'Karnataka' in r['states'] and 'Maharashtra' in r['states']
    ka = _ok(c.get('/v1/bills/billers?category=ELECTRICITY&state=Karnataka', headers=auth(token)))['billers']
    assert {b['code'] for b in ka} >= {'ELECTRICITY:BESCOM', 'ELECTRICITY:HESCOM'} and all(b['state'] == 'Karnataka' for b in ka)
    dth = _ok(c.get('/v1/bills/billers?category=DTH', headers=auth(token)))['billers']
    assert next(b for b in dth if b['code'] == 'DTH:TATAPLAY')['account_label'] == 'Subscriber ID'
    assert c.get('/v1/bills/billers?category=NOPE', headers=auth(token)).status_code == 404


# ── per-category validation ─────────────────────────────────────────────────

def _save(c, token, body):
    return c.post('/v1/bills/saved', json=body, headers=auth(token))


@pytest.mark.parametrize('body,field', [
    ({'category': 'MOBILE_PREPAID', 'biller': 'MOBILE_PREPAID:JIO', 'details': {'mobile': '12345', 'circle': 'Mumbai'}}, 'mobile'),
    ({'category': 'MOBILE_PREPAID', 'biller': 'MOBILE_PREPAID:JIO', 'details': {'mobile': '9876543210', 'circle': 'Mars'}}, 'circle'),
    ({'category': 'DTH', 'biller': 'DTH:TATAPLAY', 'details': {'account': '3012345678'}}, 'account'),     # Airtel-style id
    ({'category': 'ELECTRICITY', 'biller': 'ELECTRICITY:MSEDCL', 'details': {'state': 'Maharashtra', 'account': '12345'}}, 'account'),
    ({'category': 'ELECTRICITY', 'biller': 'ELECTRICITY:BESCOM', 'details': {'state': 'Kerala', 'account': '1234567890'}}, 'biller'),
    ({'category': 'FASTAG', 'biller': 'FASTAG:ICICIFT', 'details': {'vehicle_number': 'NOT A PLATE'}}, 'vehicle_number'),
    ({'category': 'ECHALLAN', 'biller': 'ECHALLAN:PARIVAHAN', 'details': {}}, 'vehicle_number'),             # required
    ({'category': 'ECHALLAN', 'biller': 'ECHALLAN:PARIVAHAN', 'details': {'vehicle_number': 'BIKE123'}}, 'vehicle_number'),
    ({'category': 'ECHALLAN', 'biller': 'ECHALLAN:MAHATP', 'details': {'vehicle_number': 'MH12AB1234',
                                                                      'challan_number': 'MH#123'}}, 'challan_number'),
    ({'category': 'CREDIT_CARD', 'biller': 'CREDIT_CARD:HDFC', 'details': {'card_last4': '12', 'registered_mobile': '9876543210'}}, 'card_last4'),
    ({'category': 'APPLE_STORE', 'biller': 'APPLE_STORE:APPLE', 'details': {'apple_id': 'not-an-email'}}, 'apple_id'),
    ({'category': 'RENT', 'details': {'landlord_name': 'R Kumar', 'payee_type': 'UPI', 'property_address': 'Flat 2, MG Road, Pune',
                                      'due_day': 5}}, 'payee_upi'),
    ({'category': 'RENT', 'details': {'landlord_name': 'R Kumar', 'payee_type': 'BANK', 'payee_account': '123456789012',
                                      'payee_ifsc': 'BAD', 'property_address': 'Flat 2, Pune', 'due_day': 5}}, 'payee_ifsc'),
    ({'category': 'RENT', 'details': {'landlord_name': 'R Kumar', 'payee_type': 'UPI', 'payee_upi': 'rk@okhdfc',
                                      'property_address': 'Flat 2, Pune', 'due_day': 31}}, 'due_day'),
    ({'category': 'EDUCATION', 'details': {'institution_name': 'DPS', 'institution_city': 'Pune', 'student_name': 'Ria',
                                           'student_id': 'A1', 'fee_type': 'BRIBE', 'payee_type': 'UPI', 'payee_upi': 'dps@sbi'}}, 'fee_type'),
    ({'category': 'SUBSCRIPTION', 'biller': 'SUBSCRIPTION:NETFLIX', 'details': {'account': 'a@b.com', 'frequency': 'MONTHLY',
                                                                              'next_renewal': '2099-01-01'}}, 'next_renewal'),
])
def test_each_form_is_validated(app, sent_otps, body, field):
    c, token = register(app, sent_otps)
    r = _save(c, token, body).json()['response']
    assert r['code'] == 'VALIDATION_ERROR' and field in r['errors'], r


def test_rent_pan_required_above_50000(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    rent = {'category': 'RENT', 'details': {'landlord_name': 'R Kumar', 'payee_type': 'UPI', 'payee_upi': 'rk@okhdfc',
                                            'property_address': 'Flat 2, MG Road, Pune', 'due_day': 5}}
    card = _card_id(c, token)
    r = c.post('/v1/bills/payments/review', json={**rent, 'amount': '60000', 'card_id': card}, headers=auth(token)).json()['response']
    assert 'landlord_pan' in r['errors']
    r = _ok(c.post('/v1/bills/payments/review', json={**rent, 'amount': '25000', 'card_id': card}, headers=auth(token)))
    assert r['total'] == '25000.00' and r['live'] is True and 'R Kumar' in r['account_label']
    assert r['card'] == {'card_id': card, 'label': 'HDFC •••• 4321'}


# ── E-Challan: vehicle registration number ──────────────────────────────────

def test_echallan_asks_for_the_vehicle_number_and_passes_it_to_the_provider(app, sent_otps, provider):
    c, token = onboarded(app, sent_otps)
    groups = _ok(c.get('/v1/bills/catalogue', headers=auth(token)))['groups']
    cat = next(x for g in groups for x in g['categories'] if x['code'] == 'ECHALLAN')     # what the app renders
    fields = {f['key']: f for f in cat['fields']}
    assert [f['key'] for f in cat['fields']] == ['biller', 'vehicle_number', 'challan_number']
    assert cat['account_key'] == 'vehicle_number'
    assert fields['vehicle_number']['required'] and fields['vehicle_number']['type'] == 'vehicle'
    assert fields['vehicle_number']['label'] == 'Vehicle registration number' and not fields['challan_number'].get('required')
    body = {'category': 'ECHALLAN', 'biller': 'ECHALLAN:BLRTP', 'details': {'vehicle_number': 'ka 05 hx 4321'}}
    s = _ok(_save(c, token, body), 201)['biller']
    assert s['details'] == {'vehicle_number': 'KA05HX4321'} and s['account_label'] == 'KA05HX4321'   # normalised
    assert _save(c, token, {**body, 'details': {'vehicle_number': 'KA05HX4321'}}).status_code == 409  # same bike
    _ok(c.post('/v1/bills/fetch', json={**body, 'details': {'vehicle_number': '22BH1234AA', 'challan_number': 'DL123/45'}},
               headers=auth(token)))
    assert provider.fetched == {'vehicle_number': '22BH1234AA', 'challan_number': 'DL123/45'}


def test_echallan_billers_saved_before_the_vehicle_field_still_work(app, sent_otps):
    from portal import db
    from portal.helpers.bill_forms import upgrade_details
    from portal.helpers.encryption import encrypt
    from portal.models.bill_pay import SavedBillers
    assert upgrade_details('ECHALLAN', {'account': 'mh12ab1234'}) == {'vehicle_number': 'MH12AB1234'}
    assert upgrade_details('ECHALLAN', {'account': 'DL1234567890'}) == {'challan_number': 'DL1234567890'}
    assert upgrade_details('DTH', {'account': '1234567890'}) == {'account': '1234567890'}           # others untouched
    c, token = register(app, sent_otps)
    s = _ok(_save(c, token, {'category': 'ECHALLAN', 'biller': 'ECHALLAN:PARIVAHAN',
                             'details': {'vehicle_number': 'MH12AB1234'}}), 201)['biller']
    row = SavedBillers.query.filter_by(public_id=s['id']).one()
    row.details_encrypted = encrypt(json.dumps({'account': 'MH12AB1234'}))                          # the old shape
    db.session.commit()
    got = _ok(c.get(f"/v1/bills/saved/{s['id']}", headers=auth(token)))['biller']
    assert got['details'] == {'vehicle_number': 'MH12AB1234'}
    r = _ok(c.patch(f"/v1/bills/saved/{s['id']}", json={'details': {'challan_number': 'MH9876'}}, headers=auth(token)))
    assert r['biller']['details'] == {'vehicle_number': 'MH12AB1234', 'challan_number': 'MH9876'}


# ── saved billers ───────────────────────────────────────────────────────────

def test_saved_billers_crud_favourite_search_and_reminders(app, sent_otps):
    c, token = register(app, sent_otps)
    s = _ok(_save(c, token, {**ELEC, 'nickname': 'Home power', 'next_due_date': (today_ist() - timedelta(days=2)).isoformat(),
                             'frequency': 'MONTHLY'}), 201)['biller']
    assert s['account_label'] == '••7890' and s['due_state'] == 'OVERDUE' and s['details']['account'] == '1234567890'
    assert _save(c, token, ELEC).status_code == 409                                     # same account again
    rent = _ok(_save(c, token, {'category': 'RENT', 'amount': '18000', 'details': {
        'landlord_name': 'R Kumar', 'payee_type': 'UPI', 'payee_upi': 'rk@okhdfc', 'property_address': 'Flat 2, Pune',
        'due_day': 28}}), 201)['biller']
    assert rent['frequency'] == 'MONTHLY' and rent['next_due_date'] and rent['amount'] == '18000.00'

    _ok(c.patch(f"/v1/bills/saved/{rent['id']}", json={'is_favourite': True, 'nickname': 'Flat rent'}, headers=auth(token)))
    lst = _ok(c.get('/v1/bills/saved', headers=auth(token)))['billers']
    assert lst[0]['id'] == rent['id'] and lst[0]['is_favourite']                       # favourites first
    assert [x['id'] for x in _ok(c.get('/v1/bills/saved?q=power', headers=auth(token)))['billers']] == [s['id']]

    ov = _ok(c.get('/v1/bills/overview', headers=auth(token)))
    assert [p['id'] for p in ov['pending']] == [s['id']] and ov['counts']['saved'] == 2

    moved = _ok(c.post(f"/v1/bills/saved/{s['id']}/paid-elsewhere", headers=auth(token)))['biller']
    assert moved['next_due_date'] > s['next_due_date']

    r = _ok(c.patch(f"/v1/bills/saved/{s['id']}", json={'details': {'account': '9999999999'}}, headers=auth(token)))
    assert r['biller']['account_label'] == '••9999'
    _ok(c.delete(f"/v1/bills/saved/{s['id']}", headers=auth(token)))
    assert len(_ok(c.get('/v1/bills/saved', headers=auth(token)))['billers']) == 1


def test_saved_billers_are_private(app, sent_otps):
    c, token = register(app, sent_otps)
    s = _ok(_save(c, token, ELEC), 201)['biller']
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert _ok(c2.get('/v1/bills/saved', headers=auth(t2)))['billers'] == []
    for r in (c2.get(f"/v1/bills/saved/{s['id']}", headers=auth(t2)),
              c2.patch(f"/v1/bills/saved/{s['id']}", json={'nickname': 'x'}, headers=auth(t2)),
              c2.delete(f"/v1/bills/saved/{s['id']}", headers=auth(t2))):
        assert r.status_code == 404


# ── no provider: never collect money ────────────────────────────────────────

def test_without_a_provider_nothing_can_be_fetched_or_paid(app, sent_otps, cashfree):
    from portal.models.bill_pay import BillPayments
    c, token = onboarded(app, sent_otps)
    r = _fetch(c, token)
    assert r.status_code == 503 and r.json()['response']['code'] == 'BILLPAY_NOT_CONFIGURED'
    r = _session(c, token, {**ELEC, 'amount': '1450', 'bill_token': 'x'})
    assert r.status_code == 503 and r.json()['response']['code'] == 'BILLPAY_NOT_CONFIGURED'
    assert cashfree.orders == {} and BillPayments.query.count() == 0


# ── full lifecycle ──────────────────────────────────────────────────────────

def test_electricity_bill_paid_end_to_end(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    f = _ok(_fetch(c, token))
    assert f['bill']['amount'] == '1450.00' and f['bill']['customer_name'] == 'ASHA RAO'
    s = _ok(_session(c, token, ELEC, amount='1450.00', bill_token=f['bill_token'], save=True, nickname='Home'), 201)
    order_id = s['checkout']['order_id']
    assert order_id.startswith('BP') and s['payment']['state'] == 'AWAITING_PAYMENT'
    assert cashfree.orders[order_id]['return_path'] == '/dashboard/bill-pay/return'

    # Verifying before paying changes nothing and never pays the biller.
    assert _ok(_verify(c, token, order_id), 202)['payment']['state'] == 'AWAITING_PAYMENT' and provider.paid == []

    cashfree.pay(order_id)
    p = _ok(_verify(c, token, order_id))['payment']
    assert p['state'] == 'PAID' and p['fulfilment_ref'] == 'BBPS000001' and p['transaction_id'] == order_id
    assert provider.paid == [{'txn_ref': order_id, 'amount': Decimal('1450.00'), 'bill_ref': 'BILL-1234567890', 'plan_id': None}]

    _ok(_verify(c, token, order_id))                                                      # verifying again
    _ok(c.get(f"/v1/bills/payments/{p['payment_id']}", headers=auth(token)))
    assert len(provider.paid) == 1                                                       # biller paid exactly once

    hist = _ok(c.get('/v1/bills/payments?state=PAID', headers=auth(token)))['payments']
    assert [h['payment_id'] for h in hist] == [p['payment_id']]
    saved = _ok(c.get('/v1/bills/saved', headers=auth(token)))['billers']
    assert saved[0]['nickname'] == 'Home' and saved[0]['last_paid_at']
    # The same fetched bill cannot be paid twice.
    r = _session(c, token, ELEC, amount='1450.00', bill_token=f['bill_token'])
    assert r.status_code == 409 and r.json()['response']['code'] == 'ALREADY_PAID'


def test_fetched_amount_and_token_are_enforced(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    f = _ok(_fetch(c, token))
    r = _session(c, token, ELEC, amount='10.00', bill_token=f['bill_token']).json()['response']
    assert 'amount' in r['errors']                                                       # exact-amount biller
    other = {**ELEC, 'details': {'state': 'Karnataka', 'account': '5555555555'}}
    r = _session(c, token, other, amount='1450.00', bill_token=f['bill_token']).json()['response']
    assert r['code'] == 'BILL_FETCH_REQUIRED'                                            # token for another account
    r = _session(c, token, ELEC, amount='1450.00', bill_token=f['bill_token'][:-3] + 'abc').json()['response']
    assert r['code'] == 'BILL_FETCH_REQUIRED'                                            # tampered
    c2, t2 = onboarded(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    r = _session(c2, t2, ELEC, amount='1450.00', bill_token=f['bill_token']).json()['response']
    assert r['code'] == 'BILL_FETCH_REQUIRED'                                            # another user's token
    assert cashfree.orders == {}


def test_bill_not_found(app, sent_otps, provider):
    c, token = onboarded(app, sent_otps)
    r = _fetch(c, token, {**ELEC, 'details': {'state': 'Karnataka', 'account': '0000000000'}})
    assert r.status_code == 404 and r.json()['response']['code'] == 'BILL_NOT_FOUND'


def test_credit_card_partial_payment_respects_minimum_due(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    cc = {'category': 'CREDIT_CARD', 'biller': 'CREDIT_CARD:HDFC', 'details': {'card_last4': '4321', 'registered_mobile': '9876543210'}}
    f = _ok(_fetch(c, token, cc))
    assert f['bill']['min_amount'] == '1270.00' and f['bill']['partial_allowed']
    assert 'amount' in _session(c, token, cc, amount='500', bill_token=f['bill_token']).json()['response']['errors']
    _ok(_session(c, token, cc, amount='5000', bill_token=f['bill_token']), 201)


def test_prepaid_recharge_plan_checked_with_provider(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    pre = {'category': 'MOBILE_PREPAID', 'biller': 'MOBILE_PREPAID:JIO', 'details': {'mobile': '9876543210', 'circle': 'Mumbai'}}
    plans = _ok(c.post('/v1/bills/plans', json=pre, headers=auth(token)))['plans']
    assert [p['plan_id'] for p in plans] == ['P299', 'P719']
    assert 'amount' in _session(c, token, pre, amount='199', plan_id='P299').json()['response']['errors']
    assert 'plan_id' in _session(c, token, pre, amount='299', plan_id='GONE').json()['response']['errors']
    s = _ok(_session(c, token, pre, amount='299', plan_id='P299'), 201)
    cashfree.pay(s['checkout']['order_id'])
    p = _ok(_verify(c, token, s['checkout']['order_id']))['payment']
    assert p['state'] == 'PAID' and '28 days' in p['plan_description'] and provider.paid[0]['plan_id'] == 'P299'


def test_biller_failure_is_refunded(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    provider.outcome = 'FAILED'
    s = _ok(_elec_session(c, token), 201)
    oid = s['checkout']['order_id']
    cashfree.pay(oid)
    p = _ok(_verify(c, token, oid))['payment']
    assert p['state'] == 'FAILED' and p['refund_status'] == 'REQUESTED'
    assert cashfree.refunds == [{'order_id': oid, 'refund_id': f'RF{oid}', 'amount': Decimal('1450.00')}]
    assert [x['payment_id'] for x in _ok(c.get('/v1/bills/payments?state=FAILED', headers=auth(token)))['payments']] == [p['payment_id']]


def test_customer_chooses_one_of_their_linked_cards(app, sent_otps, cashfree, provider):
    from portal import db
    from portal.models.card_link_attempts import CardLinkAttempts
    from tests.conftest import link_card
    c, token = onboarded(app, sent_otps)
    CardLinkAttempts.query.delete(); db.session.commit()                 # skip the OTP resend cooldown
    f = _ok(_fetch(c, token))
    body = {**ELEC, 'amount': f['bill']['amount'], 'bill_token': f['bill_token']}
    r = _session(c, token, body, card_id='').json()['response']
    assert r['code'] == 'VALIDATION_ERROR' and r['errors']['card_id'] == 'Choose the credit card to pay with.'
    r = _session(c, token, body, card_id='not-my-card').json()['response']
    assert 'card_id' in r['errors']
    sbi = link_card(c, token, sent_otps, provider='SBI', last4='9876')
    s = _ok(_session(c, token, body, card_id=sbi['card_id']), 201)
    assert s['payment']['card']['label'].endswith('•••• 9876')
    cashfree.pay(s['checkout']['order_id'], last4='9876')
    p = _ok(_verify(c, token, s['checkout']['order_id']))['payment']
    assert p['state'] == 'PAID' and p['card_used'] == '•••• 9876' and len(provider.paid) == 1


def test_another_card_used_in_checkout_is_refunded_and_the_biller_is_not_paid(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    s = _ok(_elec_session(c, token), 201)                       # chose HDFC •••• 4321
    oid = s['checkout']['order_id']
    cashfree.pay(oid, last4='1111')                              # …but paid with another card
    p = _ok(_verify(c, token, oid))['payment']
    assert p['state'] == 'FAILED' and p['refund_status'] == 'REQUESTED' and p['card_used'] == '•••• 1111'
    assert 'different card' in p['fulfilment_message'] and provider.paid == []
    assert cashfree.refunds == [{'order_id': oid, 'refund_id': f'RF{oid}', 'amount': Decimal('1450.00')}]
    # A non-card method (e.g. UPI) is refused the same way.
    s = _ok(_elec_session(c, token), 201)
    cashfree.pay(s['checkout']['order_id'], group='upi')
    p = _ok(_verify(c, token, s['checkout']['order_id']))['payment']
    assert p['state'] == 'FAILED' and provider.paid == [] and len(cashfree.refunds) == 2


def test_no_linked_card_means_no_payment(app, sent_otps, cashfree, provider):
    from portal import db
    from portal.models.linked_cards import LinkedCards
    c, token = onboarded(app, sent_otps)
    LinkedCards.query.update({'status': 'REMOVED'})
    db.session.commit()
    f = _ok(_fetch(c, token))
    r = c.post('/v1/bills/payments/session', json={**ELEC, 'amount': f['bill']['amount'], 'bill_token': f['bill_token'],
                                                   'idempotency_key': idem(), 'card_id': 'x', 'mpin': '4826'}, headers=auth(token)).json()['response']
    assert 'Link a credit card first' in r['errors']['card_id'] and cashfree.orders == {}


def test_school_fees_to_a_bank_account_show_the_recipient(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    body = {'category': 'SCHOOL_FEES', 'biller': 'SCHOOL_FEES:SCHOOL_FEES', 'amount': '18500', 'details': {
        'institution_name': 'Delhi Public School', 'institution_city': 'Pune', 'student_name': 'Ria Rao',
        'student_class': 'Class 7 B', 'student_id': 'DPS2231', 'fee_type': 'TUITION', 'payee_type': 'BANK',
        'payee_account': '50100234567890', 'payee_ifsc': 'HDFC0001234'}}
    r = _session(c, token, body).json()['response']
    assert set(r.get('errors', {})) == {'payee_name', 'payee_bank'}, r          # holder name and bank name are required
    body['details'].update(payee_name='Delhi Public School Society', payee_bank='HDFC Bank')
    s = _ok(_session(c, token, body), 201)
    cashfree.pay(s['checkout']['order_id'])
    p = _ok(_verify(c, token, s['checkout']['order_id']))['payment']
    assert p['state'] == 'PAID' and p['transaction_id'].startswith('BP')
    assert p['recipient'] == {'type': 'BANK', 'name': 'Delhi Public School', 'account_holder': 'Delhi Public School Society',
                              'bank_name': 'HDFC Bank', 'account_number': '••••7890', 'ifsc': 'HDFC0001234',
                              'account': p['account_label']}
    hist = _ok(c.get('/v1/bills/payments', headers=auth(token)))['payments']
    assert hist[0]['recipient']['account_number'] == '••••7890' and '50100234567890' not in json.dumps(hist)


def test_unknown_biller_outcome_stays_processing_then_resolves(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    provider.raise_on_pay, provider.later = True, 'PENDING'       # timeout at the biller, still unknown
    s = _ok(_elec_session(c, token), 201)
    oid = s['checkout']['order_id']
    cashfree.pay(oid)
    p = _ok(_verify(c, token, oid), 202)['payment']
    assert p['state'] == 'PROCESSING' and p['fulfilment_status'] == 'PENDING'
    # While the biller payment is unresolved, the same account cannot be paid again.
    r = _elec_session(c, token)
    assert r.status_code == 409 and r.json()['response']['code'] == 'PAYMENT_IN_PROGRESS'
    provider.later = 'SUCCESS'                                     # the biller confirms later
    p = _ok(c.get(f"/v1/bills/payments/{p['payment_id']}", headers=auth(token)))['payment']
    assert p['state'] == 'PAID' and p['fulfilment_ref'] == 'BBPS-LATE'


def test_gateway_failure_never_pays_the_biller(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    s = _ok(_elec_session(c, token), 201)
    oid = s['checkout']['order_id']
    cashfree.pay(oid, status='FAILED')
    p = _ok(_verify(c, token, oid))['payment']
    assert p['state'] == 'FAILED' and p['failure_reason'] == 'Declined by bank' and provider.paid == []
    _ok(_elec_session(c, token), 201)                                                    # retry allowed after failure


def test_tampered_gateway_amount_rejected(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    s = _ok(_elec_session(c, token), 201)
    oid = s['checkout']['order_id']
    cashfree.pay(oid, amount=1.0)
    assert _verify(c, token, oid).json()['response']['code'] == 'PAYMENT_MISMATCH' and provider.paid == []


def test_idempotency_and_open_payment_guard(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    f = _ok(_fetch(c, token))
    key = idem()
    a = _ok(_session(c, token, ELEC, amount='1450.00', bill_token=f['bill_token'], key=key), 201)
    b = _ok(_session(c, token, ELEC, amount='1450.00', bill_token=f['bill_token'], key=key))
    assert a['payment']['payment_id'] == b['payment']['payment_id'] and len(cashfree.orders) == 1
    r = _session(c, token, ELEC, amount='1450.00', bill_token=f['bill_token'])
    assert r.status_code == 409 and r.json()['response']['code'] == 'PAYMENT_IN_PROGRESS'
    # Closing checkout without paying cancels it, and a new attempt is allowed.
    _ok(c.post(f"/v1/bills/payments/{a['payment']['payment_id']}/cancel", headers=auth(token)))
    _ok(_session(c, token, ELEC, amount='1450.00', bill_token=f['bill_token']), 201)


def test_signed_webhook_completes_a_bill_payment(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    s = _ok(_elec_session(c, token), 201)
    oid = s['checkout']['order_id']
    pid = cashfree.pay(oid)
    p = dict(cashfree.payments[pid]); p.pop('order_id')
    raw = json.dumps({'type': 'PAYMENT_SUCCESS_WEBHOOK', 'data': {'order': {'order_id': oid}, 'payment': p}}).encode()
    ts = '1764660000000'
    sig = base64.b64encode(hmac.new(SECRET.encode(), ts.encode() + raw, hashlib.sha256).digest()).decode()
    r = c.post('/v1/payments/webhook', content=raw, headers={'Content-Type': 'application/json',
                                                             'x-webhook-timestamp': ts, 'x-webhook-signature': sig})
    assert r.status_code == 200
    got = _ok(c.get(f"/v1/bills/payments/{s['payment']['payment_id']}", headers=auth(token)))['payment']
    assert got['state'] == 'PAID' and len(provider.paid) == 1


def test_payments_are_private(app, sent_otps, cashfree, provider):
    c, token = onboarded(app, sent_otps)
    s = _ok(_elec_session(c, token), 201)
    c2, t2 = onboarded(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert _verify(c2, t2, s['checkout']['order_id']).status_code == 404
    assert c2.get(f"/v1/bills/payments/{s['payment']['payment_id']}", headers=auth(t2)).status_code == 404
    assert _ok(c2.get('/v1/bills/payments', headers=auth(t2)))['payments'] == []


def test_account_deletion_erases_saved_billers_keeps_payment_record(app, sent_otps, cashfree, provider):
    from portal.models.bill_pay import BillPayments, SavedBillers
    c, token = onboarded(app, sent_otps)
    _ok(_save(c, token, ELEC), 201)
    _ok(_elec_session(c, token), 201)
    BillPayments.query.update({'status': 'CANCELLED'})
    from portal import db
    db.session.commit()
    r = c.post('/v1/authentication/account/delete', json={'password': PASSWORD, 'confirm': 'DELETE'}, headers=auth(token))
    assert r.status_code == 200, r.json()
    assert SavedBillers.query.count() == 0
    assert BillPayments.query.count() == 1 and BillPayments.query.first().details_encrypted is None


def test_new_categories_and_saved_payee_details(app, sent_otps):
    """Water / gas / insurance / property tax have billers; a society-maintenance payee is saved encrypted,
    shown masked, and only the form's own fields are kept (no card data can ever be stored)."""
    c, token = register(app, sent_otps)
    for cat in ('WATER', 'PIPED_GAS', 'INSURANCE', 'HEALTH_INSURANCE', 'VEHICLE_INSURANCE', 'PROPERTY_TAX', 'MAINTENANCE',
                'LANDLINE', 'SCHOOL_FEES', 'COLLEGE_FEES', 'EXAM_FEES', 'DONATION'):
        billers = _ok(c.get(f'/v1/bills/billers?category={cat}', headers=auth(token)))['billers']
        assert billers, cat
    details = {'society_name': 'Green Meadows CHS', 'flat_number': 'B-1204', 'payee_type': 'BANK',
               'payee_name': 'Green Meadows CHS', 'payee_bank': 'HDFC Bank', 'payee_account': '123456789012', 'payee_ifsc': 'HDFC0001234', 'cvv': '123', 'otp': '654321', 'pin': '1234'}
    r = c.post('/v1/bills/saved', json={'category': 'MAINTENANCE', 'biller': 'MAINTENANCE:MAINTENANCE', 'details': details,
                                        'nickname': 'Society'}, headers=auth(token))
    assert r.status_code == 201, r.json()
    s = r.json()['response']['biller']
    assert s['account_label'] == 'Green Meadows CHS · A/c ••9012' and s['payee'] is True
    full = _ok(c.get(f"/v1/bills/saved/{s['id']}", headers=auth(token)))['biller']
    assert not {'cvv', 'otp', 'pin'} & set(full['details'])
    from portal.models.bill_pay import SavedBillers
    row = SavedBillers.query.filter_by(public_id=s['id']).one()
    assert '123456789012' not in row.details_encrypted and 'B-1204' not in row.details_encrypted


def test_new_bill_types_have_their_own_forms(app, sent_otps):
    """Exam fees go to the board's bank account; donations ask for the donor; vehicle insurance takes the policy
    and (optionally) the vehicle number. Each is validated against its own fields."""
    c, token = register(app, sent_otps)
    exam = {'institution_name': 'State Board', 'exam_name': 'Class 10, March 2027', 'student_name': 'Ria Sen',
            'student_id': 'RB20419', 'payee_type': 'BANK', 'payee_name': 'State Board', 'payee_bank': 'SBI',
            'payee_account': '30012345678', 'payee_ifsc': 'SBIN0001234'}
    r = c.post('/v1/bills/saved', json={'category': 'EXAM_FEES', 'biller': 'EXAM_FEES:EXAM_FEES', 'details': exam}, headers=auth(token))
    assert r.status_code == 201, r.json()
    assert r.json()['response']['biller']['account_label'] == 'Ria Sen · ID ••0419'
    r = c.post('/v1/bills/saved', json={'category': 'EXAM_FEES', 'biller': 'EXAM_FEES:EXAM_FEES',
                                        'details': {**exam, 'exam_name': ''}}, headers=auth(token))
    assert r.status_code == 400 and 'exam_name' in r.json()['response']['errors']
    r = c.post('/v1/bills/saved', json={'category': 'DONATION', 'biller': 'DONATION:GOONJ',
                                        'details': {'donor_name': 'Ria Sen', 'mobile': '9876543210', 'donor_pan': 'bad'}}, headers=auth(token))
    assert r.status_code == 400 and 'donor_pan' in r.json()['response']['errors']
    r = c.post('/v1/bills/saved', json={'category': 'DONATION', 'biller': 'DONATION:GOONJ',
                                        'details': {'donor_name': 'Ria Sen', 'mobile': '9876543210'}}, headers=auth(token))
    assert r.status_code == 201, r.json()
    r = c.post('/v1/bills/saved', json={'category': 'VEHICLE_INSURANCE', 'biller': 'VEHICLE_INSURANCE:ACKO',
                                        'details': {'account': 'POL12345', 'registered_mobile': '9876543210'}}, headers=auth(token))
    assert r.status_code == 201, r.json()
    r = c.post('/v1/bills/saved', json={'category': 'VEHICLE_INSURANCE', 'biller': 'VEHICLE_INSURANCE:ACKO',
                                        'details': {'account': 'POL12399', 'registered_mobile': '9876543210', 'vehicle_number': 'XX'}},
               headers=auth(token))
    assert r.status_code == 400 and 'vehicle_number' in r.json()['response']['errors']
