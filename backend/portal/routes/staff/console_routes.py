"""Admin console APIs (ADMIN accounts only), added to the /admin router:

    GET   /admin/analytics                       ?days=7|30|90  KPIs vs the previous period, daily series, status mix,
                                                 bill categories, customer funnel, queue health
    GET   /admin/transactions                    ?kind=ALL|BILL|TRANSFER|SCAN, status, q, from, to, customer, page
    GET   /admin/transactions/{kind}/{id}        one transaction, the customer and its audit events
    GET   /admin/customers                       ?q, status, stage, cards, sort, page   (with per-status counts)
    GET   /admin/customers/{id}                  profile, verification, cards, bank accounts, money stats
    GET   /admin/audit-logs/actions              distinct actions (for the filter)
    GET   /admin/audit-logs/export               up to 5,000 rows for the current filters (the browser builds the CSV)
    GET   /admin/settings                        profile, this admin's sessions, roles & permissions, system status
    POST  /admin/settings/sessions/{id}/revoke   sign one of your other devices out
    POST  /admin/settings/sessions/revoke-others sign out everywhere except this device

Every number comes from the database; nothing here is estimated or sampled. Secrets are never returned:
system status reports only whether an integration is configured and its mode.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import Depends, Request
from sqlalchemy import and_, false, func, or_, text as sql_text

from portal import db
from portal.database import paginate
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, revoke_session, staff_required
from portal.helpers.dates import IST, today_ist
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import money
from portal.models.audit_logs import AuditLogs
from portal.models.base import iso, utcnow
from portal.models.bill_pay import BillPayments, FulfilmentStatus, PaymentStatus
from portal.models.card_transfers import BankAccounts, BankAccountStatus, CardTransfers, TransferStatus
from portal.models.linked_cards import LinkedCards, LinkedCardStatus
from portal.models.qr_payments import QrPayments
from portal.models.support import SupportTickets
from portal.models.user_sessions import SessionStatus, UserSessions
from portal.models.users import UserRole, Users, UserStatus
from portal.settings import config

from . import logger
from .common import customer_counts, customer_detail, customers_query, customer_row, find_customer, int_arg

KINDS = ('BILL', 'TRANSFER', 'SCAN')
STATUSES = ('SUCCESS', 'FAILED', 'PENDING', 'CANCELLED', 'HANDED_OFF')
S, F, T = PaymentStatus, FulfilmentStatus, TransferStatus
BP, CT, QR = BillPayments, CardTransfers, QrPayments
ZERO = Decimal('0')

# One meaning of "status" across products. A bill is SUCCESS only when the gateway collected it AND the biller
# accepted it; a scanned UPI code is only handed to the customer's UPI app, so its outcome is unknown.
BILL_STATUS = {
    'SUCCESS': and_(BP.status == S.SUCCESS, BP.fulfilment_status == F.SUCCESS),
    'FAILED': and_(BP.status != S.CANCELLED, or_(BP.status == S.FAILED, BP.fulfilment_status == F.FAILED)),
    'PENDING': and_(BP.status.in_([S.CREATED, S.PENDING, S.SUCCESS]), BP.fulfilment_status.in_([F.NOT_STARTED, F.PENDING])),
    'CANCELLED': BP.status == S.CANCELLED,
}
TRANSFER_STATUS = {
    'SUCCESS': CT.status == T.SUCCESS, 'FAILED': CT.status == T.FAILED,
    'PENDING': CT.status.in_([T.CREATED, T.PROCESSING]), 'CANCELLED': CT.status == T.CANCELLED,
}


def _bill_state(status, fulfilment):
    if status == S.CANCELLED:
        return 'CANCELLED'
    if status == S.FAILED or fulfilment == F.FAILED:
        return 'FAILED'
    if status == S.SUCCESS and fulfilment == F.SUCCESS:
        return 'SUCCESS'
    return 'PENDING'


def _transfer_state(status):
    return {T.SUCCESS: 'SUCCESS', T.FAILED: 'FAILED', T.CANCELLED: 'CANCELLED'}.get(status, 'PENDING')


# ── arguments ───────────────────────────────────────────────────────────────

def _date_arg(request, name):
    try:
        return date.fromisoformat(str(request.query_params.get(name) or '')[:10])
    except ValueError:
        return None


def _utc(d):
    """Start of an India calendar day as a naive UTC datetime (how created_at is stored)."""
    return datetime.combine(d, time.min) - IST


def _ist_day(dt):
    return (dt + IST).date()


def _who(u):
    return {'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email} if u else None


def _like(v):
    return f'%{v.lower()}%'


# ── transactions ────────────────────────────────────────────────────────────

def _query(kind, status, q, start, end, customer):
    model = {'BILL': BP, 'TRANSFER': CT, 'SCAN': QR}[kind]
    x = db.session.query(model, Users).join(Users, Users.user_id == model.user_id)
    if status:
        if kind == 'BILL':
            x = x.filter(BILL_STATUS[status]) if status in BILL_STATUS else x.filter(false())
        elif kind == 'TRANSFER':
            x = x.filter(TRANSFER_STATUS[status]) if status in TRANSFER_STATUS else x.filter(false())
        elif status != 'HANDED_OFF':
            x = x.filter(false())
    if customer is not None:
        x = x.filter(model.user_id == customer.user_id)
    created = model.created_at
    if start:
        x = x.filter(created >= _utc(start))
    if end:
        x = x.filter(created < _utc(end + timedelta(days=1)))
    if q:
        like = _like(q)
        who = [func.lower(Users.email).like(like), func.lower(func.coalesce(Users.full_name, '')).like(like)]
        if kind == 'BILL':
            x = x.filter(or_(func.lower(BP.receipt_number).like(like), func.lower(func.coalesce(BP.biller_name, '')).like(like),
                             func.lower(func.coalesce(BP.provider_payment_id, '')).like(like),
                             func.lower(func.coalesce(BP.provider_order_id, '')).like(like), BP.public_id == q, *who))
        elif kind == 'TRANSFER':
            x = x.filter(or_(func.lower(CT.txn_ref).like(like), func.lower(func.coalesce(CT.bill_name, '')).like(like),
                             func.lower(func.coalesce(CT.provider_ref, '')).like(like),
                             func.lower(func.coalesce(CT.bank_ref, '')).like(like), CT.public_id == q, *who))
        else:
            x = x.filter(or_(func.lower(QR.payee_vpa).like(like), func.lower(func.coalesce(QR.payee_name, '')).like(like),
                             QR.public_id == q, *who))
    return x, created


def _row(kind, m, u):
    from portal.helpers.bill_catalogue import CATEGORY_BY_CODE
    if kind == 'BILL':
        cat = CATEGORY_BY_CODE.get(m.category_code, {})
        return {'kind': 'BILL', 'id': m.public_id, 'transaction_id': m.receipt_number,
                'status': _bill_state(m.status, m.fulfilment_status), 'amount': money(m.amount), 'fee': money(m.fee),
                'total': money(m.total), 'title': m.biller_name or cat.get('name'), 'subtitle': f"{cat.get('name', m.category_code)} · {m.account_label}",
                'emoji': cat.get('emoji'), 'method': m.payment_method, 'refund_status': m.refund_status,
                'reason': m.failure_reason or (m.fulfilment_message if m.fulfilment_status == F.FAILED else None),
                'customer': _who(u), 'created_at': iso(m.created_at)}
    if kind == 'TRANSFER':
        card, bank = m.card, m.bank_account
        return {'kind': 'TRANSFER', 'id': m.public_id, 'transaction_id': m.txn_ref, 'status': _transfer_state(m.status),
                'amount': money(m.amount), 'fee': money(m.fee), 'total': money(m.total),
                'title': m.bill_name or 'Card to own bank account',
                'subtitle': f"Card •••• {card.last4 if card else '----'} → A/c •••• {bank.last4 if bank else '----'}",
                'emoji': '🏦', 'method': 'card_transfer', 'refund_status': None, 'reason': m.failure_reason,
                'customer': _who(u), 'created_at': iso(m.created_at)}
    return {'kind': 'SCAN', 'id': m.public_id, 'transaction_id': m.public_id, 'status': 'HANDED_OFF',
            'amount': money(m.amount), 'fee': None, 'total': money(m.amount), 'title': m.payee_name or m.payee_vpa,
            'subtitle': f'UPI · {m.payee_vpa}', 'emoji': '📷', 'method': 'upi_app', 'refund_status': None,
            'reason': None, 'customer': _who(u), 'created_at': iso(m.created_at)}


def _events(*ids):
    ids = [i for i in ids if i]
    if not ids:
        return []
    rows = AuditLogs.query.filter(AuditLogs.entity_id.in_(ids)).order_by(AuditLogs.created_on.asc()).limit(50).all()
    return [{'action': r.action, 'status': r.status, 'details': r.details, 'created_on': iso(r.created_on)} for r in rows]


# ── analytics ───────────────────────────────────────────────────────────────

def _pct_change(cur, prev):
    if not prev:
        return None
    return round((float(cur) - float(prev)) / float(prev) * 100, 1)


def analytics_payload(days):
    today = today_ist()
    first = today - timedelta(days=days - 1)
    prev_first = first - timedelta(days=days)
    since = _utc(prev_first)

    bills = db.session.query(BP.created_at, BP.status, BP.fulfilment_status, BP.total, BP.category_code) \
        .filter(BP.created_at >= since).all()
    transfers = db.session.query(CT.created_at, CT.status, CT.total).filter(CT.created_at >= since).all()
    scans = db.session.query(QR.created_at).filter(QR.created_at >= since).all()
    signups = db.session.query(Users.created_on).filter(Users.role == UserRole.USER, Users.created_on >= since).all()

    day = defaultdict(lambda: {'signups': 0, 'success_count': 0, 'success_amount': ZERO, 'failed_count': 0,
                               'pending_count': 0})
    period = {'cur': defaultdict(lambda: ZERO), 'prev': defaultdict(lambda: ZERO)}
    mix = defaultdict(int)
    kinds = {'BILL': {'count': 0, 'amount': ZERO}, 'TRANSFER': {'count': 0, 'amount': ZERO}, 'SCAN': {'count': 0}}
    cats = defaultdict(lambda: {'count': 0, 'amount': ZERO})

    def money_event(created, state, total, kind, category=None):
        d = _ist_day(created)
        which = 'cur' if d >= first else 'prev'
        p = period[which]
        if state != 'CANCELLED':
            p['transactions'] += 1
        if state == 'SUCCESS':
            p['success'] += 1
            p['volume'] += total or ZERO
        elif state == 'FAILED':
            p['failed'] += 1
        if which == 'cur':
            mix[state] += 1
            row = day[d]
            if state == 'SUCCESS':
                row['success_count'] += 1
                row['success_amount'] += total or ZERO
                kinds[kind]['count'] += 1
                kinds[kind]['amount'] += total or ZERO
                if category:
                    cats[category]['count'] += 1
                    cats[category]['amount'] += total or ZERO
            elif state == 'FAILED':
                row['failed_count'] += 1
            elif state == 'PENDING':
                row['pending_count'] += 1

    for created, status, fulfil, total, category in bills:
        money_event(created, _bill_state(status, fulfil), total, 'BILL', category)
    for created, status, total in transfers:
        money_event(created, _transfer_state(status), total, 'TRANSFER')
    for (created,) in scans:
        if _ist_day(created) >= first:
            kinds['SCAN']['count'] += 1
    for (created,) in signups:
        d = _ist_day(created)
        period['cur' if d >= first else 'prev']['signups'] += 1
        if d >= first:
            day[d]['signups'] += 1

    def rate(p):
        done = p['success'] + p['failed']
        return round(float(p['success']) / float(done) * 100, 1) if done else None

    cur, prev = period['cur'], period['prev']
    avg = (cur['volume'] / cur['success']) if cur['success'] else None
    prev_avg = (prev['volume'] / prev['success']) if prev['success'] else None
    series = []
    for i in range(days):
        d = first + timedelta(days=i)
        r = day[d]
        series.append({'date': d.isoformat(), 'signups': r['signups'], 'success_count': r['success_count'],
                       'success_amount': money(r['success_amount']), 'failed_count': r['failed_count'],
                       'pending_count': r['pending_count']})

    from portal.helpers.bill_catalogue import CATEGORY_BY_CODE
    from portal.helpers.support import payment_issues, ticket_counts
    top = sorted(cats.items(), key=lambda kv: kv[1]['amount'], reverse=True)[:8]
    customers = customer_counts()
    return {
        'days': days, 'from': first.isoformat(), 'to': today.isoformat(),
        'kpis': {
            'volume': {'value': money(cur['volume']), 'previous': money(prev['volume']), 'change': _pct_change(cur['volume'], prev['volume'])},
            'transactions': {'value': int(cur['transactions']), 'previous': int(prev['transactions']),
                             'change': _pct_change(cur['transactions'], prev['transactions'])},
            'success_rate': {'value': rate(cur), 'previous': rate(prev),
                             'change': round(rate(cur) - rate(prev), 1) if rate(cur) is not None and rate(prev) is not None else None},
            'new_customers': {'value': int(cur['signups']), 'previous': int(prev['signups']),
                              'change': _pct_change(cur['signups'], prev['signups'])},
            'avg_value': {'value': money(avg) if avg is not None else None, 'previous': money(prev_avg) if prev_avg is not None else None,
                          'change': _pct_change(avg, prev_avg) if avg is not None and prev_avg else None},
        },
        'series': series,
        'status_mix': {s: mix.get(s, 0) for s in ('SUCCESS', 'FAILED', 'PENDING', 'CANCELLED')},
        'kinds': {k: {'count': v['count'], **({'amount': money(v['amount'])} if 'amount' in v else {})} for k, v in kinds.items()},
        'categories': [{'code': c, 'name': CATEGORY_BY_CODE.get(c, {}).get('name', c), 'emoji': CATEGORY_BY_CODE.get(c, {}).get('emoji'),
                        'count': v['count'], 'amount': money(v['amount'])} for c, v in top],
        'customers': customers,
        'funnel': {'registered': customers['total'] - customers['deleted'],
                   'email_verified': customers['email_verified'],
                   'card_linked': db.session.query(func.count(func.distinct(LinkedCards.user_id)))
                       .filter(LinkedCards.status == LinkedCardStatus.LINKED).scalar() or 0,
                   'onboarded': customers['onboarded'],
                   'paid': db.session.query(func.count(func.distinct(BP.user_id))).filter(BILL_STATUS['SUCCESS']).scalar() or 0},
        'linked_cards': LinkedCards.query.filter_by(status=LinkedCardStatus.LINKED).count(),
        'tickets': ticket_counts(),
        'issues': payment_issues()['counts'],
    }


# ── customers ───────────────────────────────────────────────────────────────

def _has_card():
    return LinkedCards.query.filter(LinkedCards.user_id == Users.user_id, LinkedCards.status == LinkedCardStatus.LINKED).exists()


def _customer_stats(u):
    paid = db.session.query(func.count(BP.bill_payment_id), func.coalesce(func.sum(BP.total), 0)) \
        .filter(BP.user_id == u.user_id, BILL_STATUS['SUCCESS']).one()
    sent = db.session.query(func.count(CT.transfer_id), func.coalesce(func.sum(CT.total), 0)) \
        .filter(CT.user_id == u.user_id, CT.status == T.SUCCESS).one()
    return {
        'bills_paid': int(paid[0] or 0), 'bills_amount': money(paid[1] or 0),
        'bills_failed': BP.query.filter(BP.user_id == u.user_id, BILL_STATUS['FAILED']).count(),
        'transfers': int(sent[0] or 0), 'transfers_amount': money(sent[1] or 0),
        'scans': QR.query.filter_by(user_id=u.user_id).count(),
        'tickets': SupportTickets.query.filter_by(user_id=u.user_id).count(),
        'lifetime_value': money(Decimal(paid[1] or 0) + Decimal(sent[1] or 0)),
    }


# ── audit ───────────────────────────────────────────────────────────────────

def audit_query(request):
    q = AuditLogs.query.outerjoin(Users, Users.user_id == AuditLogs.user_id)
    p = request.query_params
    action = (p.get('action') or '').strip().upper()[:60]
    if action:
        q = q.filter(AuditLogs.action == action)
    actor = (p.get('actor') or '').upper()
    if actor == 'STAFF':
        q = q.filter(Users.role.in_(UserRole.STAFF))
    elif actor == 'CUSTOMER':
        q = q.filter(Users.role == UserRole.USER)
    elif actor == 'SYSTEM':
        q = q.filter(AuditLogs.user_id.is_(None))
    status = (p.get('status') or '').upper()[:20]
    if status in ('SUCCESS', 'FAILED'):
        q = q.filter(AuditLogs.status == status) if status == 'SUCCESS' else q.filter(AuditLogs.status != 'SUCCESS')
    uid = (p.get('user') or '').strip()[:32]
    if uid:
        u = Users.query.filter_by(public_id=uid).first()
        q = q.filter(AuditLogs.user_id == (u.user_id if u else -1))
    text = (p.get('q') or '').strip()[:80]
    if text:
        like = _like(text)
        q = q.filter(or_(func.lower(AuditLogs.action).like(like), func.lower(func.coalesce(AuditLogs.entity_id, '')).like(like),
                         func.lower(func.coalesce(Users.email, '')).like(like), func.lower(func.coalesce(AuditLogs.ip_address, '')).like(like)))
    start, end = _date_arg(request, 'from'), _date_arg(request, 'to')
    if start:
        q = q.filter(AuditLogs.created_on >= _utc(start))
    if end:
        q = q.filter(AuditLogs.created_on < _utc(end + timedelta(days=1)))
    return q.order_by(AuditLogs.created_on.desc(), AuditLogs.log_id.desc())


def audit_rows(items):
    ids = {x.user_id for x in items if x.user_id}
    users = {u.user_id: u for u in Users.query.filter(Users.user_id.in_(ids)).all()} if ids else {}
    out = []
    for x in items:
        u = users.get(x.user_id)
        out.append({'id': x.log_id, 'action': x.action, 'status': x.status, 'entity_type': x.entity_type,
                    'entity_id': x.entity_id, 'actor_id': u.public_id if u else None,
                    'actor_name': u.full_name if u else None, 'actor_email': u.email if u else None,
                    'actor_role': u.role if u else None, 'ip_address': x.ip_address, 'user_agent': x.user_agent,
                    'details': x.details, 'created_on': iso(x.created_on)})
    return out


# ── settings ────────────────────────────────────────────────────────────────

PERMISSIONS = [
    # (area, what, ADMIN, SUPPORT, USER)
    ('Overview', 'Dashboard KPIs and analytics', True, True, False),
    ('Customers', 'Search and view customer profiles, cards and history', True, True, False),
    ('Customers', 'Suspend and reactivate accounts', True, False, False),
    ('Payments', 'View all transactions and their details', True, False, False),
    ('Payments', 'Payment issues (failed, stuck, refunds)', True, True, False),
    ('Support', 'View, reply to and resolve tickets', True, True, False),
    ('Support', 'Assign tickets', True, True, False),
    ('Audit', 'Audit trail and activity history', True, False, False),
    ('Settings', 'System configuration status', True, False, False),
    ('Customer app', 'Link cards, pay bills, raise tickets (own account only)', False, False, True),
]


def system_status():
    from portal.helpers import gateways
    from portal.helpers.bill_catalogue import CATEGORIES
    from portal.helpers.email import email_configured
    from portal.helpers.sms import sms_configured
    from portal.providers.bill_pay import registry as bill_registry
    from portal.providers.card_transfer import registry as transfer_registry
    from portal.routes.bills.routes import availability, gateway_config
    c = config
    live = sum(1 for x in CATEGORIES if availability(x['code'])['live'])
    try:
        version = db.session.execute(sql_text('SELECT version_num FROM alembic_version')).scalar()
    except Exception:
        db.session.rollback()
        version = None
    gw = gateway_config()
    return [
        {'key': 'environment', 'label': 'Environment', 'value': c.get('APP_ENV'), 'ok': True,
         'hint': 'DEV / TEST / PROD — set by APP_ENV.'},
        {'key': 'gateway', 'label': f"Payment gateway ({gw['label']})", 'ok': gw['configured'],
         'value': f"Configured · {gw['mode']}" if gw['configured'] else 'Not configured',
         'hint': 'PAYMENT_GATEWAY / ' + gateways.active().hint},
        {'key': 'billpay', 'label': 'Bill-payment provider (BBPS)', 'ok': bill_registry.get_provider() is not None,
         'value': f"{c.get('BILLPAY_PROVIDER') or 'None'} · {live} of {len(CATEGORIES)} bill types live",
         'hint': 'BILLPAY_PROVIDER — bills stay "not available" until it is configured.'},
        {'key': 'transfers', 'label': 'Card-to-bank transfer provider', 'ok': transfer_registry.get_provider() is not None,
         'value': c.get('CARD_TRANSFER_PROVIDER') or 'Not configured', 'hint': 'CARD_TRANSFER_PROVIDER'},
        {'key': 'email', 'label': 'Email delivery', 'ok': email_configured(),
         'value': (c.get('EMAIL_PROVIDER') or 'Not configured'), 'hint': 'EMAIL_PROVIDER (smtp | console)'},
        {'key': 'sms', 'label': 'SMS (OTP) delivery', 'ok': sms_configured(),
         'value': (c.get('SMS_PROVIDER') or 'Not configured'), 'hint': 'SMS_PROVIDER'},
        {'key': 'fees', 'label': 'Fees', 'ok': True,
         'value': f"Bills ₹{c.get('BILL_PAYMENT_FEE_INR') or '0'} · Transfers {c.get('CARD_TRANSFER_FEE_PERCENT') or '0'}%",
         'hint': 'BILL_PAYMENT_FEE_INR / CARD_TRANSFER_FEE_PERCENT'},
        {'key': 'sessions', 'label': 'Session security', 'ok': True,
         'value': f"App lock after {c.get('SESSION_IDLE_LOCK_MINUTES')} min · staff sign-out after {c.get('STAFF_IDLE_MINUTES')} min idle",
         'hint': 'SESSION_IDLE_LOCK_MINUTES / STAFF_IDLE_MINUTES'},
        {'key': 'database', 'label': 'Database', 'ok': version is not None,
         'value': f"{db.session.get_bind().dialect.name} · schema {version or 'unknown'}", 'hint': 'python manage.py db upgrade'},
        {'key': 'frontend', 'label': 'App URL', 'ok': True, 'value': c.get('FRONTEND_URL'), 'hint': 'FRONTEND_URL'},
    ]


def _session_row(s, current):
    return {'id': s.public_id, 'current': s.session_id == current.session_id, 'ip_address': s.ip_address,
            'user_agent': s.user_agent, 'created_on': iso(s.created_on), 'last_active_at': iso(s.last_active_at),
            'expires_at': iso(s.expires_at)}


def add_console_routes(router):
    admin = staff_required(UserRole.ADMIN)

    @router.get('/analytics', summary='Dashboard analytics',
                description='KPIs for the period vs the previous period, a daily series (India time), status mix, top bill '
                            'categories, the customer funnel and queue health. Query: days = 7 | 30 | 90.')
    def analytics(request: Request):
        days = int_arg(request, 'days', 30)
        return ok(analytics_payload(days if days in (7, 30, 90) else 30))

    @router.get('/transactions', summary='All transactions',
                description='Bill payments, card-to-bank transfers and scanned UPI hand-offs, newest first. Query: kind, '
                            'status (SUCCESS | FAILED | PENDING | CANCELLED | HANDED_OFF), q, from, to (YYYY-MM-DD, India '
                            'time), customer (public id), page, per_page.')
    def transactions(request: Request):
        p = request.query_params
        kind = (p.get('kind') or 'ALL').upper()
        kinds = KINDS if kind not in KINDS else (kind,)
        status = (p.get('status') or '').upper()
        status = status if status in STATUSES else ''
        text = (p.get('q') or '').strip()[:80]
        start, end = _date_arg(request, 'from'), _date_arg(request, 'to')
        customer = None
        if p.get('customer'):
            customer = find_customer(p.get('customer'))
            if customer is None:
                return fail('Customer not found.', 404, code='NOT_FOUND')
        page = min(max(int_arg(request, 'page', 1), 1), 200)
        per_page = min(max(int_arg(request, 'per_page', 20), 1), 50)

        rows, total = [], 0
        for k in kinds:
            x, created = _query(k, status, text, start, end, customer)
            total += x.order_by(None).count()
            rows += [(m, u, k) for m, u in x.order_by(created.desc()).limit(page * per_page).all()]
        rows.sort(key=lambda r: r[0].created_at, reverse=True)
        items = [_row(k, m, u) for m, u, k in rows[(page - 1) * per_page: page * per_page]]

        counts = {}
        for s in STATUSES:
            counts[s] = sum(_query(k, s, text, start, end, customer)[0].order_by(None).count() for k in kinds)
        volume = ZERO
        if 'BILL' in kinds:
            volume += _query('BILL', 'SUCCESS', text, start, end, customer)[0] \
                .with_entities(func.coalesce(func.sum(BP.total), 0)).scalar() or ZERO
        if 'TRANSFER' in kinds:
            volume += _query('TRANSFER', 'SUCCESS', text, start, end, customer)[0] \
                .with_entities(func.coalesce(func.sum(CT.total), 0)).scalar() or ZERO
        return ok({'transactions': items, 'page': page, 'pages': (total + per_page - 1) // per_page if total else 0,
                   'total': total, 'counts': {**counts, 'ALL': sum(counts.values())}, 'success_volume': money(volume)})

    @router.get('/transactions/{kind}/{txn_id}', summary='One transaction')
    def transaction(kind: str, txn_id: str):
        from portal.helpers.support import staff_bill_row
        kind, txn_id = kind.upper(), str(txn_id)[:40]
        if kind == 'BILL':
            p = BP.query.filter(or_(BP.public_id == txn_id, BP.receipt_number == txn_id)).first()
            if p is None:
                return fail('Transaction not found.', 404, code='NOT_FOUND')
            row = staff_bill_row(p)
            return ok({'kind': 'BILL', 'status': _bill_state(p.status, p.fulfilment_status), 'payment': row,
                       'events': _events(p.public_id, p.receipt_number)})
        if kind == 'TRANSFER':
            from portal.routes.card_transfers.routes import serialize_transfer
            t = CT.query.filter(or_(CT.public_id == txn_id, CT.txn_ref == txn_id)).first()
            if t is None:
                return fail('Transaction not found.', 404, code='NOT_FOUND')
            u = db.session.get(Users, t.user_id)
            return ok({'kind': 'TRANSFER', 'status': _transfer_state(t.status),
                       'transfer': {**serialize_transfer(t), 'customer': _who(u)}, 'events': _events(t.public_id, t.txn_ref)})
        if kind == 'SCAN':
            from portal.routes.scan.routes import serialize as serialize_scan
            s = QR.query.filter_by(public_id=txn_id).first()
            if s is None:
                return fail('Transaction not found.', 404, code='NOT_FOUND')
            u = db.session.get(Users, s.user_id)
            return ok({'kind': 'SCAN', 'status': 'HANDED_OFF', 'scan': {**serialize_scan(s), 'customer': _who(u)},
                       'events': _events(s.public_id)})
        return fail('Unknown transaction type.', 404, code='NOT_FOUND')

    @router.get('/customers', summary='Customers (console)',
                description='Query: q, status (ACTIVE | SUSPENDED | DELETED), stage (ONBOARDED | SETTING_UP | '
                            'EMAIL_UNVERIFIED), cards (WITH | WITHOUT), sort (newest | oldest | last_login | name), page.')
    def customers(request: Request):
        p = request.query_params
        status = (p.get('status') or '').upper()
        x = customers_query(p.get('q') or '', status)
        stage = (p.get('stage') or '').upper()
        if stage == 'ONBOARDED':
            x = x.filter(Users.onboarded_at.isnot(None))
        elif stage == 'SETTING_UP':
            x = x.filter(Users.onboarded_at.is_(None), Users.email_verified_at.isnot(None))
        elif stage == 'EMAIL_UNVERIFIED':
            x = x.filter(Users.email_verified_at.is_(None))
        cards = (p.get('cards') or '').upper()
        if cards == 'WITH':
            x = x.filter(_has_card())
        elif cards == 'WITHOUT':
            x = x.filter(~_has_card())
        sort = (p.get('sort') or 'newest').lower()
        order = {'oldest': Users.created_on.asc(), 'last_login': Users.last_login.desc(),
                 'name': func.lower(func.coalesce(Users.full_name, '')).asc()}.get(sort, Users.created_on.desc())
        x = x.order_by(None).order_by(order, Users.user_id.desc())
        page = max(int_arg(request, 'page', 1), 1)
        per_page = min(max(int_arg(request, 'per_page', 20), 1), 50)
        items, total, pages = paginate(x, page, per_page)
        ids = [u.user_id for u in items]
        card_n = dict(db.session.query(LinkedCards.user_id, func.count(LinkedCards.card_id))
                      .filter(LinkedCards.user_id.in_(ids), LinkedCards.status == LinkedCardStatus.LINKED)
                      .group_by(LinkedCards.user_id).all()) if ids else {}
        paid = dict(db.session.query(BP.user_id, func.coalesce(func.sum(BP.total), 0))
                    .filter(BP.user_id.in_(ids), BILL_STATUS['SUCCESS']).group_by(BP.user_id).all()) if ids else {}
        c = customer_counts()
        return ok({'customers': [{**customer_row(u), 'cards': int(card_n.get(u.user_id, 0)), 'paid_total': money(paid.get(u.user_id, 0))}
                                 for u in items],
                   'page': page, 'pages': pages, 'total': total,
                   'counts': {'ALL': c['total'], 'ACTIVE': c['total'] - c['suspended'] - c['deleted'],
                              'SUSPENDED': c['suspended'], 'DELETED': c['deleted'], 'ONBOARDED': c['onboarded'],
                              'EMAIL_UNVERIFIED': c['unverified']}})

    @router.get('/customers/{user_id}', summary='Customer profile (console)')
    def customer(user_id: str):
        from portal.routes.card_transfers.routes import serialize_bank
        u = find_customer(user_id)
        if u is None:
            return fail('Customer not found.', 404, code='NOT_FOUND')
        d = customer_detail(u)
        banks = BankAccounts.query.filter(BankAccounts.user_id == u.user_id, BankAccounts.status != BankAccountStatus.REMOVED).all()
        steps = d['onboarding']['steps']
        return ok({'user': {
            **d, 'stats': _customer_stats(u), 'bank_accounts': [serialize_bank(b) for b in banks],
            'verification': [
                {'key': 'email', 'label': 'Email address', 'done': d['email_verified'], 'how': 'One-time code sent to the email'},
                {'key': 'mobile', 'label': 'Mobile number', 'done': d['mobile_verified'], 'how': 'One-time code by SMS'},
                {'key': 'card', 'label': 'Credit card confirmed', 'done': any(c['confirmed'] for c in d['cards']),
                 'how': 'A payment charged to the linked card. Linking alone only checks the mobile number'},
                {'key': 'bank', 'label': 'Own bank account', 'done': any(b.status == BankAccountStatus.VERIFIED for b in banks),
                 'how': "Account holder's name matched at the bank"},
                {'key': 'mpin', 'label': 'MPIN set', 'done': d['has_mpin'], 'how': 'Unlocks the app and approves payments'},
                {'key': 'biometric', 'label': 'Biometric sign-in', 'done': d['biometric_enabled'], 'how': 'Passkey on the device'},
            ],
            'onboarding_steps': [{'key': k, 'state': v} for k, v in steps.items()],
        }})

    @router.get('/audit-logs/actions', summary='Audit actions', description='Every distinct action in the audit trail.')
    def audit_actions():
        rows = db.session.query(AuditLogs.action, func.count(AuditLogs.log_id)).group_by(AuditLogs.action) \
            .order_by(AuditLogs.action).all()
        return ok({'actions': [{'action': a, 'count': int(n)} for a, n in rows]})

    @router.get('/audit-logs/export', summary='Audit trail export',
                description='Up to 5,000 rows for the same filters as /audit-logs (the console turns them into a CSV).')
    def audit_export(request: Request, auth: Auth = Depends(admin)):
        rows = audit_rows(audit_query(request).limit(5000).all())
        audit('ADMIN_AUDIT_EXPORT', auth.user.user_id, 'AUDIT_LOG', None, details={'rows': len(rows)})
        return ok({'logs': rows, 'total': len(rows)})

    @router.get('/settings', summary='Admin settings',
                description='Your profile and signed-in devices, the role permission matrix and integration status. '
                            'Staff accounts are managed in the backend .env (ADMIN_* / SUPPORT_*).')
    def settings(auth: Auth = Depends(admin)):
        me = auth.user
        sessions = UserSessions.query.filter(UserSessions.user_id == me.user_id, UserSessions.status == SessionStatus.ACTIVE,
                                             UserSessions.expires_at > utcnow()).order_by(UserSessions.last_active_at.desc()).all()
        staff = Users.query.filter(Users.role.in_(UserRole.STAFF)).order_by(Users.role).all()
        return ok({
            'profile': {'user_id': me.public_id, 'full_name': me.full_name, 'email': me.email, 'role': me.role,
                        'status': me.status, 'created_on': iso(me.created_on), 'last_login': iso(me.last_login),
                        'password_set_at': iso(me.password_set_at), 'managed_by': '.env (ADMIN_EMAIL / ADMIN_PASSWORD / ADMIN_NAME)'},
            'sessions': [_session_row(s, auth.session) for s in sessions],
            'staff': [{'user_id': u.public_id, 'full_name': u.full_name, 'email': u.email, 'role': u.role, 'status': u.status,
                       'last_login': iso(u.last_login)} for u in staff],
            'roles': [{'key': r, 'label': {'ADMIN': 'Admin', 'SUPPORT': 'Support', 'USER': 'Customer'}[r]} for r in ('ADMIN', 'SUPPORT', 'USER')],
            'permissions': [{'area': a, 'what': w, 'ADMIN': ad, 'SUPPORT': su, 'USER': us} for a, w, ad, su, us in PERMISSIONS],
            'system': system_status(),
        })

    @router.post('/settings/sessions/revoke-others', summary='Sign out other devices')
    def revoke_others(auth: Auth = Depends(admin)):
        try:
            n = 0
            for s in UserSessions.query.filter(UserSessions.user_id == auth.user.user_id, UserSessions.status == SessionStatus.ACTIVE,
                                               UserSessions.session_id != auth.session.session_id):
                revoke_session(s, 'ADMIN_SIGNED_OUT_OTHERS')
                n += 1
            db.session.commit()
            audit('ADMIN_SESSIONS_REVOKED', auth.user.user_id, 'SESSION', None, details={'count': n})
            return ok({'revoked': n})
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/settings/revoke-others')

    @router.post('/settings/sessions/{session_id}/revoke', summary='Sign out one device')
    def revoke_one(session_id: str, auth: Auth = Depends(admin)):
        try:
            s = UserSessions.query.filter_by(public_id=str(session_id)[:32], user_id=auth.user.user_id,
                                             status=SessionStatus.ACTIVE).first()
            if s is None:
                return fail('Session not found.', 404, code='NOT_FOUND')
            if s.session_id == auth.session.session_id:
                return fail('Use Sign out to end this session.', 409, code='CURRENT_SESSION')
            revoke_session(s, 'ADMIN_SIGNED_OUT_DEVICE')
            db.session.commit()
            audit('ADMIN_SESSION_REVOKED', auth.user.user_id, 'SESSION', s.public_id)
            return ok({'revoked': 1})
        except Exception:
            db.session.rollback()
            return server_error(logger, 'admin/settings/revoke-one')
