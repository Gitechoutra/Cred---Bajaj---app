import logging

from fastapi import APIRouter

router = APIRouter(prefix='/tracked-loans', tags=['tracked loans'])

logger = logging.getLogger('lendease.tracked')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
