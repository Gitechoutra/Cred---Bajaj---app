# LendEase

Register (name, mobile, email, password) → sign in with email + password → 5-digit code emailed to the
registered address → choose bank → last 4 digits → OTP → credit card linked → MPIN (+ optional biometrics)
→ registration complete → dashboard → pay linked loans with the linked card.

- **backend/**: Flask + flask-restx + SQLAlchemy + MySQL (`Fintech`), same layout as the CardVault backend.
- **frontend/**: React 18 + Vite + Tailwind CSS 4 + react-router 7.

## Run locally

```bash
# backend (http://127.0.0.1:5050, Swagger at /v1/doc/)
cd backend
python -m venv venv && venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env            # then fill in the secrets (see comments in the file)
flask --app app.py db upgrade     # creates / updates the tables in the Fintech database
python app.py                     # also loads the card-provider master data
flask --app app.py set-password --email you@example.com   # accounts created before password login

# frontend (http://localhost:3000, proxies /v1 to the backend)
cd frontend
npm install
npm run dev
```

Tests: `cd backend && venv\Scripts\python -m pytest` · `cd frontend && npm test` · `npm run build`

## Card providers (master data)

The bank / card-provider list lives in the `card_providers` table and is served by `GET /v1/cards/providers`;
the frontend has no hard-coded list. Each row holds the name, logo (`logo_url`, files in
`frontend/public/banks/`), brand colour, whether it offers credit cards, the card product (when it differs from the issuer),
status (`ACTIVE` / `COMING_SOON` / `INACTIVE`), verification method and the
identifiers the user must enter (`required_identifiers`, e.g. the card's last 4 digits).

Edit `backend/portal/seeders/seed_card_providers.py` and restart the backend to change it.
32 banks are included; 24 have logo files, the rest show a badge in their brand colour.

## How card linking is verified

Once the account is verified, the user picks a provider and enters the last 4 digits; the app sends its
**own OTP to the user's registered mobile number**. A correct OTP links the card, which is labelled
*"Verified with an OTP to your registered mobile number"*. This is not a confirmation from the bank —
that needs a bank / Account Aggregator integration. The full card number and CVV are never asked for.

## Sign-in: password + emailed code

1. `POST /v1/authentication/register` saves the account (password stored as a salted scrypt hash); no session.
2. `POST /v1/authentication/login` checks email + password. A wrong email and a wrong password get the same
   answer. When correct, a random 5-digit code is emailed (SMTP) to the account's **registered** address and a
   `challenge_id` for this attempt is returned — never the code.
3. `POST /v1/authentication/login/verify` with `challenge_id` + code starts the session (same refresh cookie and
   access token as before) and marks the email verified. `POST /v1/authentication/login/resend` sends a new code.

Codes: valid 5 minutes, single use, 5 wrong tries per code, 60 s between resends, at most 5 codes per sign-in and
10 per account per hour; a new sign-in or resend voids the previous code. Only an HMAC of the code (keyed with
the server secret and the attempt) is stored; codes never appear in API responses or logs. All four endpoints
are rate-limited per IP, and login / resend / verify also per email or attempt. The MPIN and biometrics are
still the app lock when the app is reopened or idle.

## OTP / email delivery

| Channel | Development (`console`) | Production |
|---|---|---|
| SMS (card linking) | Code shown on screen + backend log | `SMS_PROVIDER=msg91` or `fast2sms` with keys |
| Email verification codes, alerts | Code shown on screen + backend log | `EMAIL_PROVIDER=smtp` with `SMTP_*` |
| Login codes | Not available — never printed | `EMAIL_PROVIDER=smtp` with `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME` |

Gmail: `smtp.gmail.com`, port 587 (STARTTLS) and an app password. The app refuses to start with `APP_ENV=PROD`
while either provider is `console`.

## Loans (master data)

Lenders live in the `loan_providers` table (`GET /v1/loans/providers`), seeded from
`backend/portal/seeders/seed_loan_providers.py`. **No lender is listed at the moment**, so the Loans and EMIs
pages show their empty states and linking a loan is not offered. Linking a loan is optional and not part of
registration. A lender added there declares its `required_identifiers` (e.g. loan account number + customer ID)
and a `verification_method`: `MOBILE_OTP` (the app sends its own OTP to the user's verified mobile; the lender
shares no figures, so balance, EMI and due date show "—") or `LENDER_API` with an adapter. Identifiers are
stored encrypted.

## EMI payments with the linked card

"Make a payment" on the dashboard uses Razorpay Checkout restricted to the **card** method, for the linked card the
user picks (primary card by default). Payments need `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` in `backend/.env`;
until then the dashboard says payments are not available. Razorpay asks the user to enter that card's details —
the app never stores them.

## Dashboard (`/dashboard`)

A fixed top bar (and a fixed bottom tab bar on phones) with six sections; the active one is highlighted.

| Section | Route | What it does |
|---|---|---|
| Home | `/dashboard` | Summary (total outstanding, upcoming EMI, next due date), a card per loan with loan amount, outstanding, EMI, due date, repayment progress and **Pay now**, upcoming payments, quick actions, recent activity |
| Cards | `/dashboard/cards` | Linked credit cards: link, make primary, remove |
| Scanner | `/dashboard/scanner` | Scan a UPI QR (camera or image) and open it in the phone's UPI app; hand-offs are recorded (`/v1/scan/payments`) |
| Bills | `/dashboard/bills` | Pending (overdue / being confirmed), upcoming and paid EMIs |
| History | `/dashboard/history` | All EMI payments with status filters and receipts, plus scan-and-pay history |
| Settings | `/dashboard/settings` | Profile, MPIN, biometrics, signed-in devices, email alert preferences, theme, sign out |

Figures the lender doesn't share (loans verified via OTP) show "—" and "Not shared" — nothing is estimated.
