"""Autopay: set up, change, pause, resume, cancel; each cycle handled once; never pays without the customer."""

from datetime import timedelta
from decimal import Decimal

from tests.conftest import PASSWORD, auth, onboarded, register
from tests.test_bills import _ok


def _card(c, token):
    return _ok(c.get('/v1/cards', headers=auth(token)))['cards'][0]


def _bill(c, token, card, total='12000', minimum='1200', days=3):
    from portal.helpers.dates import today_ist
    due = (today_ist() + timedelta(days=days)).isoformat()
    _ok(c.put(f"/v1/cards/{card['card_id']}/bill", json={'total_due': total, 'minimum_due': minimum, 'due_date': due},
              headers=auth(token)))
    return due


def _make(c, token, **body):
    return c.post('/v1/autopay', json=body, headers=auth(token))


def _run(days=0):
    from portal.helpers.autopay import run_autopay
    from portal.helpers.dates import today_ist
    return run_autopay(today_ist() + timedelta(days=days))


def test_set_up_change_and_list(app, sent_otps):
    c, token = onboarded(app, sent_otps)
    card = _card(c, token)
    listed = _ok(c.get('/v1/autopay', headers=auth(token)))
    assert listed['rules'] == [] and listed['available']['cards'][0]['card_id'] == card['card_id']
    assert listed['charging']['available'] is False and 'recurring payments' in listed['charging']['reason']
    due = _bill(c, token, card)
    r = _ok(_make(c, token, card_id=card['card_id'], amount_rule='TOTAL', max_amount='50000', days_before=2), 201)['rule']
    assert (r['status'], r['bill_due_date'], r['bill_amount'], r['mandate_status']) == ('ACTIVE', due, '12000.00', 'NOT_AVAILABLE')
    assert r['next_on'] is not None and 'credit_card?issuer=HDFC&last4=4321' in r['pay_path']
    assert _make(c, token, card_id=card['card_id']).json()['response']['code'] == 'ALREADY_SET_UP'
    r = _ok(c.patch(f"/v1/autopay/{r['id']}", json={'amount_rule': 'MINIMUM'}, headers=auth(token)))['rule']
    assert r['bill_amount'] == '1200.00'
    after = _ok(c.get('/v1/autopay', headers=auth(token)))
    assert len(after['rules']) == 1 and after['available']['cards'] == []


def test_validation(app, sent_otps):
    c, token = onboarded(app, sent_otps)
    card = _card(c, token)
    for body, field in (({'amount_rule': 'ALL'}, 'amount_rule'), ({'amount_rule': 'FIXED'}, 'fixed_amount'),
                        ({'max_amount': '300000'}, 'max_amount'), ({'days_before': 9}, 'days_before'),
                        ({'amount_rule': 'FIXED', 'fixed_amount': '6000', 'max_amount': '5000'}, 'fixed_amount')):
        e = _make(c, token, card_id=card['card_id'], **body).json()['response']
        assert e['code'] == 'VALIDATION_ERROR' and field in e['errors'], (body, e)
    assert _make(c, token).status_code == 400
    assert _make(c, token, card_id='nope').status_code == 404


def test_cycle_is_handled_once_and_never_charges(app, sent_otps):
    from portal.models.autopay import AutopayRuns
    from portal.models.bill_pay import BillPayments
    from portal.models.platform import AppNotifications
    c, token = onboarded(app, sent_otps)
    card = _card(c, token)
    _bill(c, token, card, days=5)
    _ok(_make(c, token, card_id=card['card_id'], max_amount='50000', days_before=2), 201)
    assert _run()['handled'] == 0                                       # too early: 5 days before, autopay is 2 days before
    assert _run(3)['handled'] == 1 and _run(3)['handled'] == 0 and _run(4)['handled'] == 0   # once per cycle
    run = AutopayRuns.query.one()
    assert run.status == 'ACTION_NEEDED' and run.amount == Decimal('12000.00')
    assert BillPayments.query.count() == 0                              # nothing was charged
    n = AppNotifications.query.filter(AppNotifications.ref_key.like('AUTOPAY:%')).one()
    assert 'needs your approval' in n.title and n.path.startswith('/dashboard/bill-pay/credit_card')
    rules = _ok(c.get('/v1/autopay', headers=auth(token)))['rules']
    assert rules[0]['last_run']['status'] == 'ACTION_NEEDED'


