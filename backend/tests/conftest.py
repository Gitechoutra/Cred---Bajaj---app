"""Test fixtures. Uses APP_ENV=TEST (SQLite in memory). SMS / email senders and
the Cashfree HTTP calls are replaced with in-process fakes —
no network is touched and nothing here ships with the app."""

import os
import sys
import uuid

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
os.environ['APP_ENV'] = 'TEST'

from fastapi.testclient import TestClient  # noqa: E402

from portal import create_app, db  # noqa: E402
from portal.settings import config  # noqa: E402

H = {'X-Requested-With': 'lendease'}


class AppHarness:
    """The FastAPI app under test: .config is the live settings dict, .test_client() a new
    client with its own cookie jar (one per simulated device)."""

    def __init__(self, asgi_app):
        self.asgi_app = asgi_app
        self.config = config

    def test_client(self):
        return TestClient(self.asgi_app)


@pytest.fixture(scope='session')
def app():
    return AppHarness(create_app('TEST'))


@pytest.fixture(autouse=True)
def _db(app):
    db.drop_all()
    db.create_all()
    from portal.seeders import run_all_seeders
    run_all_seeders()
    app.config['NEW_DEVICE_CODE_ENABLED'] = False        # tests/test_safer_payments.py turns it on
    yield
    db.session.remove()


PASSWORD = 'Secret123'


@pytest.fixture
def sent_otps(monkeypatch):
    """Captures every code instead of sending it: box[mobile] for SMS (card linking),
    box['email:' + address] for email verification codes, box['signup:' + address] for sign-up
    codes (and box['signup_sends'] lists every sign-up email). SMTP is never contacted."""
    box = {'signup_sends': []}

    def fake_sms(mobile, otp):
        box[mobile] = otp
        return {'success': True, 'provider': 'test', 'message': 'ok'}

    def fake_email(to_email, code):
        box['email:' + to_email] = code
        return {'success': True, 'provider': 'test'}

    def fake_signup_email(to_email, code, full_name=None):
        if box.get('smtp_down'):
            return {'success': False, 'provider': 'smtp'}
        box['signup:' + to_email] = code
        box['signup_sends'].append(to_email)
        return {'success': True, 'provider': 'smtp'}

    monkeypatch.setattr('portal.routes.cards.routes.send_otp_sms', fake_sms)
    monkeypatch.setattr('portal.routes.authentication.routes.send_verification_email', fake_email)
    monkeypatch.setattr('portal.routes.authentication.routes.send_signup_code_email', fake_signup_email)

    def fake_reset_email(to_email, code, full_name=None):
        box['reset:' + to_email] = code
        box.setdefault('reset_sends', []).append(to_email)
        return {'success': True, 'provider': 'smtp'}
    monkeypatch.setattr('portal.routes.authentication.account_routes.send_password_reset_email', fake_reset_email)
    return box


def auth(token):
    return {'Authorization': f'Bearer {token}'}


def sign_up(c, mobile='9876543210', name='Asha Rao', email='asha@example.com', password=PASSWORD):
    return c.post('/v1/authentication/register', json={'full_name': name, 'mobile_number': mobile, 'email': email,
                                                        'password': password, 'confirm_password': password})


def verify_signup(c, challenge_id, otp):
    return c.post('/v1/authentication/register/verify', json={'challenge_id': challenge_id, 'otp': otp})


def login(c, sent_otps=None, email='asha@example.com', password=PASSWORD):
    """Email + password → session (a verified account needs no code). Returns the /login response body."""
    r = c.post('/v1/authentication/login', json={'email': email, 'password': password})
    assert r.status_code == 200, r.json()
    return r.json()['response']


def register(app, sent_otps, mobile='9876543210', name='Asha Rao', email='asha@example.com', verify_email=True):
    """Register + verify the emailed sign-up code (which signs the user in). With
    verify_email=False the address is marked unverified again, as after an email change.
    Returns (client, access_token)."""
    c = app.test_client()
    r = sign_up(c, mobile=mobile, name=name, email=email)
    assert r.status_code == 201, r.json()
    r = verify_signup(c, r.json()['response']['challenge_id'], sent_otps['signup:' + email])
    assert r.status_code == 200, r.json()
    token = r.json()['response']['access_token']
    if not verify_email:
        from portal.models.users import Users
        Users.query.filter_by(email=email).update({'email_verified_at': None})
        db.session.commit()
    return c, token


def link_card(c, token, sent_otps, mobile='9876543210', provider='HDFC', last4='4321'):
    r = c.post('/v1/cards/link/start', json={'provider_code': provider, 'identifiers': {'last4': last4}},
               headers=auth(token))
    assert r.status_code == 201, r.json()
    r = c.post('/v1/cards/link/verify', json={'attempt_id': r.json()['response']['attempt_id'],
                                              'otp': sent_otps['+91' + mobile[-10:]]}, headers=auth(token))
    assert r.status_code == 201, r.json()
    return r.json()['response']['card']


def set_mpin(c, token, mpin='4826'):
    r = c.post('/v1/security/mpin', json={'new_mpin': mpin, 'confirm_mpin': mpin}, headers=auth(token))
    assert r.status_code == 201, r.json()


def onboarded(app, sent_otps, mobile='9876543210', email='asha@example.com'):
    """Registered + email verified + card linked + MPIN. Returns (client, token)."""
    c, token = register(app, sent_otps, mobile=mobile, email=email)
    link_card(c, token, sent_otps, mobile=mobile)
    set_mpin(c, token)
    return c, token


def idem():
    return uuid.uuid4().hex
