"""Starred UPI IDs on Scan & pay: list, star, unstar. A customer only ever sees their own."""

from typing import Any, Optional

from fastapi import Depends

from portal import db
from portal.helpers.auth import Auth, step_required
from portal.helpers.onboarding import STEPS
from portal.helpers.responses import fail, ok, server_error
from portal.helpers.validators import clean_text
from portal.models.base import iso
from portal.models.upi_favourites import UpiFavourites
from portal.ratelimit import rate_limit
from portal.schemas import RequestBody, _f, body_dict

from . import logger, router
from .routes import VPA_RE

LIMIT = 30


class FavouriteIn(RequestBody):
    payee_vpa: Any = _f('UPI ID', 'shop@okaxis')
    payee_name: Any = _f('Name shown for the payee (optional)', 'City Bakery')


def serialize(f):
    return {'id': f.public_id, 'payee_vpa': f.payee_vpa, 'payee_name': f.payee_name, 'created_at': iso(f.created_at)}


@router.get('/favourites', summary='Starred UPI IDs', description='Newest first.')
def list_favourites(auth: Auth = Depends(step_required(*STEPS))):
    rows = UpiFavourites.query.filter_by(user_id=auth.user.user_id).order_by(UpiFavourites.created_at.desc()).limit(LIMIT).all()
    return ok({'favourites': [serialize(f) for f in rows]})


@router.post('/favourites', status_code=201, summary='Star a UPI ID', description='Body: payee_vpa, payee_name. Starring twice is fine.',
             dependencies=[rate_limit('60 per hour')])
def add_favourite(payload: Optional[FavouriteIn] = None, auth: Auth = Depends(step_required(*STEPS))):
    try:
        body = body_dict(payload)
        vpa = str(body.get('payee_vpa') or '').strip()
        if not VPA_RE.match(vpa):
            return fail('Invalid UPI ID.', 400, code='VALIDATION_ERROR')
        uid = auth.user.user_id
        f = UpiFavourites.query.filter_by(user_id=uid, payee_vpa=vpa).first()
        if f:
            return ok({'favourite': serialize(f)})
        if UpiFavourites.query.filter_by(user_id=uid).count() >= LIMIT:
            return fail(f'You can star up to {LIMIT} UPI IDs. Remove one first.', 409, code='LIMIT')
        f = UpiFavourites(user_id=uid, payee_vpa=vpa, payee_name=clean_text(body.get('payee_name'))[:80] or None)
        db.session.add(f)
        db.session.commit()
        return ok({'favourite': serialize(f)}, 201)
    except Exception:
        db.session.rollback()
        return server_error(logger, 'scan/favourites')


@router.delete('/favourites/{favourite_id}', summary='Unstar a UPI ID')
def remove_favourite(favourite_id: str, auth: Auth = Depends(step_required(*STEPS))):
    try:
        f = UpiFavourites.query.filter_by(public_id=favourite_id[:32], user_id=auth.user.user_id).first()
        if not f:
            return fail('Not found.', 404, code='NOT_FOUND')
        db.session.delete(f)
        db.session.commit()
        return ok({'removed': True})
    except Exception:
        db.session.rollback()
        return server_error(logger, 'scan/favourites')
