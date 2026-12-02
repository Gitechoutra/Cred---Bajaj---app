import logging

from fastapi import APIRouter

router = APIRouter(prefix='/onboarding', tags=['onboarding'])

logger = logging.getLogger('lendease.onboarding')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
