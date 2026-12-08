"""Admin / Support / User roles: .env-synced staff accounts, separate sign-in flows, role-based access."""

from contextlib import contextmanager
from datetime import timedelta

import pytest

from tests.conftest import H, PASSWORD, auth, onboarded, register

ADMIN = ('admin@test.local', 'AdminPass123')
SUPPORT = ('support@test.local', 'SupportPass123')


@contextmanager
def env(app, **values):
    """Temporarily change config values (as if .env changed) and re-run the staff sync."""
    old = {k: app.config.get(k) for k in values}
    app.config.update(values)
    try:
        yield sync()
    finally:
        app.config.update(old)


def sync():
    from portal.seeders.seed_staff_accounts import seed_staff_accounts
    return seed_staff_accounts()


def staff(role):
    from portal.models.users import Users
    return Users.query.filter_by(role=role).all()


def staff_login(c, portal, email, password):
    return c.post(f'/v1/{portal}/auth/login', json={'email': email, 'password': password})


def staff_token(app, portal, creds):
    c = app.test_client()
    r = staff_login(c, portal, *creds)
    assert r.status_code == 200, r.json()
    return c, r.json()['response']['access_token']


# ── .env sync ───────────────────────────────────────────────────────────────

def test_startup_creates_one_admin_and_one_support_with_hashed_passwords(app):
    admins, supports = staff('ADMIN'), staff('SUPPORT')
    assert [a.email for a in admins] == [ADMIN[0]] and [s.email for s in supports] == [SUPPORT[0]]
    for acct, (_, pw) in ((admins[0], ADMIN), (supports[0], SUPPORT)):
        assert acct.password_hash and pw not in acct.password_hash and acct.password_hash.startswith('scrypt:')
        assert acct.mobile_number is None and acct.email_verified_at is not None and acct.status == 'ACTIVE'


def test_sync_is_idempotent(app):
    assert sync() == {'ADMIN': 'unchanged', 'SUPPORT': 'unchanged'}
    assert sync() == {'ADMIN': 'unchanged', 'SUPPORT': 'unchanged'}
    assert len(staff('ADMIN')) == 1 and len(staff('SUPPORT')) == 1


def test_email_change_in_env_updates_the_same_account(app):
    before = staff('ADMIN')[0].user_id
    with env(app, ADMIN_EMAIL='new.admin@test.local') as result:
        assert result['ADMIN'] == 'updated'
        admins = staff('ADMIN')
        assert len(admins) == 1 and admins[0].user_id == before and admins[0].email == 'new.admin@test.local'
        c = app.test_client()
        assert staff_login(c, 'admin', ADMIN[0], ADMIN[1]).status_code == 401
        assert staff_login(c, 'admin', 'new.admin@test.local', ADMIN[1]).status_code == 200
    sync()                                              # back to the original .env value
    assert staff('ADMIN')[0].email == ADMIN[0]


def test_password_change_in_env_rehashes_and_signs_out(app):
    c, token = staff_token(app, 'admin', ADMIN)
    assert c.get('/v1/admin/overview', headers=auth(token)).status_code == 200
    with env(app, ADMIN_PASSWORD='Changed456pass') as result:
        assert result['ADMIN'] == 'updated'
        r = c.get('/v1/admin/overview', headers=auth(token))
        assert r.status_code == 401 and r.json()['response']['code'] == 'SESSION_ENDED'   # old sessions revoked
        c2 = app.test_client()
        assert staff_login(c2, 'admin', ADMIN[0], ADMIN[1]).status_code == 401
        assert staff_login(c2, 'admin', ADMIN[0], 'Changed456pass').status_code == 200
        assert 'Changed456pass' not in staff('ADMIN')[0].password_hash
    sync()


