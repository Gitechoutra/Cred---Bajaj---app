import logging

from fastapi import APIRouter

router = APIRouter(prefix='/scan', tags=['scan'])

logger = logging.getLogger('lendease.scan')

from . import favourites, routes  # noqa: E402,F401  (registers the path operations on router)
