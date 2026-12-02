"""Master data: lenders whose loans users can link.

No lender is listed at the moment. A lender is verified either with an OTP to the
user's verified mobile number (MOBILE_OTP) or, with an authorised API, through
LENDER_API plus an adapter (see providers/loan_data/README.md)."""

from portal import db
from portal.models.loan_providers import LoanProviders

LOAN_PROVIDERS = []


def seed_loan_providers():
    """Idempotent: inserts missing lenders, keeps existing rows in sync with this file and
    deactivates lenders that are no longer listed."""
    added = 0
    codes = {row['code'] for row in LOAN_PROVIDERS}
    for row in LOAN_PROVIDERS:
        p = LoanProviders.query.filter_by(code=row['code']).first()
        if p is None:
            db.session.add(LoanProviders(is_active=True, **row))
            added += 1
        else:
            for k, v in row.items():
                setattr(p, k, v)
    for p in LoanProviders.query.filter(LoanProviders.is_active.is_(True)).all():
        if p.code not in codes:
            p.is_active = False
    db.session.commit()
    return added
