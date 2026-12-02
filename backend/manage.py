"""
Management commands (replace the old `flask ...` CLI).

    python manage.py db upgrade                  # create / update the schema (Alembic)
    python manage.py db migrate -m "message"     # autogenerate a migration from the models
    python manage.py db current                  # show the applied revision
    python manage.py seed                        # sync the card / loan provider master data
    python manage.py set-password --email you@example.com
    python manage.py seed-demo [--mobile +91…] [--clear]     # DEV only
"""

import os

import click

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _init():
    from portal import db
    from portal.settings import config, validate_config
    validate_config(config)
    db.init_engine(config)
    return db, config


def _alembic_config():
    from alembic.config import Config
    return Config(os.path.join(BASE_DIR, 'alembic.ini'))


@click.group()
def cli():
    """LendEase backend management."""


# ── Database schema ─────────────────────────────────────────────────────────

@cli.group('db')
def db_group():
    """Database schema (Alembic)."""


@db_group.command('upgrade')
@click.argument('revision', default='head')
def db_upgrade(revision):
    """Bring the schema up to REVISION (default: head).

    The migrations in migrations/versions start from an existing base schema, so an empty
    database is created from the models and stamped at head instead of replaying them."""
    from alembic import command
    from sqlalchemy import inspect

    db, _ = _init()
    cfg = _alembic_config()
    tables = set(inspect(db.engine).get_table_names()) - {'alembic_version'}
    if not tables:
        db.create_all()
        command.stamp(cfg, 'head')
        click.echo(f'Empty database: created {len(db.Base.metadata.tables)} tables and stamped head.')
    else:
        command.upgrade(cfg, revision)
        click.echo('Schema is up to date.')
    from portal.seeders import run_all_seeders
    run_all_seeders()
    db.session.remove()
    click.echo('Master data synced (card / loan providers).')


@db_group.command('migrate')
@click.option('-m', '--message', required=True, help='Revision message.')
def db_migrate(message):
    """Autogenerate a new revision from model changes."""
    from alembic import command
    _init()
    command.revision(_alembic_config(), message=message, autogenerate=True)


@db_group.command('downgrade')
@click.argument('revision', default='-1')
def db_downgrade(revision):
    """Revert to REVISION (default: one step back)."""
    from alembic import command
    _init()
    command.downgrade(_alembic_config(), revision)


@db_group.command('current')
def db_current():
    """Show the revision the database is at."""
    from alembic import command
    _init()
    command.current(_alembic_config(), verbose=True)


# ── Data ────────────────────────────────────────────────────────────────────

@cli.command('seed')
def seed():
    """Sync the card / loan provider master data from portal/seeders."""
    db, _ = _init()
    from portal.seeders import run_all_seeders
    run_all_seeders()
    db.session.remove()
    click.echo('Master data synced.')


@cli.command('set-password')
@click.option('--email', required=True, help='Email address of the customer account.')
@click.password_option(help='New password (prompted, hidden, asked twice when omitted).')
def set_password(email, password):
    """Set or reset a customer's login password (e.g. accounts created before password login)."""
    from werkzeug.security import generate_password_hash
    db, _ = _init()
    from portal.helpers.validators import validate_email, validate_password
    from portal.models.base import utcnow
    from portal.models.users import Users
    email, err = validate_email(email, required=True)
    if err:
        raise click.ClickException(err)
    password, err = validate_password(password)
    if err:
        raise click.ClickException(err)
    user = Users.query.filter_by(email=email).first()
    if user is None:
        raise click.ClickException('No account with that email address.')
    user.password_hash, user.password_set_at = generate_password_hash(password), utcnow()
    db.session.commit()
    click.echo(f'Password set for {user.masked_email}. Sign in with email + password + the emailed code.')


@cli.command('seed-demo')
@click.option('--mobile', help='E.164 mobile of the user to seed (default: most recent user).')
@click.option('--clear', is_flag=True, help='Remove the demo rows only.')
def seed_demo(mobile, clear):
    """DEV only: add demo loans, EMIs, cards and payments for one user."""
    _init()
    from portal.models.users import Users
    from portal.seeders.seed_demo_data import clear_demo_data, seed_demo_data
    if clear:
        user = (Users.query.filter_by(mobile_number=mobile).first() if mobile
                else Users.query.order_by(Users.created_on.desc()).first())
        click.echo(f'Removed: {clear_demo_data(user)}' if user else 'No user found.')
        return
    try:
        click.echo(f'Seeded: {seed_demo_data(mobile)}')
    except RuntimeError as e:
        raise click.ClickException(str(e))


if __name__ == '__main__':
    cli()
