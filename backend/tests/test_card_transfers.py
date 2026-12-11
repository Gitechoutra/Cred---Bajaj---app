"""Bills → Other Bills → Pay / Transfer: credit card → own verified bank account.

Without an authorised provider nothing can be added, created or charged. The lifecycle is tested with
an in-process fake of an authorised provider (registry.set_test_provider, refused outside TESTING).
No network is touched."""

import hashlib
import hmac
import json
from decimal import Decimal

import pytest

from portal import db
from portal.models.card_transfers import BankAccounts, CardTransfers
from portal.providers.card_transfer import (
    BankVerification, CardTransferProvider, InvalidWebhook, TransferInit, TransferProviderError, TransferResult,
)
from tests.conftest import PASSWORD, auth, idem, link_card, onboarded, register, set_mpin

SECRET = b'fake-transfer-webhook-secret'
BANK = {'holder_name': 'Asha Rao', 'account_number': '50100123456789', 'confirm_account_number': '50100123456789',
        'ifsc': 'HDFC0001234'}
RENT = {'category': 'RENT', 'amount': '18000', 'nickname': 'Flat rent', 'details': {
    'landlord_name': 'R Kumar', 'payee_type': 'UPI', 'payee_upi': 'rk@okhdfc', 'property_address': 'Flat 2, Pune',
    'due_day': 28}}


class FakeTransferProvider(CardTransferProvider):
    """Behaves like an authorised provider: penny drop, hosted checkout, status and signed webhooks."""
    name = 'faketransfer'

    def __init__(self):
        self.name_at_bank = 'ASHA RAO'
        self.created = {}                 # txn_ref → kwargs
        self.state = {}                   # txn_ref → TransferResult
        self.fail_create = False

    def verify_bank_account(self, *, ref, account_number, ifsc, holder_name):
        if account_number.endswith('0000'):
            return BankVerification(status='FAILED', message='Account not found at the bank.')
        return BankVerification(status='VERIFIED', name_at_bank=self.name_at_bank, bank_name='HDFC Bank', provider_ref='BV1')

    def create_transfer(self, *, txn_ref, amount, total, card_network_hint, card_last4, beneficiary, customer, return_url):
        if self.fail_create:
            raise TransferProviderError()
        self.created[txn_ref] = {'amount': amount, 'total': total, 'card_last4': card_last4,
                                 'beneficiary': beneficiary, 'return_url': return_url}
        self.state[txn_ref] = TransferResult(txn_ref=txn_ref, status='CREATED', provider_ref='P-' + txn_ref)
        return TransferInit(provider_ref='P-' + txn_ref, checkout_url=f'https://pay.example/{txn_ref}')

    def status(self, *, txn_ref):
        return self.state[txn_ref]

    def parse_webhook(self, *, headers, raw_body):
        good = hmac.new(SECRET, raw_body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, headers.get('x-signature', '')):
            raise InvalidWebhook()
        d = json.loads(raw_body)
        return TransferResult(txn_ref=d['txn_ref'], status=d['status'], provider_ref=d.get('provider_ref'),
                              amount=Decimal(d['amount']) if d.get('amount') else None,
                              card_last4=d.get('card_last4'), bank_ref=d.get('bank_ref'), message=d.get('message'))

    # test helper: the provider's own state moves on
    def settle(self, txn_ref, status, **kw):
        c = self.created[txn_ref]
        self.state[txn_ref] = TransferResult(txn_ref=txn_ref, status=status, provider_ref='P-' + txn_ref,
                                             amount=kw.get('amount', c['total']), card_last4=kw.get('card_last4', c['card_last4']),
                                             bank_ref=kw.get('bank_ref'), message=kw.get('message'))


@pytest.fixture
def provider():
    from portal.providers.card_transfer import registry
    fake = FakeTransferProvider()
    registry.set_test_provider(fake)
    yield fake
    registry.set_test_provider(None)


def _ok(r, code=200):
    assert r.status_code == code, r.json()
    return r.json()['response']


def _webhook(c, body, sign=True):
    raw = json.dumps(body).encode()
    sig = hmac.new(SECRET, raw, hashlib.sha256).hexdigest() if sign else 'bad'
    return c.post('/v1/card-transfers/webhook', content=raw, headers={'x-signature': sig, 'Content-Type': 'application/json'})


