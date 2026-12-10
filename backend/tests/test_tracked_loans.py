"""Self-tracked loans and EMIs: the EMI maths, and the API end to end."""

from datetime import date
from decimal import Decimal

from portal.helpers.emi import add_months, build_schedule, calc_emi, summarize, today_ist
from tests.conftest import PASSWORD, auth, register

URL = '/v1/tracked-loans'


# ── EMI maths ───────────────────────────────────────────────────────────────

def test_emi_formula_matches_bank_calculators():
    assert calc_emi(500000, Decimal('10.5'), 60) == Decimal('10747')     # ₹10,746.94 rounded up
    assert calc_emi(100000, 12, 12) == Decimal('8885')                   # ₹8,884.88
    assert calc_emi(2500000, Decimal('8.5'), 240) == Decimal('21696')    # home loan, 20 years
    assert calc_emi(60000, 0, 12) == Decimal('5000')                     # no-cost EMI


def test_add_months_clamps_to_month_end():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert add_months(date(2026, 1, 31), 2) == date(2026, 3, 31)
    assert add_months(date(2026, 11, 15), 3) == date(2027, 2, 15)


def test_schedule_repays_exactly_the_principal():
    emi = calc_emi(100000, 12, 12)
    rows, _ = build_schedule(100000, 12, emi, date(2026, 1, 5), today=date(2025, 1, 1))
    assert len(rows) == 12
    assert sum(r['principal'] for r in rows) == Decimal('100000.00')
    assert rows[-1]['closing'] == Decimal('0.00') and rows[-1]['payment'] <= emi
    assert rows[0]['interest'] == Decimal('1000.00')                 # 1% of 1,00,000 in month 1
    assert [r['status'] for r in rows[:2]] == ['DUE', 'UPCOMING']


def test_prepayment_shortens_tenure_and_saves_interest():
    emi = calc_emi(500000, Decimal('10.5'), 60)
    base = summarize(500000, Decimal('10.5'), emi, date(2026, 1, 5), 60, today=date(2025, 1, 1))
    pre = summarize(500000, Decimal('10.5'), emi, date(2026, 1, 5), 60, prepayments=[(date(2025, 12, 1), 100000)],
                    today=date(2025, 1, 1))
    assert base['instalments_total'] == 60 and pre['instalments_total'] < 60
    assert pre['interest_saved'] > 0 and pre['months_saved'] == 60 - pre['instalments_total']
    assert pre['outstanding_principal'] == Decimal('400000.00')


def test_overdue_and_next_due():
    emi = calc_emi(120000, 12, 12)
    s = summarize(120000, 12, emi, date(2026, 1, 10), 12, emi_payments=[date(2026, 1, 10)], today=date(2026, 3, 20))
    assert s['status'] == 'OVERDUE' and s['overdue_count'] == 2            # Feb and Mar unpaid
    assert s['next_due_date'] == date(2026, 2, 10) and s['instalments_paid'] == 1
    assert s['overdue_amount'] == emi * 2


# ── API ─────────────────────────────────────────────────────────────────────

def _loan(**kw):
    first = add_months(today_ist(), 1)
    body = {'category': 'LOAN', 'product_key': 'personal', 'lender_name': 'HDFC Bank', 'principal': '100000',
            'annual_rate': '12', 'tenure_months': 12, 'first_emi_date': first.isoformat()}
    body.update(kw)
    return body


def _create(c, token, **kw):
    r = c.post(URL, json=_loan(**kw), headers=auth(token))
    assert r.status_code == 201, r.json()
    return r.json()['response']['loan']


