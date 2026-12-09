"""Support desk engine: SLA rules, permissions, ticket history, assignment, escalation, staff
notifications, attachments, the periodic sweep (SLA breaches, overlooked tickets) and tickets opened
automatically for payments that failed after the customer's money was taken.

Roles
    ADMIN            everything: every ticket, (re)assignment, escalations, agents, SLA rules
    SUPPORT · SENIOR every ticket; handles escalations; accepts / resolves complex tickets
    SUPPORT · AGENT  tickets assigned to them and the unassigned queue; replies, internal notes,
                     accept, escalation requests
"""

import base64
import binascii
import re
import threading
import time
from datetime import timedelta

from sqlalchemy import case, func, or_

from portal import db
from portal.models.base import iso, utcnow
from portal.models.support import (
    SlaRules, StaffNotifications, StaffProfiles, SupportTickets, TicketAttachments, TicketEscalations, TicketEvents,
    TicketMessages, TicketPriority, TicketSource, TicketStatus,
)
from portal.models.users import UserRole, Users, UserStatus
from portal.settings import app_logger

# ── constants ───────────────────────────────────────────────────────────────

# minutes: (first response, resolution). Admins can change them (sla_rules table).
DEFAULT_SLA = {'CRITICAL': (15, 240), 'HIGH': (60, 1440), 'MEDIUM': (240, 4320), 'LOW': (480, 7200)}
AT_RISK_SHARE = 0.25                 # "approaching" = less than 25% of the window left
UNASSIGNED_ALERT = timedelta(minutes=15)
LEVELS = ('AGENT', 'SENIOR')
ESCALATION_LEVELS = ('SENIOR', 'ADMIN')
ESCALATION_REASONS = {
    'COMPLEX_ISSUE': 'Complex issue needs a senior',
    'PAYMENT_UNRESOLVED': 'Payment problem not resolved',
    'REFUND_ISSUE': 'Refund problem',
    'CUSTOMER_COMPLAINT': 'Customer complaint / unhappy customer',
    'SLA_RISK': 'At risk of missing the SLA',
    'NEEDS_AUTHORISATION': 'Needs Admin authorisation',
    'OTHER': 'Other',
}
MAX_ATTACHMENTS = 3
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
_SIGNATURES = [(b'\x89PNG\r\n\x1a\n', 'image/png'), (b'\xff\xd8\xff', 'image/jpeg'), (b'%PDF-', 'application/pdf'),
               (b'GIF87a', 'image/gif'), (b'GIF89a', 'image/gif')]


class DeskError(Exception):
    def __init__(self, message, status=400, code='VALIDATION_ERROR', field=None):
        super().__init__(message)
        self.message, self.status, self.code, self.field = message, status, code, field


# ── SLA ─────────────────────────────────────────────────────────────────────

def sla_rules():
    rules = {p: {'priority': p, 'first_response_minutes': f, 'resolution_minutes': r, 'custom': False,
                 'updated_at': None} for p, (f, r) in DEFAULT_SLA.items()}
    for row in SlaRules.query.all():
        if row.priority in rules:
            rules[row.priority].update(first_response_minutes=row.first_response_minutes,
                                       resolution_minutes=row.resolution_minutes, custom=True, updated_at=iso(row.updated_at))
    return rules


def apply_sla(t, rules=None):
    """Deadlines for the ticket's priority, measured from when it was raised."""
    r = (rules or sla_rules())[t.priority if t.priority in DEFAULT_SLA else 'MEDIUM']
    start = t.created_at or utcnow()
    t.response_due_at = start + timedelta(minutes=r['first_response_minutes'])
    t.resolution_due_at = start + timedelta(minutes=r['resolution_minutes'])
    now = utcnow()
    # A deadline moved into the future (e.g. lower priority) un-flags a breach that no longer applies.
    if t.first_response_at is None and t.response_due_at > now:
        t.response_breached = False
    if t.resolved_at is None and t.resolution_due_at > now:
        t.resolution_breached = False


