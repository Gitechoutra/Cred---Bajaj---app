# Bill-payment providers

Kredo collects the customer's money through **Razorpay or Cashfree** (already integrated). Paying the
**biller** needs a separate, licensed partner. Until one is integrated, every bill category
reports *"Live bill payment is not available yet"* and the server refuses to create a payment,
so no money is ever collected for a bill that cannot be paid.

| Bill categories | What you need |
| --- | --- |
| Mobile prepaid / postpaid, DTH, cable TV, broadband, electricity, LPG, FASTag, credit card bill, loan repayment, e-challan, subscriptions | A **BBPS** (Bharat Bill Payment System) agent-institution partner — e.g. Setu, Cashfree BBPS, Razorpay BBPS, PaySprint, Eko, Euronet — with production approval from the BOU |
| House rent, education fees | A **payout** service (e.g. Cashfree Payouts) to credit the landlord's / institution's bank account or UPI ID, plus the partner's rent-payment / fee-payment approval |
| Apple Store | Apple top-up / gift-card distribution through a partner that offers Apple services |

## Adding an adapter

1. Create `portal/providers/bill_pay/<name>.py` with a class extending `BillPayProvider`
   (`base.py`): set `name`, `categories`, implement `fetch_bill`, `list_plans`, `pay`, `status`,
   and `is_configured()` (reads its keys from `config`). `pay()` must be idempotent on `txn_ref`.
2. Decorate it with `@register` and import it in `registry._load_builtin()`.
3. Map biller ids: fill `billers.provider_biller_id` (master data in `helpers/bill_catalogue.py`,
   synced by `python manage.py seed`). A biller without a mapping cannot be paid.
4. Set `BILLPAY_PROVIDER=<name>` and the adapter's keys in `backend/.env`.

Every response is validated by `registry.valid_bill / valid_plans / valid_result` before use.

## Payment lifecycle

```
session → gateway order (status CREATED)
        → customer pays in the gateway's checkout
        → /bills/payments/verify or webhook: the gateway confirms SUCCESS (server-to-server)
        → provider.pay(txn_ref)                    fulfilment PENDING
        → SUCCESS: bill PAID, receipt shows the biller reference
        → FAILED : refund created at the gateway   (refund_status REQUESTED)
```

`BILLPAY_PROVIDER=sandbox` (`sandbox.py`) is a stand-in for testing payments. It pays **nobody**, works only while the gateway is
in test mode, and is refused when `APP_ENV=PROD`.

Tests use an in-process fake adapter through `registry.set_test_provider()`, which is refused
unless `TESTING` is on.
