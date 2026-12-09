"""Support desk: lifecycle, assignment, permissions, internal notes, attachments, escalation, SLA, notifications,
payment-failure tickets, payment cases, distribution and agent management — all through the real APIs."""

import base64
from datetime import timedelta
from decimal import Decimal

from tests.conftest import auth, register
from tests.test_staff import ADMIN, SUPPORT, staff_token

PNG = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'\x00' * 64).decode()


def _ok(r, code=200):
    assert r.status_code == code, r.json()
    return r.json()['response']


def _err(r, code):
    assert r.status_code == code, r.json()
    return r.json()['response']


def _ticket(c, token, **kw):
    body = {'subject': 'Bill paid but not credited', 'category': 'BILL', 'message': 'Please check my electricity bill.', **kw}
    return _ok(c.post('/v1/help/tickets', json=body, headers=auth(token)), 201)['ticket']


def _agent(ac, h, email, level='AGENT', cap=15):
    r = _ok(ac.post('/v1/admin/desk/agents', json={'full_name': email.split('@')[0].title(), 'email': email,
                                                    'password': 'AgentPass123', 'level': level, 'max_active_tickets': cap},
                    headers=h), 201)
    return r['agent']


def _desk(app):
    """Admin client + two agents (plain and senior) + the .env support account."""
    ac, at = staff_token(app, 'admin', ADMIN)
    h = auth(at)
    a1 = _agent(ac, h, 'ravi@kredo.test')
    sr = _agent(ac, h, 'sana@kredo.test', level='SENIOR')
    c1, t1 = staff_token(app, 'support', ('ravi@kredo.test', 'AgentPass123'))
    cs, ts = staff_token(app, 'support', ('sana@kredo.test', 'AgentPass123'))
    return (ac, h), (c1, auth(t1), a1), (cs, auth(ts), sr)


def _unread(c, h, portal='support'):
    return _ok(c.get(f'/v1/{portal}/notifications', headers=h))['notifications']


