import logging

from fastapi import APIRouter

router = APIRouter(prefix='/autopay', tags=['autopay'])

logger = logging.getLogger('lendease.autopay')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