def _clock(due, start, done, breached, now):
    if done is not None:
        return 'MET' if (due is None or done <= due) and not breached else 'BREACHED'
    if due is None:
        return 'NONE'
    if breached or now > due:
        return 'BREACHED'
    window = max((due - start).total_seconds(), 1) if start else 1
    return 'AT_RISK' if (due - now).total_seconds() <= window * AT_RISK_SHARE else 'ON_TRACK'


def sla_state(t, now=None):
    now = now or utcnow()
    closed = t.status in (TicketStatus.RESOLVED, TicketStatus.CLOSED)
    response = _clock(t.response_due_at, t.created_at, t.first_response_at, t.response_breached, now)
    resolution = _clock(t.resolution_due_at, t.created_at, t.resolved_at or (t.closed_at if closed else None),
                        t.resolution_breached, now)
    states = [s for s in (response if t.first_response_at is None else None, resolution if not closed else None) if s]
    overall = 'BREACHED' if 'BREACHED' in states else 'AT_RISK' if 'AT_RISK' in states else 'ON_TRACK' if states else (
        'BREACHED' if t.response_breached or t.resolution_breached else 'MET')
    nxt = None
    if not closed:
        nxt = t.response_due_at if t.first_response_at is None else t.resolution_due_at
    return {'response': response, 'resolution': resolution, 'overall': overall,
            'response_due_at': iso(t.response_due_at), 'resolution_due_at': iso(t.resolution_due_at),
            'first_response_at': iso(t.first_response_at), 'resolved_at': iso(t.resolved_at),
            'next_due_at': iso(nxt),
            'first_response_minutes': round((t.first_response_at - t.created_at).total_seconds() / 60)
            if t.first_response_at and t.created_at else None,
            'resolution_minutes': round((t.resolved_at - t.created_at).total_seconds() / 60)
            if t.resolved_at and t.created_at else None}


def sla_filter(query, which, now=None):
    """BREACHED | AT_RISK | ON_TRACK, for active tickets (SQL, approximate the same rules as sla_state)."""
    now = now or utcnow()
    T = SupportTickets
    active = T.status.in_(TicketStatus.ACTIVE)
    resp_open = T.first_response_at.is_(None)
    breached = or_(T.response_breached.is_(True), T.resolution_breached.is_(True),
                   resp_open & (T.response_due_at < now), T.resolution_due_at < now)
    if which == 'BREACHED':
        return query.filter(active, breached)
    # At risk: the next deadline is within 25% of its window. Approximated with the fixed per-priority windows.
    rules = sla_rules()
    risk = []
    for p, r in rules.items():
        resp_soon = now + timedelta(minutes=r['first_response_minutes'] * AT_RISK_SHARE)
        res_soon = now + timedelta(minutes=r['resolution_minutes'] * AT_RISK_SHARE)
        risk.append((T.priority == p) & or_(resp_open & (T.response_due_at <= resp_soon),
                                            ~resp_open & (T.resolution_due_at <= res_soon)))
    if which == 'AT_RISK':
        return query.filter(active, ~breached, or_(*risk))
    if which == 'ON_TRACK':
        return query.filter(active, ~breached, ~or_(*risk))
    return query


def priority_rank():
    return case(*[(SupportTickets.priority == p, n) for p, n in TicketPriority.RANK.items()], else_=0)


# ── staff, levels, permissions ──────────────────────────────────────────────

def profile(u, create=False):
    p = db.session.get(StaffProfiles, u.user_id) if u else None
    if p is None and create and u is not None:
        p = StaffProfiles(user_id=u.user_id, level='AGENT', available=True, max_active_tickets=15)
        db.session.add(p)
    return p


def level_of(u):
    if u is None:
        return None
    if u.role == UserRole.ADMIN:
        return 'ADMIN'
    p = profile(u)
    return p.level if p else 'AGENT'


def is_senior(u):
    return level_of(u) in ('SENIOR', 'ADMIN')


