"""
Card-to-bank transfer provider interface.

A concrete adapter talks to ONE payment provider that is contractually authorised to charge a
consumer's credit card and credit the SAME consumer's own, verified bank account. Ordinary payment
gateways (e.g. Cashfree PG) and payout APIs (e.g. Cashfree Payouts) are NOT such a service: a payout
is funded from the merchant's own balance, not from the customer's card. See README.md.
These are INTERNAL adapter methods, not anyone's public endpoints.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


class TransferProviderError(Exception):
    code = 'TRANSFER_PROVIDER_ERROR'
    http_status = 502
    user_message = "The transfer provider could not be reached. Nothing was charged. Please try again shortly."


class TransferNotSupported(TransferProviderError):
    code = 'CARD_TRANSFER_NOT_SUPPORTED'
    http_status = 503
    user_message = ('Credit card to bank transfers are not available: no payment provider authorised for '
                    'card-funded transfers to your own bank account is integrated. Nothing has been charged.')


class InvalidTransferResponse(TransferProviderError):
    code = 'INVALID_PROVIDER_RESPONSE'
    user_message = 'The transfer provider returned data we could not verify, so nothing was recorded as paid.'


class InvalidWebhook(TransferProviderError):
    code = 'INVALID_SIGNATURE'
    http_status = 401
    user_message = 'Invalid signature.'


@dataclass
class BankVerification:
    status: str                              # VERIFIED | FAILED
    name_at_bank: Optional[str] = None       # account holder name the bank returned
    bank_name: Optional[str] = None
    provider_ref: Optional[str] = None
    message: Optional[str] = None


@dataclass
class TransferInit:
    provider_ref: str                        # provider's id for this transfer
    checkout_url: str                        # provider-hosted page where the customer authorises the card charge
    status: str = 'CREATED'                  # CREATED | PROCESSING | FAILED


@dataclass
class TransferResult:
    txn_ref: str                             # our reference (echoed back)
    status: str                              # CREATED | PROCESSING | SUCCESS | FAILED | CANCELLED
    provider_ref: Optional[str] = None
    amount: Optional[Decimal] = None         # amount charged to the card (must equal our total)
    card_last4: Optional[str] = None         # card that was actually charged
    bank_ref: Optional[str] = None           # UTR of the credit to the bank account
    message: Optional[str] = None


class CardTransferProvider(ABC):
    name: str = ''

    def is_configured(self) -> bool:
        return True

    def mode(self) -> str:
        """'live' for real money, 'test' for the provider's sandbox."""
        return 'test'

    @abstractmethod
    def verify_bank_account(self, *, ref: str, account_number: str, ifsc: str, holder_name: str) -> BankVerification:
        """Penny-drop / bank-account validation. Must return the name the bank holds."""

    @abstractmethod
    def create_transfer(self, *, txn_ref: str, amount: Decimal, total: Decimal, card_network_hint: Optional[str],
                        card_last4: str, beneficiary: dict, customer: dict, return_url: str) -> TransferInit:
        """Create a card-funded transfer to the customer's own verified account. Must be idempotent on
        txn_ref, must only accept the card ending card_last4, and must credit only `beneficiary`."""

    @abstractmethod
    def status(self, *, txn_ref: str) -> TransferResult:
        """Current status of an earlier create_transfer() by our txn_ref."""

    @abstractmethod
    def parse_webhook(self, *, headers: dict, raw_body: bytes) -> TransferResult:
        """Verify the webhook's signature (raise InvalidWebhook if it fails) and return its result."""
