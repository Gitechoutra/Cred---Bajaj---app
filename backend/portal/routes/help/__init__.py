import logging

from fastapi import APIRouter

router = APIRouter(prefix='/help', tags=['help & support'])

logger = logging.getLogger('lendease.help')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
