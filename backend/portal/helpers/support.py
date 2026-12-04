"""Support desk: tickets, customer payments and payment issues, shared by the customer Help API
(routes/help) and the Admin / Support portals (routes/staff/desk_routes.py)."""

import re
import secrets
from datetime import timedelta

from sqlalchemy import func, or_

from portal import db
from portal.helpers.validators import money
from portal.models.base import iso, utcnow
from portal.models.bill_pay import BillPayments, FulfilmentStatus, RefundStatus
from portal.models.loan_payments import LoanPayments, PaymentStatus
from portal.models.support import SupportTickets, TicketCategory, TicketMessages, TicketStatus

SUBJECT_MIN, SUBJECT_MAX = 5, 120
MESSAGE_MIN, MESSAGE_MAX = 2, 2000
MAX_ACTIVE_TICKETS = 5
STUCK_AFTER = timedelta(minutes=30)
ROLE_LABEL = {'USER': 'You', 'SUPPORT': 'Kredo Support', 'ADMIN': 'Kredo Support'}


def clean_text(v, n):
    v = v if isinstance(v, str) else ''
    v = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', v).strip()
    return v[:n + 1]


def validate_message(v):
    m = clean_text(v, MESSAGE_MAX)
    if len(m) < MESSAGE_MIN:
        return None, 'Write a message.'
    if len(m) > MESSAGE_MAX:
        return None, f'Keep the message under {MESSAGE_MAX} characters.'
    return m, None


def new_reference():
    for _ in range(10):
        ref = 'KR-' + ''.join(secrets.choice('ABCDEFGHJKMNPQRSTUVWXYZ23456789') for _ in range(6))
        if not SupportTickets.query.filter_by(reference=ref).first():
            return ref
    raise RuntimeError('could not allocate a ticket reference')


def payment_owned(user_id, ref):
    """Is `ref` the transaction id of one of this customer's payments (EMI or bill)?"""
    return bool(LoanPayments.query.filter_by(user_id=user_id, receipt_number=ref).first()
                or BillPayments.query.filter_by(user_id=user_id, receipt_number=ref).first())


def serialize_message(m, for_staff=False):
    if m.author_role == 'USER':
        name = (m.author.full_name if m.author else None) if for_staff else 'You'
    else:
        # Staff see who answered; customers see the team, not an individual's account name.
        name = ((m.author.full_name if m.author else None) or m.author_role.title()) if for_staff else 'Kredo Support'
    return {'id': m.public_id, 'author_role': m.author_role, 'author_name': name, 'body': m.body,
            'created_at': iso(m.created_at)}