def test_calculator(app, sent_otps):
    c, token = register(app, sent_otps)
    r = c.post(f'{URL}/calculate', json={'principal': '100000', 'annual_rate': '12', 'tenure_months': 12},
               headers=auth(token)).json()['response']
    assert r['emi_amount'] == '8885.00' and r['instalments'] == 12 and len(r['schedule']) == 12
    assert Decimal(r['total_payable']) == Decimal('100000') + Decimal(r['total_interest'])
    bad = c.post(f'{URL}/calculate', json={'principal': '10', 'annual_rate': '99', 'tenure_months': 0},
                 headers=auth(token)).json()['response']
    assert bad['code'] == 'VALIDATION_ERROR' and set(bad['errors']) == {'principal', 'annual_rate', 'tenure_months'}


def test_requires_login(app):
    assert app.test_client().get(URL).status_code == 401


def test_create_list_and_detail(app, sent_otps):
    c, token = register(app, sent_otps)
    loan = _create(c, token, account_last4='4821', nickname='Wedding loan')
    assert loan['emi_amount'] == '8885.00' and loan['status'] == 'ACTIVE' and loan['product_name'] == 'Personal Loan'
    assert loan['outstanding_principal'] == '100000.00' and loan['instalments_left'] == 12
    assert loan['next_due_date'] == add_months(today_ist(), 1).isoformat()
    assert len(loan['schedule']) == 12 and loan['schedule'][0]['status'] == 'DUE'
    listed = c.get(URL, headers=auth(token)).json()['response']['loans']
    assert [x['id'] for x in listed] == [loan['id']] and 'schedule' not in listed[0]
    got = c.get(f"{URL}/{loan['id']}", headers=auth(token)).json()['response']['loan']
    assert got['account_last4'] == '4821' and got['nickname'] == 'Wedding loan'


def test_emi_purchase_category(app, sent_otps):
    c, token = register(app, sent_otps)
    loan = _create(c, token, category='EMI', product_key='mobile', principal='60000', annual_rate='0', tenure_months=6)
    assert loan['product_name'] == 'Mobile Phone EMI' and loan['emi_amount'] == '10000.00'
    assert loan['total_interest'] == '0.00'


def test_validation(app, sent_otps):
    c, token = register(app, sent_otps)
    r = c.post(URL, json={'category': 'X', 'principal': 'abc'}, headers=auth(token)).json()['response']
    assert r['code'] == 'VALIDATION_ERROR'
    assert {'category', 'lender_name', 'principal', 'annual_rate', 'tenure_months', 'first_emi_date'} <= set(r['errors'])
    r = c.post(URL, json=_loan(product_key='mobile'), headers=auth(token)).json()['response']
    assert 'product_key' in r['errors']                                   # a phone is an EMI purchase, not a loan type
    r = c.post(URL, json=_loan(emi_amount='500'), headers=auth(token)).json()['response']
    assert 'emi_amount' in r['errors']                                    # would never repay the loan
    r = c.post(URL, json=_loan(emis_paid=999), headers=auth(token)).json()['response']
    assert 'emis_paid' in r['errors']                                     # more EMIs than the loan has


def test_existing_loan_with_past_emis(app, sent_otps):
    c, token = register(app, sent_otps)
    first = add_months(today_ist(), -5)                                    # 6 EMIs have fallen due
    loan = _create(c, token, first_emi_date=first.isoformat(), emis_paid=4)
    assert loan['instalments_paid'] == 4 and loan['status'] == 'OVERDUE' and loan['overdue_count'] >= 1
    assert loan['next_due_date'] == add_months(first, 4).isoformat()
    assert len(loan['payments']) == 4