def test_lifecycle_assignment_and_permissions(app, sent_otps):
    cc, ct = register(app, sent_otps)
    (ac, h), (c1, h1, a1), (cs, hs, sr) = _desk(app)
    t = _ticket(cc, ct)
    # New ticket: SLA deadlines set; available agents were told.
    d = _ok(ac.get(f"/v1/admin/tickets/{t['id']}", headers=h))['ticket']
    assert d['status'] == 'OPEN' and d['priority'] == 'MEDIUM' and d['source'] == 'CUSTOMER'
    assert d['sla']['response_due_at'] and d['sla']['resolution_due_at'] and d['sla']['overall'] == 'ON_TRACK'
    assert any(n['kind'] == 'NEW_TICKET' for n in _unread(c1, h1))
    # An agent cannot assign to someone else; Admin assigns → ASSIGNED, agent notified.
    assert _err(c1.patch(f"/v1/support/tickets/{t['id']}", json={'assignee': sr['user_id']}, headers=h1), 403)
    d = _ok(ac.patch(f"/v1/admin/tickets/{t['id']}", json={'assignee': a1['user_id']}, headers=h))['ticket']
    assert d['status'] == 'ASSIGNED' and d['assignee']['email'] == 'ravi@kredo.test' and d['accepted_at'] is None
    assert any(n['kind'] == 'ASSIGNED' for n in _unread(c1, h1))
    # The .env support account (another agent) no longer sees it; the senior does.
    oc, ot = staff_token(app, 'support', SUPPORT)
    assert _err(oc.get(f"/v1/support/tickets/{t['id']}", headers=auth(ot)), 404)
    assert _ok(oc.get('/v1/support/tickets', headers=auth(ot)))['total'] == 0
    assert _ok(cs.get('/v1/support/tickets', headers=hs))['total'] == 1
    # Accept → IN_PROGRESS; reply → WAITING, first response recorded, customer emailed.
    d = _ok(c1.post(f"/v1/support/tickets/{t['id']}/accept", headers=h1))['ticket']
    assert d['status'] == 'IN_PROGRESS' and d['accepted_at']
    d = _ok(c1.post(f"/v1/support/tickets/{t['id']}/messages", json={'message': 'Checking with the biller now.'}, headers=h1), 201)['ticket']
    assert d['status'] == 'WAITING_ON_CUSTOMER' and d['sla']['first_response_at'] and d['sla']['response'] == 'MET'
    # Customer replies → back IN_PROGRESS with the agent, who is notified.
    _ok(cc.post(f"/v1/help/tickets/{t['id']}/messages", json={'message': 'Any news?'}, headers=auth(ct)), 201)
    assert _ok(c1.get(f"/v1/support/tickets/{t['id']}", headers=h1))['ticket']['status'] == 'IN_PROGRESS'
    assert any(n['kind'] == 'CUSTOMER_REPLY' for n in _unread(c1, h1))
    # Priority scale; resolve; close. History records every step.
    _ok(c1.patch(f"/v1/support/tickets/{t['id']}", json={'priority': 'LOW'}, headers=h1))
    assert _err(c1.patch(f"/v1/support/tickets/{t['id']}", json={'priority': 'URGENT'}, headers=h1), 400)
    d = _ok(c1.patch(f"/v1/support/tickets/{t['id']}", json={'status': 'RESOLVED'}, headers=h1))['ticket']
    assert d['status'] == 'RESOLVED' and d['sla']['resolved_at']
    d = _ok(c1.patch(f"/v1/support/tickets/{t['id']}", json={'status': 'CLOSED'}, headers=h1))['ticket']
    kinds = [e['kind'] for e in d['events']]
    for k in ('CREATED', 'ASSIGNED', 'ACCEPTED', 'REPLIED', 'CUSTOMER_REPLIED', 'PRIORITY_CHANGED', 'STATUS_CHANGED'):
        assert k in kinds, k
    assert d['permissions']['reply'] is False
    # Every action is in the audit trail with the actor.
    logs = _ok(ac.get('/v1/admin/audit-logs?q=ticket&per_page=100', headers=h))['logs']
    acts = {x['action'] for x in logs}
    assert {'TICKET_UPDATED', 'TICKET_ACCEPTED', 'TICKET_REPLIED'} <= acts


def test_internal_notes_and_attachments(app, sent_otps):
    cc, ct = register(app, sent_otps)
    (ac, h), (c1, h1, a1), _ = _desk(app)
    t = _ticket(cc, ct)
    _ok(c1.post(f"/v1/support/tickets/{t['id']}/accept", headers=h1))
    note = _ok(c1.post(f"/v1/support/tickets/{t['id']}/messages", json={
        'message': 'Customer sounds upset; biller confirms outage.', 'internal': True,
        'attachments': [{'filename': 'biller.png', 'data': PNG}]}, headers=h1), 201)['ticket']
    assert note['status'] == 'IN_PROGRESS' and note['note_count'] == 1
    reply = _ok(c1.post(f"/v1/support/tickets/{t['id']}/messages", json={
        'message': 'Here is the receipt from the biller.', 'attachments': [{'filename': 'receipt.png', 'data': PNG}]},
        headers=h1), 201)['ticket']
    internal_att = next(m for m in reply['messages'] if m['internal'])['attachments'][0]['id']
    public_att = next(m for m in reply['messages'] if not m['internal'] and m['attachments'])['attachments'][0]['id']
    # The customer never sees the note (or its file); they can download the reply's file.
    mine = _ok(cc.get(f"/v1/help/tickets/{t['id']}", headers=auth(ct)))['ticket']
    assert all('upset' not in m['body'] for m in mine['messages']) and mine['message_count'] == 2
    assert 'internal' not in mine['messages'][0]
    r = cc.get(f"/v1/help/tickets/{t['id']}/attachments/{public_att}", headers=auth(ct))
    assert r.status_code == 200 and r.content.startswith(b'\x89PNG') and 'attachment' in r.headers['content-disposition']
    assert r.headers['x-content-type-options'] == 'nosniff'
    assert cc.get(f"/v1/help/tickets/{t['id']}/attachments/{internal_att}", headers=auth(ct)).status_code == 404
    assert c1.get(f'/v1/support/attachments/{internal_att}', headers=h1).status_code == 200
    # Unsafe or oversized files are refused.
    exe = base64.b64encode(b'MZ\x90\x00' + b'\x00' * 20).decode()
    assert _err(c1.post(f"/v1/support/tickets/{t['id']}/messages", json={
        'message': 'x' * 5, 'attachments': [{'filename': 'run.exe', 'data': exe}]}, headers=h1), 400)['errors']['attachments']
    big = base64.b64encode(b'%PDF-' + b'0' * (5 * 1024 * 1024)).decode()
    assert _err(c1.post(f"/v1/support/tickets/{t['id']}/messages", json={
        'message': 'x' * 5, 'attachments': [{'filename': 'big.pdf', 'data': big}]}, headers=h1), 400)
    # Customer view of the assistance notes.
    cid = _ok(ac.get('/v1/admin/desk/customers?q=asha', headers=h))['customers'][0]['user_id']
    cust = _ok(ac.get(f'/v1/admin/desk/customers/{cid}', headers=h))['customer']
    assert any('upset' in n['body'] for n in cust['notes'])