def serialize_ticket(t, messages=False, for_staff=False):
    last = t.messages[-1] if t.messages else None
    out = {
        'id': t.public_id, 'reference': t.reference, 'subject': t.subject, 'category': t.category,
        'status': t.status, 'priority': t.priority, 'payment_ref': t.payment_ref,
        'created_at': iso(t.created_at), 'updated_at': iso(t.updated_at), 'last_message_at': iso(t.last_message_at),
        'closed_at': iso(t.closed_at), 'message_count': len(t.messages),
        'last_author_role': last.author_role if last else None,
        'awaiting_reply_from': 'SUPPORT' if t.status in (TicketStatus.OPEN, TicketStatus.IN_PROGRESS) else
                               'CUSTOMER' if t.status == TicketStatus.WAITING_ON_CUSTOMER else None,
    }
    if for_staff:
        u = t.user
        out['customer'] = {'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email} if u else None
    if messages:
        out['messages'] = [serialize_message(m, for_staff) for m in t.messages]
    return out


def add_message(t, author, role, body):
    now = utcnow()
    t.messages.append(TicketMessages(author_user_id=author.user_id if author else None, author_role=role, body=body,
                                     created_at=now))
    t.last_message_at = now


def tickets_query(status='', q=''):
    query = SupportTickets.query
    status = (status or 'ACTIVE').upper()
    if status == 'ALL':
        pass
    elif status not in TicketStatus.CHOICES:              # ACTIVE (default)
        query = query.filter(SupportTickets.status.in_(TicketStatus.ACTIVE))
    else:
        query = query.filter(SupportTickets.status == status)
    q = (q or '').strip()[:60]
    if q:
        from portal.models.users import Users
        like = f'%{q.lower()}%'
        query = query.join(Users, Users.user_id == SupportTickets.user_id).filter(or_(
            func.lower(SupportTickets.subject).like(like), func.lower(SupportTickets.reference).like(like),
            func.lower(Users.email).like(like), func.lower(Users.full_name).like(like),
            func.lower(func.coalesce(SupportTickets.payment_ref, '')).like(like)))
    # High priority first, then the ones waiting longest for a reply.
    return query.order_by((SupportTickets.priority == 'HIGH').desc(), SupportTickets.last_message_at.asc())


def ticket_counts():
    rows = dict(db.session.query(SupportTickets.status, func.count(SupportTickets.ticket_id))
                .group_by(SupportTickets.status).all())
    return {'open': rows.get(TicketStatus.OPEN, 0), 'in_progress': rows.get(TicketStatus.IN_PROGRESS, 0),
            'waiting_on_customer': rows.get(TicketStatus.WAITING_ON_CUSTOMER, 0),
            'resolved': rows.get(TicketStatus.RESOLVED, 0), 'closed': rows.get(TicketStatus.CLOSED, 0),
            'needs_reply': rows.get(TicketStatus.OPEN, 0) + rows.get(TicketStatus.IN_PROGRESS, 0)}


# ── payments, for staff ─────────────────────────────────────────────────────

def _emi_row(p):
    from portal.routes.payments.routes import serialize_payment
    u = p.loan.user if p.loan else None
    return {**serialize_payment(p), 'kind': 'EMI', 'customer': _who(u)}


def _bill_row(p):
    from portal.routes.bills.routes import serialize_payment
    return {**serialize_payment(p), 'kind': 'BILL', 'customer': _who(p_user(p))}


def p_user(p):
    from portal.models.users import Users
    return db.session.get(Users, p.user_id)


def _who(u):
    return {'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email} if u else None


def customer_payments(user_id, limit=50):
    emi = (LoanPayments.query.filter(LoanPayments.user_id == user_id, LoanPayments.status != PaymentStatus.CANCELLED)
           .order_by(LoanPayments.created_at.desc()).limit(limit).all())
    bills = (BillPayments.query.filter(BillPayments.user_id == user_id, BillPayments.status != PaymentStatus.CANCELLED)
             .order_by(BillPayments.created_at.desc()).limit(limit).all())
    return {'emi': [_emi_row(p) for p in emi], 'bills': [_bill_row(p) for p in bills]}


def payment_issues(days=30):
    """Failed payments, payments stuck in progress for over 30 minutes, and bill refunds."""
    since, stale = utcnow() - timedelta(days=days), utcnow() - STUCK_AFTER
    S, F = PaymentStatus, FulfilmentStatus
    failed = [_emi_row(p) for p in LoanPayments.query.filter(LoanPayments.status == S.FAILED, LoanPayments.created_at >= since)
              .order_by(LoanPayments.created_at.desc()).limit(50)]
    failed += [_bill_row(p) for p in BillPayments.query.filter(
        or_(BillPayments.status == S.FAILED, BillPayments.fulfilment_status == F.FAILED), BillPayments.created_at >= since)
        .order_by(BillPayments.created_at.desc()).limit(50)]
    stuck = [_emi_row(p) for p in LoanPayments.query.filter(LoanPayments.status == S.PENDING, LoanPayments.created_at <= stale,
                                                            LoanPayments.created_at >= since)]
    stuck += [_bill_row(p) for p in BillPayments.query.filter(
        BillPayments.created_at <= stale, BillPayments.created_at >= since,
        or_(BillPayments.status == S.PENDING,
            (BillPayments.status == S.SUCCESS) & BillPayments.fulfilment_status.in_([F.NOT_STARTED, F.PENDING])))]
    refunds = [_bill_row(p) for p in BillPayments.query.filter(BillPayments.refund_status != RefundStatus.NONE,
                                                               BillPayments.created_at >= since)
               .order_by(BillPayments.created_at.desc()).limit(50)]
    key = lambda r: r['created_at'] or ''                         # noqa: E731
    return {'failed': sorted(failed, key=key, reverse=True), 'stuck': sorted(stuck, key=key),
            'refunds': refunds, 'days': days,
            'counts': {'failed': len(failed), 'stuck': len(stuck),
                       'refund_failed': sum(1 for r in refunds if r['refund_status'] == RefundStatus.FAILED)}}


def bill_payment_stats(since=None):
    S, F = PaymentStatus, FulfilmentStatus

    def q(*conds):
        x = db.session.query(func.count(BillPayments.bill_payment_id), func.coalesce(func.sum(BillPayments.total), 0)).filter(*conds)
        if since is not None:
            x = x.filter(BillPayments.created_at >= since)
        n, total = x.one()
        return {'count': int(n or 0), 'total': money(total or 0)}
    return {'paid': q(BillPayments.status == S.SUCCESS, BillPayments.fulfilment_status == F.SUCCESS),
            'failed': q(or_(BillPayments.status == S.FAILED, BillPayments.fulfilment_status == F.FAILED)),
            'processing': q(or_(BillPayments.status == S.PENDING,
                                (BillPayments.status == S.SUCCESS) & BillPayments.fulfilment_status.in_([F.NOT_STARTED, F.PENDING]))),
            'refunds': q(BillPayments.refund_status != RefundStatus.NONE)}


CATEGORIES = TicketCategory.CHOICES
