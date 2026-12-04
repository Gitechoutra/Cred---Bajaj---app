import logging

from fastapi import APIRouter

router = APIRouter(prefix='/authentication', tags=['authentication'])

logger = logging.getLogger('lendease.authentication')

from . import routes  # noqa: E402,F401  (registers the path operations on router)
from . import account_routes  # noqa: E402,F401  (forgot password, account deletion)
from . import mobile_routes  # noqa: E402,F401  (mobile number verification)
