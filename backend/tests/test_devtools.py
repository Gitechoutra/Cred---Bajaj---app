"""`python manage.py init-env` (devtools.init_env): create backend/.env on a fresh clone, and complete it
after a pull without ever changing values the developer set."""

import pytest

import devtools

EXAMPLE = """# comment
APP_ENV=DEV                      # DEV | PROD
APP_SECRET_KEY=change-me         # generate
JWT_SECRET_KEY=change-me-min-32-chars
DATA_ENCRYPTION_KEY=
MPIN_PEPPER=
DATABASE_URL=mysql+pymysql://root:YOUR_MYSQL_PASSWORD@localhost:3306/Money
SMTP_USER=
"""


@pytest.fixture
def paths(tmp_path, monkeypatch):
    example, env = tmp_path / '.env.example', tmp_path / '.env'
    example.write_text(EXAMPLE, encoding='utf-8')
    monkeypatch.setattr(devtools, 'EXAMPLE', str(example))
    monkeypatch.setattr(devtools, 'ENV', str(env))
    return example, env


def _values(path):
    return {k: v for k, (_, v) in devtools.parse(str(path))[0].items()}


def test_fresh_clone_creates_env_with_generated_secrets(paths):
    _, env = paths
    changes = devtools.init_env(mysql_password='p@ss word', echo=lambda *_: None)
    v = _values(env)
    assert 'created backend/.env from .env.example' in changes
    assert len(v['APP_SECRET_KEY']) >= 32 and not v['APP_SECRET_KEY'].startswith('change-me')
    assert len(v['JWT_SECRET_KEY']) >= 32 and len(v['MPIN_PEPPER']) >= 32 and len(v['DATA_ENCRYPTION_KEY']) == 44
    assert v['DATABASE_URL'] == 'mysql+pymysql://root:p%40ss%20word@localhost:3306/Money'   # URL-encoded
    assert v['APP_ENV'] == 'DEV' and v['SMTP_USER'] == ''


def test_after_a_pull_new_settings_are_added_and_nothing_is_changed(paths):
    example, env = paths
    env.write_text('APP_ENV=DEV\nAPP_SECRET_KEY=mine-already-set-0123456789012345\nDATABASE_URL=mysql+pymysql://root:x@h/db\n'
                   'SMTP_USER=me@example.com\nJWT_SECRET_KEY=j' + 'x' * 40 + '\nDATA_ENCRYPTION_KEY=k\nMPIN_PEPPER=p' + 'y' * 40 + '\n',
                   encoding='utf-8')
    example.write_text(EXAMPLE + 'REMINDERS_ENABLED=true          # new in a later version\nREMINDER_HOUR_IST=9\n', encoding='utf-8')
    changes = devtools.init_env(echo=lambda *_: None)
    v = _values(env)
    assert changes == ['added new settings: REMINDERS_ENABLED, REMINDER_HOUR_IST']
    assert v['REMINDERS_ENABLED'] == 'true' and v['REMINDER_HOUR_IST'] == '9'
    assert v['APP_SECRET_KEY'] == 'mine-already-set-0123456789012345'          # untouched
    assert v['SMTP_USER'] == 'me@example.com' and v['DATABASE_URL'] == 'mysql+pymysql://root:x@h/db'
    assert devtools.init_env(echo=lambda *_: None) == []                       # idempotent


def test_placeholder_password_is_reported_not_guessed(paths):
    _, env = paths
    said = []
    devtools.init_env(echo=said.append)                                        # no password, no prompt
    assert 'YOUR_MYSQL_PASSWORD' in _values(env)['DATABASE_URL'] and any('MySQL password' in s for s in said)
    devtools.init_env(echo=said.append, prompt=lambda: 'secret')               # asked later
    assert _values(env)['DATABASE_URL'].startswith('mysql+pymysql://root:secret@')


def test_ensure_database_is_a_no_op_for_sqlite():
    from portal.migrate import ensure_database
    assert ensure_database('sqlite:///:memory:') is False


def test_ensure_database_connects_to_the_server_not_the_missing_database(monkeypatch):
    """A fresh clone has no database yet: the CREATE DATABASE connection must not select it."""
    import portal.migrate as m
    seen = {}

    def fake_engine(url, **_):
        seen['url'] = url
        raise RuntimeError('stop')                                  # no real server needed
    monkeypatch.setattr(m, 'create_engine', fake_engine)
    with pytest.raises(RuntimeError):
        m.ensure_database('mysql+pymysql://root:pw@localhost:3306/brand_new_db')
    assert seen['url'].database is None and seen['url'].host == 'localhost'


def test_frontend_needs_install_only_when_packages_are_missing_or_changed(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(devtools, 'FRONTEND', str(tmp_path))
    lock = {'packages': {'': {}, 'node_modules/vite': {'version': '6.4.6'}, 'node_modules/opt': {'version': '1', 'optional': True}}}
    (tmp_path / 'package-lock.json').write_text(json.dumps(lock), encoding='utf-8')
    assert devtools.frontend_needs_install()                                  # fresh clone: no node_modules
    (tmp_path / 'node_modules').mkdir()
    stamp = tmp_path / 'node_modules' / '.package-lock.json'
    stamp.write_text(json.dumps({'packages': {'node_modules/vite': {'version': '6.4.6'}}}), encoding='utf-8')
    assert not devtools.frontend_needs_install()                              # up to date (optional pkg ignored)
    lock['packages']['node_modules/vite']['version'] = '6.5.0'                # a pull bumped a package
    (tmp_path / 'package-lock.json').write_text(json.dumps(lock), encoding='utf-8')
    assert devtools.frontend_needs_install()
