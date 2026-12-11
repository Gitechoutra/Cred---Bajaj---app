"""Admin console APIs: analytics, transactions, customers, tickets assignment, audit filters, settings.
Every figure must come from the database rows created here."""

from datetime import timedelta
from decimal import Decimal

from tests.conftest import auth, link_card, register
from tests.test_staff import ADMIN, SUPPORT, staff_token


def _ok(r, code=200):
    assert r.status_code == code, r.json()
    return r.json()['response']


def _bill(user_id, n, status='SUCCESS', fulfil='SUCCESS', total='500.00', category='ELECTRICITY', days_ago=0, biller='BESCOM'):
    from portal import db
    from portal.models.base import utcnow
    from portal.models.bill_pay import BillPayments
    p = BillPayments(user_id=user_id, category_code=category, account_label='••7890', account_hash=f'h{n}', biller_name=biller,
                     amount=Decimal(total), fee=Decimal('0'), total=Decimal(total), provider_order_id=f'ord{n}',
                     status=status, fulfilment_status=fulfil, idempotency_key=f'k{n}', receipt_number=f'BPTEST{n:04d}',
                     created_at=utcnow() - timedelta(days=days_ago))
    db.session.add(p)
    db.session.commit()
    return p


def _customer(app, sent_otps, **kw):
    c, token = register(app, sent_otps, **kw)
    from portal.models.users import Users
    return c, token, Users.query.filter_by(email=kw.get('email', 'asha@example.com')).one()


def test_console_apis_are_admin_only(app, sent_otps):
    c, token, _ = _customer(app, sent_otps)
    sc, st = staff_token(app, 'support', SUPPORT)
    for path in ('/v1/admin/analytics', '/v1/admin/transactions', '/v1/admin/customers', '/v1/admin/settings',
                 '/v1/admin/audit-logs/actions'):
        assert c.get(path, headers=auth(token)).status_code in (401, 403), path
        assert sc.get(path, headers=auth(st)).status_code in (401, 403), path


def test_analytics_counts_only_real_rows(app, sent_otps):
    _, _, u = _customer(app, sent_otps)
    _bill(u.user_id, 1, total='1200.00')
    _bill(u.user_id, 2, total='300.00', category='WATER', biller='BWSSB')
    _bill(u.user_id, 3, status='FAILED', fulfil='NOT_STARTED')
    _bill(u.user_id, 4, status='PENDING', fulfil='NOT_STARTED')
    _bill(u.user_id, 5, status='SUCCESS', fulfil='FAILED')                 # biller refused → failed (refunded)
    _bill(u.user_id, 6, total='800.00', days_ago=10)                         # previous 7-day period
    ac, at = staff_token(app, 'admin', ADMIN)
    a = _ok(ac.get('/v1/admin/analytics?days=7', headers=auth(at)))
    k = a['kpis']
    assert k['volume']['value'] == '1500.00' and k['volume']['previous'] == '800.00'
    assert k['transactions']['value'] == 5 and k['success_rate']['value'] == 50.0     # 2 paid of 4 finished
    assert k['new_customers']['value'] == 1
    assert a['status_mix'] == {'SUCCESS': 2, 'FAILED': 2, 'PENDING': 1, 'CANCELLED': 0}
    assert len(a['series']) == 7 and sum(d['success_count'] for d in a['series']) == 2
    assert a['series'][-1]['success_amount'] == '1500.00'
    assert [c['code'] for c in a['categories']] == ['ELECTRICITY', 'WATER']
    assert a['funnel']['paid'] == 1 and a['customers']['total'] == 1
    assert _ok(ac.get('/v1/admin/analytics?days=30', headers=auth(at)))['kpis']['volume']['value'] == '2300.00'


