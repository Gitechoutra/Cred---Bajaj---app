from portal.settings import app_logger

from portal import db
from portal.context import client_ip, current_request, user_agent
from portal.models.audit_logs import AuditLogs

# Keys that must never land in the audit trail even if a caller passes them.
_FORBIDDEN = {'otp', 'otp_code', 'mpin', 'current_mpin', 'new_mpin', 'pin', 'token', 'access_token',
              'refresh_token', 'signature', 'payment_session_id', 'card_number', 'cvv', 'password',
              'identifier', 'account_number', 'loan_number'}


def audit(action, user_id=None, entity_type=None, entity_id=None, status='SUCCESS', details=None, commit=True):
    """Best-effort audit write — never breaks the request that triggered it."""
    try:
        request = current_request()
        safe = {k: v for k, v in (details or {}).items() if k.lower() not in _FORBIDDEN}
        db.session.add(AuditLogs(
            user_id=user_id, action=action, entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            status=status, details=safe or None,
            ip_address=client_ip(request) if request else None,
            user_agent=user_agent(request) if request else None,
        ))
        if commit:
            db.session.commit()
    except Exception:
        db.session.rollback()
        app_logger.warning(f'[audit] failed to record {action}')
