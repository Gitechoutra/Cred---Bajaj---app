"""Phase 1: card bills, due-date reminder emails and the support desk."""

from datetime import timedelta
from decimal import Decimal

import pytest

from portal.helpers.dates import add_months, today_ist
from portal.helpers.reminders import milestone, run_reminders
from tests.conftest import auth, link_card, onboarded, register
from tests.test_bills import _fetch, _ok, _session, _verify, cashfree, provider  # noqa: F401  (fixtures)
from tests.test_staff import ADMIN, SUPPORT, staff_token

TODAY = today_ist()


def _card(c, token, sent_otps, **kw):
    return link_card(c, token, sent_otps, **kw)


def _put_bill(c, token, card_id, **kw):
    body = {'total_due': '25400', 'minimum_due': '1270', 'due_date': (TODAY + timedelta(days=10)).isoformat()}
    body.update(kw)
    return c.put(f'/v1/cards/{card_id}/bill', json=body, headers=auth(token))


# ── card bills ──────────────────────────────────────────────────────────────

def test_enter_card_bill_pay_partly_then_fully(app, sent_otps):
    c, token = register(app, sent_otps)
    card = _card(c, token, sent_otps)
    assert card['bill'] is None
    bill = _ok(_put_bill(c, token, card['card_id']))['card']['bill']
    assert bill['total_due'] == '25400.00' and bill['minimum_due'] == '1270.00' and bill['status'] == 'OPEN'
    assert bill['days_left'] == 10 and bill['due_state'] == 'UPCOMING' and bill['source'] == 'MANUAL'

    r = _ok(c.post(f"/v1/cards/{card['card_id']}/bill/payments", json={'amount': '5000'}, headers=auth(token)))
    b = r['card']['bill']
    assert b['status'] == 'PARTIALLY_PAID' and b['remaining'] == '20400.00' and b['minimum_remaining'] == '0.00'
    too_much = c.post(f"/v1/cards/{card['card_id']}/bill/payments", json={'amount': '99999'}, headers=auth(token))
    assert 'amount' in too_much.json()['response']['errors']
    b = _ok(c.post(f"/v1/cards/{card['card_id']}/bill/payments", json={}, headers=auth(token)))['card']['bill']
    assert b['status'] == 'PAID' and b['due_state'] == 'PAID' and b['remaining'] == '0.00'

    # The next statement starts a new bill; the paid one stays in history.
    nxt = _ok(_put_bill(c, token, card['card_id'], total_due='3000', minimum_due='150',
                        due_date=(TODAY + timedelta(days=40)).isoformat()))['card']['bill']
    assert nxt['status'] == 'OPEN' and nxt['id'] != b['id']
    hist = _ok(c.get(f"/v1/cards/{card['card_id']}/bills", headers=auth(token)))['bills']
    assert [h['status'] for h in hist] == ['OPEN', 'PAID']
    _ok(c.delete(f"/v1/cards/{card['card_id']}/bill", headers=auth(token)))
    assert _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]['bill']['status'] == 'PAID'


def test_each_card_shows_its_outstanding_and_the_total_follows_payments(app, sent_otps):
    c, token = register(app, sent_otps)
    from portal import db
    from portal.models.card_link_attempts import CardLinkAttempts
    hdfc = _card(c, token, sent_otps)
    CardLinkAttempts.query.delete(); db.session.commit()                 # skip the OTP resend cooldown
    sbi = _card(c, token, sent_otps, provider='SBI', last4='9658')
    r = _ok(c.get('/v1/cards', headers=auth(token)))
    assert {x['outstanding'] for x in r['cards']} == {None}                  # no bill yet: unknown, not ₹0
    assert r['summary'] == {'total_outstanding': '0.00', 'cards': 2, 'cards_with_dues': 0, 'cards_without_bill': 2}
    _ok(_put_bill(c, token, hdfc['card_id'], total_due='25400'))
    _ok(_put_bill(c, token, sbi['card_id'], total_due='3000', minimum_due='150'))
    r = _ok(c.get('/v1/cards', headers=auth(token)))
    assert {x['last4']: x['outstanding'] for x in r['cards']} == {'4321': '25400.00', '9658': '3000.00'}
    assert r['summary']['total_outstanding'] == '28400.00' and r['summary']['cards_with_dues'] == 2
    _ok(c.post(f"/v1/cards/{hdfc['card_id']}/bill/payments", json={'amount': '5400'}, headers=auth(token)))
    _ok(c.post(f"/v1/cards/{sbi['card_id']}/bill/payments", json={}, headers=auth(token)))            # paid in full
    r = _ok(c.get('/v1/cards', headers=auth(token)))
    assert {x['last4']: x['outstanding'] for x in r['cards']} == {'4321': '20000.00', '9658': '0.00'}
    assert r['summary'] == {'total_outstanding': '20000.00', 'cards': 2, 'cards_with_dues': 1, 'cards_without_bill': 0}


