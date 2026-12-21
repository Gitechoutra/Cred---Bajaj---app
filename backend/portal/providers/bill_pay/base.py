"""
Bill-payment provider interface.

A concrete adapter talks to ONE authorised bill-payment service: a BBPS operating unit for
recharges / utilities / FASTag / credit cards / loans / challans, and a payout service for
rent and education fees (paid to the landlord's or institution's bank account / UPI ID).
These are INTERNAL adapter methods, not anyone's public endpoints. See README.md.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import List, Optional


class BillProviderError(Exception):
    code = 'BILL_PROVIDER_ERROR'
    http_status = 502
    user_message = "The biller's service could not be reached. Please try again in a few minutes."


class BillPayNotConfigured(BillProviderError):
    code = 'BILLPAY_NOT_CONFIGURED'
    http_status = 503
    user_message = ('Live bill payment is not available yet: no bill-payment provider (BBPS) is integrated '
                    'for this bill type. Your details can be saved and you will get due-date reminders.')


class BillNotFound(BillProviderError):
    code = 'BILL_NOT_FOUND'
    http_status = 404
    user_message = 'The biller found no bill for these details. Check them and try again.'


class NoBillDue(BillProviderError):
    code = 'NO_BILL_DUE'
    http_status = 404
    user_message = 'There is no bill due for this account right now.'


class InvalidBillResponse(BillProviderError):
    code = 'INVALID_PROVIDER_RESPONSE'
    user_message = 'The biller returned data we could not verify, so nothing was charged.'


@dataclass
class FetchedBill:
    amount: Decimal                          # amount due
    bill_ref: str                            # provider's reference for this bill (sent back when paying)
    customer_name: Optional[str] = None
    due_date: Optional[date] = None
    bill_date: Optional[date] = None
    bill_number: Optional[str] = None
    partial_allowed: bool = False            # may the customer pay a different amount?
    min_amount: Optional[Decimal] = None     # e.g. credit card minimum due
    extra: dict = field(default_factory=dict)   # e.g. FASTag balance, challan count


@dataclass
class Plan:
    plan_id: str
    amount: Decimal
    validity: Optional[str] = None
    description: str = ''
    category: str = 'Popular'


@dataclass
class PayResult:
    status: str                              # SUCCESS | PENDING | FAILED
    provider_ref: Optional[str] = None       # BBPS transaction reference / payout UTR
    message: Optional[str] = None


class BillPayProvider(ABC):
    name: str = ''
    sandbox: bool = False                    # a test stand-in that pays nobody
    categories: tuple = ()                   # bill categories this adapter can pay

    def is_configured(self) -> bool:
        return True

    @abstractmethod
    def fetch_bill(self, *, category: str, biller_id: str, details: dict) -> FetchedBill: ...

    @abstractmethod
    def list_plans(self, *, category: str, biller_id: str, details: dict) -> List[Plan]: ...

    @abstractmethod
    def pay(self, *, txn_ref: str, category: str, biller_id: str, details: dict, amount: Decimal,
            bill_ref: Optional[str], plan_id: Optional[str]) -> PayResult:
        """Pay the biller. Must be idempotent on txn_ref (the same txn_ref never pays twice)."""

    @abstractmethod
    def status(self, *, txn_ref: str) -> PayResult:
        """Status of an earlier pay() by our txn_ref."""
