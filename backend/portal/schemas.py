"""
Request bodies, as Pydantic models for the OpenAPI docs (/v1/doc).

Fields are deliberately typed `Any`: the routes' own validators (helpers/validators.py) are
the enforcement boundary and return field-level errors in the API envelope
({"code": "VALIDATION_ERROR", "errors": {field: message}}), which the frontend relies on.
Pydantic only guarantees the body is a JSON object. Unknown fields are kept.
"""

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class RequestBody(BaseModel):
    model_config = ConfigDict(extra='allow')


def body_dict(body: Optional[BaseModel]) -> dict:
    """The fields the client actually sent, as a dict ({} when there was no body)."""
    return body.model_dump(exclude_unset=True) if body is not None else {}


def _f(description, example=None):
    return Field(None, description=description, examples=[example] if example is not None else None)


# ── Authentication ──────────────────────────────────────────────────────────

class RegisterIn(RequestBody):
    full_name: Any = _f('Full name', 'Asha Rao')
    mobile_number: Any = _f('10-digit Indian mobile (or +91…)', '9876543210')
    email: Any = _f('Email address', 'asha@example.com')
    password: Any = _f('8–128 characters, at least one letter and one digit', 'Secret123')
    confirm_password: Any = _f('Same as password', 'Secret123')
    referral_code: Any = _f('Optional referral code')


class LoginIn(RequestBody):
    email: Any = _f('Registered email address', 'asha@example.com')
    password: Any = _f('Password', 'Secret123')


class ChallengeIn(RequestBody):
    challenge_id: Any = _f('challenge_id returned by /register (or by /login for an unverified account)')


class CodeVerifyIn(ChallengeIn):
    otp: Any = _f('The 6-digit code emailed to the registered address', '123456')


class UnlockIn(RequestBody):
    mpin: Any = _f('4-digit MPIN', '4826')


class WebAuthnAssertionIn(RequestBody):
    credential: Any = _f('PublicKeyCredential (assertion) from navigator.credentials.get(), JSON-encoded')


class ProfileIn(RequestBody):
    full_name: Any = _f('Full name', 'Asha Rao')
    email: Any = _f('Email (optional once one is on file; a new address must be verified again)')


class OtpIn(RequestBody):
    otp: Any = _f('6-digit code', '123456')


class MobileSendIn(RequestBody):
    mobile_number: Any = _f('10-digit Indian mobile (optional: defaults to the number on file)', '9876543210')


class PreferencesIn(RequestBody):
    payment_alerts: Any = _f('Email payment alerts (true / false)', True)
    login_alerts: Any = _f('Email new sign-in alerts (true / false)', True)
    reminders_enabled: Any = _f('Email due-date reminders (true / false)', True)
    remind_cards: Any = _f('… for credit-card bills', True)
    remind_bills: Any = _f('… for saved bills, rent and subscriptions', True)
    remind_loans: Any = _f('… for loan EMIs you track', True)


# ── Security ────────────────────────────────────────────────────────────────

class MpinIn(RequestBody):
    new_mpin: Any = _f('New 4-digit MPIN (no repeated / sequential digits)', '4826')
    confirm_mpin: Any = _f('Same as new_mpin', '4826')
    current_mpin: Any = _f('Required when changing an existing MPIN')


class BiometricRegisterIn(RequestBody):
    credential: Any = _f('PublicKeyCredential (attestation) from navigator.credentials.create(), JSON-encoded')
    label: Any = _f('Device label', 'My phone')


# ── Cards ───────────────────────────────────────────────────────────────────

class CardLinkStartIn(RequestBody):
    provider_code: Any = _f('Card provider code from /cards/providers', 'HDFC')
    identifiers: Any = _f("The provider's required identifiers", {'last4': '4321'})


class CardLinkVerifyIn(RequestBody):
    attempt_id: Any = _f('attempt_id returned by /cards/link/start')
    otp: Any = _f('6-digit OTP sent to the verified mobile', '123456')


# ── Scan ────────────────────────────────────────────────────────────────────

class ScanPaymentIn(RequestBody):
    payee_vpa: Any = _f('UPI ID of the payee', 'merchant@okbank')
    payee_name: Any = _f('Payee name from the QR')
    merchant_code: Any = _f('Merchant category code from the QR')
    amount: Any = _f('Amount from the QR, if any', '250.00')
    note: Any = _f('Note from the QR')


# ── Tracked loans / EMI calculator ──────────────────────────────────────────

class EmiCalculateIn(RequestBody):
    principal: Any = _f('Loan amount in rupees', '500000')
    annual_rate: Any = _f('Interest rate per year, % (reducing balance)', '10.5')
    tenure_months: Any = _f('Tenure in months', 60)
    first_emi_date: Any = _f('First EMI date, YYYY-MM-DD (default: a month from today)', '2027-01-05')
    emi_amount: Any = _f('Optional: the EMI on your loan statement (calculated when omitted)')


