"""Staff accounts (Admin / Support) kept in sync with the developer's .env.

Runs on every application start (and with `python manage.py seed` / `db upgrade`):

  * ADMIN_EMAIL / ADMIN_PASSWORD and SUPPORT_EMAIL / SUPPORT_PASSWORD define the accounts.
  * Missing account for a role  → created.
  * Email changed in .env        → the role's existing account is updated (never a second one).
  * Password changed in .env     → re-hashed and every session of that account is signed out.
  * Name changed in .env         → updated.
  * At most one account per role; the sync never takes over a customer (USER) account or the
    other staff role's account — a clash is logged and that role is skipped.
  * A role whose email or password is empty is skipped (its existing account is left as is).

Only a salted hash of the password is stored (werkzeug scrypt), and the password is never logged.
"""

import logging

from werkzeug.security import check_password_hash, generate_password_hash

from portal import db
from portal.helpers.validators import validate_email, validate_password
from portal.models.base import utcnow
from portal.models.users import UserRole, Users, UserStatus
from portal.settings import config

logger = logging.getLogger('lendease.seeders')

_ROLES = [
    (UserRole.ADMIN, 'ADMIN_EMAIL', 'ADMIN_PASSWORD', 'ADMIN_NAME'),
    (UserRole.SUPPORT, 'SUPPORT_EMAIL', 'SUPPORT_PASSWORD', 'SUPPORT_NAME'),
]


def _sync_role(role, email_key, password_key, name_key):
    """Returns 'created' | 'updated' | 'unchanged' | 'skipped'."""
    from portal.helpers.auth import revoke_all_sessions

    raw_email, password = config.get(email_key) or '', config.get(password_key) or ''
    if password.strip().upper().startswith('CHANGE_ME'):            # .env.example placeholder = not set yet
        password = ''
    if not raw_email or not password:
        logger.info(f'[staff] {role}: {email_key} / {password_key} not set — skipped')
        return 'skipped'
    email, err = validate_email(raw_email, required=True)
    if err:
        logger.error(f'[staff] {role}: {email_key} is not a valid email address — skipped')
        return 'skipped'
    _, err = validate_password(password)
    if err:
        logger.error(f'[staff] {role}: {password_key} is too weak ({err}) — skipped')
        return 'skipped'
    name = (config.get(name_key) or role.title())[:100]

    accounts = Users.query.filter_by(role=role).order_by(Users.user_id).all()
    account = accounts[0] if accounts else None
    if len(accounts) > 1:
        logger.info(f'[staff] {role}: {len(accounts)} accounts; the oldest is kept in sync with .env '
                    '(the others are managed in Admin → Support team)')

    holder = Users.query.filter_by(email=email).first()
    if holder is not None and (account is None or holder.user_id != account.user_id):
        logger.error(f'[staff] {role}: {email} already belongs to another account ({holder.role}) — skipped')
        return 'skipped'

    now = utcnow()
    if account is None:
        db.session.add(Users(role=role, email=email, full_name=name, mobile_number=None,
                             status=UserStatus.ACTIVE, email_verified_at=now,
                             password_hash=generate_password_hash(password), password_set_at=now))
        db.session.commit()
        logger.info(f'[staff] {role}: account created for {email}')
        return 'created'

    changed = []
    if account.email != email:
        account.email, account.email_verified_at = email, now
        changed.append('email')
    if not account.password_hash or not check_password_hash(account.password_hash, password):
        account.password_hash, account.password_set_at = generate_password_hash(password), now
        revoke_all_sessions(account.user_id, 'STAFF_PASSWORD_CHANGED')
        changed.append('password')
    if account.full_name != name:
        account.full_name = name
        changed.append('name')
    if account.status != UserStatus.ACTIVE or account.email_verified_at is None:
        account.status = UserStatus.ACTIVE
        account.email_verified_at = account.email_verified_at or now
        changed.append('status')
    if not changed:
        return 'unchanged'
    db.session.commit()
    logger.info(f'[staff] {role}: updated ({", ".join(changed)}) for {email}')
    return 'updated'


def seed_staff_accounts():
    """Sync the Admin and Support accounts from config. Returns {role: outcome}."""
    results = {}
    for role, email_key, password_key, name_key in _ROLES:
        try:
            results[role] = _sync_role(role, email_key, password_key, name_key)
        except Exception as e:
            db.session.rollback()
            logger.error(f'[staff] {role}: sync failed ({e.__class__.__name__})')
            results[role] = 'failed'
    return results