def staff_brief(u):
    if u is None:
        return None
    return {'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email, 'role': u.role, 'level': level_of(u)}


def active_staff(levels=None):
    rows = Users.query.filter(Users.role.in_(UserRole.STAFF), Users.status == UserStatus.ACTIVE).all()
    return [u for u in rows if levels is None or level_of(u) in levels]


def admins():
    return active_staff(('ADMIN',))


def seniors():
    return active_staff(('SENIOR',))


def agents(available_only=False):
    out = []
    for u in active_staff(('AGENT', 'SENIOR')):
        p = profile(u)
        if not available_only or p is None or p.available:
            out.append(u)
    return out


def workload(user_ids=None):
    q = (db.session.query(SupportTickets.assigned_to, func.count(SupportTickets.ticket_id))
         .filter(SupportTickets.status.in_(TicketStatus.ACTIVE), SupportTickets.assigned_to.isnot(None)))
    if user_ids is not None:
        q = q.filter(SupportTickets.assigned_to.in_(list(user_ids) or [-1]))
    return dict(q.group_by(SupportTickets.assigned_to).all())


def _raised_by(t, u):
    return any(e.raised_by == u.user_id for e in t.escalations)


def open_escalation(t):
    return next((e for e in reversed(t.escalations) if e.status == 'OPEN'), None)


def can_view(u, t):
    if is_senior(u):
        return True
    return t.assigned_to in (None, u.user_id) or _raised_by(t, u)


def permissions(u, t):
    """What `u` may do with ticket `t` (also sent to the UI so it only offers allowed actions)."""
    lvl = level_of(u)
    mine, unassigned = t.assigned_to == u.user_id, t.assigned_to is None
    closed = t.status == TicketStatus.CLOSED
    escalated = t.status == TicketStatus.ESCALATED
    esc = open_escalation(t)
    if lvl == 'ADMIN':
        act = True
    elif lvl == 'SENIOR':
        act = mine or unassigned or escalated
    else:
        act = (mine or unassigned) and not escalated
    handle_esc = esc is not None and (lvl == 'ADMIN' or (lvl == 'SENIOR' and esc.level == 'SENIOR'))
    return {
        'view': can_view(u, t),
        'reply': act and not closed,
        'note': can_view(u, t),
        'status': act,
        'priority': act and not closed,
        'assign': lvl == 'ADMIN' and not closed,
        'accept': not closed and not (mine and t.accepted_at) and (
            unassigned or (mine and not t.accepted_at) or (escalated and lvl in ('SENIOR', 'ADMIN'))),
        'escalate': act and not closed and not escalated and t.status != TicketStatus.RESOLVED,
        'handle_escalation': handle_esc,
    }


def visible_tickets(query, u):
    if is_senior(u):
        return query
    raised = db.session.query(TicketEscalations.ticket_id).filter(TicketEscalations.raised_by == u.user_id)
    return query.filter(or_(SupportTickets.assigned_to == u.user_id, SupportTickets.assigned_to.is_(None),
                            SupportTickets.ticket_id.in_(raised)))


# ── history & notifications ─────────────────────────────────────────────────

def log_event(t, kind, actor=None, **details):
    ev = TicketEvents(ticket_id=t.ticket_id, actor_id=actor.user_id if actor else None, kind=kind,
                      details={k: v for k, v in details.items() if v is not None} or None, created_at=utcnow())
    t.events.append(ev)
    return ev


def ticket_link(u, t):
    return f"/{'admin' if u.role == UserRole.ADMIN else 'support'}/tickets/{t.public_id}"


def notify(recipients, kind, title, body=None, t=None, exclude=None):
    """In-app notification for each active staff member in `recipients` (deduplicated)."""
    seen = set()
    skip = exclude.user_id if exclude is not None else None
    for u in recipients:
        if u is None or u.user_id in seen or u.user_id == skip or u.role not in UserRole.STAFF or u.status != UserStatus.ACTIVE:
            continue
        seen.add(u.user_id)
        db.session.add(StaffNotifications(user_id=u.user_id, kind=kind, title=title[:160], body=(body or '')[:500] or None,
                                          ticket_id=t.ticket_id if t is not None else None,
                                          link=ticket_link(u, t) if t is not None else None, created_at=utcnow()))
    return len(seen)


def serialize_notification(n):
    return {'id': n.public_id, 'kind': n.kind, 'title': n.title, 'body': n.body, 'link': n.link,
            'read': n.read_at is not None, 'created_at': iso(n.created_at)}


def serialize_event(e):
    a = e.actor
    return {'id': e.event_id, 'kind': e.kind, 'details': e.details or {}, 'created_at': iso(e.created_at),
            'actor': ({'full_name': a.full_name, 'role': a.role, 'level': level_of(a)} if a and a.role in UserRole.STAFF
                      else {'full_name': a.full_name, 'role': a.role} if a else None)}


def serialize_escalation(e):
    return {'id': e.public_id, 'level': e.level, 'reason': e.reason, 'reason_label': ESCALATION_REASONS.get(e.reason, e.reason),
            'details': e.details, 'automatic': e.automatic, 'status': e.status, 'raised_at': iso(e.raised_at),
            'raised_by': staff_brief(e.raiser), 'handled_by': staff_brief(e.handler), 'resolution': e.resolution,
            'resolved_at': iso(e.resolved_at)}


# ── lifecycle ───────────────────────────────────────────────────────────────

def label(t):
    return f'{t.reference} · {t.subject}'


def on_created(t, actor=None):
    """A new ticket (customer, complaint, payment failure or staff-logged): SLA, history, alerts."""
    if t.created_at is None:
        t.created_at = utcnow()
    apply_sla(t)
    log_event(t, 'CREATED', actor, source=t.source, priority=t.priority, category=t.category)
    pool = agents(available_only=True) or admins()
    notify(pool, 'NEW_TICKET', f'New ticket {t.reference}', f'{t.subject} · {t.priority.title()} priority', t, exclude=actor)
    if t.priority == TicketPriority.CRITICAL:
        flag_critical(t, actor)


def flag_critical(t, actor=None):
    log_event(t, 'CRITICAL_FLAGGED', actor)
    notify(admins() + seniors(), 'CRITICAL_TICKET', f'Critical ticket {t.reference} needs immediate attention',
           t.subject, t, exclude=actor)


def set_status(t, status, actor=None, note=None):
    if status not in TicketStatus.CHOICES:
        raise DeskError('Choose a valid status.', field='status')
    if status == TicketStatus.ESCALATED and t.status != TicketStatus.ESCALATED:
        raise DeskError('Use Escalate to send a ticket to senior support or Admin.', field='status')
    if status == TicketStatus.ASSIGNED and t.assigned_to is None:
        raise DeskError('Assign the ticket to someone first.', field='status')
    old = t.status
    if old == status:
        return False
    now = utcnow()
    t.status = status
    t.closed_at = now if status == TicketStatus.CLOSED else None
    if status in (TicketStatus.RESOLVED, TicketStatus.CLOSED):
        t.resolved_at = t.resolved_at or now
        if t.resolution_due_at and t.resolved_at > t.resolution_due_at:
            t.resolution_breached = True
        esc = open_escalation(t)
        if esc is not None:                                  # resolving the ticket settles its escalation
            esc.status, esc.handled_by, esc.resolved_at = 'RESOLVED', actor.user_id if actor else None, now
            esc.resolution = esc.resolution or f'Ticket {status.lower()}.'
        t.escalation_level = None
    else:
        t.resolved_at = None
        if old == TicketStatus.ESCALATED:
            esc = open_escalation(t)
            if esc is not None:
                esc.status, esc.handled_by, esc.resolved_at = 'RESOLVED', actor.user_id if actor else None, now
                esc.resolution = esc.resolution or 'Returned to the queue.'
            t.escalation_level = None
    log_event(t, 'STATUS_CHANGED', actor, **{'from': old, 'to': status, 'note': note})
    return True


def set_priority(t, priority, actor=None):
    priority = str(priority or '').upper()
    if priority == 'NORMAL':                                   # the old two-level scale
        priority = TicketPriority.MEDIUM
    if priority not in TicketPriority.CHOICES:
        raise DeskError('Choose Low, Medium, High or Critical.', field='priority')
    if priority == t.priority:
        return False
    old, t.priority = t.priority, priority
    apply_sla(t)
    log_event(t, 'PRIORITY_CHANGED', actor, **{'from': old, 'to': priority})
    if priority == TicketPriority.CRITICAL:
        flag_critical(t, actor)
    return True


def assign(t, who, actor):
    """Admin assigns / reassigns (who=None unassigns). The assignee must accept unless they assigned themselves."""
    if who is not None and (who.role not in UserRole.STAFF or who.status != UserStatus.ACTIVE):
        raise DeskError('Choose an active staff member.', field='assignee')
    prev = t.assignee
    if (prev.user_id if prev else None) == (who.user_id if who else None):
        return False
    now = utcnow()
    if who is None:
        t.assigned_to = t.assigned_at = t.accepted_at = None
        if t.status in (TicketStatus.ASSIGNED, TicketStatus.IN_PROGRESS):
            t.status = TicketStatus.OPEN
        log_event(t, 'UNASSIGNED', actor, previous=prev.full_name if prev else None)
    else:
        t.assigned_to, t.assigned_at = who.user_id, now
        self_assigned = actor is not None and who.user_id == actor.user_id
        t.accepted_at = now if self_assigned else None
        if t.status in (TicketStatus.OPEN, TicketStatus.ASSIGNED, TicketStatus.IN_PROGRESS):
            t.status = TicketStatus.IN_PROGRESS if self_assigned else TicketStatus.ASSIGNED
        log_event(t, 'REASSIGNED' if prev else 'ASSIGNED', actor, to=who.full_name, to_id=who.public_id,
                  previous=prev.full_name if prev else None)
        if not self_assigned:
            notify([who], 'ASSIGNED', f'{t.reference} was assigned to you', f'{t.subject} · {t.priority.title()} priority', t)
    if prev is not None and (who is None or prev.user_id != who.user_id):
        notify([prev], 'REASSIGNED', f'{t.reference} was reassigned',
               f"Now with {who.full_name}" if who else 'Returned to the unassigned queue', t, exclude=actor)
    return True


def accept(t, actor):
    p = permissions(actor, t)
    if not p['accept']:
        raise DeskError('You can only accept unassigned tickets or tickets assigned to you.', 403, 'FORBIDDEN')
    now = utcnow()
    prev = t.assignee
    t.assigned_to, t.accepted_at = actor.user_id, now
    if prev is None or prev.user_id != actor.user_id:
        t.assigned_at = now
    if t.status in (TicketStatus.OPEN, TicketStatus.ASSIGNED):
        t.status = TicketStatus.IN_PROGRESS
    log_event(t, 'ACCEPTED', actor, previous=prev.full_name if prev and prev.user_id != actor.user_id else None)
    if prev is not None and prev.user_id != actor.user_id:
        notify([prev], 'REASSIGNED', f'{t.reference} was taken over by {actor.full_name}', t.subject, t)


def staff_replied(t, actor):
    now = utcnow()
    if t.first_response_at is None:
        t.first_response_at = now
        if t.response_due_at and now > t.response_due_at:
            t.response_breached = True
    if t.assigned_to is None:                                # whoever answers first owns the ticket
        t.assigned_to, t.assigned_at, t.accepted_at = actor.user_id, now, now


def customer_replied(t):
    """The customer wrote again: back to support (re-opens a resolved request)."""
    old = t.status
    if t.status != TicketStatus.ESCALATED:
        t.status = TicketStatus.IN_PROGRESS if t.assigned_to else TicketStatus.OPEN
    t.resolved_at = None
    log_event(t, 'CUSTOMER_REPLIED', t.user, **{'from': old, 'to': t.status})
    if t.assignee is not None:
        notify([t.assignee], 'CUSTOMER_REPLY', f'{t.user.full_name if t.user else "The customer"} replied on {t.reference}',
               t.subject, t)


def escalate(t, actor, level, reason, details, automatic=False):
    level = str(level or '').upper()
    if level not in ESCALATION_LEVELS:
        raise DeskError('Escalate to Senior support or Admin.', field='level')
    reason = str(reason or '').upper()
    if reason not in ESCALATION_REASONS:
        raise DeskError('Choose the reason for escalating.', field='reason')
    details = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(details or '')).strip()
    if len(details) < 10:
        raise DeskError('Explain what has been tried and what is needed (at least 10 characters).', field='details')
    if t.status in (TicketStatus.CLOSED, TicketStatus.RESOLVED):
        raise DeskError('Reopen the ticket before escalating it.', 409, 'TICKET_CLOSED')
    if open_escalation(t) is not None:
        raise DeskError('This ticket is already escalated.', 409, 'ALREADY_ESCALATED')
    now = utcnow()
    e = TicketEscalations(level=level, reason=reason, details=details[:4000], automatic=automatic,
                          raised_by=actor.user_id if actor else None, raised_at=now, status='OPEN')
    t.escalations.append(e)
    old = t.status
    t.status, t.escalated_at, t.escalation_level = TicketStatus.ESCALATED, now, level
    log_event(t, 'ESCALATED', actor, level=level, reason=reason, **{'from': old})
    who = (seniors() if level == 'SENIOR' else []) + admins()
    by = actor.full_name if actor else 'the system'
    notify(who, 'ESCALATED', f'{t.reference} escalated to {"Senior support" if level == "SENIOR" else "Admin"}',
           f'{ESCALATION_REASONS[reason]} — by {by}. {details[:200]}', t, exclude=actor)
    return e


