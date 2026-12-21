"""Test-mode stand-in for a bill-payment partner (BILLPAY_PROVIDER=sandbox).

It lets the whole payment journey be tested before a real partner is integrated. It pays NOBODY: its bills are
marked TEST BILL and its references start with TEST-. It works only while the gateway is in test mode (no real money
can be collected) and never when APP_ENV=PROD.

The paise of the amount choose what the "biller" answers:
    .11  the biller declines, so the money is refunded
    .22  the biller stays "processing" for a minute, then accepts
    else the biller accepts
"""

import hashlib
from datetime import timedelta
from decimal import Decimal

from portal.helpers import gateways
from portal.helpers.bill_catalogue import CATEGORIES, CATEGORY_BY_CODE
from portal.models.base import utcnow
from portal.settings import config

from .base import BillPayProvider, FetchedBill, PayResult, Plan

DECLINE, SLOW = Decimal('0.11'), Decimal('0.22')


class SandboxBillPay(BillPayProvider):
    name = 'sandbox'
    sandbox = True
    categories = tuple(c['code'] for c in CATEGORIES)

    def is_configured(self):
        return config.get('APP_ENV') != 'PROD' and gateways.status()['mode'] == 'test'

    def fetch_bill(self, *, category, biller_id, details):
        lo, hi = (Decimal(x) for x in CATEGORY_BY_CODE[category]['amount'])
        # The same bill for an hour, so paying it twice is refused like a real one. No due date: a test bill must
        # not start reminders or replace the bill saved on a linked card.
        key = f'{biller_id}|{sorted((k, str(v)) for k, v in details.items())}|{utcnow():%Y%m%d%H}'
        return FetchedBill(amount=min(max(lo, Decimal('500')), hi), partial_allowed=True, min_amount=lo, customer_name='TEST BILL',
                           bill_ref='TEST-' + hashlib.sha256(key.encode()).hexdigest()[:20])

    def list_plans(self, *, category, biller_id, details):
        return [Plan(plan_id='TEST-199', amount=Decimal('199'), validity='28 days', description='Test plan (not a real recharge)'),
                Plan(plan_id='TEST-499', amount=Decimal('499'), validity='84 days', description='Test plan (not a real recharge)')]

    @staticmethod
    def _result(txn_ref, amount, age):
        paise = Decimal(amount) % 1
        if paise == DECLINE:
            return PayResult(status='FAILED', message='Test mode: the biller declined this payment.')
        if paise == SLOW and age < timedelta(minutes=1):
            return PayResult(status='PENDING', provider_ref=f'TEST-{txn_ref}')
        return PayResult(status='SUCCESS', provider_ref=f'TEST-{txn_ref}', message='Test mode: no biller was paid.')

    def pay(self, *, txn_ref, category, biller_id, details, amount, bill_ref, plan_id):
        return self._result(txn_ref, amount, timedelta(0))

    def status(self, *, txn_ref):
        from portal.models.bill_pay import BillPayments
        p = BillPayments.query.filter_by(receipt_number=txn_ref).first()
        return self._result(txn_ref, p.amount, utcnow() - (p.completed_at or p.created_at))