def test_card_bill_validation_and_privacy(app, sent_otps):
    c, token = register(app, sent_otps)
    card = _card(c, token, sent_otps)
    for kw, field in ((dict(minimum_due='30000'), 'minimum_due'), (dict(total_due='abc'), 'total_due'),
                      (dict(due_date=(TODAY + timedelta(days=200)).isoformat()), 'due_date'),
                      (dict(statement_date=(TODAY + timedelta(days=1)).isoformat()), 'statement_date')):
        assert field in _put_bill(c, token, card['card_id'], **kw).json()['response']['errors']
    assert c.post(f"/v1/cards/{card['card_id']}/bill/payments", json={}, headers=auth(token)).json()['response']['code'] == 'NO_OPEN_BILL'
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert _put_bill(c2, t2, card['card_id']).status_code == 404


def test_bbps_fetch_fills_card_bill_and_payment_settles_it(app, sent_otps, cashfree, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)                       # links HDFC •••• 4321
    card = _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]
    cc = {'category': 'CREDIT_CARD', 'biller': 'CREDIT_CARD:HDFC',
          'details': {'card_last4': card['last4'], 'registered_mobile': '9876543210'}}
    f = _ok(_fetch(c, token, cc))
    bill = _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]['bill']
    assert bill['source'] == 'BBPS' and bill['total_due'] == '25400.00' and bill['minimum_due'] == '1270.00'
    s = _ok(_session(c, token, cc, amount='25400.00', bill_token=f['bill_token']), 201)
    cashfree.pay(s['checkout']['order_id'], group='upi')       # card bills are paid from a bank account
    assert _ok(_verify(c, token, s['checkout']['order_id']))['payment']['state'] == 'PAID'
    assert _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]['bill']['status'] == 'PAID'


# ── reminders ───────────────────────────────────────────────────────────────

@pytest.fixture
def mails(monkeypatch):
    box = []

    def fake(to, subject, body, html=None):
        if box and box[0] == 'FAIL':
            return False
        box.append({'to': to, 'subject': subject, 'body': body, 'html': html})
        return True
    monkeypatch.setattr('portal.helpers.reminders.send_email', fake)
    return box


def test_milestones():
    from portal.helpers.reminders import inr
    assert [inr(v) for v in ('999', '20400', '100000', '2540000.5')] == ['₹999.00', '₹20,400.00', '₹1,00,000.00', '₹25,40,000.50']
    days = (6, 5, 2, 1, 0, -1, -30, -31)
    assert [milestone(TODAY + timedelta(days=d), TODAY) for d in days] == \
        [None, 'D5', 'D5', 'D1', 'D0', 'OVERDUE', 'OVERDUE', None]


def _setup_dues(app, sent_otps):
    c, token = register(app, sent_otps)
    card = _card(c, token, sent_otps)
    _put_bill(c, token, card['card_id'], due_date=(TODAY - timedelta(days=1)).isoformat())
    c.post('/v1/bills/saved', json={'category': 'ELECTRICITY', 'biller': 'ELECTRICITY:BESCOM', 'nickname': 'Home power',
                                    'details': {'state': 'Karnataka', 'account': '1234567890'},
                                    'next_due_date': (TODAY + timedelta(days=1)).isoformat(), 'frequency': 'MONTHLY'},
           headers=auth(token))
    return c, token, card


