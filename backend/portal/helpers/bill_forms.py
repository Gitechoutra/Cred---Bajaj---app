"""Server-side validation of each bill category's form (fields in helpers/bill_catalogue.py)."""

import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from portal.helpers.emi import add_months, today_ist
from portal.helpers.bill_catalogue import CATEGORY_BY_CODE, VEHICLE_RE

MOBILE_RE = re.compile(r'[6-9]\d{9}')
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}")
UPI_RE = re.compile(r'[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9]{1,63}')
IFSC_RE = re.compile(r'[A-Z]{4}0[A-Z0-9]{6}')
PAN_RE = re.compile(r'[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]')
NAME_RE = re.compile(r"[A-Za-z][A-Za-z .'-]{1,79}")
TEXT_RE = re.compile(r"[\w .,&'()/#:+-]{2,200}", re.UNICODE)
REF_RE = re.compile(r'[A-Za-z0-9/-]{2,30}')

MESSAGES = {
    'mobile': 'Enter a valid 10-digit mobile number.',
    'email': 'Enter a valid email address.',
    'upi': 'Enter a valid UPI ID (like name@bank).',
    'bank_account': 'Enter a valid bank account number (9 to 18 digits).',
    'ifsc': 'Enter a valid 11-character IFSC (like HDFC0001234).',
    'pan': 'Enter a valid PAN (like ABCPE1234F).',
    'vehicle': 'Enter a valid vehicle number (like MH12AB1234).',
    'digits4': 'Enter exactly 4 digits.',
    'name': 'Enter a valid name.',
    'text': 'Use letters, numbers and basic punctuation only.',
    'ref': 'Use letters, numbers, / and - only.',
    'day': 'Choose a day between 1 and 28.',
    'date': 'Choose a date within the next 2 years.',
}


def clean(v):
    return re.sub(r'\s+', ' ', v).strip() if isinstance(v, str) else ('' if v is None else str(v).strip())


def compact(v):
    return re.sub(r'[\s-]', '', clean(v)).upper()


def _check(field, raw, biller):
    """(value, error) for one field."""
    t = field['type']
    v = clean(raw)
    if t == 'mobile':
        v = re.sub(r'\D', '', v)[-10:] if v else ''
        return v, None if MOBILE_RE.fullmatch(v) else MESSAGES['mobile']
    if t == 'email':
        return v.lower(), None if EMAIL_RE.fullmatch(v) and len(v) <= 254 else MESSAGES['email']
    if t == 'upi':
        return v.lower(), None if UPI_RE.fullmatch(v) else MESSAGES['upi']
    if t == 'bank_account':
        v = re.sub(r'\s', '', v)
        return v, None if re.fullmatch(r'\d{9,18}', v) else MESSAGES['bank_account']
    if t in ('ifsc', 'pan', 'vehicle'):
        v = compact(v)
        rx = {'ifsc': IFSC_RE, 'pan': PAN_RE, 'vehicle': re.compile(VEHICLE_RE)}[t]
        return v, None if rx.fullmatch(v) else MESSAGES[t]
    if t == 'digits4':
        return v, None if re.fullmatch(r'\d{4}', v) else MESSAGES['digits4']
    if t == 'name':
        return v, None if NAME_RE.fullmatch(v) else MESSAGES['name']
    if t == 'text':
        n = field.get('max_len', 200)
        return v, None if TEXT_RE.fullmatch(v) and len(v) <= n else (
            f'Keep it under {n} characters.' if len(v) > n else MESSAGES['text'])
    if t == 'ref':
        v = compact(v)
        return v, None if REF_RE.fullmatch(v) else MESSAGES['ref']
    if t == 'select':
        allowed = [o[0] for o in field['options']]
        return v, None if v in allowed else f"Choose the {field['label'].lower()}."
    if t == 'day':
        try:
            d = int(v)
        except ValueError:
            return v, MESSAGES['day']
        return d, None if 1 <= d <= 28 else MESSAGES['day']
    if t == 'date':
        try:
            d = date.fromisoformat(v[:10])
        except ValueError:
            return v, MESSAGES['date']
        today = today_ist()
        return d.isoformat(), None if today - timedelta(days=31) <= d <= today + timedelta(days=731) else MESSAGES['date']
    if t == 'account':
        v = compact(v)
        pattern = (biller.account_pattern if biller else None) or r'[A-Za-z0-9/-]{4,25}'
        label = (biller.account_label if biller else None) or field['label']
        ok = re.fullmatch(pattern, v, re.IGNORECASE) and len(v) <= 40
        return v, None if ok else f'Enter a valid {label.lower()}.' + (f' ({biller.account_hint})' if biller and biller.account_hint else '')
    if t == 'state':
        return v, None if 1 < len(v) <= 60 else 'Choose your state.'
    return v, None


