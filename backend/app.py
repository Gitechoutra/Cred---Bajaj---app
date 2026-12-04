"""
Kredo API — FastAPI entry point.

    python app.py                                   # http://127.0.0.1:5050, docs at /v1/doc
    uvicorn app:app --host 127.0.0.1 --port 5050    # same, without auto-reload

On startup pending database migrations are applied (AUTO_MIGRATE, on outside PROD) and the master
data is synced — so after `git pull`, restarting is enough for schema changes.
"""

import os

import sys

if not os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')) and not os.getenv('DATABASE_URL'):
    sys.exit('backend/.env not found. Run:  python manage.py init-env   (or ./setup.ps1 / ./setup.sh from the repo root)')

from portal import create_app  # noqa: E402
from portal.settings import config  # noqa: E402

try:
    app = create_app()
except RuntimeError as e:                        # missing / unsafe settings
    sys.exit(f'{e}\nFix backend/.env - missing secrets can be generated with:  python manage.py init-env')


if __name__ == '__main__':
    import uvicorn

    here = os.path.dirname(os.path.abspath(__file__))
    debug = bool(config['DEBUG'])
    uvicorn.run(
        'app:app', host=os.getenv('HOST', '127.0.0.1'), port=int(os.getenv('PORT', 5050)),
        reload=debug, reload_dirs=[here] if debug else None,
        # Reload on .env edits too (keys, feature flags) — not only on .py files.
        reload_includes=['*.py', '.env'] if debug else None,
    )
