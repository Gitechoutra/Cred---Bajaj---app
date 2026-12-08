"""Per-type rules for tracked loans and EMI purchases: what each product asks for, its typical rates and
limits, eligibility criteria and how its amount is worked out. One source of truth: served to the app
(GET /v1/tracked-loans/products, the app renders each form from it) and enforced when a loan is saved.

Figures are typical Indian market ranges (2026) and RBI rules where they exist; lenders' own offers vary,
so rates outside the typical range are a warning, never an error. Hard limits (amount, tenure) are set wide
enough to cover real sanctioned loans.

funding — how the amount financed is worked out / checked:
  income      the amount is entered; an optional net income gives an eligibility check (FOIR)
  property    the amount is entered; property value → loan-to-value (LTV) check
  down        price − down payment = amount financed (vehicles, gadgets, durables)
  gold        gold weight × purity × rate → value → RBI LTV tiers give the most that can be lent
  securities  portfolio value × LTV for the security type
  moratorium  education: interest during the course + grace period is added to the amount (simple interest)
  business    the amount is entered; turnover / vintage are checked against typical criteria
  plain       just the amount
"""

from decimal import ROUND_HALF_UP, Decimal

D = Decimal
ZERO = D('0')


def _f(key, label, type_, required=False, **kw):
    return {'key': key, 'label': label, 'type': type_, 'required': required, **kw}


PRICE_VEHICLE = _f('price', 'On-road price', 'money', True, placeholder='1,20,000',
                   hint='Ex-showroom + registration + insurance')
DOWN = _f('down_payment', 'Down payment', 'money', False, placeholder='20,000', hint='What you paid upfront')
PRICE_GADGET = _f('price', 'Product price', 'money', True, placeholder='60,000')

