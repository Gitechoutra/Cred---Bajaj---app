"""Admin portal APIs (ADMIN accounts only): overview, customer management, audit trail."""

from typing import Any, Optional

from fastapi import APIRouter, Depends, Request

from portal import db
from portal.database import paginate
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, revoke_all_sessions, staff_required
from portal.helpers.responses import fail, ok, server_error
from portal.models.audit_logs import AuditLogs
from portal.models.base import iso
from portal.models.linked_cards import LinkedCards, LinkedCardStatus
from portal.models.users import UserRole, Users, UserStatus
from portal.ratelimit import rate_limit
from portal.schemas import RequestBody, _f, body_dict

from . import logger
from .common import customer_counts, customer_detail, customer_page, customer_row, find_customer, int_arg, payment_stats
from .desk_routes import add_desk_routes

router = APIRouter(prefix='/admin', tags=['admin portal'], dependencies=[Depends(staff_required(UserRole.ADMIN))])


class StatusIn(RequestBody):
    status: Any = _f('ACTIVE or SUSPENDED', 'SUSPENDED')
    reason: Any = _f('Optional note for the audit trail')


@router.get('/overview', summary='Admin overview', description='Customer, card and payment totals.')
def overview():
    recent = (Users.query.filter(Users.role == UserRole.USER).order_by(Users.created_on.desc()).limit(5).all())
    return ok({
        'customers': customer_counts(),
        'linked_cards': LinkedCards.query.filter_by(status=LinkedCardStatus.LINKED).count(),
        'payments': payment_stats(),
        'recent_signups': [customer_row(u) for u in recent],
    })


@router.get('/users', summary='Customers', description='Search and page through customer accounts. '
                                                       'Query: q (name / email / mobile), status, page, per_page.')
def users(request: Request):
    return ok(customer_page(request))


@router.get('/users/{user_id}', summary='Customer detail')
def user_detail(user_id: str):
    u = find_customer(user_id)
    if u is None:
        return fail('Customer not found.', 404, code='NOT_FOUND')
    return ok({'user': customer_detail(u)})


@router.patch('/users/{user_id}/status', summary='Suspend or reactivate a customer',
              description='SUSPENDED signs the customer out of every device and blocks sign-in; ACTIVE restores access.',
              dependencies=[rate_limit('30 per minute')])
def set_user_status(user_id: str, payload: Optional[StatusIn] = None, auth: Auth = Depends(staff_required(UserRole.ADMIN))):
    try:
        body = body_dict(payload)
        status = str(body.get('status') or '').upper()
        if status not in UserStatus.CHOICES:
            return fail('Status must be ACTIVE or SUSPENDED.', 400, code='VALIDATION_ERROR',
                        errors={'status': 'Status must be ACTIVE or SUSPENDED.'})
        u = find_customer(user_id)
        if u is None:
            return fail('Customer not found.', 404, code='NOT_FOUND')
        if u.status == UserStatus.DELETED:
            return fail('This account was closed by the customer and cannot be reactivated.', 409,
                        code='ACCOUNT_DELETED')
        if u.status != status:
            u.status = status
            if status == UserStatus.SUSPENDED:
                revoke_all_sessions(u.user_id, 'SUSPENDED_BY_ADMIN')
            db.session.commit()
            audit('ADMIN_USER_STATUS', auth.user.user_id, 'USER', u.public_id,
                  details={'status': status, 'reason': str(body.get('reason') or '')[:200] or None})
        return ok({'user': customer_detail(u)})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'admin/users/status')


@router.get('/audit-logs', summary='Audit trail', description='Newest first. Query: page, per_page (max 100), action.')
def audit_logs(request: Request):
    page = max(int_arg(request, 'page', 1), 1)
    per_page = min(max(int_arg(request, 'per_page', 25), 1), 100)
    q = AuditLogs.query
    action = (request.query_params.get('action') or '').strip().upper()[:60]
    if action:
        q = q.filter(AuditLogs.action == action)
    items, total, pages = paginate(q.order_by(AuditLogs.created_on.desc(), AuditLogs.log_id.desc()), page, per_page)
    emails = {u.user_id: (u.email, u.role) for u in
              Users.query.filter(Users.user_id.in_({x.user_id for x in items if x.user_id})).all()} if items else {}
    return ok({'logs': [{
        'id': x.log_id, 'action': x.action, 'status': x.status, 'entity_type': x.entity_type,
        'actor_email': emails.get(x.user_id, (None, None))[0], 'actor_role': emails.get(x.user_id, (None, None))[1],
        'ip_address': x.ip_address, 'details': x.details, 'created_on': iso(x.created_on),
    } for x in items], 'page': page, 'pages': pages, 'total': total})


@router.get('/payments/overview', summary='Payments overview',
            description='EMI and bill payment totals (last 7 days and all time), payment issues and open tickets.')
def payments_overview():
    from datetime import timedelta
    from portal.helpers.support import bill_payment_stats, payment_issues, ticket_counts
    from portal.models.base import utcnow
    week = utcnow() - timedelta(days=7)
    issues = payment_issues()
    return ok({'emi': {'last_7_days': payment_stats(since=week), 'all_time': payment_stats()},
               'bills': {'last_7_days': bill_payment_stats(since=week), 'all_time': bill_payment_stats()},
               'issues': issues['counts'], 'tickets': ticket_counts()})


add_desk_routes(router, UserRole.ADMIN)
