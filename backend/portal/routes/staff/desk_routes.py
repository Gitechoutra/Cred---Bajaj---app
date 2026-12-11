"""Support desk endpoints, added to both staff portals (Admin and Support). What each account may do is
decided per ticket by portal/helpers/desk.py `permissions` (Admin · Senior support · Support agent).

Tickets
    GET   /{portal}/tickets                         status, priority, category, source, sla, assignee, q, sort, page
    POST  /{portal}/tickets                         log a ticket for a customer (phone / email / complaint)
    GET   /{portal}/tickets/{id}                    conversation, notes, files, history, escalations, SLA, customer
    POST  /{portal}/tickets/{id}/messages           reply (emails the customer) or internal note, with attachments
    PATCH /{portal}/tickets/{id}                    status / priority / assignee
    POST  /{portal}/tickets/{id}/accept             take the ticket (unassigned, assigned to me, or escalated → senior)
    POST  /{portal}/tickets/{id}/escalate           to SENIOR or ADMIN, with a reason and details
    POST  /{portal}/tickets/{id}/escalation/resolve senior / Admin review of the open escalation
    GET   /{portal}/escalations                     open / resolved escalations
    GET   /{portal}/attachments/{id}                download a file
    GET   /{portal}/assignees                       staff with level, availability and workload
Desk
    GET   /{portal}/desk/me · PATCH /{portal}/desk/me (availability)
    GET   /{portal}/desk/dashboard                  KPIs, queues, SLA alerts, agent workload, recent activity
    GET   /{portal}/desk/activity                   ticket history across the desk (audit trail)
    GET   /{portal}/desk/sla                        SLA rules (Admin edits them in /admin/desk/sla)
    GET   /{portal}/desk/customers                  customer lookup: name, email, phone or customer ID
    GET   /{portal}/desk/customers/{id}             everything support needs about one customer
    GET   /{portal}/desk/payments                   failed / pending / disputed / refund payments with their cases
    GET   /{portal}/desk/payments/{kind}/{id}       one payment, its investigation and linked tickets
    POST  /{portal}/desk/payments/{kind}/{id}/case  record findings / resolve
    POST  /{portal}/desk/payments/{kind}/{id}/escalate   open (or reuse) a ticket and escalate it
Notifications
    GET   /{portal}/notifications · GET /{portal}/notifications/unread-count · POST /{portal}/notifications/read
Older endpoints kept: GET /{portal}/payment-issues, GET /{portal}/users/{id}/payments
"""

from datetime import timedelta
from typing import Optional

from fastapi import Depends, Request
from sqlalchemy import func, or_

from portal import db
from portal.database import paginate
from portal.helpers import desk
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, staff_required
from portal.helpers.desk import DeskError
from portal.helpers.notify import _deliver
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.support import (
    CATEGORIES, SUBJECT_MAX, SUBJECT_MIN, clean_text, customer_payments, new_reference, payment_issues, serialize_ticket,
    ticket_counts, tickets_query, validate_message,
)
from portal.models.base import iso, utcnow
from portal.models.support import (
    PaymentCaseNotes, PaymentCases, StaffNotifications, SupportTickets, TicketAttachments, TicketEscalations, TicketEvents,
    TicketMessages, TicketPriority, TicketSource, TicketStatus,
)
from portal.models.users import UserRole, Users, UserStatus
from portal.schemas import (
    AvailabilityIn, EscalateIn, EscalationResolveIn, NotificationsReadIn, PaymentCaseIn, StaffReplyIn, StaffTicketIn,
    TicketPatchIn, body_dict,
)

from . import logger
from .common import customer_detail, customer_row, customers_query, find_customer, int_arg

REPLY_STATUSES = [TicketStatus.IN_PROGRESS, TicketStatus.WAITING_ON_CUSTOMER, TicketStatus.RESOLVED]


def _ticket(ticket_id):
    return SupportTickets.query.filter_by(public_id=str(ticket_id)[:32]).first()


def _desk_error(e):
    return fail(e.message, e.status, code=e.code, errors={e.field: e.message} if e.field else None)


def _detail(t, me):
    out = serialize_ticket(t, messages=True, for_staff=True)
    out['permissions'] = desk.permissions(me, t)
    out['events'] = [desk.serialize_event(e) for e in reversed(t.events)]
    out['escalations'] = [desk.serialize_escalation(e) for e in reversed(t.escalations)]
    out['open_escalation'] = desk.serialize_escalation(desk.open_escalation(t)) if desk.open_escalation(t) else None
    out['attachments'] = [desk.serialize_attachment(a) for a in t.attachments]
    return out


def _customer_context(u):
    """Compact customer panel shown beside a ticket."""
    from portal.models.bill_pay import BillPayments
    from portal.models.linked_cards import LinkedCards, LinkedCardStatus
    from .console_routes import _bill_state
    bills = BillPayments.query.filter_by(user_id=u.user_id).order_by(BillPayments.created_at.desc()).limit(5).all()
    return {**customer_row(u), 'mobile_verified': u.mobile_verified_at is not None,
            'cards': LinkedCards.query.filter_by(user_id=u.user_id, status=LinkedCardStatus.LINKED).count(),
            'other_tickets': SupportTickets.query.filter(SupportTickets.user_id == u.user_id).count(),
            'recent_payments': [{'id': p.public_id, 'transaction_id': p.receipt_number, 'title': p.biller_name,
                                 'total': str(p.total), 'status': _bill_state(p.status, p.fulfilment_status),
                                 'created_at': iso(p.created_at)} for p in bills]}


