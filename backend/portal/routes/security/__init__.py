import logging

from fastapi import APIRouter

router = APIRouter(prefix='/security', tags=['security'])

logger = logging.getLogger('lendease.security')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
