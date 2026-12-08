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
    remind_loans: Any = _f('… for loan EMIs', True)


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


# ── Loans ───────────────────────────────────────────────────────────────────

class LoanLinkStartIn(RequestBody):
    provider_code: Any = _f('Lender code from /loans/providers')
    identifiers: Any = _f("The lender's required identifiers",
                          {'loan_account_number': 'LAN4482019', 'customer_id': 'CUST55120'})
    identifier: Any = _f('Older clients: the loan account number alone')


class LoanLinkVerifyIn(RequestBody):
    attempt_id: Any = _f('attempt_id returned by /loans/link/start')
    code: Any = _f('6-digit OTP', '123456')


# ── Payments ────────────────────────────────────────────────────────────────

class QuoteIn(RequestBody):
    loan_id: Any = _f('Linked loan id')
    amount: Any = _f('Amount in rupees (max 2 decimals)', '15240.00')
    payment_type: Any = _f('EMI | PART_PAYMENT (default EMI)', 'EMI')


class PaymentSessionIn(QuoteIn):
    idempotency_key: Any = _f('16–64 chars [A-Za-z0-9_-], unique per payment')
    card_id: Any = _f('Linked card to pay with (default: the primary card)')


class PaymentVerifyIn(RequestBody):
    order_id: Any = _f('checkout.order_id returned by /payments/session (also on the return URL)')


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
    idempotency_key: Any = _f('Unique key per payment attempt (16–64 chars)')


class BillVerifyIn(RequestBody):
    order_id: Any = _f('The Cashfree order id (transaction ID)')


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
    amount: Any = _f('Amount to credit to the bank account, in rupees', '2500.00')
    idempotency_key: Any = _f('Unique key per transfer attempt (16–64 chars)')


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
    category: Any = _f('PAYMENT | BILL | CARD | LOAN | ACCOUNT | OTHER', 'PAYMENT')
    message: Any = _f('What happened', 'I paid my BESCOM bill but it still shows due.')
    payment_ref: Any = _f('Optional: the transaction ID of the payment', 'BP2612031012447F432BF95')


class TicketMessageIn(RequestBody):
    message: Any = _f('Your message')


class StaffReplyIn(RequestBody):
    message: Any = _f('Reply to the customer')
    status: Any = _f('Optional new status: IN_PROGRESS | WAITING_ON_CUSTOMER (default) | RESOLVED')


class TicketPatchIn(RequestBody):
    status: Any = _f('OPEN | IN_PROGRESS | WAITING_ON_CUSTOMER | RESOLVED | CLOSED')
    priority: Any = _f('NORMAL | HIGH')
