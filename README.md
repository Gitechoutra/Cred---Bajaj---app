# Kredo

Register (name, mobile, email, password) → sign in with email + password → 6-digit code emailed to the
registered address → choose bank → last 4 digits → OTP → credit card linked → MPIN (+ optional biometrics)
→ registration complete → dashboard → pay linked loans with the linked card.

- **backend/**: FastAPI + SQLAlchemy 2.0 + Alembic + MySQL (`Money`). Routers live in `portal/routes/*`, auth and
  rate limits are FastAPI dependencies (`portal/helpers/auth.py`, `portal/ratelimit.py`).
- **frontend/**: React 18 + Vite + Tailwind CSS 4 + react-router 7.

## Run locally

### Requirements

| | Version |
| --- | --- |
| Python | 3.11 or newer (3.13 recommended) |
| Node.js | 20.19 or newer (LTS) — includes npm |
| MySQL | 8.x, running locally (the database itself is created for you) |
| Git | any recent version |

### First time (after `git clone`) — and after every `git pull`

One command does everything and is safe to run any number of times:

```powershell
# Windows (PowerShell)
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```
```bash
# macOS / Linux / Git Bash
./setup.sh
```

It creates `backend/venv` and installs the Python packages, creates `backend/.env` (secrets are generated and
your MySQL password is asked once), creates the MySQL database if it does not exist, applies all migrations,
syncs master data, installs the frontend packages and finishes with a health check. Then start the app in two
terminals:

```bash
cd backend  && venv\Scripts\python app.py   # API http://127.0.0.1:5050 · Swagger /v1/doc   (macOS/Linux: venv/bin/python)
cd frontend && npm run dev                  # app http://localhost:3000 (proxies /v1 to the API)
```

### After `git pull`

Pulls can bring new Python / npm packages, new database migrations and new settings. Either run the setup
script again (recommended), or:

```bash
cd backend
venv\Scripts\pip install -r requirements.txt    # new / changed Python packages
venv\Scripts\python manage.py init-env          # adds new settings to .env — never changes your values
venv\Scripts\python manage.py db upgrade        # applies new migrations
cd ../frontend && npm ci                        # new / changed npm packages (never rewrites package-lock.json)
```

In development the API also applies pending migrations by itself when it starts (`AUTO_MIGRATE`, on except in
PROD), so a restart after a pull is enough for schema changes. Not sure what is missing? Run
`python manage.py doctor` (in `backend`, with the venv) — it checks Python, packages, `.env`, the database,
migrations and the frontend, and prints the exact command for anything wrong.

### Manual setup (what the script does)

```bash
cd backend
python -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\python manage.py init-env            # backend/.env with generated secrets (asks the MySQL password)
venv\Scripts\python manage.py db upgrade          # creates the database + tables + master data
venv\Scripts\python app.py
cd ../frontend && npm ci && npm run dev
```

Useful extras: `python manage.py set-password --email you@example.com` (set a customer password),
`python manage.py seed-demo` (DEV only: demo cards / loans / payments). Database rules — **never run
`alembic init` or create an "initial migration"** — are in [backend/migrations/README.md](backend/migrations/README.md).

Tests: `cd backend && venv\Scripts\python -m pytest` · `cd frontend && npm test` · `npm run build`

### Troubleshooting

| Error | Cause → fix |
| --- | --- |
| `Unknown column 'users.…'` / `Table '….…' doesn't exist` / 500 errors right after a pull | Database behind the code → `python manage.py db upgrade` (or restart the API in development) |
| `KeyError: 'url'` when running `alembic …` | `migrations/env.py` was replaced (e.g. by `alembic init`) → see [backend/migrations/README.md](backend/migrations/README.md#recovering); always use `python manage.py db …` |
| `Unknown database 'Money'` | Old code; now created automatically → `python manage.py db upgrade` |
| `Missing/unsafe configuration: …` | Secrets not set → `python manage.py init-env` |
| `backend/.env not found` | `python manage.py init-env` (or the setup script) |
| `Access denied for user 'root'` | Wrong MySQL password in `DATABASE_URL` in `backend/.env` |
| `Can't connect to MySQL server` | Start the MySQL service |
| `ModuleNotFoundError: No module named '…'` | `pip install -r requirements.txt` inside the venv (activate it, or use `venv\Scripts\python`) |
| `ERR_MODULE_NOT_FOUND` / Vite fails to start after a pull | `cd frontend && npm ci` |
| `git pull`: "Your local changes to the following files would be overwritten by merge: frontend/package-lock.json" | `npm install` rewrote the lockfile → `git checkout -- frontend/package-lock.json`, `git pull`, then `cd frontend && npm ci`. Use `npm ci` (not `npm install`) unless you are adding a package |
| `git pull`: same message for `backend/migrations/…` or other files you did not mean to change | `git status` to see them; `git stash` (keep) or `git checkout -- <file>` (discard), then pull again |
| `[Errno 10048]` / address already in use | Another API is already running on port 5050 — stop it, or `set PORT=5051` |
| Setup script: "running scripts is disabled on this system" | Run it as `powershell -ExecutionPolicy Bypass -File .\setup.ps1` |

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

## Sign-up and sign-in

1. `POST /v1/authentication/register` saves the account (password stored as a salted scrypt hash) and emails a
   random 6-digit code to the registered address; it returns a `challenge_id` — never the code. No session yet.
2. `POST /v1/authentication/register/verify` with `challenge_id` + code verifies the email and starts the session
   (httpOnly refresh cookie + access token). `POST /v1/authentication/register/resend` sends a new code.
3. Later, `POST /v1/authentication/login` with email + password starts the session directly — no code. A wrong
   email and a wrong password get the same answer. An account that never verified its email gets a new code
   instead (`403 EMAIL_NOT_VERIFIED` with a `challenge_id`) and finishes on `/register/verify`.

Codes: valid 5 minutes, single use, 5 wrong tries per code, 60 s between resends, at most 5 codes per
verification and 10 per account per hour. Only an HMAC of the code (keyed with the server secret and the
verification) is stored. The MPIN and biometrics are the app lock when the app is reopened or idle.

## Forgot password, account deletion, legal pages

* **Forgot password** (`/forgot-password`, linked from Sign in): `POST /v1/authentication/password/forgot { email }`
  emails a 6-digit code (same answer whether or not the email has an account), `/password/resend`, and
  `/password/reset { reset_id, otp, password, confirm_password }`. Codes: 10 minutes, single use, 5 wrong tries,
  60 s between resends, 5 per account per hour. A reset signs the account out everywhere and emails a notice.
* **Delete account** (Settings → Account → Delete my account, `POST /v1/authentication/account/delete
  { password, confirm: "DELETE" }`): erases name, email, mobile, password, MPIN, biometrics, cards, loan links and
  scan history; payment records are kept (without contact details) as the law requires. Refused while a payment
  is in progress. Public instructions (for Google Play): `/delete-account`.
* **Legal pages**: `/privacy`, `/terms`, `/refunds`, `/contact`, `/delete-account`. Fill in the business details in
  `frontend/src/app/legal/company.js` — until then the pages show a "draft" notice — and have them reviewed by a lawyer.

## Roles: User, Admin, Support

| Role | Signs in at | API | Can do |
|---|---|---|---|
| User (customer) | `/welcome` | `/v1/authentication/*` and the app APIs | Registers in the app; everything in the dashboard |
| Admin | `/admin/login` → `/admin` | `/v1/admin/auth/*`, `/v1/admin/*` | Overview, customer search and detail, suspend / reactivate customers, audit log |
| Support | `/support/login` → `/support` | `/v1/support/auth/*`, `/v1/support/*` | Read-only: overview of what needs attention, customer search and detail |

* **Accounts from `.env`.** `ADMIN_EMAIL` / `ADMIN_PASSWORD` and `SUPPORT_EMAIL` / `SUPPORT_PASSWORD` (see
  `backend/.env.example`). On every start — and on `python manage.py db upgrade` or `python manage.py seed` — each
  account is created if missing, or updated when its email, password or name changes in `.env` (a password change
  signs that account out everywhere). There is never more than one account per role, and the sync never takes
  over a customer's account. A role with an empty or placeholder (`CHANGE_ME`) password is skipped and logged.
* **Passwords** are stored only as salted scrypt hashes; `.env` is git-ignored and must never be committed.
* **Separate flows.** Each portal has its own sign-in endpoint, refresh cookie (`le_admin_refresh`,
  `le_support_refresh`) and token scope. Staff cannot sign in to the customer app, and each portal rejects the
  other's account — all with the same "Incorrect email or password."
* **Access control** is enforced by the server on every request (`staff_required` / `auth_required` in
  `backend/portal/helpers/auth.py`): customer APIs refuse staff tokens, Admin APIs accept only Admin, and Support
  APIs only Support (`403 FORBIDDEN` otherwise). Staff sessions last at most `STAFF_SESSION_HOURS` and end after
  `STAFF_IDLE_MINUTES` of inactivity.

## OTP / email delivery

| Channel | Development (`console`) | Production |
|---|---|---|
| SMS (card linking) | Code shown on screen + backend log | `SMS_PROVIDER=msg91` or `fast2sms` with keys |
| Sign-up and email verification codes, alerts | Code shown on screen + backend log | `EMAIL_PROVIDER=smtp` with `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME` |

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

## EMI payments (Cashfree)

"Make a payment" pays an EMI or part-payment with the linked credit card the user picks, through
**Cashfree Payment Gateway** (sandbox or production).

1. `POST /v1/payments/quote` → fee and total. `POST /v1/payments/session` creates a Cashfree order (our order id =
   the receipt number, e.g. `LE2612021530…`) and returns its `payment_session_id`.
2. The browser opens Cashfree's secure pop-up with the JS SDK (`https://sdk.cashfree.com/js/v3/cashfree.js`,
   `checkout({ paymentSessionId, redirectTarget: "_modal" })`). Card details are entered there, never in Kredo.
3. When the pop-up closes, `POST /v1/payments/verify { order_id }` makes the **server** fetch the order's payments
   from Cashfree and only then updates the status. Closing without paying cancels (`/payments/{id}/cancel`) unless
   Cashfree saw a real attempt. If checkout has to leave the page (some in-app browsers), Cashfree returns the
   user to `/dashboard/payment-return?order_id=…`, which does the same server-side check.
4. `POST /v1/payments/webhook` receives Cashfree's signed webhooks (`x-webhook-signature` =
   Base64(HMAC-SHA256(`x-webhook-timestamp` + raw body, secret key))); unsigned or mis-signed calls get 401.

Safeguards: the order id, amount and currency of every Cashfree payment are checked against our record; one
idempotency key per payment (sent to Cashfree as `x-idempotency-key`); one unresolved payment per loan; the
Cashfree secret never reaches the browser. Production mode is refused until `LOAN_SETTLEMENT_PROVIDER` is set,
because collected EMIs must be remitted to the lender.

Configuration (`backend/.env`): `CASHFREE_APP_ID`, `CASHFREE_SECRET_KEY`, `CASHFREE_ENV` (`sandbox` |
`production`), optional `CASHFREE_NOTIFY_URL` (public https webhook URL), `CASHFREE_RETURN_URL`,
`CASHFREE_PAYMENT_METHODS` (default `cc` = credit cards), `CASHFREE_API_VERSION` (default `2025-01-01`). Until the
keys are set, the dashboard says payments are not available.

## Docker

```bash
cp .env.example .env                  # Compose settings: MySQL passwords, port, public URL
cp backend/.env.example backend/.env  # app secrets (fill in — see the comments in the file)
docker compose up --build             # → http://localhost:8080 , API docs at /v1/doc
```

Three containers: `db` (MySQL 8, data in the `db_data` volume, not published), `backend` (FastAPI; waits for the
database, runs `python manage.py db upgrade` — schema, master data, Admin/Support accounts — then Uvicorn) and
`frontend` (Vite build served by nginx, which proxies `/v1` to the backend, so the app and API share one origin).
For a real domain set `PUBLIC_URL` / `PUBLIC_HOST` in `.env`, terminate HTTPS in front of port 8080, and set
`REFRESH_COOKIE_SECURE=true` in `backend/.env`. Cashfree's webhook URL is then `https://<domain>/v1/payments/webhook`.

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