RULES = {
    'personal': {
        'name': 'Personal Loan', 'funding': 'income',
        'amount': [5000, 5000000], 'tenure': [3, 96], 'rate': [9.99, 24], 'default_rate': 11.5, 'default_tenure': 36,
        'amount_placeholder': '3,00,000', 'fee': 'Processing fee up to 3% of the loan + GST',
        'fields': [_f('monthly_income', 'Net monthly income', 'money', placeholder='60,000', store=False,
                      hint='Optional — checks how much you can borrow'),
                   _f('existing_emis', 'Other EMIs you pay', 'money', placeholder='0', store=False,
                      hint='Optional — per month')],
        'eligibility': ['Age 21–60 years', 'Salaried or self-employed with a steady income (₹15,000–25,000+ a month)',
                        'Credit score 700+ for the best rates', 'Total EMIs within about 50% of net income (FOIR)'],
        'notes': ['Unsecured: no collateral, so rates are higher than secured loans',
                  'Prepayment charges are usually 2–5% on fixed-rate loans'],
        'foir': 0.5,
    },
    'business': {
        'name': 'Business Loan', 'funding': 'business',
        'amount': [50000, 50000000], 'tenure': [6, 84], 'rate': [12, 30], 'default_rate': 16, 'default_tenure': 36,
        'amount_placeholder': '10,00,000', 'fee': 'Processing fee 1–3% + GST',
        'fields': [_f('annual_turnover', 'Annual turnover', 'money', placeholder='40,00,000', hint='Optional — last financial year'),
                   _f('vintage_years', 'Years in business', 'number', placeholder='3', hint='Optional')],
        'eligibility': ['Business running for at least 2–3 years', 'Annual turnover of ₹10 lakh or more',
                        'ITR / GST returns and bank statements for 1–2 years', 'Credit score 700+'],
        'notes': ['Collateral-free up to about ₹50 lakh; larger amounts may need security',
                  'MSME loans may get a CGTMSE guarantee'],
        'min_turnover': 1000000, 'min_vintage': 2,
    },
    'home': {
        'name': 'Home Loan', 'funding': 'property',
        'amount': [100000, 100000000], 'tenure': [12, 360], 'rate': [7.5, 12], 'default_rate': 8.5, 'default_tenure': 240,
        'tenure_unit': 'years', 'amount_placeholder': '40,00,000', 'fee': 'Processing fee 0.25–1% (often capped) + GST',
        'fields': [_f('property_value', 'Property value', 'money', True, placeholder='50,00,000',
                      hint='Agreement / market value of the home')],
        'eligibility': ['Age 21–65 at loan maturity (70 for some lenders)', 'Stable income; EMIs within 50–60% of income',
                        'Clear property title and approved plans', 'Credit score 750+ for the best rates'],
        'notes': ['RBI loan-to-value cap: 90% up to ₹30 lakh, 80% up to ₹75 lakh, 75% above',
                  'Tax: principal under Sec 80C (up to ₹1.5 lakh) and interest under Sec 24(b) (up to ₹2 lakh, self-occupied) in the old regime',
                  'No prepayment charges on floating-rate home loans (RBI)'],
        'ltv': [[3000000, 0.90], [7500000, 0.80], [None, 0.75]],
    },
    'lap': {
        'name': 'Loan Against Property', 'funding': 'property',
        'amount': [200000, 100000000], 'tenure': [12, 240], 'rate': [9, 15], 'default_rate': 10, 'default_tenure': 120,
        'tenure_unit': 'years', 'amount_placeholder': '25,00,000', 'fee': 'Processing fee 0.5–2% + GST',
        'fields': [_f('property_value', 'Property value', 'money', True, placeholder='60,00,000',
                      hint='Market value of the property you pledge')],
        'eligibility': ['Own a residential or commercial property with a clear title', 'Age 25–70 at maturity',
                        'Proof of income (salaried or business)', 'Credit score 700+'],
        'notes': ['Lenders fund about 50–70% of the property value', 'The property is mortgaged until the loan is repaid'],
        'ltv': [[None, 0.70]],
    },
    'car': {
        'name': 'Car Loan', 'funding': 'down',
        'amount': [50000, 20000000], 'tenure': [12, 96], 'rate': [8.5, 16], 'default_rate': 9.25, 'default_tenure': 60,
        'fee': 'Processing fee 0.5–1% (often capped) + GST',
        'fields': [PRICE_VEHICLE | {'placeholder': '8,50,000'}, DOWN | {'placeholder': '1,50,000'},
                   _f('vehicle_condition', 'Car', 'select', options=[['new', 'New'], ['used', 'Used / pre-owned']])],
        'eligibility': ['Age 21–65', 'Minimum income about ₹2.5–3 lakh a year', 'Credit score 700+',
                        'Used cars: usually up to 7–10 years old at loan end'],
        'notes': ['Lenders fund up to about 90% of the on-road price (up to 100% of ex-showroom for some)',
                  'The car is hypothecated to the lender until the loan is closed'],
        'ltv': [[None, 0.90]],
    },
    'two_wheeler': {
        'name': 'Two-Wheeler Loan', 'funding': 'down',
        'amount': [10000, 2500000], 'tenure': [6, 60], 'rate': [9, 28], 'default_rate': 12, 'default_tenure': 36,
        'fee': 'Processing fee up to 3% + GST; some dealers offer low / zero-down schemes',
        'fields': [PRICE_VEHICLE, DOWN],
        'eligibility': ['Age 18–65', 'Minimum income about ₹8,000–10,000 a month', 'KYC and address proof',
                        'Credit score helps; first-time borrowers are often accepted'],
        'notes': ['Lenders fund up to about 95% of the on-road price',
                  'The bike / scooter is hypothecated to the lender until the loan is closed'],
        'ltv': [[None, 0.95]],
    },
    'education': {
        'name': 'Education Loan', 'funding': 'moratorium',
        'amount': [50000, 20000000], 'tenure': [12, 180], 'rate': [8, 16], 'default_rate': 10, 'default_tenure': 120,
        'tenure_unit': 'years', 'amount_label': 'Loan amount (disbursed)', 'amount_placeholder': '10,00,000',
        'fee': 'Processing fee 0–1%; often nil for public-sector banks',
        'fields': [_f('course_months', 'Course length (months)', 'number', True, placeholder='24'),
                   _f('grace_months', 'Grace period after the course', 'select', True,
                      options=[['6', '6 months'], ['12', '12 months'], ['0', 'None']]),
                   _f('moratorium_interest', 'Interest during the course', 'select', True,
                      options=[['capitalised', 'Added to the loan (not paid)'], ['paid', 'Paid every month (simple interest)']])],
        'eligibility': ['Indian citizen with admission to a recognised course (India or abroad)',
                        'Co-applicant (parent / guardian) with income', 'Collateral usually above ₹7.5 lakh',
                        'Repayment starts after the course + grace period (moratorium)'],
        'notes': ['Tax: the whole interest is deductible under Sec 80E for up to 8 years',
                  'Interest during the moratorium is simple interest; if unpaid it is added to the loan'],
    },
    'gold': {
        'name': 'Gold Loan', 'funding': 'gold',
        'amount': [1000, 20000000], 'tenure': [3, 48], 'rate': [8.5, 26], 'default_rate': 10, 'default_tenure': 12,
        'amount_placeholder': '1,00,000', 'fee': 'Processing fee 0–1% + valuation charges',
        'fields': [_f('gold_grams', 'Gold weight (grams)', 'decimal', True, placeholder='25',
                      hint='Net weight of the jewellery, without stones'),
                   _f('purity', 'Purity', 'select', True, options=[['22', '22 carat'], ['24', '24 carat'], ['18', '18 carat']]),
                   _f('gold_rate', 'Gold rate today (24K, per gram)', 'money', True, placeholder='7,500',
                      hint="From the lender or today's market rate")],
        'eligibility': ['Age 18+ with KYC', 'Gold jewellery or bank-issued coins of 18–24 carat',
                        'No income proof or credit score needed for small loans'],
        'notes': ['RBI loan-to-value cap on the gold value: 85% up to ₹2.5 lakh, 80% up to ₹5 lakh, 75% above',
                  'Bullet repayment (interest + principal at the end) is also common; this tracks EMI repayment'],
        'ltv': [[250000, 0.85], [500000, 0.80], [None, 0.75]],
    },
    'las': {
        'name': 'Loan Against Securities', 'funding': 'securities',
        'amount': [25000, 100000000], 'tenure': [3, 36], 'rate': [9, 15], 'default_rate': 10.5, 'default_tenure': 12,
        'amount_placeholder': '5,00,000', 'fee': 'Processing fee about 0.5–1% + pledge charges',
        'fields': [_f('portfolio_value', 'Value of securities pledged', 'money', True, placeholder='10,00,000'),
                   _f('security_type', 'Security type', 'select', True,
                      options=[['equity', 'Shares / equity mutual funds'], ['debt', 'Debt mutual funds / bonds']])],
        'eligibility': ['Shares, mutual funds or bonds in your demat / folio, from the lender\'s approved list',
                        'Age 18+ with KYC'],
        'notes': ['RBI caps lending at 50% of the value of shares; debt funds / bonds get up to about 75–80%',
                  'If prices fall, the lender can ask for more security (margin call)'],
        'ltv_by_type': {'equity': 0.50, 'debt': 0.75},
    },
    'durable': {
        'name': 'Consumer Durable Loan', 'funding': 'down',
        'amount': [1000, 1000000], 'tenure': [3, 36], 'rate': [0, 30], 'default_rate': 0, 'default_tenure': 9,
        'fee': 'No-cost EMI: interest is paid as a discount; a processing fee may apply',
        'fields': [PRICE_GADGET, DOWN | {'placeholder': '0'}],
        'eligibility': ['Age 18+ with KYC', 'Credit card or EMI card / pre-approved offer at the store'],
        'notes': ['No-cost EMI = 0% interest; the interest is given as a discount or paid by the brand'],
    },
    'gadget': {
        'name': 'EMI purchase', 'funding': 'down',
        'amount': [1000, 1000000], 'tenure': [3, 24], 'rate': [0, 30], 'default_rate': 0, 'default_tenure': 6,
        'fee': 'No-cost EMI: interest is paid as a discount; banks may charge a processing fee',
        'fields': [PRICE_GADGET, DOWN | {'placeholder': '0'}],
        'eligibility': ['Credit card or debit card with EMI enabled, or a Cardless / EMI card limit',
                        'The amount fits your available card limit'],
        'notes': ['No-cost EMI = 0% interest; standard card EMIs are usually 13–16% a year'],
    },
    'other': {
        'name': 'Loan', 'funding': 'plain',
        'amount': [500, 100000000], 'tenure': [1, 360], 'rate': [0, 60], 'default_rate': 10.5, 'default_tenure': 60,
        'fields': [], 'eligibility': [], 'notes': [],
    },
}