def test_advance_emis_can_be_entered_when_tracking(app, sent_otps):
    """EMIs paid ahead of their due date count: the next instalments are paid, balance and EMIs left follow."""
    c, token = register(app, sent_otps)
    first = add_months(today_ist(), 1)                                     # nothing has fallen due yet
    loan = _create(c, token, first_emi_date=first.isoformat(), emis_paid=3)
    assert loan['instalments_paid'] == 3 and loan['status'] == 'ACTIVE' and loan['overdue_count'] == 0
    assert loan['instalments_left'] == loan['instalments_total'] - 3
    assert loan['next_due_date'] == add_months(first, 3).isoformat()       # the 4th instalment is next
    paid_principal = sum(Decimal(r['principal']) for r in loan['schedule'][:3])
    assert Decimal(loan['outstanding_principal']) == Decimal(loan['principal']) - paid_principal
    assert all(p['paid_on'] == today_ist().isoformat() and p['note'] == 'Paid in advance' for p in loan['payments'])
    # past and advance EMIs together: 2 fallen due + 2 ahead
    first = add_months(today_ist(), -1)
    loan = _create(c, token, first_emi_date=first.isoformat(), emis_paid=4, nickname='Mixed')
    notes = sorted(p['note'] for p in loan['payments'])
    assert loan['instalments_paid'] == 4 and notes.count('Paid before tracking') >= 1 and 'Paid in advance' in notes
    assert loan['next_due_date'] == add_months(first, 4).isoformat() and loan['status'] == 'ACTIVE'


def test_same_loan_cannot_be_added_twice_and_remove_deletes_it_everywhere(app, sent_otps):
    """A double submit used to create two identical loans; removing one left the other looking undeleted."""
    from portal.models.tracked_loans import TrackedLoanPayments, TrackedLoans
    c, token = register(app, sent_otps)
    first = add_months(today_ist(), -2)
    loan = _create(c, token, first_emi_date=first.isoformat(), emis_paid=2, nickname='Agri')
    r = c.post(URL, json=_loan(first_emi_date=first.isoformat(), emis_paid=2, lender_name='hdfc bank'), headers=auth(token))
    assert r.status_code == 409 and r.json()['response']['code'] == 'DUPLICATE'
    other = _create(c, token, principal='45000', nickname='Marriage')
    assert c.delete(f"{URL}/{loan['id']}", headers=auth(token)).status_code == 200
    assert c.get(f"{URL}/{loan['id']}", headers=auth(token)).status_code == 404
    assert [x['id'] for x in c.get(URL, headers=auth(token)).json()['response']['loans']] == [other['id']]
    assert TrackedLoans.query.filter_by(public_id=loan['id']).count() == 0
    assert TrackedLoanPayments.query.count() == 0                         # its payments went with it
    activity = c.get('/v1/activity', headers=auth(token)).json()['response']
    assert 'Agri' not in str(activity)
    assert _create(c, token, first_emi_date=first.isoformat(), emis_paid=2)['id']   # can be added again after removal


def test_record_emis_then_undo(app, sent_otps):
    c, token = register(app, sent_otps)
    loan = _create(c, token)
    r = c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'EMI'}, headers=auth(token))
    assert r.status_code == 201
    l2 = r.json()['response']['loan']
    assert l2['instalments_paid'] == 1 and l2['schedule'][0]['status'] == 'PAID'
    assert l2['next_due_date'] == l2['schedule'][1]['due_date']
    assert Decimal(l2['outstanding_principal']) == Decimal('100000') - Decimal(l2['schedule'][0]['principal'])

    r = c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'EMI', 'count': 2}, headers=auth(token)).json()['response']
    assert r['loan']['instalments_paid'] == 3 and r['message'] == '2 EMIs marked as paid.'

    oldest, latest = r['loan']['payments'][-1], r['loan']['payments'][0]
    assert c.delete(f"{URL}/{loan['id']}/payments/{oldest['id']}", headers=auth(token)).json()['response']['code'] == 'NOT_LATEST'
    r = c.delete(f"{URL}/{loan['id']}/payments/{latest['id']}", headers=auth(token)).json()['response']
    assert r['loan']['instalments_paid'] == 2


def test_paying_every_emi_closes_the_loan_and_undo_reopens(app, sent_otps):
    c, token = register(app, sent_otps)
    loan = _create(c, token, tenure_months=3, principal='30000')
    r = c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'EMI', 'count': 3}, headers=auth(token)).json()['response']
    assert r['loan']['status'] == 'CLOSED' and r['loan']['outstanding_principal'] == '0.00' and 'closed' in r['message']
    assert c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'EMI'}, headers=auth(token)).json()['response']['code'] == 'LOAN_CLOSED'
    pid = r['loan']['payments'][0]['id']
    r = c.delete(f"{URL}/{loan['id']}/payments/{pid}", headers=auth(token)).json()['response']
    assert r['loan']['status'] == 'ACTIVE' and r['loan']['instalments_left'] == 1


