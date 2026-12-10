"""Interfaces for services that are not integrated yet. An adapter subclasses one of these.

BBPS bills, recharges, rent, education fees, bank transfers and account checks already have theirs in
portal/providers/bill_pay and portal/providers/card_transfer.

`call()` gives every adapter the same timeout, retry and logging behaviour. Only reads are retried:
repeating a write could move money twice.
"""

import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import List, Optional

import requests

logger = logging.getLogger('lendease.integrations')
TIMEOUT = 15
RETRIES = 2


class IntegrationError(Exception):
    """`user_message` is safe to show to the customer."""
    user_message = 'This service is not responding. Please try again later.'


class NotConfigured(IntegrationError):
    user_message = 'This service is not available yet.'


class ConsentRequired(IntegrationError):
    user_message = 'Please give your consent to continue.'


def call(method, url, *, name, headers=None, retry=None, **kw):
    """HTTP request → parsed JSON. Never logs headers, bodies or responses: they may hold secrets or personal data."""
    retry = method.upper() == 'GET' if retry is None else retry
    last = None
    for attempt in range(RETRIES + 1 if retry else 1):
        if attempt:
            time.sleep(0.5 * 2 ** attempt)
        try:
            r = requests.request(method, url, headers=headers, timeout=TIMEOUT, **kw)
        except requests.RequestException as e:
            last = e.__class__.__name__
            continue
        if r.status_code >= 500:
            last = f'HTTP {r.status_code}'
            continue
        if r.status_code >= 400:
            logger.error(f'[{name}] refused: HTTP {r.status_code}')
            raise IntegrationError(f'{name} refused the request')
        try:
            return r.json()
        except ValueError as e:
            raise IntegrationError(f'{name} sent an unreadable response') from e
    logger.error(f'[{name}] failed: {last}')
    raise IntegrationError(f'{name} is not responding')


# ── what adapters return ────────────────────────────────────────────────────

@dataclass
class CardSnapshot:
    outstanding: Decimal
    credit_limit: Optional[Decimal] = None
    available_credit: Optional[Decimal] = None
    as_of: Optional[date] = None


@dataclass
class CardStatement:
    total_due: Decimal
    minimum_due: Decimal
    due_date: date
    statement_date: Optional[date] = None
    transactions: List[dict] = field(default_factory=list)       # {date, description, amount}


@dataclass
class BureauScore:
    score: int
    bureau: str
    checked_on: date
    factors: List[str] = field(default_factory=list)


@dataclass
class KycResult:
    status: str                                                  # VERIFIED | REJECTED | PENDING
    reference: str
    reason: Optional[str] = None


# ── interfaces ──────────────────────────────────────────────────────────────

class CardDataProvider(ABC):
    @abstractmethod
    def start_consent(self, *, user_id: str, return_url: str) -> str:
        """URL where the customer gives consent."""

    @abstractmethod
    def snapshot(self, *, consent_id: str, last4: str) -> CardSnapshot: ...

    @abstractmethod
    def statements(self, *, consent_id: str, last4: str, months: int = 6) -> List[CardStatement]: ...


class AccountAggregatorProvider(ABC):
    @abstractmethod
    def start_consent(self, *, user_id: str, mobile: str, return_url: str) -> str: ...

    @abstractmethod
    def accounts(self, *, consent_id: str) -> List[dict]: ...


class CreditBureauProvider(ABC):
    @abstractmethod
    def fetch_score(self, *, full_name: str, mobile: str, pan: str, consent_id: str) -> BureauScore:
        """The PAN is used for this call only: never stored or logged."""


class KycProvider(ABC):
    @abstractmethod
    def start(self, *, user_id: str, return_url: str) -> str:
        """URL of the KYC agency's own page: documents never pass through Kredo."""

    @abstractmethod
    def result(self, *, reference: str) -> KycResult: ...