# (category, product_key) → rule key. EMI purchases of gadgets share the "gadget" rules.
RULE_FOR = {
    'LOAN': {'personal': 'personal', 'home': 'home', 'business': 'business', 'gold': 'gold', 'durable': 'durable',
             'two_wheeler': 'two_wheeler', 'car': 'car', 'lap': 'lap', 'education': 'education', 'las': 'las',
             'other': 'other'},
    'EMI': {'mobile': 'gadget', 'electronics': 'gadget', 'appliances': 'gadget', 'laptop': 'gadget',
            'furniture': 'gadget', 'personal': 'personal', 'two_wheeler': 'two_wheeler', 'home': 'home', 'car': 'car',
            'education': 'education', 'other': 'other'},
}


def rule_for(category, product_key):
    return RULES[RULE_FOR.get(category, {}).get(product_key, 'other')]


def products_payload(names):
    """{category: {product_key: rule + name}} for the app (names = PRODUCTS from the routes)."""
    return {cat: {k: {**RULES[RULE_FOR[cat].get(k, 'other')], 'name': name, 'rule': RULE_FOR[cat].get(k, 'other')}
                  for k, name in products.items()} for cat, products in names.items()}


def _num(v):
    if v is None or isinstance(v, bool) or str(v).strip() == '':
        return None
    try:
        return D(str(v).replace(',', '').strip())
    except Exception:                                              # noqa: BLE001
        return None


