"""
portal/settings.py
==================
Runtime configuration shared by the whole backend.

`config` is a plain dict built from the class selected by APP_ENV (DEV | TEST | PROD) in
config/config.py. It is read at call time everywhere, so tests can change a value for the
duration of a test. `app_logger` is the application logger ('lendease').
"""

import logging
import os

from dotenv import load_dotenv

# In development, .env must win over values inherited from the reloader's parent process.
# In PROD the real environment / secret manager stays authoritative.
load_dotenv(override=os.environ.get('APP_ENV', '').upper() not in ('PROD', 'TEST'))

from config.config import load_config, validate_config  # noqa: E402

config = load_config()
app_logger = logging.getLogger('lendease')


def reload_config(name=None):
    """Replace the settings in place (same dict object, so every importer sees the change)."""
    config.clear()
    config.update(load_config(name))
    return config


__all__ = ['config', 'app_logger', 'reload_config', 'validate_config']
