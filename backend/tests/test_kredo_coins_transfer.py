"""Kredo Coins are never earned on card-to-bank (Credit to Bank) transfers."""

from portal.models.platform import RewardLedger
from portal.models.card_transfers import CardTransfers
from tests.test_card_transfers import _create, _ok, _setup, _webhook, provider  # noqa: F401


def test_a_successful_transfer_earns_no_coins(app, sent_otps, provider):
    c, token, card, bill, bank = _setup(app, sent_otps)
    t = _ok(_create(c, token, card, bank, bill), 201)['transfer']
    _ok(_webhook(c, {'txn_ref': t['transaction_id'], 'status': 'SUCCESS', 'amount': '2500.00', 'card_last4': card['last4'],
                     'bank_ref': 'UTR1'}))
    assert CardTransfers.query.one().status == 'SUCCESS'
    assert RewardLedger.query.count() == 0
