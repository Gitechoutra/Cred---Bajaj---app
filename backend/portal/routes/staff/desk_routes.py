"""Support desk endpoints, added to both staff portals (Admin and Support):

    GET   /{portal}/tickets                     ?status=ACTIVE (default) | OPEN | … | ALL, q, page, per_page
    GET   /{portal}/tickets/{id}                with the conversation
    POST  /{portal}/tickets/{id}/messages       reply (emails the customer); status defaults to WAITING_ON_CUSTOMER
    PATCH /{portal}/tickets/{id}                status / priority
    GET   /{portal}/payment-issues              failed, stuck (> 30 min) and refunded payments, last 30 days
    GET   /{portal}/users/{user_id}/payments    a customer's EMI and bill payments
"""

from typing import Optional

from fastapi import Depends, Request

from portal import db
from portal.database import paginate
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, staff_required
from portal.helpers.notify import _deliver
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.support import (
    add_message, customer_payments, payment_issues, serialize_ticket, ticket_counts, tickets_query, validate_message,
)
from portal.models.base import utcnow
from portal.models.support import SupportTickets, TicketStatus
from portal.schemas import StaffReplyIn, TicketPatchIn, body_dict

from . import logger
from .common import find_customer, int_arg

REPLY_STATUSES = [TicketStatus.IN_PROGRESS, TicketStatus.WAITING_ON_CUSTOMER, TicketStatus.RESOLVED]


def _ticket(ticket_id):
    return SupportTickets.query.filter_by(public_id=str(ticket_id)[:32]).first()


def _set_status(t, status):
    t.status = status
    t.closed_at = utcnow() if status == TicketStatus.CLOSED else None


def add_desk_routes(router, role):
    staff = staff_required(role)

    @router.get('/tickets', summary='Support tickets')
    def tickets(request: Request):
        page = max(int_arg(request, 'page', 1), 1)
        per_page = min(max(int_arg(request, 'per_page', 20), 1), 50)
        q = tickets_query(request.query_params.get('status') or 'ACTIVE', request.query_params.get('q') or '')
        items, total, pages = paginate(q, page, per_page)
        return ok({'tickets': [serialize_ticket(t, for_staff=True) for t in items], 'page': page, 'pages': pages,
                   'total': total, 'counts': ticket_counts()})

    @router.get('/tickets/{ticket_id}', summary='One ticket with its conversation')
    def ticket(ticket_id: str):
        t = _ticket(ticket_id)
        return ok({'ticket': serialize_ticket(t, messages=True, for_staff=True)}) if t else \
            fail('Ticket not found.', 404, code='NOT_FOUND')

    @router.post('/tickets/{ticket_id}/messages', summary='Reply to the customer', status_code=201)
    def reply(ticket_id: str, payload: Optional[StaffReplyIn] = None, auth: Auth = Depends(staff)):
        try:
            t = _ticket(ticket_id)
            if t is None:
                return fail('Ticket not found.', 404, code='NOT_FOUND')
            if t.status == TicketStatus.CLOSED:
                return fail('This ticket is closed.', 409, code='TICKET_CLOSED')
            body = body_dict(payload)
            message, err = validate_message(body.get('message'))
            if err:
                return fail(err, 400, code='VALIDATION_ERROR', errors={'message': err})
            status = str(body.get('status') or TicketStatus.WAITING_ON_CUSTOMER).upper()
            if status not in REPLY_STATUSES:
                return fail('Choose a valid status.', 400, code='VALIDATION_ERROR', errors={'status': 'Choose a valid status.'})
            add_message(t, auth.user, role, message)
            _set_status(t, status)
            db.session.commit()
            audit('TICKET_REPLIED', auth.user.user_id, 'TICKET', t.public_id,
                  details={'customer': t.user.public_id if t.user else None, 'status': status})
            if t.user:
                _deliver(t.user, f'Reply on your request {t.reference}',
                         f'Our support team replied on "{t.subject}":\n\n{message}\n\n'
                         'Open Kredo → Help & support to reply.')
            return ok({'ticket': serialize_ticket(t, messages=True, for_staff=True)}, 201)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{role.lower()}/tickets/reply')

    @router.patch('/tickets/{ticket_id}', summary='Change ticket status / priority')
    def patch(ticket_id: str, payload: Optional[TicketPatchIn] = None, auth: Auth = Depends(staff)):
        try:
            t = _ticket(ticket_id)
            if t is None:
                return fail('Ticket not found.', 404, code='NOT_FOUND')
            body = body_dict(payload)
            if 'status' in body:
                status = str(body.get('status') or '').upper()
                if status not in TicketStatus.CHOICES:
                    return fail('Choose a valid status.', 400, code='VALIDATION_ERROR', errors={'status': 'Choose a valid status.'})
                _set_status(t, status)
            if 'priority' in body:
                priority = str(body.get('priority') or '').upper()
                if priority not in ('NORMAL', 'HIGH'):
                    return fail('Choose NORMAL or HIGH.', 400, code='VALIDATION_ERROR', errors={'priority': 'Choose NORMAL or HIGH.'})
                t.priority = priority
            db.session.commit()
            audit('TICKET_UPDATED', auth.user.user_id, 'TICKET', t.public_id,
                  details={'status': t.status, 'priority': t.priority})
            return ok({'ticket': serialize_ticket(t, messages=True, for_staff=True)})
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{role.lower()}/tickets/patch')

    @router.get('/payment-issues', summary='Payment issues',
                description='Failed payments, payments stuck in progress for over 30 minutes and bill refunds (last 30 days).')
    def issues():
        return ok(payment_issues())

    @router.get('/users/{user_id}/payments', summary="A customer's payments", description='EMI and bill payments, newest first.')
    def user_payments(user_id: str):
        u = find_customer(user_id)
        if u is None:
            return fail('Customer not found.', 404, code='NOT_FOUND')
        return ok(customer_payments(u.user_id))
