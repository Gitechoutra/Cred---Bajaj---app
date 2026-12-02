"""Staff portals: Admin and Support.

    /v1/admin/auth/*     Admin sign-in, session, refresh, logout   (cookie le_admin_refresh)
    /v1/admin/*          Admin APIs   — ADMIN accounts only
    /v1/support/auth/*   Support sign-in, session, refresh, logout (cookie le_support_refresh)
    /v1/support/*        Support APIs — SUPPORT accounts only

The accounts come from .env (portal/seeders/seed_staff_accounts.py). Customers keep using
/v1/authentication; the three sign-in flows and their tokens never work for one another.
"""

import logging

logger = logging.getLogger('lendease.staff')

from .auth_routes import make_auth_router  # noqa: E402
from .admin_routes import router as admin_router  # noqa: E402
from .support_routes import router as support_router  # noqa: E402
from portal.models.users import UserRole  # noqa: E402

routers = [make_auth_router(UserRole.ADMIN), admin_router, make_auth_router(UserRole.SUPPORT), support_router]
