"""One row per reminder sent (or attempted), so each due date gets each reminder at most once —
even if the job runs twice, on several workers, or after a restart."""

import sqlalchemy as sa

from portal.database import Base
from .base import CrudMixin, utcnow


class ReminderLogs(CrudMixin, Base):
    __tablename__ = 'reminder_logs'
    __table_args__ = (sa.UniqueConstraint('user_id', 'item_type', 'item_ref', 'due_date', 'milestone', 'channel',
                                          name='uq_reminder_once'),)

    reminder_log_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    item_type = sa.Column(sa.String(20), nullable=False)        # CARD_BILL | BILLER | TRACKED_LOAN | LOAN
    item_ref = sa.Column(sa.String(40), nullable=False)
    due_date = sa.Column(sa.Date, nullable=False)
    milestone = sa.Column(sa.String(10), nullable=False)        # D5 | D1 | D0 | OVERDUE
    channel = sa.Column(sa.String(10), nullable=False, default='EMAIL')
    status = sa.Column(sa.String(10), nullable=False, default='PENDING')   # PENDING | SENT | FAILED
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