def test_transactions_filter_search_and_detail(app, sent_otps):
    _, _, u = _customer(app, sent_otps)
    _bill(u.user_id, 1, total='1200.00')
    _bill(u.user_id, 2, status='FAILED', fulfil='NOT_STARTED', biller='BWSSB', category='WATER')
    _bill(u.user_id, 3, status='CREATED', fulfil='NOT_STARTED', days_ago=40)
    from portal import db
    from portal.models.qr_payments import QrPayments
    db.session.add(QrPayments(user_id=u.user_id, payee_vpa='shop@okaxis', payee_name='Corner Shop', amount=Decimal('99')))
    db.session.commit()
    ac, at = staff_token(app, 'admin', ADMIN)
    h = auth(at)
    r = _ok(ac.get('/v1/admin/transactions', headers=h))
    assert r['total'] == 4 and r['counts'] == {'SUCCESS': 1, 'FAILED': 1, 'PENDING': 1, 'CANCELLED': 0, 'HANDED_OFF': 1, 'ALL': 4}
    assert r['success_volume'] == '1200.00'
    assert r['transactions'][0]['created_at'] >= r['transactions'][-1]['created_at']
    assert {x['kind'] for x in r['transactions']} == {'BILL', 'SCAN'}
    failed = _ok(ac.get('/v1/admin/transactions?status=FAILED', headers=h))['transactions']
    assert [x['transaction_id'] for x in failed] == ['BPTEST0002']
    assert _ok(ac.get('/v1/admin/transactions?q=bwssb', headers=h))['total'] == 1
    assert _ok(ac.get('/v1/admin/transactions?q=asha@example', headers=h))['total'] == 4
    assert _ok(ac.get('/v1/admin/transactions?kind=SCAN', headers=h))['transactions'][0]['status'] == 'HANDED_OFF'
    from portal.helpers.dates import today_ist
    since = (today_ist() - timedelta(days=7)).isoformat()
    assert _ok(ac.get(f'/v1/admin/transactions?from={since}', headers=h))['total'] == 3
    assert _ok(ac.get(f'/v1/admin/transactions?customer={u.public_id}&kind=BILL', headers=h))['total'] == 3
    d = _ok(ac.get('/v1/admin/transactions/BILL/BPTEST0001', headers=h))
    assert d['status'] == 'SUCCESS' and d['payment']['customer']['email'] == 'asha@example.com'
    assert ac.get('/v1/admin/transactions/BILL/nope', headers=h).status_code == 404
    assert ac.get('/v1/admin/transactions/LOAN/x', headers=h).status_code == 404


def test_customers_filters_profile_and_suspend(app, sent_otps):
    c, token, u = _customer(app, sent_otps)
    link_card(c, token, sent_otps)
    _customer(app, sent_otps, mobile='9876500000', name='Ravi Kumar', email='ravi@example.com')
    _bill(u.user_id, 1, total='450.00')
    ac, at = staff_token(app, 'admin', ADMIN)
    h = auth(at)
    r = _ok(ac.get('/v1/admin/customers', headers=h))
    assert r['total'] == 2 and r['counts']['ALL'] == 2
    with_cards = _ok(ac.get('/v1/admin/customers?cards=WITH', headers=h))['customers']
    assert [x['email'] for x in with_cards] == ['asha@example.com'] and with_cards[0]['cards'] == 1
    assert with_cards[0]['paid_total'] == '450.00'
    assert [x['email'] for x in _ok(ac.get('/v1/admin/customers?cards=WITHOUT', headers=h))['customers']] == ['ravi@example.com']
    assert [x['full_name'] for x in _ok(ac.get('/v1/admin/customers?sort=name', headers=h))['customers']] == ['Asha Rao', 'Ravi Kumar']
    p = _ok(ac.get(f'/v1/admin/customers/{u.public_id}', headers=h))['user']
    assert p['stats']['bills_paid'] == 1 and p['stats']['bills_amount'] == '450.00'
    # Linking alone does not confirm a card; only a payment charged to it does.
    assert next(v for v in p['verification'] if v['key'] == 'card')['done'] is False
    _ok(ac.patch(f'/v1/admin/users/{u.public_id}/status', json={'status': 'SUSPENDED'}, headers=h))
    assert _ok(ac.get('/v1/admin/customers?status=SUSPENDED', headers=h))['total'] == 1
    assert c.get('/v1/cards', headers=auth(token)).status_code == 401              # signed out everywhere
    logs = _ok(ac.get('/v1/admin/audit-logs?actor=STAFF&action=ADMIN_USER_STATUS', headers=h))['logs']
    assert logs and logs[0]['actor_role'] == 'ADMIN' and logs[0]['entity_id'] == u.public_id


