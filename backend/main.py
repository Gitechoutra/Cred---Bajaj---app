"""
LendEase API — FastAPI entry point.

    python main.py                                   # http://127.0.0.1:5050, docs at /v1/doc
    uvicorn main:app --host 127.0.0.1 --port 5050    # same, without auto-reload

On startup the card / loan provider master data is synced (when the tables exist).
"""

import os

from portal import create_app
from portal.settings import config

app = create_app()


if __name__ == '__main__':
    import uvicorn

    here = os.path.dirname(os.path.abspath(__file__))
    debug = bool(config['DEBUG'])
    uvicorn.run(
        'main:app', host=os.getenv('HOST', '127.0.0.1'), port=int(os.getenv('PORT', 5050)),
        reload=debug, reload_dirs=[here] if debug else None,
        # Reload on .env edits too (keys, feature flags) — not only on .py files.
        reload_includes=['*.py', '.env'] if debug else None,
    )
