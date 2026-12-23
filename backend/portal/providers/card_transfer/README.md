# Card-to-bank transfer providers

**Bills → Other Bills → Pay / Transfer** charges the customer's linked credit card and credits
the customer's **own, verified** bank account. No adapter is integrated, so the feature is shown as
*not available*. The server refuses every transfer with `503 CARD_TRANSFER_NOT_SUPPORTED`. Nothing is
stored and nothing is charged.

## Practice mode (`CARD_TRANSFER_PROVIDER=sandbox`)

For trying the journey before an authorised provider exists. It works only while payments are in test mode
and never when `APP_ENV=PROD`. It **moves no money**: no card is charged, no bank is credited and no bank checks
the account (the name you type is accepted, the bank is shown as "TEST BANK – not checked"). References start
with `TEST-`, nothing is written to the ledger, and the app labels accounts and transfers "Test – no money sent".
Accounts added in practice mode can never be used with a real provider; they must be added again.
Account numbers ending `0000` are refused; amounts ending `.11` are declined; `.22` stays processing for a minute.

## Why there is no adapter

| Service | Why it can't be used |
| --- | --- |
| Cashfree PG (already integrated) | Collects money into the merchant's account. Forwarding it to the payer's own bank account isn't a use the gateway authorises. |
| Cashfree Payouts / other payout APIs | A payout is funded from the merchant's own pre-loaded balance, not from the customer's card. Using it together with PG to forward card money to the payer is a card-to-own-account transfer, which needs explicit approval. |

Card networks and issuers generally treat moving card money into the cardholder's own bank account as
a quasi-cash, cash-advance-like transaction. Payment aggregators may offer it only with explicit
network/acquirer approval. In 2024 the RBI also tightened card-funded transfers to bank accounts
through intermediaries. Before integrating, get **written confirmation** from the provider, its
acquirer and the card networks that this exact flow is permitted. Also confirm the KYC, limits,
merchant category and fee disclosure it requires.

## What an adapter must do

Create `portal/providers/card_transfer/<name>.py` with a class extending `CardTransferProvider`
(`base.py`), decorate it with `@register`, import it in `registry._load_builtin()`, then set
`CARD_TRANSFER_PROVIDER=<name>` and the adapter's keys in `backend/.env`.

| Method | Contract |
| --- | --- |
| `verify_bank_account` | Penny drop / account validation. Must return the **name the bank holds**. The app also checks that name against the customer's profile name, so only the customer's own account is accepted. |
| `create_transfer` | Idempotent on `txn_ref`. Restricted to the card ending `card_last4`. Credits only `beneficiary`. Returns a provider-hosted **https** `checkout_url` where the customer authorises the charge (3-D Secure). |
| `status` | Current status by `txn_ref`: `CREATED`, `PROCESSING`, `SUCCESS`, `FAILED` or `CANCELLED`. |
| `parse_webhook` | Verifies the provider's signature and raises `InvalidWebhook` otherwise. The webhook URL is `POST /v1/card-transfers/webhook`. |
| `mode` | `'live'` or `'test'`. |

Every response passes `registry.valid_*` before it is used. The app marks a transfer `SUCCESS` only
when all of these hold:
- The confirmation came server-to-server: a signed webhook or a status call.
- `txn_ref` matches the transfer.
- The amount matches the total.
- The card charged is the card the customer selected.

## Safeguards built into the app

- **Duplicates:** every request needs an idempotency key. Only one transfer per customer can be open
  at a time; an open one is re-checked with the provider before another may start.
- **Limits:** per transfer, per day (amount and count) and per month, set by the `CARD_TRANSFER_*`
  values in `.env`. Failed and cancelled transfers don't count.
- **Requirements:** a verified mobile number and email, onboarding completed, a linked credit card,
  and a verified bank account in the customer's own name.
- **Data:** account numbers are encrypted at rest and only the last 4 digits are shown. Closing the
  account erases bank details but keeps the transfer records.
- **No fake success:** fake adapters are refused unless `TESTING` is on.