def _setup(app, sent_otps):
    """Onboarded user with a linked card, a saved rent bill and a verified bank account."""
    c, token = onboarded(app, sent_otps)
    card = _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]
    bill = _ok(c.post('/v1/bills/saved', json=RENT, headers=auth(token)), 201)['biller']
    bank = _ok(c.post('/v1/card-transfers/bank-accounts', json=BANK, headers=auth(token)), 201)['bank_account']
    return c, token, card, bill, bank


def _create(c, token, card, bank, bill=None, amount='2500.00', key=None):
    return c.post('/v1/card-transfers', json={'mpin': '4826', 'card_id': card['card_id'], 'bank_account_id': bank['id'],
                                              'saved_biller_id': bill['id'] if bill else None, 'amount': amount,
                                              'idempotency_key': key or idem()}, headers=auth(token))


# ── no provider: nothing moves ──────────────────────────────────────────────

def test_without_a_provider_nothing_is_stored_or_charged(app, sent_otps):
    c, token = onboarded(app, sent_otps)
    cfg = _ok(c.get('/v1/card-transfers/config', headers=auth(token)))
    assert cfg['available'] is False and cfg['code'] == 'CARD_TRANSFER_NOT_SUPPORTED' and 'Nothing' in cfg['reason']
    r = c.post('/v1/card-transfers/bank-accounts', json=BANK, headers=auth(token))
    assert r.status_code == 503 and r.json()['response']['code'] == 'CARD_TRANSFER_NOT_SUPPORTED'
    card = _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]
    r = c.post('/v1/card-transfers', json={'card_id': card['card_id'], 'bank_account_id': 'x', 'amount': '500',
                                           'idempotency_key': idem()}, headers=auth(token))
    assert r.status_code == 503 and r.json()['response']['code'] == 'CARD_TRANSFER_NOT_SUPPORTED'
    assert _webhook(c, {'txn_ref': 'CT1', 'status': 'SUCCESS'}).status_code == 404
    assert BankAccounts.query.count() == 0 and CardTransfers.query.count() == 0


def test_test_provider_refused_outside_testing(app):
    from portal.providers.card_transfer import registry
    app.config['TESTING'] = False
    try:
        with pytest.raises(RuntimeError):
            registry.set_test_provider(FakeTransferProvider())
    finally:
        app.config['TESTING'] = True


# ── bank accounts ───────────────────────────────────────────────────────────

def test_bank_account_validation_and_ownership(app, sent_otps, provider):
    c, token = onboarded(app, sent_otps)
    add = lambda body: c.post('/v1/card-transfers/bank-accounts', json=body, headers=auth(token))   # noqa: E731
    for field, bad in [('account_number', '12AB'), ('ifsc', 'HDFC123'), ('confirm_account_number', '50100123456780')]:
        r = add({**BANK, field: bad}).json()['response']
        assert r['code'] == 'VALIDATION_ERROR' and field in r['errors'], r
    r = add({**BANK, 'holder_name': 'Someone Else'}).json()['response']         # entered name is not the customer
    assert 'holder_name' in r['errors']
    r = add({**BANK, 'account_number': '50100123450000', 'confirm_account_number': '50100123450000'})
    assert r.status_code == 422 and r.json()['response']['code'] == 'BANK_ACCOUNT_NOT_VERIFIED'
    provider.name_at_bank = 'RAVI KUMAR'                                         # the bank says: another person's
    r = add(BANK)
    assert r.status_code == 422 and r.json()['response']['code'] == 'BANK_ACCOUNT_NAME_MISMATCH'
    assert BankAccounts.query.count() == 0                                       # nothing unverified is stored

    provider.name_at_bank = 'MRS ASHA RAO'
    b = _ok(add(BANK), 201)['bank_account']
    assert b['status'] == 'VERIFIED' and b['masked_number'] == '•••• 6789' and b['ifsc'] == 'HDFC0001234'
    assert '50100123456789' not in json.dumps(b)
    row = BankAccounts.query.one()
    assert '50100123456789' not in (row.account_number_encrypted or '')         # encrypted at rest
    assert add(BANK).status_code == 409
    assert [x['id'] for x in _ok(c.get('/v1/card-transfers/bank-accounts', headers=auth(token)))['bank_accounts']] == [b['id']]
    _ok(c.delete(f"/v1/card-transfers/bank-accounts/{b['id']}", headers=auth(token)))
    assert _ok(c.get('/v1/card-transfers/bank-accounts', headers=auth(token)))['bank_accounts'] == []
    db.session.expire_all()
    assert BankAccounts.query.one().account_number_encrypted is None