class TrackedLoanIn(EmiCalculateIn):
    category: Any = _f('LOAN or EMI (a purchase on EMI)', 'LOAN')
    product_key: Any = _f('Loan type: personal, home, car, mobile, laptop …', 'personal')
    lender_name: Any = _f('Bank / NBFC name', 'HDFC Bank')
    nickname: Any = _f('Optional label', 'Wedding loan')
    account_last4: Any = _f('Optional: last 4 characters of the loan account number', '4821')
    emis_paid: Any = _f('EMIs already paid before you started tracking', 0)
    details: Any = _f("The loan type's own fields, e.g. {\"property_value\": \"5000000\"} — see GET /tracked-loans/products")


class TrackedLoanPatchIn(EmiCalculateIn):
    lender_name: Any = _f('Bank / NBFC name')
    nickname: Any = _f('Optional label')
    account_last4: Any = _f('Last 4 characters of the loan account number')
    details: Any = _f("The loan type's own fields (only while no payment is recorded)")


class TrackedPaymentIn(RequestBody):
    kind: Any = _f('EMI or PREPAYMENT', 'EMI')
    count: Any = _f('EMI only: how many unpaid instalments to mark paid (default 1)', 1)
    amount: Any = _f('PREPAYMENT only: amount in rupees', '50000')
    paid_on: Any = _f('Payment date, YYYY-MM-DD (default: today)', '2026-12-03')
    note: Any = _f('Optional note', 'Paid via NetBanking')


# ── Bills & Payments ────────────────────────────────────────────────────────

class BillFetchIn(RequestBody):
    category: Any = _f('Bill category code (GET /bills/catalogue)', 'ELECTRICITY')
    biller: Any = _f('Biller code (GET /bills/billers)', 'ELECTRICITY:BESCOM')
    details: Any = _f("The category's form fields", {'state': 'Karnataka', 'account': '1234567890'})


class SavedBillerIn(BillFetchIn):
    nickname: Any = _f('Optional label', 'Home electricity')
    is_favourite: Any = _f('Favourite (true / false)', True)
    amount: Any = _f('Usual amount (rent, subscription)')
    frequency: Any = _f('MONTHLY | QUARTERLY | HALF_YEARLY | YEARLY (reminder)')
    next_due_date: Any = _f('Next due date YYYY-MM-DD (reminder)')


class BillPaymentIn(BillFetchIn):
    amount: Any = _f('Amount in rupees', '1450.00')
    bill_token: Any = _f('From POST /bills/fetch (required for FETCH bills)')
    plan_id: Any = _f('From POST /bills/plans (PLANS bills)')
    saved_biller_id: Any = _f('Pay a saved biller')
    save: Any = _f('Save this biller after paying (true / false)', False)
    nickname: Any = _f('Nickname when saving')
    pay_from: Any = _f('CARD = a linked credit card, BANK = UPI / net banking / debit card. Credit card bills: always BANK', 'BANK')
    card_id: Any = _f('The linked credit card to pay with when pay_from is CARD (GET /cards → card_id)')
    mpin: Any = _f('4-digit MPIN (POST /bills/payments/session)', '4826')
    idempotency_key: Any = _f('Unique key per payment attempt (16–64 chars)')


class BillVerifyIn(RequestBody):
    order_id: Any = _f("The gateway's order id")
    razorpay_payment_id: Any = _f('From Razorpay Checkout')
    razorpay_signature: Any = _f('From Razorpay Checkout: HMAC-SHA256(order id | payment id)')


# ── Card → own bank account transfers (Other Bills) ─────────────────────────

class BankAccountIn(RequestBody):
    holder_name: Any = _f('Account holder name (must be yours)', 'Asha Rao')
    account_number: Any = _f('Bank account number (9–18 digits)', '50100123456789')
    confirm_account_number: Any = _f('Same as account_number', '50100123456789')
    ifsc: Any = _f('IFSC code', 'HDFC0001234')


class CardTransferIn(RequestBody):
    card_id: Any = _f('A linked credit card (GET /cards)')
    bank_account_id: Any = _f('A verified bank account of yours (GET /card-transfers/bank-accounts)')
    saved_biller_id: Any = _f('The bill this transfer is for (GET /bills/saved)')
    category: Any = _f('Or the bill category it is for (e.g. ELECTRICITY), when there is no saved bill')
    amount: Any = _f('Amount to credit to the bank account, in rupees', '2500.00')
    idempotency_key: Any = _f('Unique key per transfer attempt (16–64 chars)')
    mpin: Any = _f('4-digit MPIN (to create a transfer)', '4826')


