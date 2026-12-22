# KREDO audit, 22 December 2026

Code version `7756cc8`. This replaces the 10 December audit. Since then the Android app, Razorpay test mode, bank-account payments (UPI, net banking, debit card) and payment recovery were added.

Status words:
- **DONE**: completed and tested
- **BUILT**: implemented but not fully tested
- **PARTNER**: waiting for an outside company or licence; the code is ready to plug one in
- **MISSING**: not implemented

## 1. What already works

| Area | What exists | Status |
|---|---|---|
| Accounts | Sign-up, email code, sign-in, password reset, MPIN, fingerprint (WebAuthn), device list, sign out other devices, delete account | DONE |
| Roles | Customer, Admin, Support, with separate staff sign-in | DONE |
| Cards | Add cards from 15+ banks (last 4 digits only), primary card, limit, statement day, due day, usage %, bill (total, minimum, due date), remove | DONE |
| Card bill payment | One bill at a time, from a bank account (UPI, net banking, debit card) through Razorpay test mode | DONE (real sandbox payments made) |
| Other bills | 27 bill types, 218 billers, saved billers, favourites, "paid elsewhere" | BUILT; real paying is PARTNER (BBPS) |
| Test biller | Sandbox biller so every bill type can be paid end to end in test mode | DONE |
| Payment safety | One attempt per order, signature checks, webhooks (signed), 15-minute reconciliation, automatic refunds for wrong card or duplicate, cancel only if no attempt | DONE |
| Fees | Admin fee rules (percent and fixed), GST, preview before paying, ledger, revenue report | DONE |
| History | All payments in one list, filters, CSV export, PDF receipts | DONE |
| Rewards | Points, coupons, referrals, offers set by admin | DONE |
| Credit score | Customer types in a score; history and trend | BUILT; real score is PARTNER (credit bureau) |
| Insights | Spending by category and card, monthly trend | DONE (from Kredo payments only) |
| Loans | Track loans, EMI schedule, prepayment, foreclosure maths | DONE; lending is PARTNER |
| UPI | Scan a UPI QR or type a UPI ID, then hand over to the phone's UPI app; scan history | DONE (hand-off only); in-app UPI is PARTNER (NPCI licence or PSP bank) |
| Card to bank / rent | Full flow built, shows "not available" | PARTNER, and may not be allowed (see section 4) |
| Notifications | In-app bell, email, admin broadcasts, preferences | DONE; SMS is PARTNER (DLT); phone push MISSING |
| Support | Tickets, categories, attachments, replies, reopen, escalation, response-time rules, internal case notes, agent assignment | DONE |
| Admin | Overview, customers, payments, refunds, reconciliation, catalogue, fees, revenue, growth, audit log with export, settings, team | DONE |
| Android app | Flutter app with all customer screens, same server and database | DONE (test build) |

## 2. What is missing from the request, and the plan

| # | Feature (request section) | Status today | Plan |
|---|---|---|---|
| 1 | Several card bills in one payment, combined bill dashboard (§3) | DONE (22 Dec), website and Android app: Cards → "Pay card bills together". Tested with real Razorpay sandbox payments | One Razorpay order for several bills, each bill tracked and refunded on its own |
| 2 | Autopay: enrol, schedule, pause, cancel (§3) | Controls DONE (22 Dec), website and Android app: Cards → Autopay. Set up for a card or saved bill, full / minimum / fixed amount, limit, 0–5 days before, pause (until a date), resume, cancel, history. On the autopay date the customer is notified and approves the payment. Automatic charging: PARTNER | Needs Razorpay "recurring payments" (UPI Autopay / e-mandate) turned on for the account; the rule already stores the mandate status and reference |
| 3 | Scratch cards, cashback campaigns, reward expiry (§11) | Scratch cards DONE (22 Dec), website and Android app: Rewards → Scratch cards; Admin → Offers & rewards → Scratch cards. The admin runs campaigns (which bills, smallest bill, points range, share of winning cards, points budget, cards per customer, days to scratch, dates). A paid and delivered bill earns at most one card; the points are drawn on the server and hidden until scratched; credited once; card expiry; void or taken back on refund. Points already expire (existing setting). Cash cashback to a bank account: PARTNER | Real-money cashback needs a payouts partner and its rules; for now rewards are points that cut Kredo's fee |
| 4 | Garage: vehicles, documents, renewal reminders (§13) | MISSING | Build now (no partner needed); insurance quotes are PARTNER |
| 5 | Phone push notifications (§14) | MISSING | Build with Firebase Cloud Messaging; needs a Firebase project: PARTNER for keys |
| 6 | Store: products, cart, orders (§12) | MISSING | Build after 1–4. Real products and delivery need merchant partners; without them the store stays empty, and nothing is shown as delivered unless a merchant confirms it |
| 7 | Card transactions, EMIs on the card, monthly statements from the bank (§2) | MISSING | PARTNER: Account Aggregator or the card issuer. Statement figures typed by the customer already work |
| 8 | Real credit score and report (§7) | PARTNER | Bureau contract with customer consent; adapter can be added |
| 9 | UPI registration, send and receive money, UPI PIN inside Kredo (§4) | PARTNER | Needs NPCI approval through a PSP bank. Kredo will not fake UPI transfers |
| 10 | RuPay credit card on UPI (§5) | PARTNER | Same as 9 |
| 11 | Loan applications, pay later, loan on mutual funds (§9) | PARTNER | Needs RBI-regulated lending partners. EMI calculator and loan tracking already work |
| 12 | Real bill fetch and payment for all billers (§6) | PARTNER | BBPS agent contract; adapter is ready, 0 of 218 billers mapped |

## 3. Problems found

| # | Problem | Severity |
|---|---|---|
| P1 | Webhooks are not reaching the computer: no webhook secret is set and the temporary link blocks the webhook address. Reconciliation covers it every 15 minutes | Medium |
| P2 | Cashfree has never been tried with real Cashfree test keys | Medium, before switching back |
| P3 | The Razorpay secret was pasted in chat; it should be rotated | Medium |
| P4 | Legal pages lack company name, address and grievance officer | High, before launch |
| P5 | Background jobs (reminders, reconciliation) run inside the web server; more than one server would run them twice | Low until scaling |

## 4. Things Kredo should not build

- **Card to bank account cash-out.** Not allowed; Kredo only pays named, eligible purposes through a licensed provider.
- **Rent by credit card.** Payment companies stopped this in September 2025 after RBI rules; check with the payment company before turning it on.
- **Fake scores, loans, UPI transfers, deliveries or "paid" bills.** Where a partner is missing the screen says so.

## 5. Tests at the start

Backend 355 passed, website 46 passed, Razorpay sandbox payments verified with Razorpay's own records (success, failure, cancel, retry, refund, wrong card).
