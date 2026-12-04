"""Alembic environment for Kredo — do NOT replace this file (e.g. with `alembic init`).

The database URL comes from the app config (DATABASE_URL in backend/.env) — alembic.ini deliberately
has no sqlalchemy.url. The target metadata is portal.database.Base.metadata with every model registered.
Use manage.py (see migrations/README.md):

    python manage.py db upgrade                  # create / update the schema (run after every git pull)
    python manage.py db migrate -m "message"     # autogenerate a revision after YOU changed a model
"""

import logging
import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from portal.settings import config as app_config  # noqa: E402
from portal.database import Base  # noqa: E402
import portal.models  # noqa: E402,F401  (register every table)

config = context.config
if config.config_file_name is not None:
    # Keep the app's loggers working when migrations run inside the API process (AUTO_MIGRATE).
    fileConfig(config.config_file_name, disable_existing_loggers=False)
logger = logging.getLogger('alembic.env')

if not app_config.get('SQLALCHEMY_DATABASE_URI'):
    raise SystemExit('DATABASE_URL is not set. Create backend/.env first:  python manage.py init-env  '
                     '(then set the MySQL password in DATABASE_URL).')
config.set_main_option('sqlalchemy.url', app_config['SQLALCHEMY_DATABASE_URI'].replace('%', '%%'))
target_metadata = Base.metadata


def run_migrations_offline():
    context.configure(url=config.get_main_option('sqlalchemy.url'), target_metadata=target_metadata,
                      literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    def process_revision_directives(ctx, revision, directives):
        # Do not write an empty revision when autogenerate finds no change.
        if getattr(config.cmd_opts, 'autogenerate', False) and directives[0].upgrade_ops.is_empty():
            directives[:] = []
            logger.info('No changes in schema detected.')

    connectable = engine_from_config(config.get_section(config.config_ini_section, {}),
                                     prefix='sqlalchemy.', poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True,
                          process_revision_directives=process_revision_directives)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