def test_escalation_workflow(app, sent_otps):
    cc, ct = register(app, sent_otps)
    (ac, h), (c1, h1, a1), (cs, hs, sr) = _desk(app)
    t = _ticket(cc, ct)
    _ok(c1.post(f"/v1/support/tickets/{t['id']}/accept", headers=h1))
    url = f"/v1/support/tickets/{t['id']}/escalate"
    assert 'reason' in _err(c1.post(url, json={'level': 'SENIOR', 'details': 'Refund not reflecting after 10 days'}, headers=h1), 400)['errors']
    assert 'details' in _err(c1.post(url, json={'level': 'SENIOR', 'reason': 'REFUND_ISSUE', 'details': 'help'}, headers=h1), 400)['errors']
    d = _ok(c1.post(url, json={'level': 'SENIOR', 'reason': 'REFUND_ISSUE',
                               'details': 'Refund not reflecting after 10 days; biller says it was reversed.'}, headers=h1))['ticket']
    assert d['status'] == 'ESCALATED' and d['escalation_level'] == 'SENIOR' and d['open_escalation']['reason'] == 'REFUND_ISSUE'
    assert _err(c1.post(url, json={'level': 'ADMIN', 'reason': 'OTHER', 'details': 'Escalating again please'}, headers=h1), 403)
    # Senior and Admin are notified; the agent can no longer change status or reply, but can add notes.
    assert any(n['kind'] == 'ESCALATED' for n in _unread(cs, hs))
    assert any(n['kind'] == 'ESCALATED' for n in _unread(ac, h, 'admin'))
    assert _err(c1.patch(f"/v1/support/tickets/{t['id']}", json={'status': 'RESOLVED'}, headers=h1), 403)
    assert _err(c1.post(f"/v1/support/tickets/{t['id']}/messages", json={'message': 'hello there'}, headers=h1), 403)
    _ok(c1.post(f"/v1/support/tickets/{t['id']}/messages", json={'message': 'Adding the bank UTR.', 'internal': True}, headers=h1), 201)
    # Escalation queues.
    assert _ok(cs.get('/v1/support/escalations', headers=hs))['total'] == 1
    assert _ok(c1.get('/v1/support/escalations', headers=h1))['total'] == 1          # the ones I raised
    # The agent cannot review it; the senior returns it to the agent with a decision.
    assert _err(c1.post(f"/v1/support/tickets/{t['id']}/escalation/resolve",
                        json={'resolution': 'done', 'outcome': 'RESOLVE'}, headers=h1), 403)
    d = _ok(cs.post(f"/v1/support/tickets/{t['id']}/escalation/resolve",
                    json={'resolution': 'Raise a manual refund with Cashfree, ref given.', 'outcome': 'RETURN'}, headers=hs))['ticket']
    assert d['status'] == 'IN_PROGRESS' and d['assignee']['email'] == 'ravi@kredo.test' and d['open_escalation'] is None
    assert d['escalations'][0]['status'] == 'RESOLVED' and d['escalations'][0]['handled_by']['email'] == 'sana@kredo.test'
    assert any(n['kind'] == 'ESCALATION_RESOLVED' for n in _unread(c1, h1))
    # Escalation to Admin: only Admin can review it.
    _ok(c1.post(url, json={'level': 'ADMIN', 'reason': 'NEEDS_AUTHORISATION', 'details': 'Goodwill credit needs approval.'}, headers=h1))
    assert _err(cs.post(f"/v1/support/tickets/{t['id']}/escalation/resolve",
                        json={'resolution': 'ok fine', 'outcome': 'RESOLVE'}, headers=hs), 403)
    d = _ok(ac.post(f"/v1/admin/tickets/{t['id']}/escalation/resolve",
                    json={'resolution': 'Approved goodwill credit of 100.', 'outcome': 'RESOLVE'}, headers=h))['ticket']
    assert d['status'] == 'RESOLVED' and len(d['escalations']) == 2
    assert [e['kind'] for e in d['events']].count('ESCALATED') == 2


