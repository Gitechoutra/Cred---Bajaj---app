"""
Management commands (replace the old `flask ...` CLI).

    python manage.py init-env                    # create / complete backend/.env (secrets generated)
    python manage.py doctor                      # check Python, packages, .env, database, migrations, frontend
    python manage.py db upgrade                  # create the database if needed and update the schema (Alembic)
    python manage.py db migrate -m "message"     # autogenerate a migration from the models
    python manage.py db current                  # show the applied revision
    python manage.py seed                        # sync the card provider master data
    python manage.py set-password --email you@example.com
    python manage.py seed-demo [--mobile +91…] [--clear]     # DEV only
    python manage.py send-reminders [--dry-run]               # due-date reminder emails (daily)
"""

import os

import click

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _init():
    if not os.path.exists(os.path.join(BASE_DIR, '.env')) and not os.getenv('DATABASE_URL'):
        raise click.ClickException('backend/.env not found. Create it with:  python manage.py init-env')
    from portal import db
    from portal.settings import config, validate_config
    try:
        validate_config(config)
    except RuntimeError as e:
        raise click.ClickException(f'{e}\nFix backend/.env - missing secrets can be generated with:  '
                                   'python manage.py init-env')
    db.init_engine(config)
    return db, config


def _alembic_config():
    from alembic.config import Config
    return Config(os.path.join(BASE_DIR, 'alembic.ini'))


@click.group()
def cli():
    """Kredo backend management."""


# ── Database schema ─────────────────────────────────────────────────────────

@cli.group('db')
def db_group():
    """Database schema (Alembic)."""


@db_group.command('upgrade')
@click.argument('revision', default='head')
def db_upgrade(revision):
    """Create the database if needed and bring the schema up to REVISION (default: latest).
    Safe to run any time — run it after every `git pull`."""
    db, config = _init()
    from portal.migrate import upgrade_database
    try:
        upgrade_database(revision, log=click.echo)
    except RuntimeError as e:
        raise click.ClickException(str(e))
    except Exception as e:                                     # noqa: BLE001
        raise click.ClickException(_db_error(e, config))


@db_group.command('stamp-head')
def db_stamp_head():
    """Mark an existing, fully up-to-date database as being at the latest revision (no changes made).
    Only for a database whose tables were created by this code at its latest version."""
    from alembic import command
    _init()
    from portal.migrate import alembic_config
    command.stamp(alembic_config(), 'head')
    click.echo('Database marked as being at the latest revision.')


def _db_error(e, config):
    """A database error explained in one line."""
    from sqlalchemy.engine import make_url
    msg = str(getattr(e, 'orig', e))
    url = make_url(config['SQLALCHEMY_DATABASE_URI'])
    if 'Access denied' in msg:
        return f"MySQL refused the login for user '{url.username}'. Check the password in DATABASE_URL (backend/.env)."
    if "Can't connect" in msg or 'Connection refused' in msg or '2003' in msg:
        return f'Cannot reach MySQL at {url.host}:{url.port or 3306}. Is the MySQL server running?'
    return f'{e.__class__.__name__}: {msg[:400]}'


@db_group.command('migrate')
@click.option('-m', '--message', required=True, help='Revision message.')
def db_migrate(message):
    """Autogenerate a new revision from model changes."""
    from alembic import command
    _init()
    from portal.migrate import schema_status
    if schema_status()['pending']:
        raise click.ClickException('Your database is behind the code. Run "python manage.py db upgrade" first, '
                                   'then generate the new migration.')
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
    """Sync the card provider master data from portal/seeders."""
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
    click.echo(f'Password set for {user.masked_email}. Sign in with email + password.')