def test_ticket_assignment(app, sent_otps):
    c, token, _ = _customer(app, sent_otps)
    t = _ok(c.post('/v1/help/tickets', json={'subject': 'Payment stuck', 'category': 'PAYMENT', 'message': 'Please check'},
                   headers=auth(token)), 201)['ticket']
    ac, at = staff_token(app, 'admin', ADMIN)
    h = auth(at)
    staff = _ok(ac.get('/v1/admin/assignees', headers=h))['staff']
    support = next(s for s in staff if s['role'] == 'SUPPORT')
    assert _ok(ac.get('/v1/admin/tickets?assignee=unassigned', headers=h))['total'] == 1
    r = _ok(ac.patch(f"/v1/admin/tickets/{t['id']}", json={'assignee': support['user_id']}, headers=h))['ticket']
    assert r['assignee']['email'] == SUPPORT[0]
    sc, st = staff_token(app, 'support', SUPPORT)
    assert _ok(sc.get('/v1/support/tickets?assignee=me', headers=auth(st)))['total'] == 1
    assert _ok(ac.get('/v1/admin/tickets?assignee=me', headers=h))['total'] == 0
    r = ac.patch(f"/v1/admin/tickets/{t['id']}", json={'assignee': 'nobody'}, headers=h)
    assert r.status_code == 400
    r = _ok(ac.patch(f"/v1/admin/tickets/{t['id']}", json={'assignee': 'me', 'status': 'RESOLVED'}, headers=h))['ticket']
    assert r['assignee']['email'] == ADMIN[0] and r['status'] == 'RESOLVED'
    assert _ok(ac.patch(f"/v1/admin/tickets/{t['id']}", json={'assignee': None}, headers=h))['ticket']['assignee'] is None


def test_audit_filters_and_export(app, sent_otps):
    _customer(app, sent_otps)
    ac, at = staff_token(app, 'admin', ADMIN)
    h = auth(at)
    actions = {a['action'] for a in _ok(ac.get('/v1/admin/audit-logs/actions', headers=h))['actions']}
    assert actions
    cust = _ok(ac.get('/v1/admin/audit-logs?actor=CUSTOMER', headers=h))['logs']
    assert cust and all(x['actor_role'] == 'USER' for x in cust)
    assert all(x['actor_role'] in ('ADMIN', 'SUPPORT') for x in _ok(ac.get('/v1/admin/audit-logs?actor=STAFF', headers=h))['logs'])
    assert _ok(ac.get('/v1/admin/audit-logs?q=asha@example', headers=h))['total'] >= 1
    assert _ok(ac.get('/v1/admin/audit-logs?from=2000-01-01&to=2000-01-02', headers=h))['total'] == 0
    exp = _ok(ac.get('/v1/admin/audit-logs/export?actor=CUSTOMER', headers=h))
    assert exp['total'] == len(cust)
    assert _ok(ac.get('/v1/admin/audit-logs?action=ADMIN_AUDIT_EXPORT', headers=h))['total'] == 1


def test_settings_profile_sessions_and_system(app):
    ac, at = staff_token(app, 'admin', ADMIN)
    ac2, at2 = staff_token(app, 'admin', ADMIN)
    s = _ok(ac.get('/v1/admin/settings', headers=auth(at)))
    assert s['profile']['email'] == ADMIN[0] and s['profile']['role'] == 'ADMIN'
    assert len(s['sessions']) == 2 and sum(x['current'] for x in s['sessions']) == 1
    assert {p['area'] for p in s['permissions']} >= {'Customers', 'Payments', 'Audit'}
    keys = {x['key'] for x in s['system']}
    assert {'gateway', 'billpay', 'email', 'database'} <= keys
    flat = str(s).lower()
    assert 'secret_key' not in flat.replace('cashfree_secret_key', '') and ADMIN[1].lower() not in flat
    current = next(x for x in s['sessions'] if x['current'])
    assert ac.post(f"/v1/admin/settings/sessions/{current['id']}/revoke", headers=auth(at)).status_code == 409
    assert _ok(ac.post('/v1/admin/settings/sessions/revoke-others', headers=auth(at)))['revoked'] == 1
    assert ac2.get('/v1/admin/settings', headers=auth(at2)).status_code == 401
    assert len(_ok(ac.get('/v1/admin/settings', headers=auth(at)))['sessions']) == 1