def test_critical_and_sla_breach(app, sent_otps):
    from portal import db
    from portal.helpers import desk
    from portal.models.support import SupportTickets
    cc, ct = register(app, sent_otps)
    (ac, h), (c1, h1, a1), (cs, hs, sr) = _desk(app)
    # Admin configures SLA rules (validated) — read-only for support.
    assert _err(ac.put('/v1/admin/desk/sla', json={'rules': [{'priority': 'HIGH', 'first_response_minutes': 90,
                                                               'resolution_minutes': 30}]}, headers=h), 400)
    _ok(ac.put('/v1/admin/desk/sla', json={'rules': [{'priority': 'CRITICAL', 'first_response_minutes': 10,
                                                      'resolution_minutes': 120}]}, headers=h))
    rules = {r['priority']: r for r in _ok(c1.get('/v1/support/desk/sla', headers=h1))['rules']}
    assert rules['CRITICAL']['first_response_minutes'] == 10 and rules['CRITICAL']['custom'] and rules['LOW']['custom'] is False
    assert c1.put('/v1/admin/desk/sla', json={'rules': []}, headers=h1).status_code in (401, 403)
    t = _ticket(cc, ct)
    d = _ok(c1.patch(f"/v1/support/tickets/{t['id']}", json={'priority': 'CRITICAL'}, headers=h1))['ticket']
    assert d['priority'] == 'CRITICAL'
    assert any(n['kind'] == 'CRITICAL_TICKET' for n in _unread(ac, h, 'admin'))
    assert any(n['kind'] == 'CRITICAL_TICKET' for n in _unread(cs, hs))
    # Time passes: the first-response deadline (10 min) and the unassigned alert (15 min) are missed.
    row = SupportTickets.query.filter_by(public_id=t['id']).one()
    row.created_at -= timedelta(minutes=20)
    desk.apply_sla(row)
    db.session.commit()
    stats = desk.sweep()
    assert stats['response_breached'] == 1 and stats['unassigned_alerts'] == 1
    d = _ok(ac.get(f"/v1/admin/tickets/{t['id']}", headers=h))['ticket']
    assert d['sla']['response'] == 'BREACHED' and d['sla']['overall'] == 'BREACHED'
    assert any(n['kind'] == 'SLA_BREACH' for n in _unread(ac, h, 'admin'))
    assert _ok(ac.get('/v1/admin/tickets?sla=BREACHED', headers=h))['total'] == 1
    assert _ok(ac.get('/v1/admin/tickets?sla=ON_TRACK', headers=h))['total'] == 0
    assert desk.sweep()['response_breached'] == 0                       # flagged once
    dash = _ok(ac.get('/v1/admin/desk/dashboard', headers=h))
    assert dash['tickets']['breached'] == 1 and dash['alerts']['breached'][0]['id'] == t['id']
    assert dash['by_priority']['CRITICAL'] == 1


