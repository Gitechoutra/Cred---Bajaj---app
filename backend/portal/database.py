"""
portal/database.py
==================
SQLAlchemy 2.0 engine, declarative Base and the request-scoped session.

`session` is a scoped_session. Inside an HTTP request it is scoped to that request (the
RequestContextMiddleware opens a scope and removes the session when the response is sent),
so helpers can use `db.session` without having a session passed through every call. Outside a
request (CLI commands, startup seeding, tests) it falls back to one session per thread.

Usage everywhere in the app:

    from portal import db
    db.session.add(obj); db.session.commit()
    Users.query.filter_by(...).first()
"""

import itertools
import threading
from contextvars import ContextVar

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, scoped_session, sessionmaker
from sqlalchemy.pool import StaticPool

engine = None

_SessionFactory = sessionmaker(autoflush=True, expire_on_commit=True)
_request_scope: ContextVar = ContextVar('db_request_scope', default=None)
_scope_ids = itertools.count(1)


def _scopefunc():
    scope = _request_scope.get()
    return scope if scope is not None else ('thread', threading.get_ident())


session = scoped_session(_SessionFactory, scopefunc=_scopefunc)


class Base(DeclarativeBase):
    """Declarative base for every model. `Model.query` is the session's legacy Query,
    e.g. Users.query.filter_by(email=...).first()."""
    query = session.query_property()


def init_engine(cfg):
    """Create the engine from config (called once by create_app / CLI)."""
    global engine
    url = cfg['SQLALCHEMY_DATABASE_URI']
    options = dict(cfg.get('SQLALCHEMY_ENGINE_OPTIONS') or {})
    if url.startswith('sqlite') and (':memory:' in url or url in ('sqlite://', 'sqlite:///')):
        # One shared in-memory database for every session and thread (tests).
        options.update(poolclass=StaticPool, connect_args={'check_same_thread': False})
    if engine is not None:
        engine.dispose()
    engine = create_engine(url, echo=cfg.get('SQLALCHEMY_ECHO', False), **options)
    _SessionFactory.configure(bind=engine)
    return engine


def begin_request_scope():
    return _request_scope.set(('request', next(_scope_ids)))


def end_request_scope(token):
    try:
        session.remove()
    finally:
        _request_scope.reset(token)


def create_all():
    import portal.models  # noqa: F401  (registers every table on Base.metadata)
    Base.metadata.create_all(bind=engine)


def drop_all():
    import portal.models  # noqa: F401
    Base.metadata.drop_all(bind=engine)


def paginate(query, page, per_page):
    """Page of a query: (items, total, pages)."""
    total = query.order_by(None).count()
    items = query.limit(per_page).offset((page - 1) * per_page).all()
    pages = (total + per_page - 1) // per_page if total else 0
    return items, total, pages
