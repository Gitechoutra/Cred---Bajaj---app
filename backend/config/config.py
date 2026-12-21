"""
config/config.py
================
Environment-driven configuration. Every secret comes from the environment
(.env in development, a secret manager in production) — never from source.

APP_ENV selects the class: DEV (default), TEST or PROD.
"""

import os
from datetime import timedelta


def _bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


class BaseConfig:
    APP_NAME = os.getenv('APP_NAME', 'Kredo')
    APP_ENV = 'DEV'
    DEBUG = False
    TESTING = False

    SECRET_KEY = os.getenv('APP_SECRET_KEY', '')
    FRONTEND_URL = os.getenv('FRONTEND_URL', 'http://localhost:3000').rstrip('/')

    # ── Database ───────────────────────────────────────────────────────────
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL', '')
    # Apply pending migrations when the API starts (so `git pull` + restart just works). Default: on,
    # except in PROD, where the deploy step runs `python manage.py db upgrade` explicitly.
    AUTO_MIGRATE = os.getenv('AUTO_MIGRATE', 'false' if os.getenv('APP_ENV', 'DEV').upper() == 'PROD' else 'true')\
        .strip().lower() in ('1', 'true', 'yes', 'on')
    SQLALCHEMY_ECHO = False
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True, 'pool_recycle': 1800}

    # ── JWT (short-lived access token; refresh token is an opaque httpOnly cookie) ──
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY', '')
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=int(os.getenv('JWT_ACCESS_TOKEN_EXPIRES_MINUTES', 15)))
    JWT_ALGORITHM = 'HS256'

    # ── Sessions / app lock ────────────────────────────────────────────────
    SESSION_ABSOLUTE_DAYS = int(os.getenv('SESSION_ABSOLUTE_DAYS', 30))
    SESSION_IDLE_LOCK_MINUTES = int(os.getenv('SESSION_IDLE_LOCK_MINUTES', 15))
    REFRESH_COOKIE_NAME = 'le_refresh'
    REFRESH_COOKIE_SECURE = _bool('REFRESH_COOKIE_SECURE', False)

    # ── MPIN ──────────────────────────────────────────────────────────────
    # A 4-digit MPIN has only 10,000 values, so a slow hash alone would not stop an
    # offline guess after a database leak. The MPIN is first keyed with this server-side
    # pepper (HMAC-SHA256) and then scrypt-hashed; the pepper never touches the database.
    MPIN_PEPPER = os.getenv('MPIN_PEPPER', '')
    MPIN_MAX_ATTEMPTS = int(os.getenv('MPIN_MAX_ATTEMPTS', 5))

    # ── OTP / SMS ──────────────────────────────────────────────────────────
    # SMS_PROVIDER: msg91 | fast2sms | console (console = DEV only, prints to server log)
    SMS_PROVIDER = os.getenv('SMS_PROVIDER', '').strip().lower()
    OTP_LENGTH = 6
    OTP_TTL_SECONDS = int(os.getenv('OTP_TTL_SECONDS', 300))
    OTP_RESEND_COOLDOWN_SECONDS = int(os.getenv('OTP_RESEND_COOLDOWN_SECONDS', 30))
    OTP_MAX_PER_HOUR = int(os.getenv('OTP_MAX_PER_HOUR', 5))                    # unused codes / hour / number
    OTP_ABSOLUTE_MAX_PER_HOUR = int(os.getenv('OTP_ABSOLUTE_MAX_PER_HOUR', 20))  # all codes / hour / number
    OTP_MAX_ATTEMPTS = 5

    # ── Email verification ────────────────────────────────────────────────
    # EMAIL_PROVIDER: smtp | console (console = DEV only, prints the code to the server log)
    EMAIL_PROVIDER = os.getenv('EMAIL_PROVIDER', '').strip().lower()
    SMTP_HOST = os.getenv('SMTP_HOST', '')
    SMTP_PORT = int(os.getenv('SMTP_PORT', 587))
    # SMTP_USER / SMTP_FROM_EMAIL are the current names; SMTP_USERNAME / MAIL_FROM still work.
    SMTP_USERNAME = os.getenv('SMTP_USER') or os.getenv('SMTP_USERNAME', '')
    SMTP_PASSWORD = os.getenv('SMTP_PASSWORD', '')
    SMTP_USE_TLS = _bool('SMTP_USE_TLS', True)          # STARTTLS; port 465 uses implicit TLS instead
    MAIL_FROM = os.getenv('SMTP_FROM_EMAIL') or os.getenv('MAIL_FROM', '')
    SMTP_FROM_NAME = os.getenv('SMTP_FROM_NAME', '') or APP_NAME

    # ── Forgot password: a one-time code to the registered email ─────────────
    PASSWORD_RESET_CODE_LENGTH = 6
    PASSWORD_RESET_TTL_SECONDS = int(os.getenv('PASSWORD_RESET_TTL_SECONDS', 600))
    PASSWORD_RESET_RESEND_COOLDOWN_SECONDS = int(os.getenv('PASSWORD_RESET_RESEND_COOLDOWN_SECONDS', 60))
    PASSWORD_RESET_MAX_ATTEMPTS = 5             # wrong codes before the code is invalidated
    PASSWORD_RESET_MAX_SENDS = 5                # codes per reset (first send + resends)
    PASSWORD_RESET_MAX_PER_HOUR = int(os.getenv('PASSWORD_RESET_MAX_PER_HOUR', 5))   # per account

    # ── Staff accounts (Admin / Support) ──────────────────────────────────
    # Created or updated in the local database from these values on every start. Leave a
    # role's email or password empty to skip it. Passwords are hashed, never stored as given.
    ADMIN_EMAIL = os.getenv('ADMIN_EMAIL', '').strip()
    ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', '')
    ADMIN_NAME = os.getenv('ADMIN_NAME', '').strip() or 'Administrator'
    SUPPORT_EMAIL = os.getenv('SUPPORT_EMAIL', '').strip()
    SUPPORT_PASSWORD = os.getenv('SUPPORT_PASSWORD', '')
    SUPPORT_NAME = os.getenv('SUPPORT_NAME', '').strip() or 'Customer Support'
    STAFF_SESSION_HOURS = int(os.getenv('STAFF_SESSION_HOURS', 12))       # absolute staff session lifetime
    STAFF_IDLE_MINUTES = int(os.getenv('STAFF_IDLE_MINUTES', 30))         # staff sessions end when idle

    # ── Sign-up: a one-time code to the registered email verifies a new account ──
    # Login is email + password, plus a code on a device that has not been confirmed yet.
    # (The older LOGIN_OTP_* variable names still work.)
    SIGNUP_OTP_LENGTH = 6
    SIGNUP_OTP_TTL_SECONDS = int(os.getenv('SIGNUP_OTP_TTL_SECONDS') or os.getenv('LOGIN_OTP_TTL_SECONDS') or 300)
    SIGNUP_OTP_RESEND_COOLDOWN_SECONDS = int(os.getenv('SIGNUP_OTP_RESEND_COOLDOWN_SECONDS')
                                             or os.getenv('LOGIN_OTP_RESEND_COOLDOWN_SECONDS') or 60)
    SIGNUP_OTP_MAX_ATTEMPTS = 5                 # wrong codes before the code is invalidated
    SIGNUP_OTP_MAX_SENDS = 5                    # codes per verification (first send + resends)
    SIGNUP_OTP_MAX_PER_HOUR = int(os.getenv('SIGNUP_OTP_MAX_PER_HOUR') or os.getenv('LOGIN_OTP_MAX_PER_HOUR') or 10)

    NEW_DEVICE_CODE_ENABLED = _bool('NEW_DEVICE_CODE_ENABLED', True)

    # ── Card linking (OTP to the user's verified mobile for the chosen bank) ──
    CARD_LINK_OTP_TTL_SECONDS = int(os.getenv('CARD_LINK_OTP_TTL_SECONDS', 300))
    CARD_LINK_MAX_STARTS_PER_HOUR = int(os.getenv('CARD_LINK_MAX_STARTS_PER_HOUR', 10))

    # ── WebAuthn (fingerprint / Face ID) ──────────────────────────────────
    WEBAUTHN_RP_ID = os.getenv('WEBAUTHN_RP_ID', 'localhost')
    WEBAUTHN_RP_NAME = os.getenv('WEBAUTHN_RP_NAME', 'Kredo')
    WEBAUTHN_ORIGIN = os.getenv('WEBAUTHN_ORIGIN', 'http://localhost:3000')
    WEBAUTHN_APP_ORIGIN = os.getenv('WEBAUTHN_APP_ORIGIN', 'android:com.kredo.app')  # the Android app signs with this name

    # ── Field encryption (provider references / tokens) ───────────────────
    DATA_ENCRYPTION_KEY = os.getenv('DATA_ENCRYPTION_KEY', '')

    # ── Rate limiting ─────────────────────────────────────────────────────
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = os.getenv('RATELIMIT_STORAGE_URI', 'memory://')
    RATELIMIT_DEFAULT = os.getenv('RATELIMIT_DEFAULT', '300 per minute')

    # ── CORS ──────────────────────────────────────────────────────────────
    CORS_ORIGINS = [o.strip() for o in os.getenv('CORS_ORIGINS', 'http://localhost:3000').split(',') if o.strip()]

    # Interactive API docs (/v1/doc, /v1/openapi.json): on by default except in PROD, where they
    # would publish every endpoint (incl. Admin / Support). API_DOCS_ENABLED=true turns them on.
    API_DOCS_ENABLED = _bool('API_DOCS_ENABLED', os.getenv('APP_ENV', 'DEV').upper() != 'PROD')

    # ── Payments ──────────────────────────────────────────────────────────
    # Who collects NEW payments: razorpay | cashfree. Payments already made stay with their own gateway.
    PAYMENT_GATEWAY = os.getenv('PAYMENT_GATEWAY', '').strip().lower() or 'cashfree'
    # test | live. test refuses live keys, so no real money can be collected. Empty = test for Razorpay
    # (Cashfree keeps following CASHFREE_ENV).
    PAYMENT_MODE = os.getenv('PAYMENT_MODE', '').strip().lower()
    # Razorpay Dashboard (Test Mode) → Account & Settings → API Keys / Webhooks. The key id is public; the key
    # secret and the webhook secret (your own choice, typed into the dashboard's webhook form) are not.
    RAZORPAY_KEY_ID = os.getenv('RAZORPAY_KEY_ID', '').strip()
    RAZORPAY_KEY_SECRET = os.getenv('RAZORPAY_KEY_SECRET', '').strip()
    RAZORPAY_WEBHOOK_SECRET = os.getenv('RAZORPAY_WEBHOOK_SECRET', '').strip()

    # ── Cashfree Payment Gateway ───────────────────────────────
    # App ID / Secret key: Cashfree Merchant Dashboard → Payment Gateway → Developers → API Keys.
    # The secret also verifies webhook signatures. Sandbox and production keys are different.
    CASHFREE_APP_ID = os.getenv('CASHFREE_APP_ID', '').strip()
    CASHFREE_SECRET_KEY = os.getenv('CASHFREE_SECRET_KEY', '').strip()
    CASHFREE_ENV = (os.getenv('CASHFREE_ENV', 'sandbox').strip().lower() or 'sandbox')   # sandbox | production
    CASHFREE_API_VERSION = os.getenv('CASHFREE_API_VERSION', '2025-01-01').strip() or '2025-01-01'
    # Server-to-server webhook URL sent with each order (must be public https in production), e.g.
    # https://api.yourdomain.com/v1/payments/webhook. Empty = use the URL set in the Cashfree dashboard.
    CASHFREE_NOTIFY_URL = os.getenv('CASHFREE_NOTIFY_URL', '').strip()
    # Payment methods offered in Cashfree checkout: bills are paid with the user's credit card.
    CASHFREE_PAYMENT_METHODS = os.getenv('CASHFREE_PAYMENT_METHODS', 'cc').strip()
    # Bills & Payments: the BBPS / payout adapter that pays billers (providers/bill_pay). Empty = none,
    # so bill payment is unavailable (bills can still be saved and tracked).
    BILLPAY_PROVIDER = os.getenv('BILLPAY_PROVIDER', '').strip().lower()
    BILL_PAYMENT_FEE_INR = os.getenv('BILL_PAYMENT_FEE_INR', '0.00')
    # Due-date reminder emails: a daily in-process job (portal/scheduler.py). Turn off when a cron
    # job runs `python manage.py send-reminders` instead.
    REMINDERS_ENABLED = os.getenv('REMINDERS_ENABLED', 'true').strip().lower() in ('1', 'true', 'yes', 'on')
    REMINDER_HOUR_IST = int(os.getenv('REMINDER_HOUR_IST', 9))
    # Bills → Other Bills → Pay / Transfer: credit card → the customer's own verified bank account.
    # Needs a provider contractually authorised for consumer card-funded transfers (providers/card_transfer).
    # Empty = none, so the feature is shown as unavailable and every transfer is refused (nothing charged).
    CARD_TRANSFER_PROVIDER = os.getenv('CARD_TRANSFER_PROVIDER', '').strip().lower()
    CARD_TRANSFER_MIN_INR = os.getenv('CARD_TRANSFER_MIN_INR', '100')
    CARD_TRANSFER_MAX_INR = os.getenv('CARD_TRANSFER_MAX_INR', '100000')            # per transfer
    CARD_TRANSFER_DAILY_LIMIT_INR = os.getenv('CARD_TRANSFER_DAILY_LIMIT_INR', '100000')
    CARD_TRANSFER_MONTHLY_LIMIT_INR = os.getenv('CARD_TRANSFER_MONTHLY_LIMIT_INR', '200000')
    CARD_TRANSFER_DAILY_COUNT = os.getenv('CARD_TRANSFER_DAILY_COUNT', '5')
    CARD_TRANSFER_FEE_PERCENT = os.getenv('CARD_TRANSFER_FEE_PERCENT', '0')          # charged on top, e.g. 1.5


