"""
Kredo backend — FastAPI application factory.

    from portal import create_app
    app = create_app()          # app.py does this; run with `python app.py` or uvicorn app:app
"""

import logging
import os
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import database as db  # noqa: F401  (`from portal import db` → db.session, db.create_all, ...)

API_PREFIX = '/v1'
DESCRIPTION = ('Backend API for Kredo — registration, app security, cards, bill payments and card transfers. '
               'Every response is an envelope: {"bool": true|false, "status": <http code>, "response": {...}}.')

TAGS = [
    {'name': 'authentication', 'description': 'Registration, email + password login with an emailed code, '
                                              'sessions and app unlock'},
    {'name': 'onboarding', 'description': 'Onboarding progress (account → card → security)'},
    {'name': 'security', 'description': 'MPIN, biometric (WebAuthn) enrolment and device sessions'},
    {'name': 'cards', 'description': 'Credit-card linking (OTP to the verified mobile)'},
    {'name': 'payments', 'description': 'Payment gateway webhooks (Razorpay, Cashfree)'},
    {'name': 'scan', 'description': 'Scanned UPI QR hand-offs'},
]


def _init_logger(cfg):
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'logs')
    os.makedirs(log_dir, exist_ok=True)

    logger = logging.getLogger('lendease')
    logger.setLevel(logging.DEBUG if cfg['DEBUG'] else logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
        fh = RotatingFileHandler(os.path.join(log_dir, 'app.log'), maxBytes=10 * 1024 * 1024, backupCount=5,
                                 encoding='utf-8')
        fh.setFormatter(fmt)
        ch = logging.StreamHandler()
        ch.setFormatter(fmt)
        logger.addHandler(fh)
        logger.addHandler(ch)
    return logger


def bootstrap_database(cfg, logger):
    """Schema is owned by Alembic. With AUTO_MIGRATE (default on outside PROD) the API applies any
    pending migrations itself at start-up — so a `git pull` that brings new migrations just works.
    Otherwise (PROD: the Docker entrypoint runs `python manage.py db upgrade` before Uvicorn) a
    database that is behind the code is reported loudly instead of failing later on missing columns.
    Then the master data (card providers, bill catalogue, staff accounts) is synced."""
    from sqlalchemy import inspect

    from portal.migrate import schema_status, upgrade_database

    try:
        if cfg.get('AUTO_MIGRATE'):
            try:
                upgrade_database(log=logger.info)
                return
            except Exception as e:                       # e.g. MySQL down / wrong password
                logger.error(f'Automatic database migration failed: {e.__class__.__name__}: {str(e)[:300]}  '
                             '— fix it and run:  python manage.py db upgrade')
                return
        if os.getenv('AUTO_CREATE_TABLES', 'false').lower() == 'true' and cfg['APP_ENV'] != 'PROD':
            db.create_all()
        if not inspect(db.engine).has_table('card_providers'):
            logger.warning('Tables not found — run:  python manage.py db upgrade')
            return
        st = schema_status()
        if st['pending']:
            logger.error('DATABASE SCHEMA IS OUT OF DATE (database at %s, code expects %s). Requests that use new '
                         'tables or columns will fail. Run:  python manage.py db upgrade',
                         ', '.join(st['current']) or 'none', ', '.join(st['head']))
        from portal.seeders import run_all_seeders
        try:
            run_all_seeders()
            logger.info('All seeders executed successfully.')
        except Exception as e:
            db.session.rollback()
            logger.error(f'Seeder execution failed: {e}')
    except Exception as e:      # DB down / not created yet — the API still starts
        logger.warning(f'Database bootstrap skipped: {e.__class__.__name__}. '
                       'Is MySQL running and does the database exist?')
    finally:
        db.session.remove()


def _register_error_handlers(app, logger):
    from portal.helpers.responses import ApiError, fail

    @app.exception_handler(ApiError)
    async def _api_error(request, exc: ApiError):
        return exc.response

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            return fail('Not found.', 404, code='NOT_FOUND')
        if exc.status_code == 405:
            return fail('Method not allowed.', 405, code='METHOD_NOT_ALLOWED')
        if exc.status_code == 429:
            return fail('Too many requests. Please slow down and try again shortly.', 429, code='RATE_LIMITED')
        return fail(str(exc.detail) if exc.detail else 'Request failed.', exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request, exc: RequestValidationError):
        # Bodies are validated by the routes' own validators; this only catches a body that is
        # not a JSON object or a malformed path parameter.
        if any(e.get('loc', [None])[0] == 'path' for e in exc.errors()):
            return fail('Not found.', 404, code='NOT_FOUND')
        return fail('The request body must be a JSON object.', 400, code='VALIDATION_ERROR')

    @app.exception_handler(Exception)
    async def _server_error(request, exc: Exception):
        # Never leak stack traces, SQL or secrets to the client.
        logger.error('Unhandled server error', exc_info=exc)
        return fail('Something went wrong. Please try again.', 500, code='SERVER_ERROR')


def create_app(config_name=None) -> FastAPI:
    from portal.settings import config, reload_config, validate_config

    if config_name:
        reload_config(config_name)
    validate_config(config)
    logger = _init_logger(config)
    db.init_engine(config)

    import portal.models  # noqa: F401  (register tables)
    from portal.context import RequestContextMiddleware
    from portal.ratelimit import default_rate_limit
    from portal.routes import ROUTERS

    @asynccontextmanager
    async def lifespan(app):
        if not config.get('TESTING'):
            bootstrap_database(config, logger)
            from portal import scheduler
            scheduler.start()                       # daily due-date reminders (REMINDERS_ENABLED)
            scheduler.start_reconcile()             # payments and refunds vs. the providers
            scheduler.start_desk()                  # support desk: SLA breaches, alerts (not when TESTING)
        yield
        if not config.get('TESTING'):
            from portal import scheduler
            scheduler.stop()
            scheduler.stop_desk()
            scheduler.stop_reconcile()
        if db.engine is not None:
            db.engine.dispose()

    docs = bool(config.get('API_DOCS_ENABLED'))
    app = FastAPI(
        title=f"{config['APP_NAME']} API", version='1.0', description=DESCRIPTION, openapi_tags=TAGS,
        docs_url=f'{API_PREFIX}/doc' if docs else None, redoc_url=None,
        swagger_ui_oauth2_redirect_url=f'{API_PREFIX}/doc/oauth2-redirect' if docs else None,
        openapi_url=f'{API_PREFIX}/openapi.json' if docs else None,
        debug=False, lifespan=lifespan, dependencies=[default_rate_limit()],
    )
    for router in ROUTERS:
        app.include_router(router, prefix=API_PREFIX)

    @app.get(f'{API_PREFIX}/health', include_in_schema=False)
    def health():
        """For container / load balancer checks. Never depends on the API docs being enabled."""
        from sqlalchemy import text
        try:
            db.session.execute(text('SELECT 1'))
            return {'status': 'ok'}
        except Exception:
            from fastapi.responses import JSONResponse
            return JSONResponse({'status': 'unavailable'}, status_code=503)

    _register_error_handlers(app, logger)
    app.add_middleware(CORSMiddleware, allow_origins=config['CORS_ORIGINS'], allow_credentials=True,
                       allow_methods=['*'], allow_headers=['*'])
    app.add_middleware(RequestContextMiddleware)        # outermost: DB session scope + security headers

    logger.info(f"{config['APP_NAME']} initialised — environment: {config['APP_ENV']}")
    return app