def add_desk_routes(router, role):
    staff = staff_required(role)

    def guard(auth, t, perm):
        if t is None or not desk.can_view(auth.user, t):
            return fail('Ticket not found.', 404, code='NOT_FOUND')
        if perm and not desk.permissions(auth.user, t)[perm]:
            return fail(PERM_MSG.get(perm, 'You cannot do that on this ticket.'), 403, code='FORBIDDEN')
        return None

    # ── tickets ──────────────────────────────────────────────────────────────

    @router.get('/tickets', summary='Support tickets')
    def tickets(request: Request, auth: Auth = Depends(staff)):
        desk.sweep_if_due()
        p = request.query_params
        page = max(int_arg(request, 'page', 1), 1)
        per_page = min(max(int_arg(request, 'per_page', 20), 1), 50)
        q = tickets_query(p.get('status') or 'ACTIVE', p.get('q') or '', p.get('assignee') or '', me=auth.user.user_id,
                          priority=p.get('priority') or '', category=p.get('category') or '', source=p.get('source') or '',
                          sla=p.get('sla') or '', sort=p.get('sort') or '', viewer=auth.user)
        items, total, pages = paginate(q, page, per_page)
        scope = desk.visible_tickets(db.session.query(SupportTickets), auth.user)
        return ok({'tickets': [serialize_ticket(t, for_staff=True) for t in items], 'page': page, 'pages': pages,
                   'total': total, 'counts': ticket_counts(scope),
                   'mine': scope.filter(SupportTickets.assigned_to == auth.user.user_id,
                                        SupportTickets.status.in_(TicketStatus.ACTIVE)).count(),
                   'unassigned': scope.filter(SupportTickets.assigned_to.is_(None),
                                              SupportTickets.status.in_(TicketStatus.ACTIVE)).count()})

    @router.post('/tickets', summary='Log a ticket for a customer', status_code=201)
    def create(payload: Optional[StaffTicketIn] = None, auth: Auth = Depends(staff)):
        try:
            body = body_dict(payload)
            errors = {}
            customer = find_customer(str(body.get('customer') or ''))
            if customer is None or customer.status == UserStatus.DELETED:
                errors['customer'] = 'Choose a customer.'
            subject = clean_text(body.get('subject'), SUBJECT_MAX)
            if not SUBJECT_MIN <= len(subject) <= SUBJECT_MAX:
                errors['subject'] = f'Subject: {SUBJECT_MIN}–{SUBJECT_MAX} characters.'
            category = str(body.get('category') or '').upper()
            if category not in CATEGORIES:
                errors['category'] = 'Choose a category.'
            priority = str(body.get('priority') or 'MEDIUM').upper()
            if priority not in TicketPriority.CHOICES:
                errors['priority'] = 'Choose a priority.'
            message, err = validate_message(body.get('message'))
            if err:
                errors['message'] = err
            ref = clean_text(body.get('payment_ref'), 40).upper() or None
            if errors:
                return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)
            source = TicketSource.COMPLAINT if (str(body.get('source') or '').upper() == 'COMPLAINT' or category == 'COMPLAINT') \
                else TicketSource.STAFF
            now = utcnow()
            t = SupportTickets(reference=new_reference(), user_id=customer.user_id, subject=subject, category=category,
                               priority=priority, payment_ref=ref, status=TicketStatus.OPEN, source=source,
                               created_by=auth.user.user_id, created_at=now, last_message_at=now)
            db.session.add(t)
            desk.add_staff_message(t, auth.user, message, False, [])
            db.session.flush()
            desk.on_created(t, auth.user)
            desk.accept(t, auth.user)                          # whoever logs it owns it
            desk.staff_replied(t, auth.user)
            db.session.commit()
            audit('TICKET_CREATED', auth.user.user_id, 'TICKET', t.public_id,
                  details={'customer': customer.public_id, 'by': 'staff', 'source': source, 'priority': priority})
            _deliver(customer, f'We opened request {t.reference} for you',
                     f'Our support team opened a request "{subject}":\n\n{message}\n\nOpen Kredo → Help & support to reply.')
            return ok({'ticket': _detail(t, auth.user)}, 201)
        except DeskError as e:
            db.session.rollback()
            return _desk_error(e)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{role.lower()}/tickets/create')

    @router.get('/tickets/{ticket_id}', summary='One ticket with its conversation, notes, history and customer context')
    def ticket(ticket_id: str, auth: Auth = Depends(staff)):
        t = _ticket(ticket_id)
        bad = guard(auth, t, None)
        if bad:
            return bad
        out = _detail(t, auth.user)
        return ok({'ticket': out, 'customer': _customer_context(t.user) if t.user else None})

    @router.post('/tickets/{ticket_id}/messages', summary='Reply to the customer or add an internal note', status_code=201)
    def reply(ticket_id: str, payload: Optional[StaffReplyIn] = None, auth: Auth = Depends(staff)):
        try:
            t = _ticket(ticket_id)
            body = body_dict(payload)
            internal = body.get('internal') is True or str(body.get('internal')).lower() == 'true'
            bad = guard(auth, t, 'note' if internal else 'reply')
            if bad:
                return bad
            if t.status == TicketStatus.CLOSED and not internal:
                return fail('This ticket is closed.', 409, code='TICKET_CLOSED')
            message, err = validate_message(body.get('message'))
            if err:
                return fail(err, 400, code='VALIDATION_ERROR', errors={'message': err})
            files = desk.parse_attachments(body.get('attachments'))
            status = None
            if not internal:
                status = str(body.get('status') or TicketStatus.WAITING_ON_CUSTOMER).upper()
                if status not in REPLY_STATUSES:
                    return fail('Choose a valid status.', 400, code='VALIDATION_ERROR', errors={'status': 'Choose a valid status.'})
            m = desk.add_staff_message(t, auth.user, message, internal, files)
            if internal:
                desk.log_event(t, 'NOTE_ADDED', auth.user, files=len(files) or None)
            else:
                desk.staff_replied(t, auth.user)
                # An escalated ticket stays escalated until it is reviewed — unless the reply resolves it.
                if t.status != TicketStatus.ESCALATED or status == TicketStatus.RESOLVED:
                    desk.set_status(t, status, auth.user)
                desk.log_event(t, 'REPLIED', auth.user, files=len(files) or None)
            db.session.commit()
            audit('TICKET_NOTE_ADDED' if internal else 'TICKET_REPLIED', auth.user.user_id, 'TICKET', t.public_id,
                  details={'customer': t.user.public_id if t.user else None, 'status': t.status, 'files': len(files)})
            if not internal and t.user:
                _deliver(t.user, f'Reply on your request {t.reference}',
                         f'Our support team replied on "{t.subject}":\n\n{message}\n\n'
                         + (f'{len(files)} file(s) attached — open the request in the app to download them.\n\n' if files else '')
                         + 'Open Kredo → Help & support to reply.')
            if internal and t.assignee is not None:
                desk.notify([t.assignee], 'NOTE', f'{auth.user.full_name} added a note on {t.reference}', message[:200], t,
                            exclude=auth.user)
                db.session.commit()
            return ok({'ticket': _detail(t, auth.user), 'message_id': m.public_id}, 201)
        except DeskError as e:
            db.session.rollback()
            return _desk_error(e)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{role.lower()}/tickets/reply')

    @router.patch('/tickets/{ticket_id}', summary='Change ticket status / priority / assignee')
    def patch(ticket_id: str, payload: Optional[TicketPatchIn] = None, auth: Auth = Depends(staff)):
        try:
            t = _ticket(ticket_id)
            bad = guard(auth, t, None)
            if bad:
                return bad
            body = body_dict(payload)
            perms = desk.permissions(auth.user, t)
            changes = {}
            if 'assignee' in body:
                raw = str(body.get('assignee') or '').strip()[:32]
                if perms['assign']:
                    who = None if not raw else auth.user if raw == 'me' else Users.query.filter_by(public_id=raw).first()
                    if raw and who is None:
                        return fail('Choose an active staff member.', 400, code='VALIDATION_ERROR',
                                    errors={'assignee': 'Choose an active staff member.'})
                    if desk.assign(t, who, auth.user):
                        changes['assignee'] = who.email if who else None
                elif raw == 'me' or raw == auth.user.public_id:
                    if t.assigned_to != auth.user.user_id or not t.accepted_at:
                        desk.accept(t, auth.user)
                        changes['assignee'] = auth.user.email
                else:
                    return fail('Only Admin can assign tickets to other people.', 403, code='FORBIDDEN')
            if 'priority' in body:
                if not desk.permissions(auth.user, t)['priority']:
                    return fail(PERM_MSG['priority'], 403, code='FORBIDDEN')
                if desk.set_priority(t, body.get('priority'), auth.user):
                    changes['priority'] = t.priority
            if 'status' in body:
                if not desk.permissions(auth.user, t)['status']:
                    return fail(PERM_MSG['status'], 403, code='FORBIDDEN')
                if desk.set_status(t, str(body.get('status') or '').upper(), auth.user):
                    changes['status'] = t.status
            db.session.commit()
            if changes:
                audit('TICKET_UPDATED', auth.user.user_id, 'TICKET', t.public_id,
                      details={**changes, 'status': t.status, 'priority': t.priority,
                               'assignee': t.assignee.email if t.assignee else None})
            return ok({'ticket': _detail(t, auth.user)})
        except DeskError as e:
            db.session.rollback()
            return _desk_error(e)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{role.lower()}/tickets/patch')

    @router.post('/tickets/{ticket_id}/accept', summary='Accept / take the ticket')
    def accept(ticket_id: str, auth: Auth = Depends(staff)):
        try:
            t = _ticket(ticket_id)
            bad = guard(auth, t, 'accept')
            if bad:
                return bad
            desk.accept(t, auth.user)
            db.session.commit()
            audit('TICKET_ACCEPTED', auth.user.user_id, 'TICKET', t.public_id)
            return ok({'ticket': _detail(t, auth.user), 'message': f'{t.reference} is now yours.'})
        except DeskError as e:
            db.session.rollback()
            return _desk_error(e)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{role.lower()}/tickets/accept')

    @router.post('/tickets/{ticket_id}/escalate', summary='Escalate to senior support or Admin')
    def escalate(ticket_id: str, payload: Optional[EscalateIn] = None, auth: Auth = Depends(staff)):
        try:
            t = _ticket(ticket_id)
            bad = guard(auth, t, 'escalate')
            if bad:
                return bad
            body = body_dict(payload)
            e = desk.escalate(t, auth.user, body.get('level'), body.get('reason'), body.get('details'))
            db.session.commit()
            audit('TICKET_ESCALATED', auth.user.user_id, 'TICKET', t.public_id,
                  details={'level': e.level, 'reason': e.reason})
            return ok({'ticket': _detail(t, auth.user),
                       'message': f'Escalated to {"senior support" if e.level == "SENIOR" else "Admin"}. They have been notified.'})
        except DeskError as e:
            db.session.rollback()
            return _desk_error(e)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{role.lower()}/tickets/escalate')

    @router.post('/tickets/{ticket_id}/escalation/resolve', summary='Review the open escalation')
    def resolve_escalation(ticket_id: str, payload: Optional[EscalationResolveIn] = None, auth: Auth = Depends(staff)):
        try:
            t = _ticket(ticket_id)
            bad = guard(auth, t, None)
            if bad:
                return bad
            body = body_dict(payload)
            e = desk.resolve_escalation(t, auth.user, body.get('resolution'), body.get('outcome'))
            db.session.commit()
            audit('TICKET_ESCALATION_RESOLVED', auth.user.user_id, 'TICKET', t.public_id,
                  details={'outcome': str(body.get('outcome')).upper(), 'escalation': e.public_id})
            return ok({'ticket': _detail(t, auth.user), 'message': 'Escalation reviewed.'})
        except DeskError as e:
            db.session.rollback()
            return _desk_error(e)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{role.lower()}/tickets/escalation')

    @router.get('/escalations', summary='Escalations', description='status: OPEN (default) | RESOLVED | ALL; level; mine=1')
    def escalations(request: Request, auth: Auth = Depends(staff)):
        p = request.query_params
        q = TicketEscalations.query.join(SupportTickets, SupportTickets.ticket_id == TicketEscalations.ticket_id)
        status = (p.get('status') or 'OPEN').upper()
        if status in ('OPEN', 'RESOLVED'):
            q = q.filter(TicketEscalations.status == status)
        level = (p.get('level') or '').upper()
        if level in desk.ESCALATION_LEVELS:
            q = q.filter(TicketEscalations.level == level)
        if not desk.is_senior(auth.user) or p.get('mine') == '1':
            q = q.filter(TicketEscalations.raised_by == auth.user.user_id)
        page = max(int_arg(request, 'page', 1), 1)
        items, total, pages = paginate(q.order_by(TicketEscalations.raised_at.desc()), page, 20)
        counts = dict(db.session.query(TicketEscalations.status, func.count(TicketEscalations.escalation_id))
                      .group_by(TicketEscalations.status).all())
        return ok({'escalations': [{**desk.serialize_escalation(e), 'ticket': serialize_ticket(e.ticket, for_staff=True)}
                                   for e in items], 'page': page, 'pages': pages, 'total': total,
                   'counts': {'open': counts.get('OPEN', 0), 'resolved': counts.get('RESOLVED', 0)},
                   'can_handle': desk.is_senior(auth.user)})

    @router.get('/attachments/{attachment_id}', summary='Download a ticket attachment')
    def attachment(attachment_id: str, auth: Auth = Depends(staff)):
        from portal.routes.help.routes import file_response
        a = TicketAttachments.query.filter_by(public_id=str(attachment_id)[:32]).first()
        if a is None or not desk.can_view(auth.user, a.ticket):
            return fail('File not found.', 404, code='NOT_FOUND')
        return file_response(a)

    @router.get('/assignees', summary='Staff a ticket can be assigned to',
                description='Active Admin and Support accounts with level, availability and active-ticket workload.')
    def assignees(auth: Auth = Depends(staff)):
        rows = Users.query.filter(Users.role.in_(UserRole.STAFF), Users.status == UserStatus.ACTIVE).order_by(Users.role).all()
        load = desk.workload([u.user_id for u in rows])
        out = []
        for u in rows:
            p = desk.profile(u)
            out.append({'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email, 'role': u.role,
                        'level': desk.level_of(u), 'available': p.available if p else True,
                        'capacity': p.max_active_tickets if p else 15, 'active_tickets': int(load.get(u.user_id, 0)),
                        'is_me': u.user_id == auth.user.user_id})
        return ok({'staff': out})

    # ── desk ────────────────────────────────────────────────────────────────

    @router.get('/desk/me', summary='My desk profile')
    def me(auth: Auth = Depends(staff)):
        u, p = auth.user, desk.profile(auth.user)
        return ok({'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email, 'role': u.role,
                   'level': desk.level_of(u), 'available': p.available if p else True,
                   'capacity': p.max_active_tickets if p else 15,
                   'active_tickets': int(desk.workload([u.user_id]).get(u.user_id, 0)),
                   'can': {'assign': u.role == UserRole.ADMIN, 'handle_escalations': desk.is_senior(u),
                           'see_all_tickets': desk.is_senior(u), 'configure_sla': u.role == UserRole.ADMIN,
                           'manage_agents': u.role == UserRole.ADMIN}})

    @router.patch('/desk/me', summary='Set my availability')
    def set_me(payload: Optional[AvailabilityIn] = None, auth: Auth = Depends(staff)):
        body = body_dict(payload)
        if not isinstance(body.get('available'), bool):
            return fail('Send available: true or false.', 400, code='VALIDATION_ERROR')
        p = desk.profile(auth.user, create=True)
        p.available = body['available']
        db.session.commit()
        audit('DESK_AVAILABILITY', auth.user.user_id, 'STAFF', auth.user.public_id, details={'available': p.available})
        return ok({'available': p.available})

    @router.get('/desk/dashboard', summary='Support dashboard')
    def dashboard(auth: Auth = Depends(staff)):
        from .console_routes import BILL_STATUS, TRANSFER_STATUS
        from portal.models.bill_pay import BillPayments
        from portal.models.card_transfers import CardTransfers
        desk.sweep_if_due()
        me = auth.user
        now = utcnow()
        T = SupportTickets
        scope = desk.visible_tickets(db.session.query(T), me)
        counts = ticket_counts(scope)
        active = scope.filter(T.status.in_(TicketStatus.ACTIVE))
        by_priority = dict(active.with_entities(T.priority, func.count(T.ticket_id)).group_by(T.priority).order_by(None).all())
        week, month = now - timedelta(days=7), now - timedelta(days=30)

        def pay(model, cond, since):
            n, amt = db.session.query(func.count(), func.coalesce(func.sum(model.total), 0)).select_from(model) \
                .filter(cond, model.created_at >= since).one()
            return int(n or 0), float(amt or 0)
        payments = {}
        for key, since in (('7d', week), ('30d', month)):
            bf, bfa = pay(BillPayments, BILL_STATUS['FAILED'], since)
            bp, bpa = pay(BillPayments, BILL_STATUS['PENDING'] & (BillPayments.status != 'CREATED'), since)
            tf, tfa = pay(CardTransfers, TRANSFER_STATUS['FAILED'], since)
            tp, tpa = pay(CardTransfers, CardTransfers.status == 'PROCESSING', since)
            payments[key] = {'failed': bf + tf, 'failed_amount': f'{bfa + tfa:.2f}', 'pending': bp + tp,
                             'pending_amount': f'{bpa + tpa:.2f}'}
        disputed = db.session.query(func.count(func.distinct(T.payment_ref))).filter(
            T.payment_ref.isnot(None), T.status.in_(TicketStatus.ACTIVE)).scalar() or 0

        def rows(query, n=6):
            return [serialize_ticket(t, for_staff=True) for t in query.limit(n).all()]
        due = func.coalesce(T.response_due_at, T.created_at)
        breached = desk.sla_filter(scope, 'BREACHED', now).order_by(desk.priority_rank().desc(), due.asc())
        at_risk = desk.sla_filter(scope, 'AT_RISK', now).order_by(due.asc())
        unassigned = active.filter(T.assigned_to.is_(None)).order_by(desk.priority_rank().desc(), T.created_at.asc())
        critical = active.filter(T.priority == TicketPriority.CRITICAL).order_by(T.created_at.asc())

        # Agent performance (last 30 days) and current workload.
        team = [u for u in desk.active_staff(('AGENT', 'SENIOR', 'ADMIN'))
                if desk.is_senior(me) or u.user_id == me.user_id]
        load = desk.workload([u.user_id for u in team])
        perf = []
        for u in team:
            mine = T.query.filter(T.assigned_to == u.user_id)
            resolved = mine.filter(T.resolved_at >= month).all()
            first = [(t.first_response_at - t.created_at).total_seconds() / 60 for t in resolved if t.first_response_at]
            res = [(t.resolved_at - t.created_at).total_seconds() / 60 for t in resolved if t.resolved_at]
            p = desk.profile(u)
            perf.append({'user_id': u.public_id, 'full_name': u.full_name, 'role': u.role, 'level': desk.level_of(u),
                         'available': p.available if p else True, 'capacity': p.max_active_tickets if p else 15,
                         'active': int(load.get(u.user_id, 0)), 'resolved_30d': len(resolved),
                         'awaiting_accept': mine.filter(T.status == TicketStatus.ASSIGNED).count(),
                         'breached_active': desk.sla_filter(mine, 'BREACHED', now).count(),
                         'avg_first_response_min': round(sum(first) / len(first)) if first else None,
                         'avg_resolution_min': round(sum(res) / len(res)) if res else None,
                         'sla_met_pct': round(100 * sum(1 for t in resolved if not (t.response_breached or t.resolution_breached))
                                              / len(resolved)) if resolved else None})
        perf.sort(key=lambda x: (-x['active'], x['full_name'] or ''))

        events = (TicketEvents.query.join(T, T.ticket_id == TicketEvents.ticket_id)
                  .filter(T.ticket_id.in_(scope.with_entities(T.ticket_id)))
                  .order_by(TicketEvents.created_at.desc(), TicketEvents.event_id.desc()).limit(12).all())
        from .common import customer_counts
        c = customer_counts()
        open_esc = TicketEscalations.query.filter_by(status='OPEN')
        if not desk.is_senior(me):
            open_esc = open_esc.filter(TicketEscalations.raised_by == me.user_id)
        resolved_week = scope.filter(T.resolved_at >= week).count()
        return ok({
            'customers': {'total': c['total'] - c['deleted'], 'new_7d': c['new_last_7_days'], 'suspended': c['suspended']},
            'tickets': {**counts, 'unresolved': counts['active'], 'resolved_7d': resolved_week,
                        'created_7d': scope.filter(T.created_at >= week).count(),
                        'mine': active.filter(T.assigned_to == me.user_id).count(),
                        'unassigned': active.filter(T.assigned_to.is_(None)).count(),
                        'breached': desk.sla_filter(scope, 'BREACHED', now).count(),
                        'at_risk': desk.sla_filter(scope, 'AT_RISK', now).count(),
                        'escalations_open': open_esc.count()},
            'by_priority': {p: int(by_priority.get(p, 0)) for p in TicketPriority.CHOICES},
            'by_status': {s: counts[k] for s, k in (('OPEN', 'open'), ('ASSIGNED', 'assigned'), ('IN_PROGRESS', 'in_progress'),
                                                    ('WAITING_ON_CUSTOMER', 'waiting_on_customer'), ('ESCALATED', 'escalated'),
                                                    ('RESOLVED', 'resolved'), ('CLOSED', 'closed'))},
            'payments': {**payments, 'disputed': int(disputed)},
            'alerts': {'breached': rows(breached), 'at_risk': rows(at_risk), 'unassigned': rows(unassigned),
                       'critical': rows(critical)},
            'agents': perf,
            'recent_activity': [{**desk.serialize_event(e), 'ticket': {'id': e.ticket.public_id, 'reference': e.ticket.reference,
                                                                       'subject': e.ticket.subject}} for e in events],
            'recent_tickets': rows(scope.order_by(T.created_at.desc()), 8),
            'me': {'level': desk.level_of(me)},
        })

    @router.get('/desk/activity', summary='Support activity log',
                description='Ticket history across the desk. Query: kind, actor (me | staff public id), q (ticket ref / subject), '
                            'ticket, from, to (YYYY-MM-DD), page.')
    def activity(request: Request, auth: Auth = Depends(staff)):
        from .console_routes import _date_arg, _utc
        p = request.query_params
        T, E = SupportTickets, TicketEvents
        q = E.query.join(T, T.ticket_id == E.ticket_id)
        if not desk.is_senior(auth.user):
            q = q.filter(T.ticket_id.in_(desk.visible_tickets(db.session.query(T.ticket_id), auth.user)))
        kind = (p.get('kind') or '').upper()[:40]
        if kind:
            q = q.filter(E.kind == kind)
        actor = (p.get('actor') or '').strip()[:32]
        if actor == 'me':
            q = q.filter(E.actor_id == auth.user.user_id)
        elif actor == 'system':
            q = q.filter(E.actor_id.is_(None))
        elif actor:
            u = Users.query.filter_by(public_id=actor).first()
            q = q.filter(E.actor_id == (u.user_id if u else -1))
        text = (p.get('q') or '').strip()[:60]
        if text:
            like = f'%{text.lower()}%'
            q = q.filter(or_(func.lower(T.reference).like(like), func.lower(T.subject).like(like)))
        start, end = _date_arg(request, 'from'), _date_arg(request, 'to')
        if start:
            q = q.filter(E.created_at >= _utc(start))
        if end:
            q = q.filter(E.created_at < _utc(end + timedelta(days=1)))
        page = max(int_arg(request, 'page', 1), 1)
        items, total, pages = paginate(q.order_by(E.created_at.desc(), E.event_id.desc()), page, 30)
        kinds = [k for (k,) in db.session.query(E.kind).distinct().order_by(E.kind).all()]
        return ok({'events': [{**desk.serialize_event(e), 'ticket': {'id': e.ticket.public_id, 'reference': e.ticket.reference,
                                                                     'subject': e.ticket.subject}} for e in items],
                   'page': page, 'pages': pages, 'total': total, 'kinds': kinds})

    @router.get('/desk/sla', summary='SLA rules (read)')
    def sla(auth: Auth = Depends(staff)):
        return ok({'rules': list(desk.sla_rules().values()), 'at_risk_share': desk.AT_RISK_SHARE,
                   'unassigned_alert_minutes': int(desk.UNASSIGNED_ALERT.total_seconds() // 60),
                   'can_edit': auth.user.role == UserRole.ADMIN})

    # ── customer assistance ─────────────────────────────────────────────────

    @router.get('/desk/customers', summary='Customer lookup', description='q: name, email, phone or customer ID.')
    def customers(request: Request, auth: Auth = Depends(staff)):
        q = (request.query_params.get('q') or '').strip()[:100]
        page = max(int_arg(request, 'page', 1), 1)
        query = customers_query(q, (request.query_params.get('status') or '').upper())
        if q and len(q) >= 16:
            exact = find_customer(q)
            if exact is not None:
                query = Users.query.filter(Users.user_id == exact.user_id)
        items, total, pages = paginate(query, page, 20)
        open_by = dict(db.session.query(SupportTickets.user_id, func.count(SupportTickets.ticket_id))
                       .filter(SupportTickets.user_id.in_([u.user_id for u in items] or [-1]),
                               SupportTickets.status.in_(TicketStatus.ACTIVE)).group_by(SupportTickets.user_id).all())
        return ok({'customers': [{**customer_row(u), 'open_tickets': int(open_by.get(u.user_id, 0))} for u in items],
                   'page': page, 'pages': pages, 'total': total})

    @router.get('/desk/customers/{user_id}', summary='Customer assistance view')
    def customer(user_id: str, auth: Auth = Depends(staff)):
        u = find_customer(user_id)
        if u is None:
            return fail('Customer not found.', 404, code='NOT_FOUND')
        from portal.helpers.card_bills import serialize_bill
        from portal.models.card_bills import CardBills
        from portal.models.card_transfers import BankAccounts, BankAccountStatus, CardTransfers
        from portal.models.qr_payments import QrPayments
        from portal.routes.card_transfers.routes import serialize_bank
        from .console_routes import _row
        d = customer_detail(u)
        banks = BankAccounts.query.filter(BankAccounts.user_id == u.user_id, BankAccounts.status != BankAccountStatus.REMOVED).all()
        from portal.models.bill_pay import BillPayments
        bills = BillPayments.query.filter_by(user_id=u.user_id).order_by(BillPayments.created_at.desc()).limit(50).all()
        transfers = CardTransfers.query.filter_by(user_id=u.user_id).order_by(CardTransfers.created_at.desc()).limit(30).all()
        scans = QrPayments.query.filter_by(user_id=u.user_id).order_by(QrPayments.created_at.desc()).limit(20).all()
        refs = {r for (r,) in db.session.query(SupportTickets.payment_ref).filter(
            SupportTickets.user_id == u.user_id, SupportTickets.payment_ref.isnot(None)).all()}
        cases = {(c.payment_kind, c.payment_id): c for c in PaymentCases.query.filter_by(user_id=u.user_id).all()}
        txns = [_row('BILL', p, u) for p in bills] + [_row('TRANSFER', t, u) for t in transfers] + [_row('SCAN', s, u) for s in scans]
        for r in txns:
            r['disputed'] = r['transaction_id'] in refs
            c = cases.get((r['kind'], r['id']))
            r['case'] = {'status': c.status, 'resolution': c.resolution} if c else None
        txns.sort(key=lambda r: r['created_at'] or '', reverse=True)
        card_bills = CardBills.query.filter_by(user_id=u.user_id).order_by(CardBills.due_date.desc()).limit(12).all()
        tickets = SupportTickets.query.filter_by(user_id=u.user_id).order_by(SupportTickets.last_message_at.desc()).limit(30).all()
        notes = (TicketMessages.query.join(SupportTickets, SupportTickets.ticket_id == TicketMessages.ticket_id)
                 .filter(SupportTickets.user_id == u.user_id, TicketMessages.is_internal.is_(True))
                 .order_by(TicketMessages.created_at.desc()).limit(20).all())
        audit('DESK_CUSTOMER_VIEWED', auth.user.user_id, 'USER', u.public_id)
        return ok({'customer': {
            **{k: v for k, v in d.items() if k not in ('recent_bill_payments', 'tickets')},
            'kyc': {'status': 'VERIFIED' if d['email_verified'] and d['mobile_verified']
                    and any(c['confirmed'] for c in d['cards']) else
                    'PARTIAL' if d['email_verified'] else 'NOT_STARTED',
                    'checks': [{'key': 'email', 'label': 'Email address', 'done': d['email_verified']},
                               {'key': 'mobile', 'label': 'Mobile number', 'done': d['mobile_verified']},
                               {'key': 'card', 'label': 'Credit card confirmed by a payment', 'done': any(c['confirmed'] for c in d['cards'])},
                               {'key': 'bank', 'label': 'Own bank account (name match)',
                                'done': any(b.status == BankAccountStatus.VERIFIED for b in banks)},
                               {'key': 'mpin', 'label': 'MPIN set', 'done': d['has_mpin']}],
                    'note': 'Kredo verifies identity through these checks; it does not collect identity documents.'},
            'bank_accounts': [serialize_bank(b) for b in banks],
            'transactions': txns,
            'problems': {'failed': sum(1 for r in txns if r['status'] == 'FAILED'),
                         'pending': sum(1 for r in txns if r['status'] == 'PENDING'),
                         'disputed': sum(1 for r in txns if r['disputed'])},
            'card_bills': [serialize_bill(b) for b in card_bills],
            'loans': {'available': False, 'note': 'Loans and EMIs are no longer part of Kredo; there is no loan data to show.'},
            'tickets': [serialize_ticket(t, for_staff=True) for t in tickets],
            'notes': [{'id': m.public_id, 'body': m.body, 'author': m.author.full_name if m.author else None,
                       'ticket': m.ticket.reference, 'ticket_id': m.ticket.public_id, 'created_at': iso(m.created_at)}
                      for m in notes],
        }})

    # ── payment issues ──────────────────────────────────────────────────────

    def _payment(kind, pid):
        from portal.models.bill_pay import BillPayments
        from portal.models.card_transfers import CardTransfers
        model = {'BILL': BillPayments, 'TRANSFER': CardTransfers}.get(str(kind).upper())
        m = model.query.filter_by(public_id=str(pid)[:32]).first() if model else None
        return (str(kind).upper(), m) if m else (None, None)

    def _case_row(c):
        if c is None:
            return None
        return {'id': c.public_id, 'status': c.status, 'resolution': c.resolution, 'created_at': iso(c.created_at),
                'updated_at': iso(c.updated_at), 'resolved_at': iso(c.resolved_at),
                'ticket': {'id': c.ticket.public_id, 'reference': c.ticket.reference, 'status': c.ticket.status} if c.ticket else None,
                'notes': [{'body': n.body, 'status': n.status, 'author': n.author.full_name if n.author else None,
                           'created_at': iso(n.created_at)} for n in reversed(c.notes)]}

    @router.get('/desk/payments', summary='Payment issues',
                description='type: FAILED (default) | PENDING | DISPUTED | REFUNDS; case: OPEN | RESOLVED | NONE; q; page.')
    def payments(request: Request, auth: Auth = Depends(staff)):
        from portal.models.bill_pay import BillPayments as BP, RefundStatus
        from portal.models.card_transfers import CardTransfers as CT
        from .console_routes import BILL_STATUS, TRANSFER_STATUS, _row
        p = request.query_params
        typ = (p.get('type') or 'FAILED').upper()
        text = (p.get('q') or '').strip()[:60]
        since = utcnow() - timedelta(days=int_arg(request, 'days', 90) if int_arg(request, 'days', 90) in (7, 30, 90, 365) else 90)
        disputed_refs = db.session.query(SupportTickets.payment_ref).filter(SupportTickets.payment_ref.isnot(None))
        conds = {
            'FAILED': (BILL_STATUS['FAILED'], TRANSFER_STATUS['FAILED']),
            'PENDING': (BILL_STATUS['PENDING'] & (BP.status != 'CREATED'), CT.status == 'PROCESSING'),
            'DISPUTED': (BP.receipt_number.in_(disputed_refs), CT.txn_ref.in_(disputed_refs)),
            'REFUNDS': (BP.refund_status != RefundStatus.NONE, None),
        }
        if typ not in conds:
            typ = 'FAILED'
        out = []
        for kind, model, cond, ref in (('BILL', BP, conds[typ][0], BP.receipt_number), ('TRANSFER', CT, conds[typ][1], CT.txn_ref)):
            if cond is None:
                continue
            x = db.session.query(model, Users).join(Users, Users.user_id == model.user_id).filter(cond, model.created_at >= since)
            if text:
                like = f'%{text.lower()}%'
                x = x.filter(or_(func.lower(ref).like(like), func.lower(Users.email).like(like),
                                 func.lower(func.coalesce(Users.full_name, '')).like(like), model.public_id == text))
            for m, u in x.order_by(model.created_at.desc()).limit(500):
                out.append(_row(kind, m, u))
        cases = {(c.payment_kind, c.payment_id): c for c in PaymentCases.query.filter(
            PaymentCases.payment_id.in_([r['id'] for r in out] or ['-'])).all()}
        refs = [r['transaction_id'] for r in out]
        tickets = {}
        for t in SupportTickets.query.filter(SupportTickets.payment_ref.in_(refs or ['-'])).all():
            tickets.setdefault(t.payment_ref, []).append({'id': t.public_id, 'reference': t.reference, 'status': t.status})
        for r in out:
            c = cases.get((r['kind'], r['id']))
            r['case'] = {'status': c.status, 'resolution': c.resolution, 'updated_at': iso(c.updated_at)} if c else None
            r['tickets'] = tickets.get(r['transaction_id'], [])
        case_f = (p.get('case') or '').upper()
        if case_f == 'NONE':
            out = [r for r in out if r['case'] is None]
        elif case_f == 'OPEN':
            out = [r for r in out if r['case'] and r['case']['status'] != 'RESOLVED']
        elif case_f == 'RESOLVED':
            out = [r for r in out if r['case'] and r['case']['status'] == 'RESOLVED']
        out.sort(key=lambda r: r['created_at'] or '', reverse=True)
        page = max(int_arg(request, 'page', 1), 1)
        per = 20
        counts = {}
        for k in conds:
            n = 0
            for model, cond in ((BP, conds[k][0]), (CT, conds[k][1])):
                if cond is not None:
                    n += db.session.query(func.count()).select_from(model).filter(cond, model.created_at >= since).scalar() or 0
            counts[k] = int(n)
        return ok({'payments': out[(page - 1) * per: page * per], 'page': page, 'pages': (len(out) + per - 1) // per,
                   'total': len(out), 'counts': counts, 'type': typ})

    @router.get('/desk/payments/{kind}/{payment_id}', summary='One payment with its investigation')
    def payment(kind: str, payment_id: str, auth: Auth = Depends(staff)):
        from .console_routes import _events, _row
        k, m = _payment(kind, payment_id)
        if m is None:
            return fail('Payment not found.', 404, code='NOT_FOUND')
        u = db.session.get(Users, m.user_id)
        row = _row(k, m, u)
        c = PaymentCases.query.filter_by(payment_kind=k, payment_id=m.public_id).first()
        ref = row['transaction_id']
        tickets = SupportTickets.query.filter_by(payment_ref=ref).order_by(SupportTickets.created_at.desc()).all()
        return ok({'payment': row, 'case': _case_row(c), 'tickets': [serialize_ticket(t, for_staff=True) for t in tickets],
                   'events': _events(m.public_id, ref)})

    @router.post('/desk/payments/{kind}/{payment_id}/case', summary='Record an investigation note / resolve')
    def payment_case(kind: str, payment_id: str, payload: Optional[PaymentCaseIn] = None, auth: Auth = Depends(staff)):
        try:
            k, m = _payment(kind, payment_id)
            if m is None:
                return fail('Payment not found.', 404, code='NOT_FOUND')
            body = body_dict(payload)
            status = str(body.get('status') or 'INVESTIGATING').upper()
            if status not in ('INVESTIGATING', 'RESOLVED'):
                return fail('Choose Investigating or Resolved.', 400, code='VALIDATION_ERROR', errors={'status': 'Choose a status.'})
            note = clean_text(body.get('note'), 2000)
            resolution = clean_text(body.get('resolution'), 2000)
            if status == 'RESOLVED' and len(resolution) < 5:
                return fail('Describe how it was resolved.', 400, code='VALIDATION_ERROR',
                            errors={'resolution': 'Describe how it was resolved (at least 5 characters).'})
            if status == 'INVESTIGATING' and len(note) < 3:
                return fail('Write what you found or did.', 400, code='VALIDATION_ERROR', errors={'note': 'Write a note.'})
            now = utcnow()
            c = PaymentCases.query.filter_by(payment_kind=k, payment_id=m.public_id).first()
            ref = m.receipt_number if k == 'BILL' else m.txn_ref
            if c is None:
                c = PaymentCases(payment_kind=k, payment_id=m.public_id, txn_ref=ref, user_id=m.user_id, status=status,
                                 opened_by=auth.user.user_id, created_at=now, updated_at=now)
                db.session.add(c)
            c.status, c.updated_at = status, now
            if status == 'RESOLVED':
                c.resolution, c.resolved_by, c.resolved_at = resolution, auth.user.user_id, now
            else:
                c.resolved_at = None
            c.notes.append(PaymentCaseNotes(author_id=auth.user.user_id, body=(resolution if status == 'RESOLVED' else note)
                                            or note, status=status, created_at=now))
            db.session.commit()
            audit('PAYMENT_CASE_RESOLVED' if status == 'RESOLVED' else 'PAYMENT_CASE_NOTE', auth.user.user_id, 'PAYMENT', m.public_id,
                  details={'kind': k, 'txn': ref, 'status': status})
            return ok({'case': _case_row(c), 'message': 'Resolution recorded.' if status == 'RESOLVED' else 'Note saved.'})
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{role.lower()}/payments/case')

    @router.post('/desk/payments/{kind}/{payment_id}/escalate', summary='Escalate an unresolved payment problem')
    def payment_escalate(kind: str, payment_id: str, payload: Optional[EscalateIn] = None, auth: Auth = Depends(staff)):
        try:
            k, m = _payment(kind, payment_id)
            if m is None:
                return fail('Payment not found.', 404, code='NOT_FOUND')
            body = body_dict(payload)
            ref = m.receipt_number if k == 'BILL' else m.txn_ref
            t = (SupportTickets.query.filter(SupportTickets.payment_ref == ref, SupportTickets.status.in_(TicketStatus.ACTIVE))
                 .order_by(SupportTickets.created_at.desc()).first())
            now = utcnow()
            created = False
            if t is None:
                title = (m.biller_name if k == 'BILL' else m.bill_name) or ('bill payment' if k == 'BILL' else 'card-to-bank transfer')
                t = SupportTickets(reference=new_reference(), user_id=m.user_id, category='PAYMENT', payment_ref=ref,
                                   subject=f'Payment {ref} ({title}) needs investigation'[:120], status=TicketStatus.OPEN,
                                   source=TicketSource.STAFF, priority=TicketPriority.HIGH, created_by=auth.user.user_id,
                                   created_at=now, last_message_at=now)
                db.session.add(t)
                db.session.flush()
                desk.on_created(t, auth.user)
                desk.accept(t, auth.user)
                created = True
            elif not desk.can_view(auth.user, t):
                return fail('This payment already has a ticket handled by someone else. Ask Admin to reassign it.', 409,
                            code='TICKET_OWNED')
            desk.add_staff_message(t, auth.user, f'Payment {ref} escalated from Payment issues: {clean_text(body.get("details"), 1500)}',
                                   True, [])
            e = desk.escalate(t, auth.user, body.get('level'), body.get('reason') or 'PAYMENT_UNRESOLVED', body.get('details'))
            c = PaymentCases.query.filter_by(payment_kind=k, payment_id=m.public_id).first()
            if c is None:
                c = PaymentCases(payment_kind=k, payment_id=m.public_id, txn_ref=ref, user_id=m.user_id,
                                 opened_by=auth.user.user_id, created_at=now)
                db.session.add(c)
            c.status, c.ticket_id, c.updated_at, c.resolved_at = 'ESCALATED', t.ticket_id, now, None
            c.notes.append(PaymentCaseNotes(author_id=auth.user.user_id, body=f'Escalated to {e.level.title()}: {e.details}',
                                            status='ESCALATED', created_at=now))
            db.session.commit()
            audit('PAYMENT_ESCALATED', auth.user.user_id, 'PAYMENT', m.public_id,
                  details={'kind': k, 'txn': ref, 'ticket': t.reference, 'level': e.level, 'ticket_created': created})
            return ok({'ticket': {'id': t.public_id, 'reference': t.reference}, 'case': _case_row(c),
                       'message': f'Escalated as {t.reference}.'})
        except DeskError as e:
            db.session.rollback()
            return _desk_error(e)
        except Exception:
            db.session.rollback()
            return server_error(logger, f'{role.lower()}/payments/escalate')

    # ── notifications ───────────────────────────────────────────────────────

    @router.get('/notifications', summary='My notifications', description='unread=1 for unread only; page.')
    def notifications(request: Request, auth: Auth = Depends(staff)):
        desk.sweep_if_due()
        q = StaffNotifications.query.filter_by(user_id=auth.user.user_id)
        if request.query_params.get('unread') == '1':
            q = q.filter(StaffNotifications.read_at.is_(None))
        kind = (request.query_params.get('kind') or '').upper()[:30]
        if kind:
            q = q.filter(StaffNotifications.kind == kind)
        page = max(int_arg(request, 'page', 1), 1)
        items, total, pages = paginate(q.order_by(StaffNotifications.created_at.desc(), StaffNotifications.notification_id.desc()),
                                       page, min(max(int_arg(request, 'per_page', 20), 1), 50))
        unread = StaffNotifications.query.filter_by(user_id=auth.user.user_id).filter(StaffNotifications.read_at.is_(None)).count()
        return ok({'notifications': [desk.serialize_notification(n) for n in items], 'page': page, 'pages': pages,
                   'total': total, 'unread': unread})

    @router.get('/notifications/unread-count', summary='Unread notifications (for the bell)')
    def unread_count(auth: Auth = Depends(staff)):
        desk.sweep_if_due()
        q = StaffNotifications.query.filter_by(user_id=auth.user.user_id).filter(StaffNotifications.read_at.is_(None))
        latest = q.order_by(StaffNotifications.created_at.desc()).limit(5).all()
        return ok({'unread': q.count(), 'latest': [desk.serialize_notification(n) for n in latest]})

    @router.post('/notifications/read', summary='Mark notifications read')
    def mark_read(payload: Optional[NotificationsReadIn] = None, auth: Auth = Depends(staff)):
        body = body_dict(payload)
        q = StaffNotifications.query.filter_by(user_id=auth.user.user_id).filter(StaffNotifications.read_at.is_(None))
        if body.get('all') is not True:
            ids = [str(i)[:32] for i in (body.get('ids') or []) if i][:100]
            if not ids:
                return fail('Nothing to mark.', 400, code='VALIDATION_ERROR')
            q = q.filter(StaffNotifications.public_id.in_(ids))
        n = q.update({'read_at': utcnow()}, synchronize_session=False)
        db.session.commit()
        return ok({'marked': n})

    # ── kept from the first support desk ────────────────────────────────────

    @router.get('/payment-issues', summary='Payment issues (summary)',
                description='Failed payments, payments stuck in progress for over 30 minutes and bill refunds (last 30 days).')
    def issues():
        return ok(payment_issues())

    @router.get('/users/{user_id}/payments', summary="A customer's payments", description='Bill payments, newest first.')
    def user_payments(user_id: str):
        u = find_customer(user_id)
        if u is None:
            return fail('Customer not found.', 404, code='NOT_FOUND')
        return ok(customer_payments(u.user_id))


PERM_MSG = {
    'reply': 'Accept this ticket before replying — it is assigned to someone else or escalated.',
    'status': 'Only the assigned agent, senior support or Admin can change this ticket.',
    'priority': 'Only the assigned agent, senior support or Admin can change the priority.',
    'accept': 'This ticket is already assigned to someone else.',
    'escalate': 'You cannot escalate this ticket.',
    'note': 'You cannot add notes to this ticket.',
}
