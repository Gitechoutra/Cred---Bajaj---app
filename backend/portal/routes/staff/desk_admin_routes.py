"""Admin-only support-desk controls:

    PUT   /admin/desk/sla                 response / resolution deadlines per priority
    GET   /admin/desk/agents              support agents with level, availability, capacity and workload
    POST  /admin/desk/agents              add a support agent (signs in at /support/login)
    PATCH /admin/desk/agents/{id}         level, availability, capacity, status, new password
    POST  /admin/desk/distribute          assign every unassigned ticket to the least-loaded available agent
"""

from typing import Optional

from fastapi import Depends
from werkzeug.security import generate_password_hash

from portal import db
from portal.helpers import desk
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, revoke_all_sessions, staff_required
from portal.helpers.desk import DeskError
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import validate_email, validate_password
from portal.models.base import iso, utcnow
from portal.models.support import SlaRules, StaffProfiles, SupportTickets, TicketPriority, TicketStatus
from portal.models.users import UserRole, Users, UserStatus
from portal.schemas import AgentIn, AgentPatchIn, SlaRulesIn, body_dict

from . import logger

admin = staff_required(UserRole.ADMIN)


def _agent(u, load):
    p = desk.profile(u)
    resolved = SupportTickets.query.filter(SupportTickets.assigned_to == u.user_id,
                                           SupportTickets.status.in_([TicketStatus.RESOLVED, TicketStatus.CLOSED])).count()
    return {'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email, 'role': u.role, 'status': u.status,
            'level': desk.level_of(u), 'available': p.available if p else True,
            'capacity': p.max_active_tickets if p else 15, 'active_tickets': int(load.get(u.user_id, 0)),
            'resolved_total': resolved, 'last_login': iso(u.last_login), 'created_on': iso(u.created_on)}


def _capacity(v):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 100 else None


