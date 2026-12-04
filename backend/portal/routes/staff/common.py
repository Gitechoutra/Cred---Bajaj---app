"""Customer data views shared by the Admin and Support portals (customers = role USER only)."""

import re
from datetime import timedelta

from sqlalchemy import func, or_

from portal import db
from portal.database import paginate
from portal.helpers.onboarding import status_for
from portal.helpers.validators import money
from portal.models.base import iso, utcnow
from portal.models.linked_cards import LinkedCards, LinkedCardStatus
from portal.models.loan_accounts import LoanAccounts, LoanLinkStatus
from portal.models.loan_payments import LoanPayments, PaymentStatus
from portal.models.user_sessions import SessionStatus, UserSessions
from portal.models.users import UserRole, Users, UserStatus


def int_arg(request, name, default):
    try:
        return int(request.query_params.get(name, default))
    except (TypeError, ValueError):
        return default


def customer_row(u):
    return {
        'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email, 'mobile_number': u.masked_mobile,
        'status': u.status, 'email_verified': u.email_verified_at is not None,
        'onboarded': u.onboarded_at is not None, 'created_on': iso(u.created_on), 'last_login': iso(u.last_login),
    }


def customers_query(q='', status=''):
    query = Users.query.filter(Users.role == UserRole.USER)
    q = (q or '').strip()[:100]
    if q:
        like = f'%{q.lower()}%'
        conds = [func.lower(Users.email).like(like), func.lower(Users.full_name).like(like)]
        digits = re.sub(r'\D', '', q)
        if len(digits) >= 4:
            conds.append(Users.mobile_number.like(f'%{digits}%'))
        query = query.filter(or_(*conds))
    if status in UserStatus.CHOICES + [UserStatus.DELETED]:
        query = query.filter(Users.status == status)
    return query.order_by(Users.created_on.desc())


def customer_page(request):
    page = max(int_arg(request, 'page', 1), 1)
    per_page = min(max(int_arg(request, 'per_page', 20), 1), 50)
    q = request.query_params.get('q') or ''
    status = (request.query_params.get('status') or '').upper()
    items, total, pages = paginate(customers_query(q, status), page, per_page)
    return {'users': [customer_row(u) for u in items], 'page': page, 'pages': pages, 'total': total}


def find_customer(public_id):
    return Users.query.filter_by(public_id=str(public_id)[:32], role=UserRole.USER).first()


def customer_detail(u):
    from portal.routes.cards.routes import serialize_card
    from portal.routes.payments.routes import serialize_payment

    cards = (LinkedCards.query.filter_by(user_id=u.user_id, status=LinkedCardStatus.LINKED)
             .order_by(LinkedCards.is_primary.desc(), LinkedCards.created_on.asc()).all())
    payments = (LoanPayments.query.filter(LoanPayments.user_id == u.user_id,
                                          LoanPayments.status != PaymentStatus.CANCELLED)
                .order_by(LoanPayments.created_at.desc()).limit(10).all())
    sessions = UserSessions.query.filter(UserSessions.user_id == u.user_id,
                                         UserSessions.status == SessionStatus.ACTIVE,
                                         UserSessions.expires_at > utcnow()).count()
    loans = LoanAccounts.query.filter_by(user_id=u.user_id, status=LoanLinkStatus.VERIFIED).count()
    from portal.helpers.support import serialize_ticket
    from portal.models.bill_pay import BillPayments
    from portal.models.support import SupportTickets
    from portal.routes.bills.routes import serialize_payment as bill_row
    bills = (BillPayments.query.filter(BillPayments.user_id == u.user_id, BillPayments.status != PaymentStatus.CANCELLED)
             .order_by(BillPayments.created_at.desc()).limit(10).all())
    tickets = SupportTickets.query.filter_by(user_id=u.user_id).order_by(SupportTickets.last_message_at.desc()).limit(10).all()
    return {
        **customer_row(u),
        'has_mpin': bool(u.mpin_hash),
        'biometric_enabled': u.webauthn_credentials.count() > 0,
        'onboarding': status_for(u),
        'cards': [serialize_card(c) for c in cards],
        'loans_linked': loans,
        'active_sessions': sessions,
        'recent_payments': [serialize_payment(p) for p in payments],
        'recent_bill_payments': [bill_row(p) for p in bills],
        'tickets': [serialize_ticket(t, for_staff=True) for t in tickets],
        'mobile_verified': u.mobile_verified_at is not None,
    }


def payment_stats(since=None):
    def q(*statuses):
        x = db.session.query(func.count(LoanPayments.payment_id), func.coalesce(func.sum(LoanPayments.total), 0)) \
            .filter(LoanPayments.status.in_(statuses))
        if since is not None:
            x = x.filter(LoanPayments.created_at >= since)
        n, total = x.one()
        return {'count': int(n or 0), 'total': money(total or 0)}
    return {'success': q(PaymentStatus.SUCCESS), 'failed': q(PaymentStatus.FAILED), 'open': q(*PaymentStatus.OPEN)}


def customer_counts():
    base = Users.query.filter(Users.role == UserRole.USER)
    week = utcnow() - timedelta(days=7)
    return {
        'total': base.count(),
        'email_verified': base.filter(Users.email_verified_at.isnot(None)).count(),
        'unverified': base.filter(Users.email_verified_at.is_(None)).count(),
        'onboarded': base.filter(Users.onboarded_at.isnot(None)).count(),
        'suspended': base.filter(Users.status == UserStatus.SUSPENDED).count(),
        'deleted': base.filter(Users.status == UserStatus.DELETED).count(),
        'new_last_7_days': base.filter(Users.created_on >= week).count(),
    }