def test_names_match():
    from portal.routes.card_transfers.routes import names_match
    assert names_match('Asha Rao', 'ASHA RAO') and names_match('Lingam Revanth', 'REVANTH LINGAM')
    assert names_match('Asha Rao', 'Mrs. Asha K Rao')                            # title and initial ignored
    assert names_match('Asha Rao', 'ASHA KUMARI RAO') and not names_match('Asha Rao', 'ASHA SHARMA')
    assert not names_match('Asha', 'ASHA RAO') and not names_match('', 'ASHA')


# ── the transfer lifecycle ──────────────────────────────────────────────────

def test_transfer_end_to_end_confirmed_by_signed_webhook(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    cfg = _ok(c.get('/v1/card-transfers/config', headers=auth(token)))
    assert cfg['available'] is True and cfg['requirements'] == {'mobile_verified': True, 'email_verified': True}

    rv = _ok(c.post('/v1/card-transfers/review', json={'card_id': card['card_id'], 'bank_account_id': bank['id'],
                                                        'amount': '2500'}, headers=auth(token)))
    assert rv['total'] == '2500.00' and rv['available'] is True
    assert CardTransfers.query.count() == 0                                      # review creates nothing

    t = _ok(_create(c, token, card, bank, bill), 201)['transfer']
    assert t['status'] == 'CREATED' and t['checkout_url'].startswith('https://') and t['bill']['name'] == 'Flat rent'
    sent = provider.created[t['transaction_id']]
    assert sent['card_last4'] == card['last4'] and sent['beneficiary']['account_number'] == '50100123456789'
    assert sent['beneficiary']['name'] == 'ASHA RAO' and t['transfer_id'] in sent['return_url']

    assert _webhook(c, {'txn_ref': t['transaction_id'], 'status': 'SUCCESS'}, sign=False).status_code == 401
    assert CardTransfers.query.one().status == 'CREATED'                         # unsigned: ignored

    _ok(_webhook(c, {'txn_ref': t['transaction_id'], 'status': 'PROCESSING', 'amount': '2500.00', 'card_last4': card['last4']}))
    assert CardTransfers.query.one().status == 'PROCESSING'
    _ok(_webhook(c, {'txn_ref': t['transaction_id'], 'status': 'SUCCESS', 'amount': '2500.00', 'card_last4': card['last4'],
                     'bank_ref': 'UTR123'}))
    row = CardTransfers.query.one()
    assert row.status == 'SUCCESS' and row.bank_ref == 'UTR123' and row.verified_via == 'WEBHOOK'
    _ok(_webhook(c, {'txn_ref': t['transaction_id'], 'status': 'FAILED'}))       # SUCCESS is terminal
    assert CardTransfers.query.one().status == 'SUCCESS'

    got = _ok(c.get(f"/v1/card-transfers/{t['transfer_id']}", headers=auth(token)))['transfer']
    assert got['status'] == 'SUCCESS' and 'checkout_url' not in got
    hist = _ok(c.get(f"/v1/card-transfers?saved_biller_id={bill['id']}", headers=auth(token)))['transfers']
    assert [h['transfer_id'] for h in hist] == [t['transfer_id']]
    # The saved bill itself is untouched (money went to the customer's own account, not the biller).
    assert _ok(c.get(f"/v1/bills/saved/{bill['id']}", headers=auth(token)))['biller']['last_paid_at'] is None


def test_mismatched_amount_or_card_is_never_marked_paid(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    t = _ok(_create(c, token, card, bank, bill), 201)['transfer']
    _ok(_webhook(c, {'txn_ref': t['transaction_id'], 'status': 'SUCCESS', 'amount': '9999.00'}))
    assert CardTransfers.query.one().status == 'CREATED'
    _ok(_webhook(c, {'txn_ref': t['transaction_id'], 'status': 'SUCCESS', 'amount': '2500.00', 'card_last4': '0000'}))
    assert CardTransfers.query.one().status == 'CREATED'
    provider.settle(t['transaction_id'], 'SUCCESS', card_last4='9999')          # status check: same rule
    assert _ok(c.get(f"/v1/card-transfers/{t['transfer_id']}", headers=auth(token)))['transfer']['status'] == 'CREATED'


def test_status_check_reconciles_failure(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    t = _ok(_create(c, token, card, bank, bill), 201)['transfer']
    provider.settle(t['transaction_id'], 'FAILED', message='Card issuer declined the transaction.')
    got = _ok(c.get(f"/v1/card-transfers/{t['transfer_id']}", headers=auth(token)))['transfer']
    assert got['status'] == 'FAILED' and got['failure_reason'] == 'Card issuer declined the transaction.'


def test_duplicates_are_prevented(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    key = idem()
    t1 = _ok(_create(c, token, card, bank, bill, key=key), 201)['transfer']
    t2 = _ok(_create(c, token, card, bank, bill, key=key))['transfer']            # retried request
    assert t1['transfer_id'] == t2['transfer_id'] and len(provider.created) == 1
    r = _create(c, token, card, bank, bill, amount='3000', key=key)
    assert r.status_code == 409 and r.json()['response']['code'] == 'IDEMPOTENCY_CONFLICT'
    r = _create(c, token, card, bank, bill)                                       # new key while one is open
    assert r.status_code == 409 and r.json()['response']['code'] == 'TRANSFER_IN_PROGRESS'
    provider.settle(t1['transaction_id'], 'CANCELLED')                            # abandoned at the provider
    assert _ok(_create(c, token, card, bank, bill), 201)['transfer']['status'] == 'CREATED'
    assert CardTransfers.query.filter_by(status='CANCELLED').count() == 1


def test_limits_and_ownership(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    for amount in ('50', '100001', 'abc', '10.005'):
        r = _create(c, token, card, bank, bill, amount=amount).json()['response']
        assert r['code'] == 'VALIDATION_ERROR' and 'amount' in r['errors'], (amount, r)
    app.config['CARD_TRANSFER_DAILY_LIMIT_INR'] = '3000'
    try:
        t = _ok(_create(c, token, card, bank, bill, amount='2500'), 201)['transfer']
        provider.settle(t['transaction_id'], 'SUCCESS', bank_ref='UTR1')
        _ok(c.get(f"/v1/card-transfers/{t['transfer_id']}", headers=auth(token)))
        r = _create(c, token, card, bank, bill, amount='600')
        assert r.status_code == 400 and r.json()['response']['code'] == 'TRANSFER_LIMIT'
    finally:
        app.config['CARD_TRANSFER_DAILY_LIMIT_INR'] = '100000'

    other, otoken = register(app, sent_otps, mobile='9123456780', name='Ravi Kumar', email='ravi@example.com')
    link_card(other, otoken, sent_otps, mobile='9123456780', last4='8765')
    set_mpin(other, otoken)
    r = _create(other, otoken, card, bank, bill).json()['response']             # someone else's card, account, bill
    assert r['code'] == 'VALIDATION_ERROR' and {'card_id', 'bank_account_id', 'saved_biller_id'} <= set(r['errors'])
    assert _ok(other.get('/v1/card-transfers', headers=auth(otoken)))['transfers'] == []
    assert other.get(f"/v1/card-transfers/{t['transfer_id']}", headers=auth(otoken)).status_code == 404


def test_provider_error_creates_nothing(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    provider.fail_create = True
    r = _create(c, token, card, bank, bill)
    assert r.status_code == 502 and CardTransfers.query.count() == 0


def test_account_deletion_erases_bank_details(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    t = _ok(_create(c, token, card, bank, bill), 201)['transfer']
    body = {'password': PASSWORD, 'confirm': 'DELETE'}
    r = c.post('/v1/authentication/account/delete', json=body, headers=auth(token))
    assert r.status_code == 409                                                  # transfer still open
    provider.settle(t['transaction_id'], 'SUCCESS', bank_ref='UTR9')
    _ok(c.get(f"/v1/card-transfers/{t['transfer_id']}", headers=auth(token)))
    _ok(c.post('/v1/authentication/account/delete', json=body, headers=auth(token)))
    db.session.expire_all()
    row = BankAccounts.query.one()
    assert row.status == 'REMOVED' and row.account_number_encrypted is None and row.name_at_bank is None
    assert CardTransfers.query.one().status == 'SUCCESS'                         # the record is kept


# ── below every bill category, and managing saved accounts ──────────────────

def test_transfer_for_a_bill_category_without_a_saved_bill(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    base = {'card_id': card['card_id'], 'bank_account_id': bank['id'], 'amount': '1200'}
    r = c.post('/v1/card-transfers', json={**base, 'mpin': '4826', 'category': 'NOT_A_THING', 'idempotency_key': idem()}, headers=auth(token))
    assert r.status_code == 400 and 'category' in r.json()['response']['errors']
    assert CardTransfers.query.count() == 0

    rv = _ok(c.post('/v1/card-transfers/review', json={**base, 'category': 'electricity'}, headers=auth(token)))
    assert rv['for'] == 'Electricity Bill' and 'fee_percent' in rv
    t = _ok(c.post('/v1/card-transfers', json={**base, 'mpin': '4826', 'category': 'ELECTRICITY', 'idempotency_key': idem()},
                   headers=auth(token)), 201)['transfer']
    row = CardTransfers.query.one()
    assert row.bill_category == 'ELECTRICITY' and row.bill_name == 'Electricity Bill' and row.saved_biller_id is None
    assert t['transfer_id']
    got = lambda q: [h['transfer_id'] for h in _ok(c.get(f'/v1/card-transfers?{q}', headers=auth(token)))['transfers']]  # noqa: E731
    assert got('category=ELECTRICITY') == [t['transfer_id']] and got('category=WATER') == []


def test_edit_saved_bank_account(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    lst = _ok(c.get('/v1/card-transfers/bank-accounts', headers=auth(token)))
    assert lst['max'] == 5 and lst['bank_accounts'][0]['transfers'] == 0
    url = f"/v1/card-transfers/bank-accounts/{bank['id']}"
    r = c.put(url, json=BANK, headers=auth(token))                                # nothing changed
    assert r.status_code == 400 and r.json()['response']['code'] == 'NO_CHANGE'

    t = _ok(_create(c, token, card, bank, bill), 201)['transfer']
    new = {**BANK, 'account_number': '60200987654321', 'confirm_account_number': '60200987654321', 'ifsc': 'ICIC0000456'}
    r = c.put(url, json=new, headers=auth(token))
    assert r.status_code == 409 and r.json()['response']['code'] == 'TRANSFER_IN_PROGRESS'
    provider.settle(t['transaction_id'], 'SUCCESS', bank_ref='UTR7')
    _ok(c.get(f"/v1/card-transfers/{t['transfer_id']}", headers=auth(token)))
    assert _ok(c.get('/v1/card-transfers/bank-accounts', headers=auth(token)))['bank_accounts'][0]['transfers'] == 1

    bad = {**new, 'account_number': '60200987650000', 'confirm_account_number': '60200987650000'}
    assert c.put(url, json=bad, headers=auth(token)).status_code == 422             # fails verification: old one kept
    assert [b['id'] for b in _ok(c.get('/v1/card-transfers/bank-accounts', headers=auth(token)))['bank_accounts']] == [bank['id']]

    b2 = _ok(c.put(url, json=new, headers=auth(token)))['bank_account']
    assert b2['id'] != bank['id'] and b2['masked_number'] == '•••• 4321' and b2['ifsc'] == 'ICIC0000456'
    assert [b['id'] for b in _ok(c.get('/v1/card-transfers/bank-accounts', headers=auth(token)))['bank_accounts']] == [b2['id']]
    db.session.expire_all()
    old = BankAccounts.query.filter_by(public_id=bank['id']).one()
    assert old.status == 'REMOVED' and old.account_number_encrypted is None
    past = _ok(c.get(f"/v1/card-transfers/{t['transfer_id']}", headers=auth(token)))['transfer']
    assert past['status'] == 'SUCCESS' and '6789' in json.dumps(past)             # history keeps the old account
    assert c.put(url, json=new, headers=auth(token)).status_code == 404            # the retired one can't be edited

    from portal.providers.card_transfer import registry
    registry.set_test_provider(None)
    r = c.put(f"/v1/card-transfers/bank-accounts/{b2['id']}", json=BANK, headers=auth(token))
    assert r.status_code == 503 and r.json()['response']['code'] == 'CARD_TRANSFER_NOT_SUPPORTED'


def test_edit_moves_same_account_to_a_new_branch_ifsc(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    r = c.put(f"/v1/card-transfers/bank-accounts/{bank['id']}", json={**BANK, 'ifsc': 'HDFC0009999'}, headers=auth(token))
    b = _ok(r)['bank_account']
    assert b['ifsc'] == 'HDFC0009999' and b['masked_number'] == '•••• 6789'
    assert [x['ifsc'] for x in _ok(c.get('/v1/card-transfers/bank-accounts', headers=auth(token)))['bank_accounts']] == ['HDFC0009999']
