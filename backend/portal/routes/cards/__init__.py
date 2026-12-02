import logging

from fastapi import APIRouter

router = APIRouter(prefix='/cards', tags=['cards'])

logger = logging.getLogger('lendease.cards')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
