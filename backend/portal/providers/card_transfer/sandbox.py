"""Practice mode for credit card → own bank transfers (CARD_TRANSFER_PROVIDER=sandbox).

It lets the whole journey be tried before an authorised provider is integrated. It moves NO money: no card is
charged, no bank is credited and no bank is asked to check an account. Every reference starts with TEST-, the
bank name is read from the IFSC only (nothing is checked), and the app labels these accounts and transfers "Test – no money sent". It works only while
payments are in test mode and never when APP_ENV=PROD. Accounts added here can never be used with a real provider.

What the practice "bank" answers:
    account number ending 0000      the bank refuses the account
    amount ending .11 (paise)       the transfer is declined
    amount ending .22 (paise)       the transfer stays "processing" for a minute, then completes
    anything else                   the transfer completes
"""

import hashlib
from datetime import timedelta
from decimal import Decimal

from portal.helpers import gateways
from portal.helpers.ifsc import bank_from_ifsc
from portal.models.base import utcnow
from portal.settings import config

from .base import BankVerification, CardTransferProvider, InvalidWebhook, TransferInit, TransferResult

NAME = 'sandbox'
TEST_BANK = 'TEST BANK – not checked'  # what older practice accounts were saved with
UNKNOWN_BANK = 'Bank not recognised'
DECLINE, SLOW = Decimal('0.11'), Decimal('0.22')


def _ref(*parts):
    return 'TEST-' + hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest()[:16].upper()


class SandboxCardTransfer(CardTransferProvider):
    name = NAME

    def is_configured(self):
        return config.get('APP_ENV') != 'PROD' and gateways.status()['mode'] == 'test'

    def mode(self):
        return 'test'

    def verify_bank_account(self, *, ref, account_number, ifsc, holder_name):
        if account_number.endswith('0000'):
            return BankVerification(status='FAILED', provider_ref=_ref('BV', ref),
                                    message='Test bank: accounts ending 0000 are refused. Nothing was checked with a real bank.')
        return BankVerification(status='VERIFIED', name_at_bank=holder_name, bank_name=bank_from_ifsc(ifsc) or UNKNOWN_BANK, provider_ref=_ref('BV', ref))

    def create_transfer(self, *, txn_ref, amount, total, card_network_hint, card_last4, beneficiary, customer, return_url):
        # No card page: in practice mode nothing is charged, so there is nothing for the customer to authorise.
        return TransferInit(provider_ref=_ref('CT', txn_ref), checkout_url='', status='PROCESSING')

    def status(self, *, txn_ref):
        from portal.models.card_transfers import CardTransfers
        t = CardTransfers.query.filter_by(txn_ref=txn_ref).first()
        if t is None:
            return TransferResult(txn_ref=txn_ref, status='FAILED', message='Test transfer not found.')
        paise = Decimal(t.amount) % 1
        if paise == DECLINE:
            return TransferResult(txn_ref=txn_ref, status='FAILED', provider_ref=t.provider_ref,
                                  message='Test: declined (amounts ending .11 are declined). No money was moved.')
        if paise == SLOW and utcnow() - t.created_at < timedelta(minutes=1):
            return TransferResult(txn_ref=txn_ref, status='PROCESSING', provider_ref=t.provider_ref)
        return TransferResult(txn_ref=txn_ref, status='SUCCESS', provider_ref=t.provider_ref, bank_ref=_ref('UTR', txn_ref),
                              message='Test transfer: no money was sent.')

    def parse_webhook(self, *, headers, raw_body):
        raise InvalidWebhook()                       # practice mode never sends webhooks
