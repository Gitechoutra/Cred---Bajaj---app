import logging

from fastapi import APIRouter

router = APIRouter(prefix='/payments', tags=['payments'])

logger = logging.getLogger('lendease.payments')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
