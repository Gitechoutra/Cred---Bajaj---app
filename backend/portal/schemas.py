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
    otp: Any = _f('The 5-digit code emailed to the registered address', '12345')


class UnlockIn(RequestBody):
    mpin: Any = _f('4-digit MPIN', '4826')


class WebAuthnAssertionIn(RequestBody):
    credential: Any = _f('PublicKeyCredential (assertion) from navigator.credentials.get(), JSON-encoded')


class ProfileIn(RequestBody):
    full_name: Any = _f('Full name', 'Asha Rao')
    email: Any = _f('Email (optional once one is on file; a new address must be verified again)')


class OtpIn(RequestBody):
    otp: Any = _f('6-digit code', '123456')


class PreferencesIn(RequestBody):
    payment_alerts: Any = _f('Email payment alerts (true / false)', True)
    login_alerts: Any = _f('Email new sign-in alerts (true / false)', True)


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