def test_prepayment(app, sent_otps):
    c, token = register(app, sent_otps)
    loan = _create(c, token, principal='500000', annual_rate='10.5', tenure_months=60)
    r = c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'PREPAYMENT', 'amount': '100000'}, headers=auth(token)).json()['response']
    l2 = r['loan']
    assert l2['outstanding_principal'] == '400000.00' and l2['emi_amount'] == loan['emi_amount']
    assert l2['instalments_total'] < 60 and Decimal(l2['interest_saved']) > 0 and 'save' in r['message']
    too_much = c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'PREPAYMENT', 'amount': '400000.01'},
                      headers=auth(token)).json()['response']
    assert 'amount' in too_much['errors']
    future = c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'EMI', 'paid_on': add_months(today_ist(), 1).isoformat()},
                    headers=auth(token)).json()['response']
    assert 'paid_on' in future['errors']


def test_foreclose_clears_dues_and_closes(app, sent_otps):
    c, token = register(app, sent_otps)
    loan = _create(c, token, first_emi_date=add_months(today_ist(), -2).isoformat())
    assert loan['overdue_count'] >= 2
    r = c.post(f"{URL}/{loan['id']}/foreclose", json={}, headers=auth(token)).json()['response']
    assert r['loan']['status'] == 'CLOSED' and r['loan']['closed_on'] == today_ist().isoformat()
    assert r['loan']['outstanding_principal'] == '0.00' and r['loan']['overdue_count'] == 0
    kinds = [p['kind'] for p in r['loan']['payments']]
    assert 'PREPAYMENT' in kinds and kinds.count('EMI') >= 2
    assert c.post(f"{URL}/{loan['id']}/foreclose", json={}, headers=auth(token)).json()['response']['code'] == 'LOAN_CLOSED'


def test_edit_terms_only_before_payments(app, sent_otps):
    c, token = register(app, sent_otps)
    loan = _create(c, token)
    r = c.patch(f"{URL}/{loan['id']}", json={'annual_rate': '0', 'lender_name': 'ICICI Bank'}, headers=auth(token)).json()['response']
    assert r['loan']['emi_amount'] == '8334.00'                          # 1,00,000 / 12 rounded up
    assert r['loan']['lender_name'] == 'ICICI Bank'
    c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'EMI'}, headers=auth(token))
    r = c.patch(f"{URL}/{loan['id']}", json={'principal': '200000'}, headers=auth(token))
    assert r.status_code == 409 and r.json()['response']['code'] == 'HAS_PAYMENTS'
    r = c.patch(f"{URL}/{loan['id']}", json={'nickname': 'Car fund'}, headers=auth(token)).json()['response']
    assert r['loan']['nickname'] == 'Car fund'


def test_other_users_cannot_see_or_change(app, sent_otps):
    c, token = register(app, sent_otps)
    loan = _create(c, token)
    c2, t2 = register(app, sent_otps, mobile='9876500000', email='ravi@example.com', name='Ravi Kumar')
    assert c2.get(URL, headers=auth(t2)).json()['response']['loans'] == []
    for r in (c2.get(f"{URL}/{loan['id']}", headers=auth(t2)),
              c2.post(f"{URL}/{loan['id']}/payments", json={'kind': 'EMI'}, headers=auth(t2)),
              c2.delete(f"{URL}/{loan['id']}", headers=auth(t2))):
        assert r.status_code == 404


