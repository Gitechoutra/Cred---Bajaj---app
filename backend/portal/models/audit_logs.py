import sqlalchemy as sa

from portal.database import Base
from .base import CrudMixin, utcnow


class AuditLogs(CrudMixin, Base):
    """Append-only trail of security- and money-relevant actions.
    Never write OTPs, MPINs, tokens, signatures, loan numbers or card data here."""
    __tablename__ = 'audit_logs'

    log_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=True, index=True)
    action = sa.Column(sa.String(60), nullable=False, index=True)
    entity_type = sa.Column(sa.String(40), nullable=True)
    entity_id = sa.Column(sa.String(64), nullable=True)
    status = sa.Column(sa.String(20), nullable=False, default='SUCCESS')
    details = sa.Column(sa.JSON, nullable=True)
    ip_address = sa.Column(sa.String(64), nullable=True)
    user_agent = sa.Column(sa.String(255), nullable=True)
    created_on = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