# ── Card bills ──────────────────────────────────────────────────────────────

class CardBillIn(RequestBody):
    total_due: Any = _f('Total amount due on the statement', '25400.00')
    minimum_due: Any = _f('Minimum amount due', '1270.00')
    due_date: Any = _f('Payment due date, YYYY-MM-DD', '2026-12-20')
    statement_date: Any = _f('Statement date, YYYY-MM-DD (optional)', '2026-11-30')


class CardBillPaymentIn(RequestBody):
    amount: Any = _f('Amount paid (default: everything left)', '25400.00')


# ── Help & support ──────────────────────────────────────────────────────────

class TicketIn(RequestBody):
    subject: Any = _f('Short subject', 'Electricity bill paid but not credited')
    category: Any = _f('PAYMENT | BILL | CARD | ACCOUNT | OTHER', 'PAYMENT')
    message: Any = _f('What happened', 'I paid my BESCOM bill but it still shows due.')
    payment_ref: Any = _f('Optional: the transaction ID of the payment', 'BP2612031012447F432BF95')


class TicketMessageIn(RequestBody):
    message: Any = _f('Your message')


class StaffReplyIn(RequestBody):
    message: Any = _f('Reply to the customer (or the internal note)')
    status: Any = _f('Optional new status: IN_PROGRESS | WAITING_ON_CUSTOMER (default) | RESOLVED')
    internal: Any = _f('true = internal note, visible to staff only (no email, status unchanged)')
    attachments: Any = _f('Up to 3 files: [{filename, data (base64)}], PNG / JPEG / GIF / PDF / TXT / CSV, max 5 MB each')


class TicketPatchIn(RequestBody):
    status: Any = _f('OPEN | ASSIGNED | IN_PROGRESS | WAITING_ON_CUSTOMER | RESOLVED | CLOSED')
    priority: Any = _f('LOW | MEDIUM | HIGH | CRITICAL')
    assignee: Any = _f('Staff account public id, "me", or null to unassign (Admin; agents may only take "me")')


class StaffTicketIn(RequestBody):
    customer: Any = _f("Customer's public id")
    subject: Any = _f('Subject')
    category: Any = _f('PAYMENT | REFUND | BILL | CARD | ACCOUNT | LOGIN | REWARDS | COMPLAINT | OTHER')
    priority: Any = _f('LOW | MEDIUM | HIGH | CRITICAL')
    message: Any = _f('First message, visible to the customer')
    payment_ref: Any = _f('Optional transaction ID')
    source: Any = _f('STAFF (default) | COMPLAINT')


class EscalateIn(RequestBody):
    level: Any = _f('SENIOR | ADMIN')
    reason: Any = _f('COMPLEX_ISSUE | PAYMENT_UNRESOLVED | REFUND_ISSUE | CUSTOMER_COMPLAINT | SLA_RISK | NEEDS_AUTHORISATION | OTHER')
    details: Any = _f('What has been tried and what is needed')


class EscalationResolveIn(RequestBody):
    resolution: Any = _f('What was decided')
    outcome: Any = _f('RETURN (back to the agent) | TAKE_OVER (assign to me) | RESOLVE (resolve the ticket)')


class NotificationsReadIn(RequestBody):
    ids: Any = _f('Notification ids to mark read')
    all: Any = _f('true = mark every notification read')


class AvailabilityIn(RequestBody):
    available: Any = _f('true / false')


class PaymentCaseIn(RequestBody):
    status: Any = _f('INVESTIGATING | RESOLVED')
    note: Any = _f('What was found / done')
    resolution: Any = _f('How it was resolved (required to resolve)')


class SlaRulesIn(RequestBody):
    rules: Any = _f('[{priority, first_response_minutes, resolution_minutes}]')


class AgentIn(RequestBody):
    full_name: Any = _f('Name')
    email: Any = _f('Sign-in email')
    password: Any = _f('Initial password (share it securely; the agent signs in at /support/login)')
    level: Any = _f('AGENT | SENIOR')
    max_active_tickets: Any = _f('Capacity (1-100)')


class AgentPatchIn(RequestBody):
    level: Any = _f('AGENT | SENIOR')
    available: Any = _f('true / false')
    max_active_tickets: Any = _f('Capacity (1-100)')
    status: Any = _f('ACTIVE | SUSPENDED')
    password: Any = _f('New password')


# ── Money platform ──────────────────────────────────────────────────────────

class CardDetailsIn(RequestBody):
    nickname: Any = _f('Your name for the card', 'Travel card')
    network: Any = _f('VISA | MASTERCARD | RUPAY | AMEX | DINERS')
    holder_name: Any = _f('Name on the card')
    expiry_month: Any = _f('1-12')
    expiry_year: Any = _f('e.g. 2029')
    credit_limit: Any = _f('Credit limit in rupees', '200000')
    statement_day: Any = _f('Day of the month the statement is generated (1-31)')
    due_day: Any = _f('Day of the month the payment is due (1-31)')


