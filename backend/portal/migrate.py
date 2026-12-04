"""
Database creation and schema migration — one implementation used by `python manage.py db upgrade`,
by the API at start-up (AUTO_MIGRATE) and by `python manage.py doctor`.

    ensure_database()     create the MySQL database named in DATABASE_URL if it does not exist
    schema_status()       which revision the database is at vs. the latest in migrations/versions
    upgrade_database()    bring the schema to the latest revision, then sync master data

An empty database is created from the models and stamped at the latest revision (the first
migration in migrations/versions assumes an existing base schema); otherwise the pending
migrations are applied in order. Never edit or delete files in migrations/versions, never run
`alembic init`, and never create an "initial migration" — see migrations/README.md.
"""

import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from portal import db
from portal.settings import config

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def alembic_config():
    from alembic.config import Config
    cfg = Config(os.path.join(BASE_DIR, 'alembic.ini'))
    cfg.set_main_option('script_location', os.path.join(BASE_DIR, 'migrations'))
    return cfg


def ensure_database(url=None):
    """Create the MySQL database if it is missing (utf8mb4). Returns True when it was created.
    Other databases (e.g. SQLite) are created by the driver on first use."""
    u = make_url(url or config['SQLALCHEMY_DATABASE_URI'])
    if not u.drivername.startswith('mysql') or not u.database:
        return False
    # Connect to the server without selecting a database. (URL.set(database=None) means "unchanged" in
    # SQLAlchemy 2.x, so clear the field on the NamedTuple directly.)
    server = create_engine(u._replace(database=None), pool_pre_ping=True)
    try:
        with server.connect() as conn:
            exists = conn.execute(text('SELECT 1 FROM information_schema.schemata WHERE schema_name = :n'),
                                  {'n': u.database}).first()
            if exists:
                return False
            name = u.database.replace('`', '``')
            conn.execute(text(f'CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci'))
            conn.commit()
            return True
    finally:
        server.dispose()


def schema_status():
    """{'current': [...], 'head': [...], 'empty': bool, 'pending': bool}."""
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    heads = list(ScriptDirectory.from_config(alembic_config()).get_heads())
    with db.engine.connect() as conn:
        tables = set(inspect(conn).get_table_names()) - {'alembic_version'}
        current = list(MigrationContext.configure(conn).get_current_heads())
    return {'current': current, 'head': heads, 'empty': not tables, 'pending': set(current) != set(heads)}


def upgrade_database(revision='head', log=print, seed=True):
    """Create the database if needed, bring the schema up to date, sync master data.
    Returns a short description of what was done."""
    from alembic import command
    if ensure_database():
        log(f"Created database '{make_url(config['SQLALCHEMY_DATABASE_URI']).database}'.")
    st = schema_status()
    cfg = alembic_config()
    if st['empty']:
        db.create_all()
        command.stamp(cfg, 'head')
        done = f'Empty database: created {len(db.Base.metadata.tables)} tables at the latest schema.'
    elif not st['current']:
        # Tables exist but Alembic never recorded a revision (e.g. created by AUTO_CREATE_TABLES):
        # applying migrations from the start would fail on existing tables.
        raise RuntimeError('The database has tables but no migration record (alembic_version). '
                           'If it was created by this app at the latest version, run '
                           '"python manage.py db stamp-head"; otherwise use a new empty database.')
    elif st['pending'] or revision != 'head':
        command.upgrade(cfg, revision)
        done = f"Schema upgraded from {', '.join(st['current'])} to {', '.join(schema_status()['current'])}."
    else:
        done = 'Schema is up to date.'
    log(done)
    if seed:
        from portal.seeders import run_all_seeders
        run_all_seeders()
        log('Master data synced (card / loan providers, bill catalogue, staff accounts).')
    db.session.remove()
    return done