def resolve_escalation(t, actor, resolution, outcome):
    e = open_escalation(t)
    if e is None:
        raise DeskError('There is no open escalation on this ticket.', 409, 'NOT_ESCALATED')
    if not permissions(actor, t)['handle_escalation']:
        raise DeskError('Only Admin can handle an escalation to Admin.' if e.level == 'ADMIN'
                        else 'Only senior support or Admin can handle escalations.', 403, 'FORBIDDEN')
    resolution = str(resolution or '').strip()
    if len(resolution) < 5:
        raise DeskError('Write what was decided (at least 5 characters).', field='resolution')
    outcome = str(outcome or '').upper()
    if outcome not in ('RETURN', 'RESOLVE', 'TAKE_OVER'):
        raise DeskError('Choose what happens next.', field='outcome')
    now = utcnow()
    e.status, e.handled_by, e.resolution, e.resolved_at = 'RESOLVED', actor.user_id, resolution[:4000], now
    t.escalation_level = None
    log_event(t, 'ESCALATION_RESOLVED', actor, outcome=outcome, resolution=resolution[:300])
    if outcome == 'RESOLVE':
        t.status = TicketStatus.ESCALATED                      # so set_status records the change
        set_status(t, TicketStatus.RESOLVED, actor, note='Resolved by escalation review')
    elif outcome == 'TAKE_OVER':
        t.assigned_to, t.assigned_at, t.accepted_at = actor.user_id, now, now
        t.status = TicketStatus.IN_PROGRESS
    else:
        t.status = TicketStatus.IN_PROGRESS if t.assigned_to else TicketStatus.OPEN
    notify([e.raiser, t.assignee], 'ESCALATION_RESOLVED', f'Escalation on {t.reference} reviewed by {actor.full_name}',
           resolution[:300], t, exclude=actor)
    return e


