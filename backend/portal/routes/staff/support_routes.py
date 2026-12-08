"""Support portal APIs (SUPPORT accounts only): customer lookup, the support desk (tickets,
payment issues). Support cannot change accounts or read the audit trail — those are Admin-only."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Request

from portal.helpers.auth import staff_required
from portal.helpers.responses import fail, ok
from portal.models.base import utcnow
from portal.models.bill_pay import BillPayments, FulfilmentStatus, PaymentStatus
from portal.models.users import UserRole

from .common import customer_counts, customer_detail, customer_page, find_customer, payment_stats
from .desk_routes import add_desk_routes

router = APIRouter(prefix='/support', tags=['support portal'],
                   dependencies=[Depends(staff_required(UserRole.SUPPORT))])


@router.get('/overview', summary='Support overview',
            description='What needs attention: unverified customers and failed / unresolved payments in the last 7 days.')
def overview():
    from sqlalchemy import or_
    from portal.helpers.support import staff_bill_row
    week = utcnow() - timedelta(days=7)
    failed = (BillPayments.query.filter(or_(BillPayments.status == PaymentStatus.FAILED,
                                            BillPayments.fulfilment_status == FulfilmentStatus.FAILED),
                                        BillPayments.created_at >= week)
              .order_by(BillPayments.created_at.desc()).limit(8).all())
    c = customer_counts()
    return ok({
        'customers': {k: c[k] for k in ('total', 'unverified', 'suspended', 'new_last_7_days')},
        'payments_last_7_days': payment_stats(since=week),
        'recent_failed_payments': [staff_bill_row(p) for p in failed],
    })


@router.get('/users', summary='Find a customer', description='Query: q (name / email / mobile), status, page, per_page.')
def users(request: Request):
    return ok(customer_page(request))


@router.get('/users/{user_id}', summary='Customer detail (read-only)')
def user_detail(user_id: str):
    u = find_customer(user_id)
    if u is None:
        return fail('Customer not found.', 404, code='NOT_FOUND')
    return ok({'user': customer_detail(u)})


add_desk_routes(router, UserRole.SUPPORT)