class DevelopmentConfig(BaseConfig):
    APP_ENV = 'DEV'
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.getenv(
        'DATABASE_URL', 'mysql+pymysql://root:password@localhost:3306/Money'
    )


class TestingConfig(BaseConfig):
    APP_ENV = 'TEST'
    TESTING = True
    SECRET_KEY = 'test-secret'
    JWT_SECRET_KEY = 'test-jwt-secret-that-is-long-enough-for-hs256'
    MPIN_PEPPER = 'test-mpin-pepper-that-is-long-enough-000'
    SQLALCHEMY_DATABASE_URI = os.getenv('TEST_DATABASE_URL', 'sqlite:///:memory:')
    SQLALCHEMY_ENGINE_OPTIONS = {}
    RATELIMIT_ENABLED = False
    SMS_PROVIDER = 'console'
    EMAIL_PROVIDER = 'console'
    PAYMENT_GATEWAY = 'cashfree'                   # tests/test_razorpay.py switches to razorpay
    PAYMENT_MODE = 'test'
    RAZORPAY_KEY_ID = ''
    RAZORPAY_KEY_SECRET = ''
    RAZORPAY_WEBHOOK_SECRET = ''
    CASHFREE_APP_ID = 'TEST_APP_ID'
    CASHFREE_SECRET_KEY = 'test_cashfree_secret'
    CASHFREE_ENV = 'sandbox'
    CASHFREE_NOTIFY_URL = ''
    CASHFREE_RETURN_URL = ''
    BILLPAY_PROVIDER = ''
    BILL_PAYMENT_FEE_INR = '0.00'
    CARD_TRANSFER_PROVIDER = ''
    CARD_TRANSFER_FEE_PERCENT = '0'
    REMINDERS_ENABLED = False
    DATA_ENCRYPTION_KEY = 'mW1eJ7cRk6yQx2Yp0w5S3qQyQ9pM8aV1hB4nD6fG2jA='
    # Fixed staff credentials for tests (never the developer's .env values).
    ADMIN_EMAIL = 'admin@test.local'
    ADMIN_PASSWORD = 'AdminPass123'
    SUPPORT_EMAIL = 'support@test.local'
    SUPPORT_PASSWORD = 'SupportPass123'