# ── attachments ─────────────────────────────────────────────────────────────

def _sniff(data, name):
    for sig, ctype in _SIGNATURES:
        if data.startswith(sig):
            return ctype
    if name.lower().endswith(('.txt', '.csv', '.log')) and b'\x00' not in data[:4096]:
        try:
            data.decode('utf-8')
            return 'text/csv' if name.lower().endswith('.csv') else 'text/plain'
        except UnicodeDecodeError:
            return None
    return None


def parse_attachments(items):
    """[{filename, data (base64)}] → [(filename, content_type, bytes)]. Only PNG / JPEG / GIF / PDF / TXT / CSV, ≤ 5 MB."""
    if not items:
        return []
    if not isinstance(items, list) or len(items) > MAX_ATTACHMENTS:
        raise DeskError(f'Attach up to {MAX_ATTACHMENTS} files.', field='attachments')
    out = []
    for it in items:
        if not isinstance(it, dict):
            raise DeskError('Invalid attachment.', field='attachments')
        name = re.sub(r'[^A-Za-z0-9._ -]', '_', str(it.get('filename') or 'file'))[:120].strip(' .') or 'file'
        raw = str(it.get('data') or '')
        if ',' in raw[:100] and raw.startswith('data:'):
            raw = raw.split(',', 1)[1]
        if len(raw) > MAX_ATTACHMENT_BYTES * 4 // 3 + 8:
            raise DeskError(f'{name} is larger than 5 MB.', field='attachments')
        try:
            data = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError):
            raise DeskError(f'{name} could not be read.', field='attachments')
        if not data or len(data) > MAX_ATTACHMENT_BYTES:
            raise DeskError(f'{name} is empty or larger than 5 MB.', field='attachments')
        ctype = _sniff(data, name)
        if ctype is None:
            raise DeskError(f'{name}: only images (PNG, JPEG, GIF), PDF, TXT and CSV files can be attached.', field='attachments')
        out.append((name, ctype, data))
    return out


