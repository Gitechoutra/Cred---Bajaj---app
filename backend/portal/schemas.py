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
    card_id: Any = _f('The linked credit card to pay with (GET /cards → card_id)')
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
    category: Any = _f('Or the bill category it is for (e.g. ELECTRICITY), when there is no saved bill')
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
    category: Any = _f('PAYMENT | BILL | CARD | ACCOUNT | COMPLAINT | OTHER')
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
