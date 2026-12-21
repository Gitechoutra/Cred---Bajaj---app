# Integrations

The Admin panel (Money → Integrations) lists every outside service and its status. The list is in
[`__init__.py`](__init__.py).

| Status | Meaning |
|---|---|
| READY | Working now with live credentials |
| SANDBOX | Working now in test mode |
| INTEGRATION_PENDING | The app has a place for it; a provider contract and an adapter are still needed |
| UNSUPPORTED | Not possible for a third-party app |

## Where each one plugs in

| Service | Interface |
|---|---|
| BBPS, recharges, DTH, electricity, rent, education | `portal/providers/bill_pay/base.py` (see its README) |
| Card to bank transfer, bank account check | `portal/providers/card_transfer/base.py` |
| Card data, statements, bank information, credit bureau, KYC | `base.py` in this folder |
| Payments and refunds | `portal/helpers/gateways.py` (Razorpay, Cashfree) |
| Email, SMS | `portal/helpers/email.py`, `portal/helpers/sms.py` |

## Adding an adapter

1. Sign up with a licensed provider and get sandbox credentials. Put them in `backend/.env` only.
2. Read them in `config/config.py`. Use empty defaults, so a missing key switches the feature off.
3. Subclass the interface. Use `call()` from `base.py`: 15 second timeout, two retries for reads, no
   retries for anything that moves money, and no personal data in the logs.
4. Raise `IntegrationError` (or a subclass) with a `user_message` that is safe to show.
5. Change the service's row in `__init__.py` so its status comes from the configuration.
6. Test with a fake adapter, as `tests/test_bills.py` does. Never call the network from a test.

## Rules

- Never store a full card number, CVV, PIN, UPI PIN or OTP.
- Never mark money as moved until the provider confirms it server to server.
- Get the customer's consent before fetching their data, and fetch only what is shown to them.