def _r2(x):
    return D(x).quantize(D('0.01'), rounding=ROUND_HALF_UP)


def _inr(x):
    """₹ with Indian digit grouping (₹12,34,567), whole rupees."""
    n = int(D(x).quantize(D('1'), rounding=ROUND_HALF_UP))
    sign, s = ('-' if n < 0 else ''), str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        s = ','.join(([head] if head else []) + groups) + ',' + tail
    return f'{sign}₹{s}'


def ltv_cap(tiers, amount):
    """The LTV for a loan of `amount` from [[upto, ltv], …] (upto None = any amount)."""
    for upto, ltv in tiers:
        if upto is None or amount <= upto:
            return D(str(ltv))
    return D(str(tiers[-1][1]))


def max_loan_for_emi(emi, annual_rate, months):
    """The largest loan an EMI of `emi` repays over `months` at `annual_rate`."""
    r = D(str(annual_rate)) / D(1200)
    if r == 0:
        return emi * months
    return emi * (1 - (1 + r) ** -months) / r


def evaluate(category, product_key, raw, principal=None, rate=None, tenure=None):
    """Validate a product's own fields and work out its figures.

    Returns {'principal': amount to track (derived for down / moratorium types), 'details': fields to store,
    'checks': [{'ok': bool, 'text': str}], 'errors': {field: message}}. `principal` is the entered amount
    (ignored where it is derived); rate / tenure feed the eligibility maths."""
    rule = rule_for(category, product_key)
    raw = raw if isinstance(raw, dict) else {}
    errors, details, checks, vals = {}, {}, [], {}
    for f in rule['fields']:
        k, v = f['key'], raw.get(f['key'])
        if v in (None, '') or str(v).strip() == '':
            if f.get('required'):
                errors[k] = f"Enter the {f['label'][0].lower() + f['label'][1:]}." if f['type'] != 'select' \
                    else f"Choose the {f['label'].lower()}."
            continue
        if f['type'] == 'select':
            allowed = [o[0] for o in f['options']]
            if str(v) not in allowed:
                errors[k] = f"Choose the {f['label'].lower()}."
                continue
            vals[k] = str(v)
        else:
            n = _num(v)
            if n is None or n < 0 or n > D('10000000000'):
                errors[k] = f"Enter a valid {f['label'].lower()}."
                continue
            if f['type'] == 'number' and n != n.to_integral_value():
                errors[k] = f"Enter a whole number for the {f['label'].lower()}."
                continue
            vals[k] = n
        if f.get('store', True):
            details[k] = vals[k] if isinstance(vals[k], str) else str(_r2(vals[k]) if f['type'] != 'number' else int(vals[k]))
    if errors:
        return {'principal': principal, 'details': details, 'checks': [], 'errors': errors}

    p = _num(principal)
    rate = _num(rate)
    fund = rule['funding']

    if fund == 'down':
        price, down = vals['price'], vals.get('down_payment', ZERO)
        if price <= 0:
            errors['price'] = 'Enter the price.'
        elif down >= price:
            errors['down_payment'] = 'The down payment must be less than the price.'
        else:
            p = _r2(price - down)
            details['financed'] = str(p)
            if 'ltv' in rule:
                cap = ltv_cap(rule['ltv'], price)
                ok = p <= price * cap
                checks.append({'ok': ok, 'text': f'Financing {p / price * 100:.0f}% of the price'
                               + ('' if ok else f' — lenders usually fund up to {cap * 100:.0f}% (down payment of at least '
                                                f'{_inr(price * (1 - cap))})')})
    elif fund == 'property' and p:
        value = vals['property_value']
        cap = ltv_cap(rule['ltv'], p)
        if value <= 0:
            errors['property_value'] = 'Enter the property value.'
        else:
            ltv = p / value
            details['ltv_pct'] = str(_r2(ltv * 100))
            checks.append({'ok': ltv <= cap, 'text': f'Loan-to-value {ltv * 100:.0f}%' + (
                f' — within the {cap * 100:.0f}% limit' if ltv <= cap else
                f' — above the {cap * 100:.0f}% limit: lenders lend at most {_inr(value * cap)} on this property')})
    elif fund == 'gold':
        value = vals['gold_grams'] * D(vals['purity']) / 24 * vals['gold_rate']
        details['gold_value'] = str(_r2(value))
        # The cap depends on the loan size (smaller loans get a higher LTV): the most that can be lent is the
        # largest amount that stays within its own tier.
        best = ZERO
        for upto, ltv in rule['ltv']:
            amt = value * D(str(ltv))
            if upto is not None:
                amt = min(amt, D(upto))
            best = max(best, amt)
        details['max_loan'] = str(_r2(best))
        if p:
            ok = p <= best
            checks.append({'ok': ok, 'text': f'Gold worth {_inr(value)}: up to {_inr(best)} can be lent (RBI LTV)'
                           + ('' if ok else ' — this loan is above that')})
    elif fund == 'securities':
        cap = D(str(rule['ltv_by_type'][vals['security_type']]))
        best = vals['portfolio_value'] * cap
        details['max_loan'] = str(_r2(best))
        if p:
            checks.append({'ok': p <= best, 'text': f'Up to {_inr(best)} ({cap * 100:.0f}% of the securities)'
                           + ('' if p <= best else ' — this loan is above that')})
    elif fund == 'moratorium' and p and rate is not None:
        months = int(vals['course_months']) + int(vals['grace_months'])
        if months > 120:
            errors['course_months'] = 'The course and grace period can be at most 10 years.'
        else:
            interest = _r2(p * rate / 100 * months / 12)
            details['disbursed'] = str(_r2(p))
            details['moratorium_months'] = str(months)
            details['moratorium_interest_amount'] = str(interest)
            if vals['moratorium_interest'] == 'capitalised':
                p = _r2(p + interest)
                checks.append({'ok': True, 'text': f'{_inr(interest)} interest over the {months}-month moratorium is added: '
                                                   f'you repay {_inr(p)}'})
            else:
                checks.append({'ok': True, 'text': f'Interest of {_inr(interest / months)} a month during the '
                                                   f'{months}-month moratorium, then EMIs on {_inr(p)}'})
    elif fund == 'income' and p and rate is not None and tenure:
        income = vals.get('monthly_income')
        if income:
            room = income * D(str(rule['foir'])) - vals.get('existing_emis', ZERO)
            best = max(ZERO, max_loan_for_emi(room, rate, int(tenure))) if room > 0 else ZERO
            ok = p <= best
            checks.append({'ok': ok, 'text': f'At {rule["foir"] * 100:.0f}% of income for EMIs you can borrow about '
                                             f'{_inr(best)} over {int(tenure)} months'
                           + ('' if ok else ' — this loan is above that')})
    elif fund == 'business':
        if 'annual_turnover' in vals:
            ok = vals['annual_turnover'] >= rule['min_turnover']
            checks.append({'ok': ok, 'text': f'Turnover {_inr(vals["annual_turnover"])}'
                           + (' meets' if ok else ' is below') + f' the usual {_inr(rule["min_turnover"])} minimum'})
        if 'vintage_years' in vals:
            ok = vals['vintage_years'] >= rule['min_vintage']
            checks.append({'ok': ok, 'text': f'{int(vals["vintage_years"])} years in business'
                           + (' meets' if ok else ' is below') + f' the usual {rule["min_vintage"]}-year minimum'})
    if rate is not None and not D(str(rule['rate'][0])) <= rate <= D(str(rule['rate'][1])):
        checks.append({'ok': False, 'text': f'{rate}% is outside the typical {rule["rate"][0]}%–{rule["rate"][1]}% '
                                            f'for a {rule["name"].lower()} — check your loan agreement'})
    return {'principal': p, 'details': details, 'checks': checks, 'errors': errors}


