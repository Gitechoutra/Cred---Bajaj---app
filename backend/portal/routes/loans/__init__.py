import logging

from fastapi import APIRouter

router = APIRouter(prefix='/loans', tags=['loans'])

logger = logging.getLogger('lendease.loans')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
