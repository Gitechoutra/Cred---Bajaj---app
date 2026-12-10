"""Master data for Bills & Payments: `bill_categories` and `billers`, synced from
portal/helpers/bill_catalogue.py. Idempotent: missing rows are inserted, existing rows are
updated; rows no longer in the catalogue are deactivated (never deleted — payments refer to them).
provider_biller_id is never overwritten here (it is mapped per bill-payment provider)."""

from portal import db
from portal.helpers.bill_catalogue import CATEGORIES, biller_rows
from portal.models.bill_pay import BillCategories, Billers


def switched_off():
    """Bill types and billers an Admin turned off (they stay off when the catalogue is synced again)."""
    from portal.models.platform import PlatformSettings
    row = db.session.get(PlatformSettings, 'catalogue_off')
    v = row.value if row and isinstance(row.value, dict) else {}
    return set(v.get('categories') or []), set(v.get('billers') or [])


def set_switch(kind, code, on):
    """Remember an Admin's on / off choice. `kind`: categories | billers. The caller commits."""
    from portal.models.platform import PlatformSettings
    cats, billers = switched_off()
    chosen = cats if kind == 'categories' else billers
    chosen.discard(code) if on else chosen.add(code)
    row = db.session.get(PlatformSettings, 'catalogue_off') or PlatformSettings(key='catalogue_off')
    row.value = {'categories': sorted(cats), 'billers': sorted(billers)}
    db.session.add(row)


def seed_bill_catalogue():
    added = 0
    off_cats, off_billers = switched_off()
    cats = {c.code: c for c in BillCategories.query.all()}
    for c in CATEGORIES:
        row = cats.get(c['code'])
        if row is None:
            row = BillCategories(code=c['code'])
            db.session.add(row)
            added += 1
        row.group_code, row.name, row.emoji, row.flow = c['group'], c['name'], c['emoji'], c['flow']
        row.sort_order, row.is_active = c['sort'], c['code'] not in off_cats
    known = {c['code'] for c in CATEGORIES}
    for code, row in cats.items():
        if code not in known:
            row.is_active = False

    billers = {b.code: b for b in Billers.query.all()}
    seen = set()
    for cat, code, name, state, label, pattern, hint, sort in biller_rows():
        seen.add(code)
        row = billers.get(code)
        if row is None:
            row = Billers(code=code)
            db.session.add(row)
            added += 1
        row.category_code, row.name, row.state = cat, name, state
        row.account_label, row.account_pattern, row.account_hint = label, pattern, hint
        row.sort_order, row.is_active = sort, code not in off_billers
    for code, row in billers.items():
        if code not in seen:
            row.is_active = False
    db.session.commit()
    return added