def limit_errors(category, product_key, principal, tenure):
    """Hard per-product limits on the amount and the tenure."""
    rule = rule_for(category, product_key)
    errors = {}
    lo, hi = rule['amount']
    if principal is not None and not D(lo) <= D(principal) <= D(hi):
        errors['principal'] = f'A {rule["name"].lower()} can be {_inr(lo)} to {_inr(hi)}.'
    lo, hi = rule['tenure']
    if tenure is not None and not lo <= int(tenure) <= hi:
        errors['tenure_months'] = f'A {rule["name"].lower()} runs {lo} to {hi} months.'
    return errors


LABELS = {'price': 'Price', 'down_payment': 'Down payment', 'financed': 'Amount financed', 'vehicle_condition': 'Condition',
          'property_value': 'Property value', 'ltv_pct': 'Loan-to-value', 'gold_grams': 'Gold weight', 'purity': 'Purity',
          'gold_rate': 'Gold rate (24K / g)', 'gold_value': 'Gold value', 'max_loan': 'Most that can be lent',
          'portfolio_value': 'Securities pledged', 'security_type': 'Security type', 'course_months': 'Course length',
          'grace_months': 'Grace period', 'moratorium_interest': 'Interest during the course',
          'moratorium_interest_amount': 'Interest during moratorium', 'disbursed': 'Amount disbursed',
          'moratorium_months': 'Moratorium', 'annual_turnover': 'Annual turnover', 'vintage_years': 'Years in business'}
MONEY_KEYS = {'price', 'down_payment', 'financed', 'property_value', 'gold_rate', 'gold_value', 'max_loan',
              'portfolio_value', 'disbursed', 'annual_turnover', 'moratorium_interest_amount'}


def details_view(category, product_key, details):
    """Stored product details as [label, value] rows for the loan page."""
    if not details:
        return []
    rule = rule_for(category, product_key)
    options = {f['key']: dict(f.get('options') or []) for f in rule['fields']}
    own = {f['key']: f['label'] for f in rule['fields']}            # the label the form used, e.g. "On-road price"
    rows = []
    for k, v in details.items():
        if k in MONEY_KEYS:
            v = _inr(v)
        elif k == 'ltv_pct':
            v = f'{D(v):.0f}%'
        elif k == 'gold_grams':
            v = f'{D(v).normalize()} g'
        elif k == 'purity':
            v = f'{v} carat'
        elif k in ('course_months', 'grace_months', 'moratorium_months'):
            v = f'{v} months'
        elif k in options and options[k]:
            v = options[k].get(v, v)
        rows.append([own.get(k) or LABELS.get(k, k.replace('_', ' ').capitalize()), v])
    return rows