def test_over_limit_and_paid_bills(app, sent_otps):
    from portal.models.autopay import AutopayRuns
    c, token = onboarded(app, sent_otps)
    card = _card(c, token)
    _bill(c, token, card, total='60000', minimum='3000', days=1)
    _ok(_make(c, token, card_id=card['card_id'], max_amount='50000', days_before=2), 201)
    _run()
    assert AutopayRuns.query.one().status == 'OVER_LIMIT'


def test_pause_resume_cancel(app, sent_otps):
    from portal.helpers.dates import today_ist
    c, token = onboarded(app, sent_otps)
    card = _card(c, token)
    _bill(c, token, card, days=1)
    rid = _ok(_make(c, token, card_id=card['card_id'], max_amount='50000'), 201)['rule']['id']
    until = (today_ist() + timedelta(days=3)).isoformat()
    assert _ok(c.post(f'/v1/autopay/{rid}/pause', json={'until': until}, headers=auth(token)))['rule']['status'] == 'PAUSED'
    assert _run()['handled'] == 0                                       # paused: nothing happens
    assert c.post(f'/v1/autopay/{rid}/pause', json={'until': '2001-01-01'}, headers=auth(token)).status_code == 400
    assert _ok(c.post(f'/v1/autopay/{rid}/resume', headers=auth(token)))['rule']['status'] == 'ACTIVE'
    assert _ok(c.post(f'/v1/autopay/{rid}/cancel', headers=auth(token)))['rule']['status'] == 'CANCELLED'
    assert c.patch(f'/v1/autopay/{rid}', json={}, headers=auth(token)).status_code == 404
    listed = _ok(c.get('/v1/autopay', headers=auth(token)))
    assert listed['rules'] == [] and listed['cancelled'][0]['id'] == rid
    assert _ok(_make(c, token, card_id=card['card_id'], max_amount='50000'), 201)       # can be set up again


def test_pause_until_a_date_resumes_by_itself(app, sent_otps):
    from portal.helpers.dates import today_ist
    from portal.models.autopay import AutopayRules
    c, token = onboarded(app, sent_otps)
    card = _card(c, token)
    _bill(c, token, card, days=4)
    rid = _ok(_make(c, token, card_id=card['card_id'], max_amount='50000', days_before=2), 201)['rule']['id']
    _ok(c.post(f'/v1/autopay/{rid}/pause', json={'until': (today_ist() + timedelta(days=1)).isoformat()}, headers=auth(token)))
    assert _run(2)['handled'] == 1 and AutopayRules.query.one().status == 'ACTIVE'


def test_saved_bill_autopay(app, sent_otps):
    from portal.helpers.dates import today_ist
    c, token = onboarded(app, sent_otps)
    due = (today_ist() + timedelta(days=1)).isoformat()
    s = _ok(c.post('/v1/bills/saved', headers=auth(token), json={
        'category': 'ELECTRICITY', 'biller': 'ELECTRICITY:BESCOM', 'details': {'state': 'Karnataka', 'account': '1234567890'},
        'next_due_date': due, 'frequency': 'MONTHLY'}), 201)
    sid = s['biller']['id']
    assert _make(c, token, saved_biller_id=sid, amount_rule='TOTAL').json()['response']['code'] == 'VALIDATION_ERROR'   # no usual amount
    assert _make(c, token, saved_biller_id=sid, amount_rule='MINIMUM').status_code == 400
    r = _ok(_make(c, token, saved_biller_id=sid, amount_rule='FIXED', fixed_amount='1450', max_amount='5000'), 201)['rule']
    assert (r['bill_amount'], r['bill_due_date'], r['target_type']) == ('1450.00', due, 'SAVED_BILL')
    assert _run()['handled'] == 1


def test_others_cannot_touch_it_and_account_delete_removes_it(app, sent_otps):
    from portal.models.autopay import AutopayRules
    c, token = onboarded(app, sent_otps)
    card = _card(c, token)
    rid = _ok(_make(c, token, card_id=card['card_id'], max_amount='50000'), 201)['rule']['id']
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    for call in (lambda: c2.post(f'/v1/autopay/{rid}/cancel', headers=auth(t2)), lambda: c2.get(f'/v1/autopay/{rid}/runs', headers=auth(t2)),
                 lambda: c2.post('/v1/autopay', json={'card_id': card['card_id']}, headers=auth(t2))):
        assert call().status_code == 404
    assert c.get('/v1/autopay', headers=auth(t2)).status_code == 200
    _ok(c.post('/v1/authentication/account/delete', json={'password': PASSWORD, 'confirm': 'DELETE'}, headers=auth(token)))
    assert AutopayRules.query.count() == 0
