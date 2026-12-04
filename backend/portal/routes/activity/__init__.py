import logging

from fastapi import APIRouter

router = APIRouter(prefix='/activity', tags=['activity'])

logger = logging.getLogger('lendease.activity')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
