"""Onboarding progress. Every step's state is computed from server-side facts
(helpers/onboarding.py) — the browser cannot declare a step done."""

from fastapi import Depends

from portal import db
from portal.helpers.audit import audit
from portal.helpers.auth import Auth, auth_required
from portal.helpers.onboarding import mark_complete_if_done, status_for
from portal.helpers.responses import ok, server_error

from . import logger, router


@router.get('/status', summary='Onboarding status',
            description='Step states (DONE | CURRENT | PENDING) for account → card → security, and the next step.')
def onboarding_status(auth: Auth = Depends(auth_required)):
    try:
        user = auth.user
        if mark_complete_if_done(user):
            db.session.commit()
            audit('ONBOARDING_COMPLETED', user.user_id)
        return ok(status_for(user))
    except Exception:
        db.session.rollback()
        return server_error(logger, 'onboarding/status')
