"""In-app notifications (the bell): payments, refunds and notices from Kredo, plus what is due soon."""

from typing import Optional

from fastapi import Depends

from portal import db
from portal.helpers.auth import Auth, auth_required
from portal.helpers.dates import today_ist
from portal.helpers.reminders import due_items, milestone
from portal.helpers.responses import ok, server_error
from portal.helpers.validators import money
from portal.models.base import iso, utcnow
from portal.models.platform import AppNotifications
from portal.schemas import NotificationsReadIn, body_dict

from . import logger, router


@router.get('/notifications', summary='My notifications', description='The newest 50, the unread count, and what is due within 5 days or overdue.')
def notifications(auth: Auth = Depends(auth_required)):
    try:
        N, uid, today = AppNotifications, auth.user.user_id, today_ist()
        rows = N.query.filter_by(user_id=uid).order_by(N.created_at.desc(), N.notification_id.desc()).limit(50).all()
        dues = sorted((i for i in due_items(auth.user, today, everything=True) if milestone(i['due'], today)), key=lambda i: i['due'])
        return ok({'notifications': [{'id': n.public_id, 'kind': n.kind, 'title': n.title, 'body': n.body, 'path': n.path,
                                      'read': n.read_at is not None, 'created_at': iso(n.created_at)} for n in rows],
                   'unread': N.query.filter_by(user_id=uid, read_at=None).count(),
                   'dues': [{'title': i['title'], 'kind': i['kind'], 'due_date': i['due'].isoformat(), 'days_left': (i['due'] - today).days,
                             'amount': money(i['amount']) if i['amount'] else None, 'path': i['path']} for i in dues[:20]]})
    except Exception:
        return server_error(logger, 'notifications')


@router.post('/notifications/read', summary='Mark notifications read', description='Body: ids, or all = true.')
def mark_read(payload: Optional[NotificationsReadIn] = None, auth: Auth = Depends(auth_required)):
    body = body_dict(payload)
    q = AppNotifications.query.filter_by(user_id=auth.user.user_id, read_at=None)
    if body.get('all') is not True:
        ids = [str(i)[:32] for i in body.get('ids') or []][:100] if isinstance(body.get('ids'), list) else []
        q = q.filter(AppNotifications.public_id.in_(ids))
    q.update({'read_at': utcnow()}, synchronize_session=False)
    db.session.commit()
    return ok({'unread': AppNotifications.query.filter_by(user_id=auth.user.user_id, read_at=None).count()})
