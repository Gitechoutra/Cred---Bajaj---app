import logging

from fastapi import APIRouter

router = APIRouter(prefix='/bills', tags=['bills & payments'])

logger = logging.getLogger('lendease.bills')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
