"""Practice mode for card → own bank transfers (CARD_TRANSFER_PROVIDER=sandbox): test mode only, moves no money,
labelled as a test everywhere, never in the ledger, and its accounts are never usable with a real provider."""

from datetime import timedelta

import pytest

from portal import db
from portal.models.card_transfers import CardTransfers
from portal.models.platform import AppNotifications, LedgerEntries
from portal.helpers.ifsc import bank_from_ifsc
from portal.providers.card_transfer import registry, sandbox
from tests.conftest import auth, idem, onboarded
from tests.test_card_transfers import BANK, FakeTransferProvider, _ok


@pytest.fixture
def practice(app):
    app.config['CARD_TRANSFER_PROVIDER'] = 'sandbox'
    yield
    app.config['CARD_TRANSFER_PROVIDER'] = ''


def _send(c, token, card, bank, amount):
    return c.post('/v1/card-transfers', json={'mpin': '4826', 'card_id': card['card_id'], 'bank_account_id': bank['id'],
                                              'amount': amount, 'idempotency_key': idem()}, headers=auth(token))


def _get(c, token, t):
    return _ok(c.get(f"/v1/card-transfers/{t['transfer_id']}", headers=auth(token)))['transfer']


def test_practice_transfer_is_labelled_and_moves_nothing(app, sent_otps, practice):
    c, token = onboarded(app, sent_otps)
    cfg = _ok(c.get('/v1/card-transfers/config', headers=auth(token)))
    assert cfg['available'] is True and cfg['practice'] is True and 'no money is sent' in cfg['practice_note'] and cfg['mode'] == 'test'
    bank = _ok(c.post('/v1/card-transfers/bank-accounts', json=BANK, headers=auth(token)), 201)['bank_account']
    assert bank['test'] is True and bank['bank_name'] == bank_from_ifsc(BANK['ifsc'])   # read from the IFSC, nothing checked
    from portal.models.card_transfers import BankAccounts
    row = BankAccounts.query.filter_by(public_id=bank['id']).one()                    # accounts saved before keep working
    row.bank_name = sandbox.TEST_BANK; db.session.commit()
    assert _ok(c.get('/v1/card-transfers/bank-accounts', headers=auth(token)))['bank_accounts'][0]['bank_name'] == bank['bank_name']
    bad = {**BANK, 'account_number': '50100123450000', 'confirm_account_number': '50100123450000'}
    r = c.post('/v1/card-transfers/bank-accounts', json=bad, headers=auth(token))
    assert r.status_code == 422 and 'Test bank' in r.json()['response']['message']
    other = {**BANK, 'holder_name': 'Someone Else'}                  # own name only, even in practice mode
    assert c.post('/v1/card-transfers/bank-accounts', json=other, headers=auth(token)).status_code == 400

    card = _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]
    t = _ok(_send(c, token, card, bank, '2500'), 201)['transfer']
    assert t['test'] is True and t['status'] == 'PROCESSING' and 'checkout_url' not in t and t['provider_ref'].startswith('TEST-')
    got = _get(c, token, t)
    assert got['status'] == 'SUCCESS' and got['bank_ref'].startswith('TEST-') and got['test'] is True
    assert LedgerEntries.query.count() == 0                              # no money: nothing in the books
    n = AppNotifications.query.filter(AppNotifications.ref_key.like('PAID:%')).one()
    assert 'no money sent' in n.title and 'No card was charged' in n.body


def test_practice_declined_and_slow(app, sent_otps, practice):
    c, token = onboarded(app, sent_otps)
    bank = _ok(c.post('/v1/card-transfers/bank-accounts', json=BANK, headers=auth(token)), 201)['bank_account']
    card = _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]
    t = _ok(_send(c, token, card, bank, '500.11'), 201)['transfer']
    got = _get(c, token, t)
    assert got['status'] == 'FAILED' and 'No money was moved' in got['failure_reason']
    t = _ok(_send(c, token, card, bank, '500.22'), 201)['transfer']
    assert _get(c, token, t)['status'] == 'PROCESSING'
    row = CardTransfers.query.filter_by(public_id=t['transfer_id']).one()
    row.created_at -= timedelta(minutes=2)
    row.last_reconciled_at -= timedelta(minutes=2)
    db.session.commit()
    assert _get(c, token, t)['status'] == 'SUCCESS'


def test_practice_needs_test_mode_and_never_runs_in_production(app, sent_otps, practice):
    c, token = onboarded(app, sent_otps)
    app.config['APP_ENV'] = 'PROD'
    try:
        assert _ok(c.get('/v1/card-transfers/config', headers=auth(token)))['available'] is False
    finally:
        app.config['APP_ENV'] = 'TEST'


def test_a_practice_account_is_never_used_for_a_real_transfer(app, sent_otps, practice):
    c, token = onboarded(app, sent_otps)
    bank = _ok(c.post('/v1/card-transfers/bank-accounts', json=BANK, headers=auth(token)), 201)['bank_account']
    card = _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]
    real = FakeTransferProvider()
    registry.set_test_provider(real)
    try:
        r = _send(c, token, card, bank, '2500')
        assert r.status_code == 400 and 'test mode' in r.json()['response']['errors']['bank_account_id']
        # Adding it again checks it with the real provider.
        again = _ok(c.post('/v1/card-transfers/bank-accounts', json=BANK, headers=auth(token)), 201)['bank_account']
        assert again['test'] is False and again['bank_name'] == 'HDFC Bank'
        assert _send(c, token, card, again, '2500').status_code == 201
    finally:
        registry.set_test_provider(None)


def test_bank_is_read_from_the_ifsc():
    assert bank_from_ifsc('SBIN0001105') == 'State Bank of India'
    assert bank_from_ifsc('hdfc0000123') == 'HDFC Bank'
    assert bank_from_ifsc('KKBK0000958') == 'Kotak Mahindra Bank'
    assert bank_from_ifsc('ZZZZ0000001') is None     # unknown bank code: not guessed
    assert bank_from_ifsc('SBIN1001105') is None     # 5th character must be 0
    assert bank_from_ifsc('') is None and bank_from_ifsc(None) is None