class ChangePasswordIn(RequestBody):
    current_password: Any = _f('Your password now')
    new_password: Any = _f('The new password')
    confirm_password: Any = _f('The new password again')


class ReferralIn(RequestBody):
    code: Any = _f('Referral code', 'KX7M2QPA')


class CreditScoreIn(RequestBody):
    score: Any = _f('300-900', 760)
    bureau: Any = _f('CIBIL | EXPERIAN | EQUIFAX | CRIF')
    checked_on: Any = _f('YYYY-MM-DD')


class FeeRuleIn(RequestBody):
    name: Any = _f('Name', 'Rent fee')
    fee_category: Any = _f('CARD_BILL | UTILITY | RECHARGE | RENT | EDUCATION | LOAN | BENEFICIARY | OTHER | ALL')
    bill_category: Any = _f('Optional: one bill type only')
    payment_method: Any = _f('ANY | CREDIT_CARD')
    kind: Any = _f('PERCENT | FLAT | SLAB')
    percent: Any = _f('% of the amount')
    flat: Any = _f('Flat rupees (added to the percentage)')
    slabs: Any = _f('[{upto, percent, flat}] — the last upto is null')
    min_fee: Any = _f('Minimum fee')
    max_fee: Any = _f('Maximum fee')
    exempt_upto: Any = _f('No fee up to this amount')
    tax_percent: Any = _f('GST on the fee, %')
    provider_percent: Any = _f('Gateway charge passed to the customer, %')
    effective_from: Any = _f('ISO date-time (default now)')
    effective_to: Any = _f('ISO date-time, optional')
    override_reason: Any = _f('Why the fee is not below a verified benchmark')


class FeePreviewIn(FeeRuleIn):
    category: Any = _f('Bill type to price (default: what the rule covers)')
    amount: Any = _f('Amount in rupees')


class BenchmarkIn(RequestBody):
    fee_category: Any = _f('Fee category')
    competitor: Any = _f('CRED')
    percent: Any = _f('% of the amount')
    flat: Any = _f('Flat rupees')
    source: Any = _f('Where you saw it (URL or description)')
    verified_on: Any = _f('YYYY-MM-DD')
    note: Any = _f('Optional')


class OfferIn(RequestBody):
    title: Any = _f('Title')
    description: Any = _f('Short description')
    merchant: Any = _f('Merchant')
    terms: Any = _f('Terms and conditions')
    url: Any = _f('INFO offers: https link')
    kind: Any = _f('FEE_PERCENT | FEE_FLAT | BONUS_POINTS | INFO')
    code: Any = _f('Coupon code')
    value: Any = _f('% / rupees / points')
    max_discount: Any = _f('Cap in rupees')
    min_amount: Any = _f('Minimum payment')
    fee_category: Any = _f('Fee category or ALL')
    audience: Any = _f('ALL | NEW')
    starts_at: Any = _f('ISO date-time')
    ends_at: Any = _f('ISO date-time')
    total_limit: Any = _f('Uses overall')
    per_user_limit: Any = _f('Uses per customer')
    is_active: Any = _f('true / false')


class ScratchCampaignIn(RequestBody):
    title: Any = _f('Title')
    description: Any = _f('Short description')
    fee_category: Any = _f('Fee category or ALL')
    min_amount: Any = _f('Smallest bill that earns a card')
    min_points: Any = _f('Fewest points on a winning card')
    max_points: Any = _f('Most points on a winning card')
    win_percent: Any = _f('Cards that hold points, 1 to 100')
    points_budget: Any = _f('Most points across all cards')
    per_user_limit: Any = _f('Cards per customer')
    card_valid_days: Any = _f('Days to scratch a card')
    starts_at: Any = _f('ISO date-time')
    ends_at: Any = _f('ISO date-time')
    is_active: Any = _f('true / false')


class RewardSettingsIn(RequestBody):
    enabled: Any = _f('true / false')


class PointsAdjustIn(RequestBody):
    points: Any = _f('+ / − points')
    reason: Any = _f('Why')


class RefundIn(RequestBody):
    amount: Any = _f('Rupees (default: everything left)')
    reason: Any = _f('Why')


class ToggleIn(RequestBody):
    is_active: Any = _f('true / false')
    provider_biller_id: Any = _f('Biller id at the bill-payment provider')


class BroadcastIn(RequestBody):
    title: Any = _f('Title')
    body: Any = _f('Message')
    path: Any = _f('Where it opens, e.g. /dashboard/rewards')
    audience: Any = _f('ALL | ONBOARDED')
