"""Test fixtures. Uses APP_ENV=TEST (SQLite in memory). SMS / email senders, the
lender adapter and the Cashfree HTTP calls are replaced with in-process fakes —
no network is touched and nothing here ships with the app."""

import os
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal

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
    yield
    db.session.remove()
    from portal.providers.loan_data import registry
    registry._override = None
    app.config['LOAN_DATA_PROVIDER'] = ''


PASSWORD = 'Secret123'


@pytest.fixture
def sent_otps(monkeypatch):
    """Captures every code instead of sending it: box[mobile] for SMS (card / loan linking),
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
    monkeypatch.setattr('portal.routes.loans.routes.send_otp_sms', fake_sms)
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


def use_otp_lender():
    """A test-only lender verified with an OTP to the user's mobile (MOBILE_OTP); the app
    itself lists no lender."""
    from portal.models.loan_providers import LoanProviders
    db.session.add(LoanProviders(code='OTP_LENDER', display_name='OTP Lender', verification_method='MOBILE_OTP',
                                 required_identifiers=[
                                     {'key': 'loan_account_number', 'label': 'Loan account number',
                                      'pattern': r'[A-Z0-9]{6,20}'},
                                     {'key': 'customer_id', 'label': 'Customer ID', 'pattern': r'[A-Z0-9]{4,20}'}],
                                 sort_order=1))
    db.session.commit()


def link_otp_loan(c, token, sent_otps, mobile='9876543210', loan_no='LAN4482019', customer_id='CUST55120'):
    r = c.post('/v1/loans/link/start', json={'provider_code': 'OTP_LENDER', 'identifiers': {
        'loan_account_number': loan_no, 'customer_id': customer_id}}, headers=auth(token))
    assert r.status_code == 201, r.json()
    r = c.post('/v1/loans/link/verify', json={'attempt_id': r.json()['response']['attempt_id'],
                                              'code': sent_otps['+91' + mobile[-10:]]}, headers=auth(token))
    assert r.status_code == 201, r.json()
    return r.json()['response']['loan']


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


# ── Fake lender (tests only) ────────────────────────────────────────────────

class FakeLender:
    """Stands in for a real lender adapter so the loan and payment code paths can be tested."""
    name = 'fake'

    def is_configured(self):
        return True

    def start_ownership_check(self, *, identifier, verified_mobile):
        from portal.providers.loan_data import AccountNotFound, OwnershipChallenge
        if identifier != 'LN12345678':
            raise AccountNotFound()
        return OwnershipChallenge(status='CHALLENGE_SENT', session_ref='fake-1', state='{}',
                                  destination=verified_mobile[:3] + ' ••••• ' + verified_mobile[-4:])

    def complete_ownership_check(self, *, session_ref, state, code):
        from portal.providers.loan_data import ChallengeInvalid
        if code != '246810':
            raise ChallengeInvalid()
        return self.fetch_loan(provider_reference='fake:LN12345678')

    def fetch_loan(self, *, provider_reference):
        from portal.models.base import utcnow
        from portal.providers.loan_data import LoanDetails
        return LoanDetails(provider_reference=provider_reference, as_of=utcnow(), product_name='Personal Loan',
                           loan_status='ACTIVE', sanctioned_amount=Decimal('500000.00'),
                           outstanding_balance=Decimal('312450.75'), emi_amount=Decimal('15240.00'),
                           next_due_date=date.today() + timedelta(days=10))


def use_fake_lender(app):
    from portal.models.loan_providers import LoanProviders
    from portal.providers.loan_data import registry
    app.config['LOAN_DATA_PROVIDER'] = 'fake'
    registry.set_test_provider(FakeLender())
    db.session.add(LoanProviders(code='FAKE', display_name='Fake Lender', adapter='fake', verification_method='LENDER_API',
                                 required_identifiers=[{'key': 'loan_account_number', 'label': 'Loan account number',
                                                        'pattern': r'LN\d{8}'}]))
    db.session.commit()


def link_loan(c, token):
    r = c.post('/v1/loans/link/start', json={'provider_code': 'FAKE', 'identifier': 'LN12345678'}, headers=auth(token))
    assert r.status_code == 201, r.json()
    r = c.post('/v1/loans/link/verify', json={'attempt_id': r.json()['response']['attempt_id'], 'code': '246810'},
               headers=auth(token))
    assert r.status_code == 201, r.json()
    return r.json()['response']['loan']


def idem():
    return uuid.uuid4().hex