def test_delete_loan(app, sent_otps):
    from portal.models.tracked_loans import TrackedLoanPayments
    c, token = register(app, sent_otps)
    loan = _create(c, token)
    c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'EMI'}, headers=auth(token))
    assert c.delete(f"{URL}/{loan['id']}", headers=auth(token)).status_code == 200
    assert c.get(URL, headers=auth(token)).json()['response']['loans'] == []
    assert TrackedLoanPayments.query.count() == 0


def test_account_deletion_erases_tracked_loans(app, sent_otps):
    from portal.models.tracked_loans import TrackedLoanPayments, TrackedLoans
    c, token = register(app, sent_otps)
    loan = _create(c, token)
    c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'EMI'}, headers=auth(token))
    r = c.post('/v1/authentication/account/delete', json={'password': PASSWORD, 'confirm': 'DELETE'}, headers=auth(token))
    assert r.status_code == 200, r.json()
    assert TrackedLoans.query.count() == 0 and TrackedLoanPayments.query.count() == 0


def test_recent_payments_across_loans(app, sent_otps):
    c, token = register(app, sent_otps)
    a = _create(c, token)
    b = _create(c, token, category='EMI', product_key='laptop', principal='80000', annual_rate='0', tenure_months=8,
                nickname='MacBook')
    c.post(f"{URL}/{a['id']}/payments", json={'kind': 'EMI'}, headers=auth(token))
    c.post(f"{URL}/{b['id']}/payments", json={'kind': 'EMI'}, headers=auth(token))
    pays = c.get(f'{URL}/payments', headers=auth(token)).json()['response']['payments']
    assert len(pays) == 2 and {p['loan_label'] for p in pays} == {'Personal Loan', 'MacBook'}
    assert {p['amount'] for p in pays} == {'8885.00', '10000.00'}


def test_emi_paid_early_then_foreclose_today(app, sent_otps):
    """Paying the first EMI before its due date and closing the loan today must work."""
    c, token = register(app, sent_otps)
    loan = _create(c, token, category='EMI', product_key='mobile', principal='60000', annual_rate='0', tenure_months=6)
    r = c.post(f"{URL}/{loan['id']}/payments", json={'kind': 'EMI'}, headers=auth(token)).json()['response']
    assert r['loan']['instalments_paid'] == 1 and r['loan']['outstanding_principal'] == '50000.00'
    r = c.post(f"{URL}/{loan['id']}/foreclose", json={}, headers=auth(token)).json()['response']
    assert r['loan']['status'] == 'CLOSED', r
    assert [p['amount'] for p in r['loan']['payments'] if p['kind'] == 'PREPAYMENT'] == ['50000.00']
    assert r['loan']['principal_paid'] == '60000.00'


def test_prepayment_after_early_emi_keeps_paid_instalment_intact():
    emi = calc_emi(100000, 12, 12)
    s = summarize(100000, 12, emi, date(2026, 2, 5), 12, emi_payments=[date(2026, 1, 20)],
                  prepayments=[(date(2026, 1, 25), 20000)], today=date(2026, 1, 26))
    first = s['rows'][0]
    assert first['status'] == 'PAID' and first['prepayment'] == Decimal('0.00') and first['interest'] == Decimal('1000.00')
    assert s['rows'][1]['prepayment'] == Decimal('20000.00')
    assert s['outstanding_principal'] == Decimal('100000') - first['principal'] - 20000


# ── per-loan-type rules ─────────────────────────────────────────────────────

def test_products_endpoint_gives_each_type_its_own_rules(app, sent_otps):
    c, token = register(app, sent_otps)
    p = c.get(f'{URL}/products', headers=auth(token)).json()['response']['products']
    home, bike, gold, personal = p['LOAN']['home'], p['LOAN']['two_wheeler'], p['LOAN']['gold'], p['LOAN']['personal']
    assert home['funding'] == 'property' and [f['key'] for f in home['fields']] == ['property_value']
    assert bike['funding'] == 'down' and {f['key'] for f in bike['fields']} == {'price', 'down_payment'}
    assert gold['funding'] == 'gold' and gold['tenure'][1] == 48
    assert home['default_rate'] != personal['default_rate'] and home['tenure'][1] == 360 and personal['tenure'][1] == 96
    assert all(t['eligibility'] for k, t in p['LOAN'].items() if k != 'other')
    assert p['EMI']['mobile']['rule'] == 'gadget'


