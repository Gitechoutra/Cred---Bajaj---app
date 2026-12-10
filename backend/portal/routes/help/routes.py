"""
Help & support for customers: raise a request and talk to the support team.

    GET  /tickets               my requests, most recent activity first
    POST /tickets               new request: subject, category, message, payment_ref (optional)
    GET  /tickets/{id}          one request with its conversation
    POST /tickets/{id}/messages reply
    POST /tickets/{id}/close    close a request
    GET  /tickets/{id}/attachments/{aid}   a file support attached to a reply
"""

from typing import Optional

from fastapi import Depends
from fastapi.responses import Response

from portal import db
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.support import (
    CATEGORIES, MAX_ACTIVE_TICKETS, SUBJECT_MAX, SUBJECT_MIN, add_message, clean_text, new_reference, payment_owned,
    serialize_ticket, validate_message,
)
from portal.models.base import utcnow
from portal.helpers import desk
from portal.models.support import SupportTickets, TicketAttachments, TicketPriority, TicketSource, TicketStatus
from portal.ratelimit import rate_limit
from portal.schemas import TicketIn, TicketMessageIn, body_dict

from . import logger, router


def _own(auth, ticket_id):
    return SupportTickets.query.filter_by(public_id=str(ticket_id)[:32], user_id=auth.user.user_id).first()


def _invalid(errors):
    return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)


@router.get('/tickets', summary='My support requests')
def my_tickets(auth: Auth = Depends(auth_required)):
    rows = (SupportTickets.query.filter_by(user_id=auth.user.user_id)
            .order_by(SupportTickets.last_message_at.desc()).limit(50).all())
    return ok({'tickets': [serialize_ticket(t) for t in rows], 'categories': CATEGORIES})


@router.post('/tickets', summary='Raise a support request', status_code=201,
             description='Body: subject, category (PAYMENT | REFUND | BILL | CARD | ACCOUNT | LOGIN | REWARDS | COMPLAINT | OTHER), message, '
                         'payment_ref (optional transaction ID of one of your payments).',
             dependencies=[rate_limit('5 per minute'), rate_limit('20 per day')])
def create_ticket(payload: Optional[TicketIn] = None, auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        body = body_dict(payload)
        errors = {}
        subject = clean_text(body.get('subject'), SUBJECT_MAX)
        if len(subject) < SUBJECT_MIN:
            errors['subject'] = 'Add a short subject (at least 5 characters).'
        elif len(subject) > SUBJECT_MAX:
            errors['subject'] = f'Keep the subject under {SUBJECT_MAX} characters.'
        category = str(body.get('category') or '').upper()
        if category not in CATEGORIES:
            errors['category'] = 'Choose what this is about.'
        message, err = validate_message(body.get('message'))
        if err:
            errors['message'] = err
        ref = clean_text(body.get('payment_ref'), 40).upper() or None
        if ref and not payment_owned(user.user_id, ref):
            errors['payment_ref'] = "We couldn't find a payment of yours with this transaction ID."
        if errors:
            return _invalid(errors)
        active = SupportTickets.query.filter(SupportTickets.user_id == user.user_id,
                                             SupportTickets.status.in_(TicketStatus.ACTIVE),
                                             SupportTickets.source != TicketSource.PAYMENT_FAILURE).count()
        if active >= MAX_ACTIVE_TICKETS:
            return fail(f'You already have {active} open requests. Reply on one of them, or close one first.', 409,
                        code='TOO_MANY_OPEN_TICKETS')
        complaint = category == 'COMPLAINT'
        t = SupportTickets(reference=new_reference(), user_id=user.user_id, subject=subject, category=category,
                           payment_ref=ref, status=TicketStatus.OPEN, created_at=utcnow(),
                           source=TicketSource.COMPLAINT if complaint else TicketSource.CUSTOMER,
                           priority=TicketPriority.HIGH if complaint or (category == 'PAYMENT' and ref) else TicketPriority.MEDIUM)
        add_message(t, user, 'USER', message)
        db.session.add(t)
        db.session.flush()
        desk.on_created(t, user)
        db.session.commit()
        audit('TICKET_CREATED', user.user_id, 'TICKET', t.public_id, details={'category': category})
        return ok({'ticket': serialize_ticket(t, messages=True),
                   'message': f'Request {t.reference} sent. Our support team will reply here and by email.'}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'help/create')


@router.get('/tickets/{ticket_id}', summary='One support request')
def get_ticket(ticket_id: str, auth: Auth = Depends(auth_required)):
    t = _own(auth, ticket_id)
    return ok({'ticket': serialize_ticket(t, messages=True)}) if t else fail('Request not found.', 404, code='NOT_FOUND')


@router.post('/tickets/{ticket_id}/messages', summary='Reply on a support request', status_code=201,
             dependencies=[rate_limit('20 per minute')])
def reply(ticket_id: str, payload: Optional[TicketMessageIn] = None, auth: Auth = Depends(auth_required)):
    try:
        t = _own(auth, ticket_id)
        if t is None:
            return fail('Request not found.', 404, code='NOT_FOUND')
        if t.status == TicketStatus.CLOSED:
            return fail('This request is closed. Raise a new one if you still need help.', 409, code='TICKET_CLOSED')
        message, err = validate_message(body_dict(payload).get('message'))
        if err:
            return _invalid({'message': err})
        add_message(t, auth.user, 'USER', message)
        desk.customer_replied(t)                        # back to support (also reopens a resolved request)
        db.session.commit()
        return ok({'ticket': serialize_ticket(t, messages=True)}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'help/reply')


@router.post('/tickets/{ticket_id}/close', summary='Close a support request')
def close(ticket_id: str, auth: Auth = Depends(auth_required)):
    try:
        t = _own(auth, ticket_id)
        if t is None:
            return fail('Request not found.', 404, code='NOT_FOUND')
        if t.status != TicketStatus.CLOSED:
            t.status, t.closed_at = TicketStatus.CLOSED, utcnow()
            db.session.commit()
            audit('TICKET_CLOSED', auth.user.user_id, 'TICKET', t.public_id, details={'by': 'customer'})
        return ok({'ticket': serialize_ticket(t, messages=True), 'message': 'Request closed.'})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'help/close')


@router.get('/tickets/{ticket_id}/attachments/{attachment_id}', summary='Download a file attached to a reply')
def attachment(ticket_id: str, attachment_id: str, auth: Auth = Depends(auth_required)):
    t = _own(auth, ticket_id)
    a = TicketAttachments.query.filter_by(public_id=str(attachment_id)[:32], ticket_id=t.ticket_id).first() if t else None
    # Files on internal staff notes are never available to the customer.
    if a is None or a.message is None or a.message.is_internal:
        return fail('File not found.', 404, code='NOT_FOUND')
    return file_response(a)


def file_response(a):
    safe = a.filename.replace('"', '')
    return Response(content=a.data, media_type=a.content_type, headers={
        'Content-Disposition': f'attachment; filename="{safe}"', 'X-Content-Type-Options': 'nosniff',
        'Cache-Control': 'private, no-store', 'Content-Security-Policy': "default-src 'none'; sandbox"})