@cli.command('send-test-email')
@click.option('--to', 'to_email', required=True, help='Address that should receive the test email.')
def send_test_email(to_email):
    """Check the SMTP settings in .env and send a real 6-digit verification email."""
    import smtplib
    import ssl
    _init()
    from portal.helpers.email import email_configured, send_signup_code_email
    from portal.settings import config as c

    click.echo(f"EMAIL_PROVIDER = {c.get('EMAIL_PROVIDER') or '(empty)'}")
    if c.get('EMAIL_PROVIDER') != 'smtp':
        raise click.ClickException('EMAIL_PROVIDER is not "smtp" in backend/.env, so no real email is sent '
                                   '(console only shows codes on screen). Set EMAIL_PROVIDER=smtp.')
    missing = [k for k, v in (('SMTP_HOST', c.get('SMTP_HOST')), ('SMTP_USER', c.get('SMTP_USERNAME')),
                              ('SMTP_PASSWORD', c.get('SMTP_PASSWORD')), ('SMTP_FROM_EMAIL', c.get('MAIL_FROM'))) if not v]
    if missing or not email_configured():
        raise click.ClickException(f"Missing in backend/.env: {', '.join(missing)}")
    click.echo(f"SMTP server     = {c['SMTP_HOST']}:{c['SMTP_PORT']} ({'SSL' if int(c['SMTP_PORT']) == 465 else 'STARTTLS' if c['SMTP_USE_TLS'] else 'no TLS'})")
    click.echo(f"SMTP user       = {c['SMTP_USERNAME']}   (password: {len(c['SMTP_PASSWORD'])} characters)")
    click.echo(f"From            = {c.get('SMTP_FROM_NAME')} <{c['MAIL_FROM']}>")

    # 1) Connect and log in, reporting the exact problem (the app itself never shows SMTP errors to users).
    try:
        if int(c['SMTP_PORT']) == 465:
            server = smtplib.SMTP_SSL(c['SMTP_HOST'], c['SMTP_PORT'], timeout=15, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(c['SMTP_HOST'], c['SMTP_PORT'], timeout=15)
            if c['SMTP_USE_TLS']:
                server.starttls(context=ssl.create_default_context())
        server.login(c['SMTP_USERNAME'], c['SMTP_PASSWORD'])
        server.quit()
        click.echo('Login to the SMTP server: OK')
    except smtplib.SMTPAuthenticationError as e:
        raise click.ClickException(
            f'The SMTP server rejected the login ({e.smtp_code}). For Gmail, SMTP_PASSWORD must be a 16-character '
            'App Password (Google Account -> Security -> 2-Step Verification -> App passwords), not your normal '
            'Gmail password, and SMTP_USER must be the full Gmail address.')
    except (smtplib.SMTPException, OSError) as e:
        raise click.ClickException(f'Could not reach the SMTP server: {e.__class__.__name__}: {e}. '
                                   'Check SMTP_HOST / SMTP_PORT and that your network allows outgoing port '
                                   f"{c['SMTP_PORT']}.")

    # 2) Send the real sign-up email (same code path as registration).
    result = send_signup_code_email(to_email, '482913', 'Test')
    if not result.get('success'):
        raise click.ClickException('Login worked but sending failed - check SMTP_FROM_EMAIL is an address this '
                                   'account may send from (for Gmail: the same Gmail address).')
    click.echo(f'Sent a sample verification email (code 482913) to {to_email}. Check the inbox and the spam folder.')


@cli.command('reconcile')
def reconcile_cmd():
    """Check open payments, refunds and transfers with their providers, and the ledger."""
    _init()
    from portal.helpers.reconcile import run
    r = run()
    click.echo(f'checked {r.checked}, updated {r.updated}, errors {r.errors}, to look at: {len(r.mismatches or [])}')


@cli.command('send-reminders')
@click.option('--dry-run', is_flag=True, help='Only count the reminders that would be sent.')
@click.option('--date', 'on_date', help='Pretend today is YYYY-MM-DD (testing).')
def send_reminders(dry_run, on_date):
    """Send today's due-date reminder emails (safe to run more than once a day)."""
    from datetime import date
    db, _ = _init()
    from portal.helpers.reminders import run_reminders
    stats = run_reminders(date.fromisoformat(on_date) if on_date else None, dry_run=dry_run)
    db.session.remove()
    click.echo(f"{'Would send' if dry_run else 'Sent'}: {stats}")


@db_group.command('merge-heads')
@click.option('-m', '--message', default='merge parallel migrations', help='Revision message.')
def db_merge_heads(message):
    """When two people added migrations in parallel (several heads), create the merge migration."""
    from alembic import command
    from alembic.script import ScriptDirectory
    from portal.migrate import alembic_config
    cfg = alembic_config()
    heads = ScriptDirectory.from_config(cfg).get_heads()
    if len(heads) < 2:
        click.echo('Only one head - nothing to merge.')
        return
    command.merge(cfg, 'heads', message=message)
    click.echo(f"Merged {', '.join(heads)}. Commit the new file in migrations/versions, then run: python manage.py db upgrade")


@cli.command('init-env')
@click.option('--mysql-password', default=None, envvar='KREDO_MYSQL_PASSWORD',
              help='MySQL password for DATABASE_URL (or env KREDO_MYSQL_PASSWORD; asked if needed).')
def init_env(mysql_password):
    """Create backend/.env from .env.example — or complete an existing one after a git pull.
    Generates the secrets, adds settings that newer versions introduced, never changes values you set."""
    import sys
    from devtools import init_env as run
    ask = (lambda: click.prompt('MySQL password for DATABASE_URL (leave empty to set it later)', default='',
                                hide_input=True, show_default=False)) if sys.stdin.isatty() else None
    changes = run(mysql_password, echo=click.echo, prompt=ask)
    click.echo('\n'.join(f'  * {c}' for c in changes) if changes else 'backend/.env is already complete.')


@cli.command('doctor')
def doctor():
    """Check everything needed to run Kredo (Python, packages, .env, database, migrations, frontend)."""
    from devtools import doctor as run
    if run(echo=click.echo):
        raise SystemExit(1)


@cli.command('seed-demo')
@click.option('--mobile', help='E.164 mobile of the user to seed (default: most recent user).')
@click.option('--clear', is_flag=True, help='Remove the demo rows only.')
def seed_demo(mobile, clear):
    """DEV only: add demo linked cards for one user."""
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