def test_one_digest_per_day_never_repeated(app, sent_otps, mails):
    c, token, card = _setup_dues(app, sent_otps)
    stats = run_reminders(TODAY)
    assert stats['users'] == 1 and stats['reminders'] == 2 and len(mails) == 1
    m = mails[0]
    assert m['to'] == 'asha@example.com' and 'overdue' in m['subject']          # the card bill is overdue
    for text in ('HDFC Bank card •••• 4321', 'Home power', 'due tomorrow', 'Settings → Notifications'):
        assert text in m['body']
    assert '<table' in m['html'] and 'Home power' in m['html']
    assert m['body'].index('HDFC Bank card') < m['body'].index('Home power')  # overdue first

    assert run_reminders(TODAY)['reminders'] == 0 and len(mails) == 1        # same day: nothing new
    # Two days later the saved bill is overdue too (the card's overdue reminder was already sent).
    later = run_reminders(TODAY + timedelta(days=2))
    assert later['reminders'] == 1 and len(mails) == 2


def test_preferences_filter_reminders(app, sent_otps, mails):
    c, token, card = _setup_dues(app, sent_otps)
    r = _ok(c.patch('/v1/authentication/preferences', json={'remind_cards': False}, headers=auth(token)))
    assert r['notifications']['remind_cards'] is False and r['notifications']['reminders_enabled'] is True
    assert run_reminders(TODAY)['reminders'] == 1
    assert 'Home power' in mails[0]['body'] and 'HDFC Bank card' not in mails[0]['body']
    c.patch('/v1/authentication/preferences', json={'reminders_enabled': False}, headers=auth(token))
    assert run_reminders(TODAY + timedelta(days=1))['users'] == 0
    bad = c.patch('/v1/authentication/preferences', json={'remind_bills': 'yes'}, headers=auth(token))
    assert bad.status_code == 400


def test_failed_send_is_retried_next_run(app, sent_otps, mails):
    _setup_dues(app, sent_otps)
    mails.append('FAIL')
    assert run_reminders(TODAY)['reminders'] == 0
    mails.clear()
    assert run_reminders(TODAY)['reminders'] == 2 and len(mails) == 1


def test_unverified_email_gets_no_reminders(app, sent_otps, mails):
    c, token = register(app, sent_otps, verify_email=False)
    assert run_reminders(TODAY)['users'] == 0 and mails == []


# ── support desk ────────────────────────────────────────────────────────────

def _ticket(c, token, **kw):
    body = {'subject': 'Bill paid but still due', 'category': 'BILL', 'message': 'I paid my electricity bill yesterday.'}
    body.update(kw)
    return c.post('/v1/help/tickets', json=body, headers=auth(token))


def test_customer_raises_and_follows_a_ticket(app, sent_otps):
    c, token = register(app, sent_otps)
    r = _ticket(c, token, subject='Hi').json()['response']
    assert r['code'] == 'VALIDATION_ERROR' and 'subject' in r['errors']
    assert 'payment_ref' in _ticket(c, token, payment_ref='BPNOTMINE123').json()['response']['errors']
    t = _ok(_ticket(c, token), 201)['ticket']
    assert t['reference'].startswith('KR-') and t['status'] == 'OPEN' and t['messages'][0]['author_name'] == 'You'
    t = _ok(c.post(f"/v1/help/tickets/{t['id']}/messages", json={'message': 'Any update?'}, headers=auth(token)), 201)['ticket']
    assert t['message_count'] == 2
    assert len(_ok(c.get('/v1/help/tickets', headers=auth(token)))['tickets']) == 1
    t = _ok(c.post(f"/v1/help/tickets/{t['id']}/close", headers=auth(token)))['ticket']
    assert t['status'] == 'CLOSED'
    assert c.post(f"/v1/help/tickets/{t['id']}/messages", json={'message': 'x?'}, headers=auth(token)).status_code == 409
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert c2.get(f"/v1/help/tickets/{t['id']}", headers=auth(t2)).status_code == 404


def test_too_many_open_tickets(app, sent_otps):
    c, token = register(app, sent_otps)
    for i in range(5):
        _ok(_ticket(c, token, subject=f'Question number {i}'), 201)
    assert _ticket(c, token).json()['response']['code'] == 'TOO_MANY_OPEN_TICKETS'


