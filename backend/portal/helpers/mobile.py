"""Mobile-number ownership.

A number counts as the user's only after an SMS OTP to it succeeded (mobile verification, or
the OTP sent when linking a card or loan). An UNVERIFIED number is not reserved: registering
or verifying it elsewhere takes it over, so nobody can block the real owner by typing their
number into a sign-up form."""

from portal.helpers.audit import audit
from portal.models.base import utcnow
from portal.models.users import Users


def holder(mobile, except_user_id=None):
    q = Users.query.filter(Users.mobile_number == mobile)
    if except_user_id is not None:
        q = q.filter(Users.user_id != except_user_id)
    return q.first()


def release_unverified(mobile, except_user_id=None):
    """Free `mobile` from another account that never verified it. Returns the account that still
    holds it VERIFIED (the caller must refuse), or None. Caller commits."""
    other = holder(mobile, except_user_id)
    if other is None:
        return None
    if other.mobile_verified_at is not None:
        return other
    other.mobile_number = None
    audit('MOBILE_RELEASED', other.user_id, 'USER', other.public_id,
          details={'reason': 'unverified number claimed by another account'}, commit=False)
    return None


def mark_verified(user):
    """An SMS OTP to user.mobile_number just succeeded. Caller commits."""
    if user.mobile_number and user.mobile_verified_at is None:
        user.mobile_verified_at = utcnow()