def serialize_attachment(a):
    return {'id': a.public_id, 'filename': a.filename, 'content_type': a.content_type, 'size': a.size,
            'created_at': iso(a.created_at)}


def add_staff_message(t, actor, body, internal, files):
    now = utcnow()
    m = TicketMessages(author_user_id=actor.user_id, author_role=actor.role, body=body, is_internal=internal, created_at=now)
    t.messages.append(m)
    for name, ctype, data in files:
        att = TicketAttachments(filename=name, content_type=ctype, size=len(data), data=data, uploaded_by=actor.user_id,
                                created_at=now)
        t.attachments.append(att)
        m.attachments.append(att)
    if not internal:
        t.last_message_at = now
    return m


# ── periodic sweep ──────────────────────────────────────────────────────────

_last_sweep = [0.0]
_lock = threading.Lock()


def sweep(now=None):
    """Flag SLA breaches, alert on tickets nobody picked up, open tickets for failed payments. Idempotent."""
    now = now or utcnow()
    stats = {'response_breached': 0, 'resolution_breached': 0, 'unassigned_alerts': 0, 'payment_tickets': 0}
    T = SupportTickets
    for t in T.query.filter(T.status.in_(TicketStatus.SUPPORT_TURN), T.first_response_at.is_(None),
                            T.response_breached.is_(False), T.response_due_at < now).limit(200):
        t.response_breached = True
        log_event(t, 'SLA_RESPONSE_BREACHED', None, due=iso(t.response_due_at))
        notify(admins() + ([t.assignee] if t.assignee else []), 'SLA_BREACH',
               f'SLA breached: no first response on {t.reference}', f'{t.subject} · {t.priority.title()} priority', t)
        stats['response_breached'] += 1
    for t in T.query.filter(T.status.in_(TicketStatus.ACTIVE), T.resolution_breached.is_(False),
                            T.resolution_due_at < now).limit(200):
        t.resolution_breached = True
        log_event(t, 'SLA_RESOLUTION_BREACHED', None, due=iso(t.resolution_due_at))
        notify(admins() + ([t.assignee] if t.assignee else []), 'SLA_BREACH',
               f'SLA breached: {t.reference} not resolved in time', f'{t.subject} · {t.priority.title()} priority', t)
        stats['resolution_breached'] += 1
    for t in T.query.filter(T.status == TicketStatus.OPEN, T.assigned_to.is_(None), T.unassigned_alerted_at.is_(None),
                            T.created_at < now - UNASSIGNED_ALERT).limit(200):
        t.unassigned_alerted_at = now
        log_event(t, 'UNASSIGNED_ALERT', None)
        notify(admins() + seniors(), 'UNASSIGNED', f'{t.reference} has not been picked up',
               f'Unassigned for over {int(UNASSIGNED_ALERT.total_seconds() // 60)} minutes · {t.subject}', t)
        stats['unassigned_alerts'] += 1
    db.session.commit()
    stats['payment_tickets'] = sync_payment_failure_tickets()
    return stats