@pytest.mark.parametrize('portal,creds', [('support', SUPPORT), ('admin', ADMIN)])
def test_staff_answer_tickets(app, sent_otps, monkeypatch, portal, creds):
    sent = []
    monkeypatch.setattr('portal.routes.staff.desk_routes._deliver', lambda user, subject, body: sent.append(subject) or True)
    c, token = register(app, sent_otps)
    t = _ok(_ticket(c, token), 201)['ticket']
    s, st = staff_token(app, portal, creds)
    lst = _ok(s.get(f'/v1/{portal}/tickets', headers=auth(st)))
    assert [x['id'] for x in lst['tickets']] == [t['id']] and lst['counts']['needs_reply'] == 1
    assert lst['tickets'][0]['customer']['email'] == 'asha@example.com'
    r = _ok(s.post(f"/v1/{portal}/tickets/{t['id']}/messages", json={'message': 'We are checking with the biller.'},
                   headers=auth(st)), 201)['ticket']
    assert r['status'] == 'WAITING_ON_CUSTOMER' and sent == [f"Reply on your request {t['reference']}"]
    mine = _ok(c.get(f"/v1/help/tickets/{t['id']}", headers=auth(token)))['ticket']
    assert mine['messages'][-1]['author_name'].endswith('Kredo Support') and mine['awaiting_reply_from'] == 'CUSTOMER'
    r = _ok(s.patch(f"/v1/{portal}/tickets/{t['id']}", json={'status': 'RESOLVED', 'priority': 'HIGH'}, headers=auth(st)))['ticket']
    assert r['status'] == 'RESOLVED' and r['priority'] == 'HIGH'
    assert _ok(s.get(f'/v1/{portal}/tickets?status=ALL&q=paid', headers=auth(st)))['total'] == 1
    # A customer reply reopens a resolved request — back with the agent who answered first (they own it now).
    _ok(c.post(f"/v1/help/tickets/{t['id']}/messages", json={'message': 'Still not credited.'}, headers=auth(token)), 201)
    back = _ok(s.get(f"/v1/{portal}/tickets/{t['id']}", headers=auth(st)))['ticket']
    assert back['status'] == 'IN_PROGRESS' and back['assignee']['email'] == creds[0]


def test_customers_cannot_use_staff_desk(app, sent_otps):
    c, token = register(app, sent_otps)
    assert c.get('/v1/support/tickets', headers=auth(token)).status_code in (401, 403)
    assert c.get('/v1/admin/payment-issues', headers=auth(token)).status_code in (401, 403)


def test_staff_see_payment_issues_and_customer_payments(app, sent_otps, cashfree, provider):  # noqa: F811
    c, token = onboarded(app, sent_otps)
    provider.outcome = 'FAILED'
    f = _ok(_fetch(c, token))
    from tests.test_bills import ELEC
    s = _ok(_session(c, token, ELEC, amount='1450.00', bill_token=f['bill_token']), 201)
    cashfree.pay(s['checkout']['order_id'])
    _ok(_verify(c, token, s['checkout']['order_id']))                        # biller declined → refund
    ss, st = staff_token(app, 'support', SUPPORT)
    issues = _ok(ss.get('/v1/support/payment-issues', headers=auth(st)))
    assert issues['counts']['failed'] == 1 and issues['refunds'][0]['refund_status'] == 'REQUESTED'
    assert issues['failed'][0]['customer']['email'] == 'asha@example.com'
    users = _ok(ss.get('/v1/support/users', headers=auth(st)))['users']
    pays = _ok(ss.get(f"/v1/support/users/{users[0]['user_id']}/payments", headers=auth(st)))
    assert len(pays['bills']) == 1 and pays['bills'][0]['state'] == 'FAILED'
    detail = _ok(ss.get(f"/v1/support/users/{users[0]['user_id']}", headers=auth(st)))['user']
    assert len(detail['recent_bill_payments']) == 1 and detail['mobile_verified'] is True
    sa, ta = staff_token(app, 'admin', ADMIN)
    ov = _ok(sa.get('/v1/admin/payments/overview', headers=auth(ta)))
    assert ov['bills']['all_time']['failed']['count'] == 1 and ov['issues']['failed'] == 1 and 'needs_reply' in ov['tickets']


def test_account_deletion_erases_card_bills_and_tickets(app, sent_otps):
    from portal.models.card_bills import CardBills
    from portal.models.support import SupportTickets, TicketMessages
    from tests.conftest import PASSWORD
    c, token = register(app, sent_otps)
    card = _card(c, token, sent_otps)
    _put_bill(c, token, card['card_id'])
    _ok(_ticket(c, token), 201)
    r = c.post('/v1/authentication/account/delete', json={'password': PASSWORD, 'confirm': 'DELETE'}, headers=auth(token))
    assert r.status_code == 200, r.json()
    assert CardBills.query.count() == 0 and SupportTickets.query.count() == 0 and TicketMessages.query.count() == 0
