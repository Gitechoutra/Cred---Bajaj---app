"""Support desk: tickets, customer payments and payment issues, shared by the customer Help API
(routes/help) and the Admin / Support portals (routes/staff/desk_routes.py)."""

import re
import secrets
from datetime import timedelta

from sqlalchemy import case, func, or_

from portal import db
from portal.helpers.validators import money
from portal.models.base import iso, utcnow
from portal.models.bill_pay import BillPayments, FulfilmentStatus, PaymentStatus, RefundStatus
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
    """Is `ref` the transaction id of one of this customer's bill payments?"""
    return bool(BillPayments.query.filter_by(user_id=user_id, receipt_number=ref).first())


def serialize_message(m, for_staff=False):
    if m.author_role == 'USER':
        name = (m.author.full_name if m.author else None) if for_staff else 'You'
    elif m.author_role == 'SYSTEM':
        name = 'Kredo (automatic)' if for_staff else 'Kredo Support'
    else:
        # Staff see who answered; customers see the team, not an individual's account name.
        name = ((m.author.full_name if m.author else None) or m.author_role.title()) if for_staff else 'Kredo Support'
    out = {'id': m.public_id, 'author_role': m.author_role, 'author_name': name, 'body': m.body,
           'created_at': iso(m.created_at),
           'attachments': [{'id': a.public_id, 'filename': a.filename, 'content_type': a.content_type, 'size': a.size}
                           for a in m.attachments]}
    if for_staff:
        out['internal'] = bool(m.is_internal)
    return out


def visible_messages(t, for_staff=False):
    """Customers never see internal notes."""
    return list(t.messages) if for_staff else [m for m in t.messages if not m.is_internal]


def serialize_ticket(t, messages=False, for_staff=False):
    msgs = visible_messages(t, for_staff)
    public = [m for m in msgs if not m.is_internal]
    last = public[-1] if public else None
    status = t.status
    out = {
        'id': t.public_id, 'reference': t.reference, 'subject': t.subject, 'category': t.category,
        'status': status, 'priority': t.priority, 'payment_ref': t.payment_ref,
        'created_at': iso(t.created_at), 'updated_at': iso(t.updated_at), 'last_message_at': iso(t.last_message_at),
        'closed_at': iso(t.closed_at), 'message_count': len(public),
        'last_author_role': last.author_role if last else None,
        'awaiting_reply_from': 'SUPPORT' if status in TicketStatus.SUPPORT_TURN else
                               'CUSTOMER' if status == TicketStatus.WAITING_ON_CUSTOMER else None,
    }
    if for_staff:
        from portal.helpers.desk import sla_state, staff_brief
        u = t.user
        out['customer'] = {'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email,
                           'mobile_number': u.masked_mobile, 'status': u.status} if u else None
        out['assignee'] = staff_brief(t.assignee)
        out['assigned_at'] = iso(t.assigned_at)
        out['accepted_at'] = iso(t.accepted_at)
        out['source'] = t.source
        out['created_by'] = staff_brief(t.creator)
        out['escalation_level'] = t.escalation_level
        out['escalated_at'] = iso(t.escalated_at)
        out['sla'] = sla_state(t)
        out['note_count'] = sum(1 for m in msgs if m.is_internal)
        out['attachment_count'] = len(t.attachments)
    if messages:
        out['messages'] = [serialize_message(m, for_staff) for m in msgs]
    return out


def add_message(t, author, role, body):
    now = utcnow()
    t.messages.append(TicketMessages(author_user_id=author.user_id if author else None, author_role=role, body=body,
                                     created_at=now))
    t.last_message_at = now


SORTS = ('urgency', 'newest', 'oldest', 'updated', 'due')