def validate_details(category_code, raw, biller, amount=None):
    """Validate a category's form. Returns (details dict, errors dict). `biller` is the chosen
    Billers row (or None for categories without one)."""
    cat = CATEGORY_BY_CODE[category_code]
    raw = raw if isinstance(raw, dict) else {}
    details, errors = {}, {}
    for f in cat['fields']:
        k = f['key']
        if f['type'] == 'biller':
            continue                                   # validated by the caller
        v = raw.get(k)
        required = f.get('required') or (f.get('required_if') and clean(raw.get(f['required_if'][0])) == f['required_if'][1]) \
            or (f.get('required_over') and amount is not None and amount > Decimal(f['required_over']))
        if v in (None, '') or clean(v) == '':
            if required:
                errors[k] = f"Enter the {f['label'][0].lower() + f['label'][1:]}." if f['type'] not in ('select', 'state') \
                    else f"Choose the {f['label'].lower()}."
            continue
        if f.get('required_if') and clean(raw.get(f['required_if'][0])) != f['required_if'][1]:
            continue                                   # e.g. a UPI ID when paying to a bank account
        val, err = _check(f, v, biller)
        if err:
            errors[k] = err
        else:
            details[k] = val
    if category_code == 'ELECTRICITY' and biller and details.get('state') and biller.state != details['state']:
        errors['biller'] = 'Choose an electricity board in your state.'
    return details, errors


def upgrade_details(category_code, details):
    """Stored details from before a form changed, in today's shape. E-Challan used one 'account' field
    (vehicle or challan number); it now has a required vehicle_number and an optional challan_number."""
    if category_code == 'ECHALLAN' and isinstance(details, dict) and 'account' in details             and 'vehicle_number' not in details:
        details = dict(details)
        v = compact(details.pop('account'))
        details['vehicle_number' if re.fullmatch(VEHICLE_RE, v) else 'challan_number'] = v
    return details


def account_of(category_code, details):
    """The identifying value (for the blind index) and a masked label for display."""
    cat = CATEGORY_BY_CODE[category_code]
    key = cat['account_key']
    if key == 'payee':
        value = details.get('payee_upi') or f"{details.get('payee_account', '')}/{details.get('payee_ifsc', '')}"
        upi = details.get('payee_upi')
        shown = f"UPI {mask_handle(upi)}" if upi else f"A/c ••{details.get('payee_account', '')[-4:]}"
        if category_code == 'MAINTENANCE':            # one society account is paid for many flats
            return f"{value}/{details.get('flat_number', '')}", f"{details.get('society_name', 'Society')} · {shown}"
        return value, f"{details.get('landlord_name', 'Landlord')} · {shown}"
    value = str(details.get(key) or '')
    if key in ('apple_id',) or '@' in value:
        name, _, dom = value.partition('@')
        return value, f'{name[:2]}•••@{dom}'
    if key == 'vehicle_number':
        return value, value                                   # a number plate is not secret
    if key == 'student_id':
        return value, f"{details.get('student_name', '')} · ID ••{value[-4:]}".strip(' ·')
    return value, f'••{value[-4:]}' if len(value) > 4 else value


def mask_handle(v):
    """rk.kumar@okhdfc → rk•••@okhdfc (UPI IDs and emails in lists)."""
    name, _, dom = str(v or '').partition('@')
    return f'{name[:2]}•••@{dom}' if dom else f'{name[:2]}•••'


def parse_amount(v):
    try:
        d = Decimal(str(v).replace(',', '').strip())
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite() or d != d.quantize(Decimal('0.01')):
        return None
    return d


def next_cycle(d: date, frequency: str):
    months = {'MONTHLY': 1, 'QUARTERLY': 3, 'HALF_YEARLY': 6, 'YEARLY': 12}.get(frequency or 'MONTHLY', 1)
    return add_months(d, months)


def next_due_from_day(day: int, today: date = None):
    """The next date (today or later) falling on `day` of the month."""
    today = today or today_ist()
    d = date(today.year, today.month, day)
    return d if d >= today else add_months(d, 1)