def test_sync_never_takes_over_a_customer_account(app, sent_otps):
    register(app, sent_otps)                            # customer asha@example.com
    with env(app, SUPPORT_EMAIL='asha@example.com') as result:
        assert result['SUPPORT'] == 'skipped'
    from portal.models.users import Users
    asha = Users.query.filter_by(email='asha@example.com').one()
    assert asha.role == 'USER' and asha.mobile_number                  # untouched
    assert staff('SUPPORT')[0].email == SUPPORT[0]


def test_admin_and_support_cannot_share_an_email(app):
    with env(app, SUPPORT_EMAIL=ADMIN[0]) as result:
        assert result['SUPPORT'] == 'skipped'
    assert staff('SUPPORT')[0].email == SUPPORT[0] and staff('ADMIN')[0].email == ADMIN[0]


@pytest.mark.parametrize('values', [
    {'ADMIN_EMAIL': ''}, {'ADMIN_PASSWORD': ''}, {'ADMIN_EMAIL': 'not-an-email'}, {'ADMIN_PASSWORD': 'short'},
    {'ADMIN_PASSWORD': 'CHANGE_ME'},                                # the .env.example placeholder
])
def test_missing_or_invalid_env_values_are_skipped(app, values):
    before = (staff('ADMIN')[0].email, staff('ADMIN')[0].password_hash)
    with env(app, **values) as result:
        assert result['ADMIN'] == 'skipped'
        assert (staff('ADMIN')[0].email, staff('ADMIN')[0].password_hash) == before


# ── Separate sign-in flows ──────────────────────────────────────────────────

def test_each_portal_accepts_only_its_own_role(app, sent_otps):
    register(app, sent_otps)
    c = app.test_client()
    assert staff_login(c, 'admin', *ADMIN).status_code == 200
    assert staff_login(c, 'support', *SUPPORT).status_code == 200
    bad = [staff_login(c, 'support', *ADMIN), staff_login(c, 'admin', *SUPPORT),
           staff_login(c, 'admin', 'asha@example.com', PASSWORD), staff_login(c, 'admin', ADMIN[0], 'Wrong12345')]
    for r in bad:                                       # all identical to a wrong password
        assert r.status_code == 401 and r.json()['response'] == {
            'message': 'Incorrect email or password.', 'code': 'INVALID_CREDENTIALS'}


def test_staff_cannot_sign_in_to_the_customer_app(app):
    c = app.test_client()
    for email, pw in (ADMIN, SUPPORT):
        r = c.post('/v1/authentication/login', json={'email': email, 'password': pw})
        assert r.status_code == 401 and r.json()['response']['code'] == 'INVALID_CREDENTIALS'


def test_staff_session_refresh_and_logout(app):
    c, token = staff_token(app, 'support', SUPPORT)
    s = c.get('/v1/support/auth/session', headers=H).json()['response']
    assert s['has_session'] is True and s['user']['role'] == 'SUPPORT'
    r = c.post('/v1/support/auth/refresh', headers=H)
    assert r.status_code == 200 and r.json()['response']['access_token']
    assert c.post('/v1/admin/auth/refresh', headers=H).json()['response']['code'] == 'NO_SESSION'   # other portal
    assert c.post('/v1/authentication/refresh', headers=H).json()['response']['code'] == 'NO_SESSION'  # customer app
    assert c.post('/v1/support/auth/logout', headers=H).status_code == 200
    assert c.get('/v1/support/overview', headers=auth(token)).json()['response']['code'] == 'SESSION_ENDED'


def test_idle_staff_session_ends(app):
    from portal import db
    from portal.models.user_sessions import UserSessions
    c, token = staff_token(app, 'admin', ADMIN)
    s = UserSessions.query.filter_by(user_id=staff('ADMIN')[0].user_id).one()
    s.last_active_at -= timedelta(minutes=31)
    db.session.commit()
    r = c.get('/v1/admin/overview', headers=auth(token))
    assert r.status_code == 401 and r.json()['response']['code'] == 'SESSION_ENDED'


# ── Role-based access control ───────────────────────────────────────────────