def test_unassigned_alert_and_distribution(app, sent_otps):
    from portal import db
    from portal.helpers import desk
    from portal.models.support import SupportTickets
    cc, ct = register(app, sent_otps)
    (ac, h), (c1, h1, a1), (cs, hs, sr) = _desk(app)
    ids = [_ticket(cc, ct, subject=f'Question number {i}')['id'] for i in range(3)]
    for row in SupportTickets.query.all():
        row.created_at -= timedelta(minutes=30)
    db.session.commit()
    assert desk.sweep()['unassigned_alerts'] == 3
    assert sum(n['kind'] == 'UNASSIGNED' for n in _unread(ac, h, 'admin')) == 3
    # The .env agent is away; the senior is at capacity 1 after the first assignment.
    oc, ot = staff_token(app, 'support', SUPPORT)
    _ok(oc.patch('/v1/support/desk/me', json={'available': False}, headers=auth(ot)))
    _ok(ac.patch(f"/v1/admin/desk/agents/{sr['user_id']}", json={'max_active_tickets': 1}, headers=h))
    r = _ok(ac.post('/v1/admin/desk/distribute', headers=h))
    assert len(r['assigned']) == 3
    agents = {a['email']: a for a in _ok(ac.get('/v1/admin/desk/agents', headers=h))['agents']}
    assert agents['sana@kredo.test']['active_tickets'] == 1 and agents['ravi@kredo.test']['active_tickets'] == 2
    assert agents[SUPPORT[0]]['active_tickets'] == 0 and agents[SUPPORT[0]]['available'] is False
    assert all(_ok(ac.get(f'/v1/admin/tickets/{i}', headers=h))['ticket']['status'] == 'ASSIGNED' for i in ids)
    assert _ok(ac.post('/v1/admin/desk/distribute', headers=h))['assigned'] == []
    # Suspending an agent sends their tickets back to the queue; they can no longer sign in.
    _ok(ac.patch(f"/v1/admin/desk/agents/{a1['user_id']}", json={'status': 'SUSPENDED'}, headers=h))
    assert _ok(ac.get('/v1/admin/tickets?assignee=unassigned', headers=h))['total'] == 2
    assert c1.get('/v1/support/desk/me', headers=h1).status_code in (401, 403)
    # Agent management validation.
    assert _err(ac.post('/v1/admin/desk/agents', json={'full_name': 'X', 'email': 'ravi@kredo.test', 'password': 'short'},
                        headers=h), 400)['errors']
    assert c1.get('/v1/admin/desk/agents', headers=h1).status_code in (401, 403)