def tickets_query(status='', q='', assignee='', me=None, priority='', category='', source='', sla='', sort='', viewer=None):
    """`assignee`: '' (anyone) | 'me' (needs `me`, the staff user id) | 'unassigned' | a staff public id.
    `viewer` (a staff user) limits Support agents to their own tickets and the unassigned queue."""
    from portal.helpers.desk import priority_rank, sla_filter, visible_tickets
    from portal.models.support import TicketPriority, TicketSource
    from portal.models.users import Users
    query = SupportTickets.query
    if viewer is not None:
        query = visible_tickets(query, viewer)
    assignee = (assignee or '').strip()[:32]
    if assignee == 'unassigned':
        query = query.filter(SupportTickets.assigned_to.is_(None))
    elif assignee == 'me' and me is not None:
        query = query.filter(SupportTickets.assigned_to == me)
    elif assignee and assignee != 'me':
        staff = Users.query.filter_by(public_id=assignee).first()
        query = query.filter(SupportTickets.assigned_to == (staff.user_id if staff else -1))
    status = (status or 'ACTIVE').upper()
    if status == 'ALL':
        pass
    elif status == 'UNRESOLVED':
        query = query.filter(SupportTickets.status.notin_([TicketStatus.RESOLVED, TicketStatus.CLOSED]))
    elif status == 'NEEDS_REPLY':
        query = query.filter(SupportTickets.status.in_(TicketStatus.SUPPORT_TURN))
    elif status not in TicketStatus.CHOICES:              # ACTIVE (default)
        query = query.filter(SupportTickets.status.in_(TicketStatus.ACTIVE))
    else:
        query = query.filter(SupportTickets.status == status)
    priority = (priority or '').upper()
    if priority in TicketPriority.CHOICES:
        query = query.filter(SupportTickets.priority == priority)
    category = (category or '').upper()
    if category in TicketCategory.CHOICES:
        query = query.filter(SupportTickets.category == category)
    source = (source or '').upper()
    if source in TicketSource.CHOICES:
        query = query.filter(SupportTickets.source == source)
    sla = (sla or '').upper()
    if sla in ('BREACHED', 'AT_RISK', 'ON_TRACK'):
        query = sla_filter(query, sla)
    q = (q or '').strip()[:60]
    if q:
        like = f'%{q.lower()}%'
        conds = [func.lower(SupportTickets.subject).like(like), func.lower(SupportTickets.reference).like(like),
                 func.lower(Users.email).like(like), func.lower(Users.full_name).like(like),
                 func.lower(func.coalesce(SupportTickets.payment_ref, '')).like(like), Users.public_id == q,
                 SupportTickets.public_id == q]
        digits = re.sub(r'\D', '', q)
        if len(digits) >= 4:
            conds.append(Users.mobile_number.like(f'%{digits}%'))
        query = query.join(Users, Users.user_id == SupportTickets.user_id).filter(or_(*conds))
    sort = (sort or 'urgency').lower()
    T = SupportTickets
    if sort == 'newest':
        return query.order_by(T.created_at.desc(), T.ticket_id.desc())
    if sort == 'oldest':
        return query.order_by(T.created_at.asc(), T.ticket_id.asc())
    if sort == 'updated':
        return query.order_by(T.last_message_at.desc())
    due = func.coalesce(case((T.first_response_at.is_(None), T.response_due_at), else_=T.resolution_due_at), T.created_at)
    if sort == 'due':
        return query.order_by(due.asc())
    # Urgency (default): most urgent priority first, then the nearest SLA deadline.
    return query.order_by(priority_rank().desc(), due.asc(), T.created_at.asc())


def ticket_counts(query=None):
    base = query if query is not None else db.session.query(SupportTickets)
    rows = dict(base.with_entities(SupportTickets.status, func.count(SupportTickets.ticket_id))
                .group_by(SupportTickets.status).order_by(None).all())
    g = lambda k: rows.get(k, 0)                              # noqa: E731
    return {'open': g(TicketStatus.OPEN), 'assigned': g(TicketStatus.ASSIGNED), 'in_progress': g(TicketStatus.IN_PROGRESS),
            'waiting_on_customer': g(TicketStatus.WAITING_ON_CUSTOMER), 'escalated': g(TicketStatus.ESCALATED),
            'resolved': g(TicketStatus.RESOLVED), 'closed': g(TicketStatus.CLOSED),
            'needs_reply': sum(g(s) for s in TicketStatus.SUPPORT_TURN),
            'active': sum(g(s) for s in TicketStatus.ACTIVE), 'all': sum(rows.values())}


# ── payments, for staff ─────────────────────────────────────────────────────

def staff_bill_row(p):
    """A bill payment as staff see it: the customer's receipt plus who the customer is."""
    from portal.routes.bills.routes import serialize_payment
    return {**serialize_payment(p), 'kind': 'BILL', 'customer': _who(p_user(p))}


def p_user(p):
    from portal.models.users import Users
    return db.session.get(Users, p.user_id)


def _who(u):
    return {'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email} if u else None


def customer_payments(user_id, limit=50):
    bills = (BillPayments.query.filter(BillPayments.user_id == user_id, BillPayments.status != PaymentStatus.CANCELLED)
             .order_by(BillPayments.created_at.desc()).limit(limit).all())
    return {'bills': [staff_bill_row(p) for p in bills]}


def payment_issues(days=30):
    """Failed payments, payments stuck in progress for over 30 minutes, and bill refunds."""
    since, stale = utcnow() - timedelta(days=days), utcnow() - STUCK_AFTER
    S, F = PaymentStatus, FulfilmentStatus
    failed = [staff_bill_row(p) for p in BillPayments.query.filter(
        or_(BillPayments.status == S.FAILED, BillPayments.fulfilment_status == F.FAILED), BillPayments.created_at >= since)
        .order_by(BillPayments.created_at.desc()).limit(50)]
    stuck = [staff_bill_row(p) for p in BillPayments.query.filter(
        BillPayments.created_at <= stale, BillPayments.created_at >= since,
        or_(BillPayments.status == S.PENDING,
            (BillPayments.status == S.SUCCESS) & BillPayments.fulfilment_status.in_([F.NOT_STARTED, F.PENDING])))]
    refunds = [staff_bill_row(p) for p in BillPayments.query.filter(BillPayments.refund_status != RefundStatus.NONE,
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
