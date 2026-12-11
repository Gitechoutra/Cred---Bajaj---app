"""The MPIN asked before any payment is created."""

from portal import db
from portal.helpers.audit import audit
from portal.helpers.auth import clear_refresh_cookie, revoke_all_sessions
from portal.helpers.mpin import check_mpin
from portal.helpers.responses import fail
from portal.models.users import Users
from portal.settings import config


def lock_and_check(user_id, mpin):
    """Take this customer's payment lock, then check the MPIN. Returns an error response, or None with the
    lock still held: the caller commits or rolls back.

    The commit first ends the transaction's snapshot, so what the caller reads next includes a payment that
    another request created while this one waited for the lock. The lock also counts wrong MPINs one at a time.
    Wrong MPINs share the app-lock counter; at the limit every device is signed out."""
    db.session.commit()
    user = Users.query.filter_by(user_id=user_id).with_for_update().populate_existing().one()
    if not user.mpin_hash:
        db.session.rollback()
        return fail('Set up your MPIN in Settings before paying.', 400, code='MPIN_NOT_SET')
    mpin = str(mpin or '')[:8]
    if not mpin:
        db.session.rollback()
        return fail('Enter your MPIN to pay.', 400, code='MPIN_REQUIRED', errors={'mpin': 'Enter your MPIN to pay.'})
    if check_mpin(user.mpin_hash, mpin):
        user.mpin_failed_attempts = 0
        return None
    user.mpin_failed_attempts += 1
    remaining = config['MPIN_MAX_ATTEMPTS'] - user.mpin_failed_attempts
    if remaining <= 0:
        revoke_all_sessions(user_id, 'MPIN_ATTEMPTS_EXCEEDED')
        user.mpin_failed_attempts = 0
        db.session.commit()
        audit('MPIN_LOCKOUT', user_id, status='FAILED')
        resp = fail('Too many wrong MPIN attempts. For your security, please sign in again.', 401, code='SESSION_ENDED')
        clear_refresh_cookie(resp)
        return resp
    db.session.commit()
    audit('PAYMENT_MPIN_INVALID', user_id, status='FAILED')
    msg = f'Incorrect MPIN. {remaining} attempt{"" if remaining == 1 else "s"} left.'
    return fail(msg, 400, code='MPIN_INVALID', attempts_remaining=remaining, errors={'mpin': msg})