def test_payment_failure_tickets_and_cases(app, sent_otps):
    from portal import db
    from portal.helpers import desk
    from portal.models.bill_pay import BillPayments
    from portal.models.users import Users
    cc, ct = register(app, sent_otps)
    (ac, h), (c1, h1, a1), (cs, hs, sr) = _desk(app)
    u = Users.query.filter_by(email='asha@example.com').one()

    def bill(n, status, fulfil, refund='NONE'):
        p = BillPayments(user_id=u.user_id, category_code='ELECTRICITY', account_label='••7890', account_hash=f'h{n}',
                         biller_name='BESCOM', amount=Decimal('640'), fee=Decimal('0'), total=Decimal('640'),
                         provider_order_id=f'o{n}', status=status, fulfilment_status=fulfil, refund_status=refund,
                         idempotency_key=f'k{n}', receipt_number=f'BPDESK{n:04d}', failure_reason='Declined' if status == 'FAILED' else None)
        db.session.add(p)
        db.session.commit()
        return p
    biller_failed = bill(1, 'SUCCESS', 'FAILED', 'REQUESTED')
    bill(2, 'FAILED', 'NOT_STARTED')                       # card declined: no money taken → no automatic ticket
    pending = bill(3, 'PENDING', 'NOT_STARTED')
    assert desk.sweep()['payment_tickets'] == 1
    assert desk.sweep()['payment_tickets'] == 0            # once per payment
    auto = _ok(ac.get('/v1/admin/tickets?source=PAYMENT_FAILURE', headers=h))['tickets']
    assert len(auto) == 1 and auto[0]['payment_ref'] == 'BPDESK0001' and auto[0]['priority'] == 'HIGH'
    mine = _ok(cc.get('/v1/help/tickets', headers=auth(ct)))['tickets']
    assert mine[0]['payment_ref'] == 'BPDESK0001'
    # The refund then fails → the ticket becomes Critical.
    biller_failed.refund_status = 'FAILED'
    db.session.commit()
    desk.sweep()
    assert _ok(ac.get(f"/v1/admin/tickets/{auto[0]['id']}", headers=h))['ticket']['priority'] == 'CRITICAL'
    # Automatic tickets don't count towards the customer's limit of open requests.
    for i in range(5):
        _ticket(cc, ct, subject=f'Question number {i}')
    # Payment issues: failed / pending / disputed.
    lst = _ok(c1.get('/v1/support/desk/payments?type=FAILED', headers=h1))
    assert {p['transaction_id'] for p in lst['payments']} == {'BPDESK0001', 'BPDESK0002'}
    assert lst['counts']['PENDING'] == 1 and lst['counts']['DISPUTED'] == 1
    assert _ok(c1.get('/v1/support/desk/payments?type=DISPUTED', headers=h1))['payments'][0]['tickets'][0]['reference']
    url = f"/v1/support/desk/payments/BILL/{pending.public_id}"
    assert _err(c1.post(url + '/case', json={'status': 'RESOLVED', 'resolution': ''}, headers=h1), 400)['errors']['resolution']
    _ok(c1.post(url + '/case', json={'status': 'INVESTIGATING', 'note': 'Gateway shows authorised, awaiting capture.'}, headers=h1))
    r = _ok(c1.post(url + '/case', json={'status': 'RESOLVED', 'resolution': 'Captured after 2h; bill paid.'}, headers=h1))
    assert r['case']['status'] == 'RESOLVED' and len(r['case']['notes']) == 2
    assert _ok(c1.get('/v1/support/desk/payments?type=PENDING&case=RESOLVED', headers=h1))['total'] == 1
    # Escalate an unresolved payment → a ticket is opened (or reused) and escalated to senior support.
    declined = BillPayments.query.filter_by(receipt_number='BPDESK0002').one()
    r = _ok(c1.post(f'/v1/support/desk/payments/BILL/{declined.public_id}/escalate',
                    json={'level': 'SENIOR', 'reason': 'PAYMENT_UNRESOLVED', 'details': 'Customer insists money was debited twice.'},
                    headers=h1))
    t = _ok(cs.get(f"/v1/support/tickets/{r['ticket']['id']}", headers=hs))['ticket']
    assert t['status'] == 'ESCALATED' and t['payment_ref'] == 'BPDESK0002' and r['case']['status'] == 'ESCALATED'
    detail = _ok(c1.get(f'/v1/support/desk/payments/BILL/{declined.public_id}', headers=h1))
    assert detail['case']['ticket']['reference'] == t['reference'] and detail['tickets']