def add_desk_admin_routes(router):

    @router.put('/desk/sla', summary='Update SLA rules')
    def update_sla(payload: Optional[SlaRulesIn] = None, auth: Auth = Depends(admin)):
        try:
            rules = body_dict(payload).get('rules')
            if not isinstance(rules, list) or not rules:
                return fail('Send the rules to change.', 400, code='VALIDATION_ERROR')
            errors, clean = {}, {}
            for r in rules:
                prio = str((r or {}).get('priority') or '').upper()
                if prio not in TicketPriority.CHOICES:
                    return fail('Unknown priority.', 400, code='VALIDATION_ERROR')
                try:
                    first, total = int(r.get('first_response_minutes')), int(r.get('resolution_minutes'))
                except (TypeError, ValueError):
                    errors[prio] = 'Enter whole minutes.'
                    continue
                if not 1 <= first <= 10080:
                    errors[prio] = 'First response: 1 minute to 7 days.'
                elif not first <= total <= 43200:
                    errors[prio] = 'Resolution: at least the first-response time and at most 30 days.'
                else:
                    clean[prio] = (first, total)
            if errors:
                return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)
            now = utcnow()
            for prio, (first, total) in clean.items():
                row = db.session.get(SlaRules, prio) or SlaRules(priority=prio)
                row.first_response_minutes, row.resolution_minutes = first, total
                row.updated_by, row.updated_at = auth.user.user_id, now
                db.session.add(row)
            db.session.flush()
            # Re-time the deadlines of active tickets of the changed priorities.
            rules_now = desk.sla_rules()
            for t in SupportTickets.query.filter(SupportTickets.status.in_(TicketStatus.ACTIVE),
                                                 SupportTickets.priority.in_(list(clean))).all():
                desk.apply_sla(t, rules_now)
            db.session.commit()
            audit('DESK_SLA_UPDATED', auth.user.user_id, 'SLA', None,
                  details={p: {'first_response_minutes': f, 'resolution_minutes': r} for p, (f, r) in clean.items()})
            return ok({'rules': list(desk.sla_rules().values()), 'message': 'SLA rules saved. Active tickets were re-timed.'})
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/desk/sla')

    @router.get('/desk/agents', summary='Support agents and workload')
    def agents(auth: Auth = Depends(admin)):
        rows = Users.query.filter(Users.role.in_(UserRole.STAFF), Users.status != UserStatus.DELETED) \
            .order_by(Users.role, Users.created_on).all()
        load = desk.workload([u.user_id for u in rows])
        unassigned = SupportTickets.query.filter(SupportTickets.assigned_to.is_(None),
                                                 SupportTickets.status.in_(TicketStatus.ACTIVE)).count()
        return ok({'agents': [_agent(u, load) for u in rows], 'unassigned': unassigned})

    @router.post('/desk/agents', summary='Add a support agent', status_code=201)
    def create_agent(payload: Optional[AgentIn] = None, auth: Auth = Depends(admin)):
        try:
            body = body_dict(payload)
            errors = {}
            name = str(body.get('full_name') or '').strip()[:100]
            if len(name) < 2:
                errors['full_name'] = 'Enter the agent\'s name.'
            email, err = validate_email(body.get('email'), required=True)
            if err:
                errors['email'] = err
            elif Users.query.filter_by(email=email).first():
                errors['email'] = 'This email already has an account.'
            password = str(body.get('password') or '')
            _, err = validate_password(password)
            if err:
                errors['password'] = err
            level = str(body.get('level') or 'AGENT').upper()
            if level not in desk.LEVELS:
                errors['level'] = 'Choose Agent or Senior.'
            cap = _capacity(body.get('max_active_tickets') or 15)
            if cap is None:
                errors['max_active_tickets'] = 'Capacity: 1 to 100 tickets.'
            if errors:
                return fail(next(iter(errors.values())), 400, code='VALIDATION_ERROR', errors=errors)
            now = utcnow()
            u = Users(role=UserRole.SUPPORT, email=email, full_name=name, status=UserStatus.ACTIVE, email_verified_at=now,
                      password_hash=generate_password_hash(password), password_set_at=now)
            db.session.add(u)
            db.session.flush()
            db.session.add(StaffProfiles(user_id=u.user_id, level=level, available=True, max_active_tickets=cap,
                                         created_by=auth.user.user_id, updated_at=now))
            db.session.commit()
            audit('DESK_AGENT_CREATED', auth.user.user_id, 'STAFF', u.public_id, details={'email': email, 'level': level})
            return ok({'agent': _agent(u, {}), 'message': f'{name} can now sign in at /support/login.'}, 201)
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/desk/agents/create')

    @router.patch('/desk/agents/{user_id}', summary='Update a support agent')
    def update_agent(user_id: str, payload: Optional[AgentPatchIn] = None, auth: Auth = Depends(admin)):
        try:
            u = Users.query.filter(Users.public_id == str(user_id)[:32], Users.role == UserRole.SUPPORT).first()
            if u is None:
                return fail('Support agent not found.', 404, code='NOT_FOUND')
            body = body_dict(payload)
            p = desk.profile(u, create=True)
            changes = {}
            if 'level' in body:
                level = str(body.get('level') or '').upper()
                if level not in desk.LEVELS:
                    return fail('Choose Agent or Senior.', 400, code='VALIDATION_ERROR', errors={'level': 'Choose Agent or Senior.'})
                p.level = changes['level'] = level
            if 'available' in body:
                if not isinstance(body['available'], bool):
                    return fail('available must be true or false.', 400, code='VALIDATION_ERROR')
                p.available = changes['available'] = body['available']
            if 'max_active_tickets' in body:
                cap = _capacity(body.get('max_active_tickets'))
                if cap is None:
                    return fail('Capacity: 1 to 100 tickets.', 400, code='VALIDATION_ERROR',
                                errors={'max_active_tickets': 'Capacity: 1 to 100 tickets.'})
                p.max_active_tickets = changes['max_active_tickets'] = cap
            if 'status' in body:
                status = str(body.get('status') or '').upper()
                if status not in (UserStatus.ACTIVE, UserStatus.SUSPENDED):
                    return fail('Choose Active or Suspended.', 400, code='VALIDATION_ERROR')
                if status != u.status:
                    u.status = changes['status'] = status
                    if status == UserStatus.SUSPENDED:
                        revoke_all_sessions(u.user_id, 'STAFF_SUSPENDED')
                        # Their open tickets go back to the queue so nothing is stranded.
                        for t in SupportTickets.query.filter(SupportTickets.assigned_to == u.user_id,
                                                             SupportTickets.status.in_(TicketStatus.ACTIVE)).all():
                            desk.assign(t, None, auth.user)
            if body.get('password'):
                _, err = validate_password(str(body['password']))
                if err:
                    return fail(err, 400, code='VALIDATION_ERROR', errors={'password': err})
                u.password_hash, u.password_set_at = generate_password_hash(str(body['password'])), utcnow()
                revoke_all_sessions(u.user_id, 'STAFF_PASSWORD_CHANGED')
                changes['password'] = 'reset'
            db.session.commit()
            audit('DESK_AGENT_UPDATED', auth.user.user_id, 'STAFF', u.public_id, details=changes)
            return ok({'agent': _agent(u, desk.workload([u.user_id])), 'message': 'Agent updated.'})
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/desk/agents/update')

    @router.post('/desk/distribute', summary='Distribute unassigned tickets')
    def distribute(auth: Auth = Depends(admin)):
        try:
            done = desk.distribute(auth.user)
            db.session.commit()
            audit('DESK_DISTRIBUTED', auth.user.user_id, 'TICKET', None,
                  details={'assigned': len(done), 'tickets': [t.reference for t, _ in done][:50]})
            return ok({'assigned': [{'reference': t.reference, 'to': who.full_name} for t, who in done],
                       'message': f'Assigned {len(done)} ticket{"" if len(done) == 1 else "s"}.' if done
                       else 'Nothing to assign: no unassigned tickets, or every available agent is at capacity.'})
        except DeskError as e:
            db.session.rollback()
            return fail(e.message, e.status, code=e.code)
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/desk/distribute')
