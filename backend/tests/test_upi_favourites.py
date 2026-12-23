"""Scan & pay favourites are private and validated; UPI hand-offs are listed as Unconfirmed, never as paid."""

from tests.conftest import auth, onboarded


def _ok(r, code=200):
    assert r.status_code == code, r.json()
    return r.json()['response']


def test_favourites_star_unstar_and_privacy(app, sent_otps):
    c, token = onboarded(app, sent_otps)
    assert c.get('/v1/scan/favourites').status_code == 401
    assert c.post('/v1/scan/favourites', json={'payee_vpa': 'not a vpa'}, headers=auth(token)).status_code == 400

    f = _ok(c.post('/v1/scan/favourites', json={'payee_vpa': 'shop@okaxis', 'payee_name': 'City Bakery'}, headers=auth(token)), 201)['favourite']
    again = _ok(c.post('/v1/scan/favourites', json={'payee_vpa': 'shop@okaxis'}, headers=auth(token)), 200)['favourite']
    assert again['id'] == f['id']
    assert [x['payee_vpa'] for x in _ok(c.get('/v1/scan/favourites', headers=auth(token)))['favourites']] == ['shop@okaxis']

    c2, token2 = onboarded(app, sent_otps, mobile='9876500000', email='ravi@example.com')
    assert _ok(c2.get('/v1/scan/favourites', headers=auth(token2)))['favourites'] == []
    assert c2.delete(f"/v1/scan/favourites/{f['id']}", headers=auth(token2)).status_code == 404

    _ok(c.delete(f"/v1/scan/favourites/{f['id']}", headers=auth(token)))
    assert _ok(c.get('/v1/scan/favourites', headers=auth(token)))['favourites'] == []


def test_handoffs_are_unconfirmed(app, sent_otps):
    c, token = onboarded(app, sent_otps)
    _ok(c.post('/v1/scan/payments', json={'payee_vpa': 'shop@okaxis', 'amount': '120.00'}, headers=auth(token)), 201)
    rows = _ok(c.get('/v1/transactions?kind=UPI', headers=auth(token)))['transactions']
    assert len(rows) == 1 and rows[0]['status'] == 'HANDED_OFF' and rows[0]['status_label'] == 'Unconfirmed'
    assert _ok(c.get('/v1/transactions?status=SUCCESSFUL', headers=auth(token)))['transactions'] == []