class ProductionConfig(BaseConfig):
    APP_ENV = 'PROD'
    REFRESH_COOKIE_SECURE = True
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_pre_ping': True,
        'pool_recycle': 1800,
        'pool_size': int(os.getenv('DB_POOL_SIZE', 10)),
        'max_overflow': int(os.getenv('DB_MAX_OVERFLOW', 20)),
    }


CONFIGS = {'DEV': DevelopmentConfig, 'TEST': TestingConfig, 'PROD': ProductionConfig}


def get_config(name=None):
    return CONFIGS.get((name or os.getenv('APP_ENV', 'DEV')).upper(), DevelopmentConfig)


def load_config(name=None):
    """The selected config class as a plain dict (the app's runtime settings)."""
    cls = get_config(name)
    return {k: getattr(cls, k) for k in dir(cls) if k.isupper()}


def validate_config(c):
    """Fail fast on missing or unsafe secrets instead of running insecurely."""
    problems = []
    # Template placeholders ('change-me...') are refused in PROD only, so an existing development .env keeps
    # working after a pull; `python manage.py doctor` flags them and `init-env` replaces them.
    prod = c['APP_ENV'] == 'PROD'
    def _placeholder(v):
        return prod and str(v or '').startswith('change-me')
    if not c.get('SECRET_KEY') or _placeholder(c.get('SECRET_KEY')):
        problems.append('APP_SECRET_KEY')
    if len(c.get('JWT_SECRET_KEY') or '') < 32 or _placeholder(c.get('JWT_SECRET_KEY')):
        problems.append('JWT_SECRET_KEY (min 32 chars)')
    if len(c.get('MPIN_PEPPER') or '') < 32:
        problems.append('MPIN_PEPPER (min 32 chars)')
    if not c.get('SQLALCHEMY_DATABASE_URI'):
        problems.append('DATABASE_URL')
    if not c.get('DATA_ENCRYPTION_KEY'):
        problems.append('DATA_ENCRYPTION_KEY')
    if c['APP_ENV'] == 'PROD':
        # Development adapters must never serve real users.
        if c.get('SMS_PROVIDER') in ('', 'console'):
            problems.append('SMS_PROVIDER (console is not allowed in PROD)')
        if c.get('EMAIL_PROVIDER') in ('', 'console'):
            problems.append('EMAIL_PROVIDER (console is not allowed in PROD)')
        if any(o == '*' for o in c['CORS_ORIGINS']):
            problems.append('CORS_ORIGINS (wildcard not allowed in PROD)')
        # Secure cookies, WebAuthn and Cashfree return URLs only work on the real https origin.
        def _public_https(url):
            return url.startswith('https://') and 'localhost' not in url and '127.0.0.1' not in url
        if not _public_https(c.get('FRONTEND_URL') or ''):
            problems.append('FRONTEND_URL (must be the public https:// address in PROD)')
        if not c['CORS_ORIGINS'] or not all(_public_https(o) for o in c['CORS_ORIGINS']):
            problems.append('CORS_ORIGINS (public https:// origins only in PROD)')
        if not _public_https(c.get('WEBAUTHN_ORIGIN') or '') or c.get('WEBAUTHN_RP_ID') in ('', 'localhost'):
            problems.append('WEBAUTHN_ORIGIN / WEBAUTHN_RP_ID (your public https domain in PROD)')
        if c.get('CASHFREE_NOTIFY_URL') and not c['CASHFREE_NOTIFY_URL'].startswith('https://'):
            problems.append('CASHFREE_NOTIFY_URL (must be https in PROD)')
    if c.get('CASHFREE_ENV') not in ('sandbox', 'production'):
        problems.append('CASHFREE_ENV (must be sandbox or production)')
    gateway, mode, key = c.get('PAYMENT_GATEWAY'), c.get('PAYMENT_MODE') or '', c.get('RAZORPAY_KEY_ID') or ''
    if gateway not in ('razorpay', 'cashfree'):
        problems.append('PAYMENT_GATEWAY (must be razorpay or cashfree)')
    if mode not in ('', 'test', 'live'):
        problems.append('PAYMENT_MODE (must be test or live)')
    if key and not key.startswith('rzp_live_' if mode == 'live' else 'rzp_test_'):
        problems.append('RAZORPAY_KEY_ID (PAYMENT_MODE=test needs an rzp_test_ key, live an rzp_live_ key)')
    if gateway == 'cashfree' and mode == 'test' and c.get('CASHFREE_ENV') == 'production':
        problems.append('CASHFREE_ENV (production is not allowed while PAYMENT_MODE=test)')
    if c['APP_ENV'] == 'PROD':
        if c.get('BILLPAY_PROVIDER') == 'sandbox':
            problems.append('BILLPAY_PROVIDER (sandbox pays nobody and is not allowed in PROD)')
        if gateway == 'razorpay' and key and not c.get('RAZORPAY_WEBHOOK_SECRET'):
            problems.append('RAZORPAY_WEBHOOK_SECRET')
    if problems:
        raise RuntimeError('Missing/unsafe configuration: ' + ', '.join(problems))