def test_two_wheeler_amount_is_price_minus_down_payment(app, sent_otps):
    c, token = register(app, sent_otps)
    loan = _create(c, token, product_key='two_wheeler', principal='100000', annual_rate='12', tenure_months=24,
                   details={'price': '120000', 'down_payment': '20000'})
    assert loan['principal'] == '100000.00' and loan['emi_amount'] == str(calc_emi(100000, 12, 24)) + '.00'
    assert loan['details'] == {'price': '120000.00', 'down_payment': '20000.00', 'financed': '100000.00'}
    assert ['Amount financed', '₹1,00,000'] in loan['details_view']
    r = c.post(URL, json=_loan(product_key='two_wheeler', details={'price': '50000', 'down_payment': '60000'}),
               headers=auth(token)).json()['response']
    assert 'down_payment' in r['errors']


def test_home_loan_needs_property_value_and_its_own_tenure(app, sent_otps):
    c, token = register(app, sent_otps)
    r = c.post(URL, json=_loan(product_key='home', principal='4000000', details={}), headers=auth(token)).json()['response']
    assert r['code'] == 'VALIDATION_ERROR' and 'property_value' in r['errors']
    r = c.post(URL, json=_loan(product_key='home', principal='4000000', tenure_months=480,
                               details={'property_value': '5000000'}), headers=auth(token)).json()['response']
    assert 'tenure_months' in r['errors']
    loan = _create(c, token, product_key='home', principal='4000000', annual_rate='8.5', tenure_months=240,
                   details={'property_value': '5000000'})
    assert loan['details']['ltv_pct'] == '80.00' and loan['rule'] == 'home'
    # A personal loan can't run 20 years
    r = c.post(URL, json=_loan(tenure_months=240, details={}), headers=auth(token)).json()['response']
    assert 'tenure_months' in r['errors']


def test_education_loan_adds_moratorium_interest_when_capitalised(app, sent_otps):
    c, token = register(app, sent_otps)
    d = {'course_months': '24', 'grace_months': '12', 'moratorium_interest': 'capitalised'}
    loan = _create(c, token, product_key='education', principal='1000000', annual_rate='10', tenure_months=120, details=d)
    assert loan['principal'] == '1300000.00'                      # 10% simple interest for 36 months
    assert loan['details']['disbursed'] == '1000000.00' and loan['details']['moratorium_interest_amount'] == '300000.00'
    paid = _create(c, token, product_key='education', principal='1000000', annual_rate='10', tenure_months=120,
                   details={**d, 'moratorium_interest': 'paid'}, lender_name='SBI')
    assert paid['principal'] == '1000000.00'
    # Editing the rate re-works the capitalised amount from the disbursed amount
    r = c.patch(f"{URL}/{loan['id']}", json={'annual_rate': '12'}, headers=auth(token)).json()['response']
    assert r['loan']['principal'] == '1360000.00', r


def test_gold_and_securities_checks():
    from portal.helpers.loan_products import evaluate
    g = evaluate('LOAN', 'gold', {'gold_grams': '40', 'purity': '22', 'gold_rate': '7200'}, '220000', '10', 12)
    assert g['details']['gold_value'] == '264000.00' and g['details']['max_loan'] == '224400.00'
    assert g['checks'][0]['ok'] is True
    s = evaluate('LOAN', 'las', {'portfolio_value': '1000000', 'security_type': 'equity'}, '600000', '10', 12)
    assert s['details']['max_loan'] == '500000.00' and s['checks'][0]['ok'] is False
    bad = evaluate('LOAN', 'gold', {'gold_grams': 'x', 'purity': '21'}, '1000', '10', 12)
    assert set(bad['errors']) == {'gold_grams', 'purity', 'gold_rate'}
