import logging

from fastapi import APIRouter

router = APIRouter(prefix='/card-transfers', tags=['credit card to bank transfers'])

logger = logging.getLogger('lendease.card_transfers')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