def test_rbac_matrix(app, sent_otps):
    cu, user_token = onboarded(app, sent_otps)
    _, admin_token = staff_token(app, 'admin', ADMIN)
    _, support_token = staff_token(app, 'support', SUPPORT)
    c = app.test_client()

    def code(path, token, method='get'):
        r = getattr(c, method)(path, headers=auth(token) if token else {})
        return r.status_code

    # Admin APIs: admin only
    assert code('/v1/admin/overview', admin_token) == 200
    assert code('/v1/admin/overview', support_token) == 403
    assert code('/v1/admin/overview', user_token) == 403
    assert code('/v1/admin/overview', None) == 401
    assert code('/v1/admin/audit-logs', support_token) == 403
    # Support APIs: support only
    assert code('/v1/support/overview', support_token) == 200
    assert code('/v1/support/overview', admin_token) == 403
    assert code('/v1/support/overview', user_token) == 403
    # Customer APIs: customers only
    for path in ('/v1/cards', '/v1/authentication/me', '/v1/bills/payments', '/v1/onboarding/status'):
        assert code(path, user_token) == 200
        assert code(path, admin_token) == 403
        assert code(path, support_token) == 403


def test_support_is_read_only_and_admin_can_suspend(app, sent_otps):
    cu, user_token = onboarded(app, sent_otps)
    _, admin_token = staff_token(app, 'admin', ADMIN)
    _, support_token = staff_token(app, 'support', SUPPORT)
    c = app.test_client()

    found = c.get('/v1/support/users?q=asha', headers=auth(support_token)).json()['response']
    assert found['total'] == 1 and found['users'][0]['email'] == 'asha@example.com'
    uid = found['users'][0]['user_id']
    detail = c.get(f'/v1/support/users/{uid}', headers=auth(support_token)).json()['response']['user']
    assert detail['cards'][0]['masked_number'] == '•••• 4321' and detail['has_mpin'] is True
    assert c.patch(f'/v1/admin/users/{uid}/status', json={'status': 'SUSPENDED'},
                   headers=auth(support_token)).status_code == 403

    r = c.patch(f'/v1/admin/users/{uid}/status', json={'status': 'SUSPENDED'}, headers=auth(admin_token))
    assert r.status_code == 200 and r.json()['response']['user']['status'] == 'SUSPENDED'
    assert cu.get('/v1/cards', headers=auth(user_token)).status_code == 401           # signed out everywhere
    r = app.test_client().post('/v1/authentication/login', json={'email': 'asha@example.com', 'password': PASSWORD})
    assert r.status_code == 403 and r.json()['response']['code'] == 'ACCOUNT_INACTIVE'
    c.patch(f'/v1/admin/users/{uid}/status', json={'status': 'ACTIVE'}, headers=auth(admin_token))
    r = app.test_client().post('/v1/authentication/login', json={'email': 'asha@example.com', 'password': PASSWORD})
    assert r.status_code == 200

    logs = c.get('/v1/admin/audit-logs?action=ADMIN_USER_STATUS', headers=auth(admin_token)).json()['response']
    assert logs['total'] == 2 and logs['logs'][0]['actor_role'] == 'ADMIN'


def test_staff_accounts_are_not_listed_or_managed_as_customers(app, sent_otps):
    register(app, sent_otps)
    _, admin_token = staff_token(app, 'admin', ADMIN)
    c = app.test_client()
    listed = c.get('/v1/admin/users', headers=auth(admin_token)).json()['response']
    assert [u['email'] for u in listed['users']] == ['asha@example.com']
    support_id = staff('SUPPORT')[0].public_id
    r = c.patch(f'/v1/admin/users/{support_id}/status', json={'status': 'SUSPENDED'}, headers=auth(admin_token))
    assert r.status_code == 404
    overview = c.get('/v1/admin/overview', headers=auth(admin_token)).json()['response']
    assert overview['customers']['total'] == 1