def test_staff_logged_tickets_complaints_customers_dashboard_notifications(app, sent_otps):
    cc, ct = register(app, sent_otps)
    (ac, h), (c1, h1, a1), (cs, hs, sr) = _desk(app)
    # Complaint from the app → High priority, source COMPLAINT.
    comp = _ticket(cc, ct, category='COMPLAINT', subject='Rude response on call')
    d = _ok(ac.get(f"/v1/admin/tickets/{comp['id']}", headers=h))['ticket']
    assert d['priority'] == 'HIGH' and d['source'] == 'COMPLAINT'
    # Customer lookup by phone, email, name or ID; assistance view.
    by_phone = _ok(c1.get('/v1/support/desk/customers?q=43210', headers=h1))['customers']
    assert len(by_phone) == 1 and by_phone[0]['open_tickets'] == 1
    cid = by_phone[0]['user_id']
    assert _ok(c1.get(f'/v1/support/desk/customers?q={cid}', headers=h1))['total'] == 1
    view = _ok(c1.get(f'/v1/support/desk/customers/{cid}', headers=h1))['customer']
    assert view['kyc']['checks'] and view['loans']['available'] is False and 'transactions' in view and view['tickets']
    # An agent logs a ticket for the customer (phone call) — it is theirs, the customer sees it.
    t = _ok(c1.post('/v1/support/tickets', json={'customer': cid, 'subject': 'Called about card linking', 'category': 'CARD',
                                                 'priority': 'LOW', 'message': 'As discussed on the call, try linking again.'},
                    headers=h1), 201)['ticket']
    assert t['source'] == 'STAFF' and t['assignee']['email'] == 'ravi@kredo.test' and t['sla']['first_response_at']
    assert len(_ok(cc.get('/v1/help/tickets', headers=auth(ct)))['tickets']) == 2
    assert _err(c1.post('/v1/support/tickets', json={'customer': 'nope', 'subject': 'x', 'category': 'X', 'message': ''},
                        headers=h1), 400)['errors'].keys() >= {'customer', 'subject', 'category', 'message'}
    # Dashboard reflects real rows; notifications can be read.
    dash = _ok(cs.get('/v1/support/desk/dashboard', headers=hs))
    assert dash['customers']['total'] == 1 and dash['tickets']['unresolved'] == 2 and dash['tickets']['unassigned'] == 1
    assert dash['by_priority']['HIGH'] == 1 and dash['by_priority']['LOW'] == 1
    assert any(a['full_name'] == 'Ravi' and a['active'] == 1 for a in dash['agents'])
    assert dash['recent_activity'] and dash['recent_tickets']
    agent_dash = _ok(c1.get('/v1/support/desk/dashboard', headers=h1))
    assert [a['full_name'] for a in agent_dash['agents']] == ['Ravi']            # agents only see their own row
    count = _ok(c1.get('/v1/support/notifications/unread-count', headers=h1))['unread']
    assert count >= 1
    first = _ok(c1.get('/v1/support/notifications?unread=1', headers=h1))['notifications'][0]
    assert first['link'].startswith('/support/tickets/')
    _ok(c1.post('/v1/support/notifications/read', json={'ids': [first['id']]}, headers=h1))
    assert _ok(c1.get('/v1/support/notifications/unread-count', headers=h1))['unread'] == count - 1
    _ok(c1.post('/v1/support/notifications/read', json={'all': True}, headers=h1))
    assert _ok(c1.get('/v1/support/notifications/unread-count', headers=h1))['unread'] == 0
    # Activity log; my desk profile.
    act = _ok(c1.get('/v1/support/desk/activity?actor=me', headers=h1))
    assert act['total'] >= 2 and all(e['actor']['full_name'] == 'Ravi' for e in act['events'])
    me = _ok(cs.get('/v1/support/desk/me', headers=hs))
    assert me['level'] == 'SENIOR' and me['can']['handle_escalations'] and not me['can']['assign']
