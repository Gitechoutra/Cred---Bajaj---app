# Razorpay in Test Mode

**Razorpay is a temporary gateway for testing. Kredo's own gateway is Cashfree**, and the finished app must use it (see
[Switch back to Cashfree](#switch-back-to-cashfree)). Nothing here can move real money:
with `PAYMENT_MODE=test` the server only accepts keys that start with `rzp_test_`.

## Set it up

1. Sign in at <https://dashboard.razorpay.com> and switch to **Test Mode**.
2. **Account & Settings → API Keys → Generate Key.** Copy the key id and the key secret (the secret is shown once).
3. Put them in `backend/.env` yourself. Never send them in a chat or commit them:

   ```
   PAYMENT_GATEWAY=razorpay
   PAYMENT_MODE=test
   RAZORPAY_KEY_ID=rzp_test_...
   RAZORPAY_KEY_SECRET=...
   RAZORPAY_WEBHOOK_SECRET=        # only when you set up the webhook (below)
   BILLPAY_PROVIDER=sandbox        # the test biller: it pays nobody
   ```
4. Run `pip install -r requirements.txt` in `backend/` and restart the backend. The Admin panel's system page should say
   **Payment gateway (Razorpay): Configured · test**.

**Webhook (optional for a first test).** Kredo also checks each payment itself after checkout, when a receipt is opened, and during
reconciliation. To test webhooks, in the Razorpay dashboard open **Webhooks → Add**:
- Address: `https://<public address>/v1/payments/razorpay/webhook`. Razorpay cannot reach `localhost`.
- Secret: a long random text, the same one as `RAZORPAY_WEBHOOK_SECRET`.
- Events: `payment.authorized`, `payment.captured`, `payment.failed`, `order.paid`, `refund.created`, `refund.processed`, `refund.failed`.

## Try each result

Pick any bill, fetch it, choose **Bank account**, review, slide to pay and enter the MPIN.

| To see | Do this in Razorpay's window |
| --- | --- |
| Success | UPI ID `success@razorpay` |
| Failure | UPI ID `failure@razorpay` |
| Cancelled | Close the window without paying |
| Success with a credit card | First link a card in Kredo with last 4 digits `1005`. Pay with it, using RuPay `6527 6589 0000 1005`, any future expiry, any CVV, and any OTP of 4 to 10 digits |
| Failed card | The same card, with an OTP shorter than 4 digits |
| Wrong card used | Choose a different linked card, then pay with the card above: the bill isn't paid and the money is refunded |
| Biller declines, refund | Success as above, with an amount that ends in `.11`, such as 500.11 |
| Biller is slow | Success as above, with an amount that ends in `.22`: Processing for a minute, then Paid |

Razorpay says that cancelling a UPI payment after it has started counts as **paid** in test mode, so Kredo then shows Paid too.
Test cards change from time to time: <https://razorpay.com/docs/payments/payments/test-card-details/>.

## How it works

1. `POST /v1/bills/payments/session` works out the amount on the server, makes the Razorpay order and returns the options that open checkout.
   Only the public key id leaves the server.
2. The website opens Razorpay Checkout; the Android app opens Razorpay's own plugin.
3. `POST /v1/bills/payments/verify` checks Razorpay's signature, then asks Razorpay for the order's payments. The order id, amount and currency
   must match our record. A signature alone never marks anything as paid.
4. `POST /v1/payments/razorpay/webhook` does the same when the customer never comes back. Each event is handled once.
5. Only a captured payment goes on to the biller. If the biller declines, everything is refunded.

| Razorpay says | Stored (`bill_payments.status`) | Customer sees |
| --- | --- | --- |
| Order made, nothing tried | `CREATED` | Awaiting payment |
| `created` (under 30 minutes) or `authorized` | `PENDING` | Processing |
| `captured` | `SUCCESS` | Processing, then Paid once the biller confirms |
| `failed`, or `created` for over 30 minutes | `FAILED` | Failed, with the reason |
| Closed or cancelled by the customer | `CANCELLED` | Cancelled |
| Refund | `refund_status` = `REQUESTED`, `PARTIAL`, `REFUNDED` | Refund line on the receipt |

Each payment stores the gateway that took it (`bill_payments.provider`). Checks and refunds always go back to that gateway, so
`PAYMENT_GATEWAY` can be switched at any time. No database change was needed.

## Switch back to Cashfree

1. In `backend/.env` set:

   ```
   PAYMENT_GATEWAY=cashfree
   CASHFREE_APP_ID=...
   CASHFREE_SECRET_KEY=...
   CASHFREE_ENV=sandbox            # production for real money
   PAYMENT_MODE=test               # live together with CASHFREE_ENV=production
   ```
2. Restart the backend. The website and the Android app follow the server; neither needs a new version.
3. Keep the Razorpay test keys while the database still has open or refundable Razorpay test payments. After that, empty them.

Nothing of Cashfree was removed: `portal/helpers/cashfree.py`, its webhook `/v1/payments/webhook` and
`frontend/src/app/utils/cashfree.js` work as before. Once testing is over, these Razorpay parts can be removed:
`portal/helpers/razorpay_gateway.py`, the `Razorpay` class in `gateways.py`, `/v1/payments/razorpay/webhook`,
`frontend/src/app/utils/razorpay.js` and the app's `razorpay_flutter` package.

## Before real money

- Cashfree production keys, with `CASHFREE_ENV=production` and `PAYMENT_MODE=live`.
- A real bill-payment partner in place of `BILLPAY_PROVIDER=sandbox`, which is refused in production.