def sweep_if_due(min_interval=30):
    """Run the sweep at most every `min_interval` seconds (called on desk requests and by the scheduler)."""
    if time.monotonic() - _last_sweep[0] < min_interval or not _lock.acquire(blocking=False):
        return None
    try:
        _last_sweep[0] = time.monotonic()
        return sweep()
    except Exception:                                    # noqa: BLE001  never break the request
        db.session.rollback()
        app_logger.exception('[desk] sweep failed')
        return None
    finally:
        _lock.release()


def sync_payment_failure_tickets(days=7):
    """One ticket per bill payment where the customer was charged but the bill was not paid (biller failed), or
    the refund failed. Skipped if the customer already raised a ticket about that payment."""
    from portal.helpers.support import new_reference
    from portal.models.bill_pay import BillPayments, FulfilmentStatus, PaymentStatus, RefundStatus
    since = utcnow() - timedelta(days=days)
    BP = BillPayments
    rows = BP.query.filter(BP.created_at >= since, BP.status == PaymentStatus.SUCCESS,
                           or_(BP.fulfilment_status == FulfilmentStatus.FAILED, BP.refund_status == RefundStatus.FAILED)).limit(100).all()
    made = 0
    for p in rows:
        existing = SupportTickets.query.filter_by(payment_ref=p.receipt_number).order_by(SupportTickets.ticket_id.desc()).first()
        refund_failed = p.refund_status == RefundStatus.FAILED
        if existing is not None:
            if (refund_failed and existing.source == TicketSource.PAYMENT_FAILURE and existing.status in TicketStatus.ACTIVE
                    and existing.priority != TicketPriority.CRITICAL):
                set_priority(existing, TicketPriority.CRITICAL, None)
                db.session.commit()
            continue
        customer = db.session.get(Users, p.user_id)
        if customer is None or customer.status == UserStatus.DELETED:
            continue
        amount = f'₹{p.total:,.2f}'
        t = SupportTickets(reference=new_reference(), user_id=p.user_id, category='PAYMENT', payment_ref=p.receipt_number,
                           subject=f'Payment {p.receipt_number} to {p.biller_name or "a biller"} failed'[:120],
                           status=TicketStatus.OPEN, source=TicketSource.PAYMENT_FAILURE,
                           priority=TicketPriority.CRITICAL if refund_failed else TicketPriority.HIGH, created_at=utcnow())
        t.messages.append(TicketMessages(author_role='SYSTEM', created_at=t.created_at, body=(
            f'Your payment of {amount} ({p.receipt_number}) was collected, but the bill could not be paid'
            + (' and the automatic refund did not go through' if refund_failed else '')
            + '. Our support team has opened this request and will update you here.')))
        t.last_message_at = t.created_at
        db.session.add(t)
        db.session.flush()
        on_created(t)
        db.session.commit()
        made += 1
    return made


# ── distribution ────────────────────────────────────────────────────────────

def distribute(actor):
    """Assign every unassigned active ticket (most urgent first) to the available agent with the fewest active
    tickets, within each agent's capacity."""
    pool = []
    for u in agents(available_only=True):
        p = profile(u)
        pool.append([u, p.max_active_tickets if p else 15])
    if not pool:
        raise DeskError('No support agents are available right now.', 409, 'NO_AGENTS')
    load = workload([u.user_id for u, _ in pool])
    T = SupportTickets
    queue = (T.query.filter(T.assigned_to.is_(None), T.status.in_([TicketStatus.OPEN, TicketStatus.ESCALATED]))
             .order_by(priority_rank().desc(), T.created_at.asc()).all())
    done = []
    for t in queue:
        cands = [(load.get(u.user_id, 0), i, u) for i, (u, cap) in enumerate(pool) if load.get(u.user_id, 0) < cap]
        if t.status == TicketStatus.ESCALATED:
            cands = [c for c in cands if is_senior(c[2])]
        if not cands:
            continue
        _, _, who = min(cands)
        assign(t, who, actor)
        load[who.user_id] = load.get(who.user_id, 0) + 1
        done.append((t, who))
    return done
