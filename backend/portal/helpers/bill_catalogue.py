"""Bills & Payments catalogue: groups, bill categories (each with its own form) and the
billers seeded into the `bill_categories` / `billers` tables.

Each category declares:
  flow         PLANS  — pick a recharge plan (or enter an amount): prepaid mobile, DTH
               FETCH  — fetch the bill from the biller, then pay: postpaid, electricity, FASTag …
               AMOUNT — the customer enters the amount and payee details: rent, fees, Apple
  fields       the form, in order. Validated on the server (portal/helpers/bill_forms.py) and
               rendered by the app. `account` takes its label / pattern from the chosen biller.
  account_key  the field that identifies the account (masked for display, blind-indexed
               for duplicate checks, never stored in clear)
  amount       min / max in rupees
  recurring    the customer may set a due day / renewal date for reminders
  tile         (position, short name) in the Bills & Payments grid. Home shows the first 9 (7 on
               phones) and a More tile that lists them all
  payee        True when the money goes to a person's / institution's bank account or UPI ID
               (rent, fees, society maintenance) rather than to a BBPS biller

Billers are the BBPS / payee master list. `provider_biller_id` stays empty until a bill-payment
provider is integrated and its biller ids are mapped (see providers/bill_pay/README.md).
"""

GROUPS = [
    # code            name                    emoji  sort
    ('UTILITIES',     'Utilities',            '💡',  1),
    ('EDUCATION',     'Education',            '🎓',  2),
    ('TELECOM',       'Telecom',              '📶',  3),
    ('ENTERTAINMENT', 'Entertainment',        '🎬',  4),
    ('HOUSING',       'Housing',              '🏘️',  5),
    ('INSURANCE',     'Insurance',            '🛡️',  6),
    ('FINANCIAL',     'Financial',            '🏦',  7),
    ('OTHER',         'Other Payments',       '🧾',  8),
]

MOBILE = {'key': 'mobile', 'label': 'Mobile number', 'type': 'mobile', 'required': True, 'placeholder': '98765 43210'}
BILLER = lambda label: {'key': 'biller', 'label': label, 'type': 'biller', 'required': True}   # noqa: E731
ACCOUNT = {'key': 'account', 'label': 'Account number', 'type': 'account', 'required': True}
PAYEE = [
    {'key': 'payee_type', 'label': 'Pay to', 'type': 'select', 'required': True,
     'options': [['BANK', 'Bank account'], ['UPI', 'UPI ID']]},
    {'key': 'payee_upi', 'label': 'UPI ID', 'type': 'upi', 'required_if': ['payee_type', 'UPI'], 'placeholder': 'name@bank'},
    {'key': 'payee_name', 'label': 'Account holder name', 'type': 'name', 'required_if': ['payee_type', 'BANK'],
     'hint': 'As printed on the passbook or cheque.'},
    {'key': 'payee_bank', 'label': 'Bank name', 'type': 'text', 'required_if': ['payee_type', 'BANK'], 'max_len': 80,
     'placeholder': 'e.g. HDFC Bank'},
    {'key': 'payee_account', 'label': 'Bank account number', 'type': 'bank_account', 'required_if': ['payee_type', 'BANK']},
    {'key': 'payee_ifsc', 'label': 'IFSC', 'type': 'ifsc', 'required_if': ['payee_type', 'BANK'], 'placeholder': 'HDFC0001234'},
]
FREQUENCIES = [['MONTHLY', 'Monthly'], ['QUARTERLY', 'Every 3 months'], ['HALF_YEARLY', 'Every 6 months'], ['YEARLY', 'Yearly']]
CIRCLES = ['Andhra Pradesh', 'Assam', 'Bihar & Jharkhand', 'Chennai', 'Delhi NCR', 'Gujarat', 'Haryana',
           'Himachal Pradesh', 'Jammu & Kashmir', 'Karnataka', 'Kerala', 'Kolkata', 'Madhya Pradesh & Chhattisgarh',
           'Maharashtra & Goa', 'Mumbai', 'North East', 'Odisha', 'Punjab', 'Rajasthan', 'Tamil Nadu',
           'Uttar Pradesh (East)', 'Uttar Pradesh (West)', 'West Bengal']

CATEGORIES = [
    # ── Telecom & Recharges ──
    {'tile': (2, 'Mobile Recharge'), 'code': 'MOBILE_PREPAID', 'group': 'TELECOM', 'name': 'Mobile Prepaid', 'emoji': '📱', 'flow': 'PLANS', 'sort': 1,
     'account_key': 'mobile', 'amount': [10, 5000],
     'fields': [MOBILE, BILLER('Operator'),
                {'key': 'circle', 'label': 'Circle', 'type': 'select', 'required': True, 'options': [[c, c] for c in CIRCLES]}]},
    {'tile': (10, 'Postpaid'), 'code': 'MOBILE_POSTPAID', 'group': 'TELECOM', 'name': 'Mobile Postpaid', 'emoji': '📞', 'flow': 'FETCH', 'sort': 2,
     'account_key': 'mobile', 'amount': [1, 100000], 'fields': [MOBILE, BILLER('Operator')]},
    {'tile': (6, 'DTH'), 'code': 'DTH', 'group': 'ENTERTAINMENT', 'name': 'DTH', 'emoji': '📡', 'flow': 'PLANS', 'sort': 1,
     'account_key': 'account', 'amount': [50, 25000], 'fields': [BILLER('DTH operator'), ACCOUNT]},
    {'tile': (16, 'Cable TV'), 'code': 'CABLE_TV', 'group': 'ENTERTAINMENT', 'name': 'Cable TV', 'emoji': '📺', 'flow': 'FETCH', 'sort': 3,
     'account_key': 'account', 'amount': [50, 25000], 'fields': [BILLER('Cable operator'), ACCOUNT]},
    {'tile': (23, 'Apple Store'), 'code': 'APPLE_STORE', 'group': 'ENTERTAINMENT', 'name': 'Apple Store', 'emoji': '🍎', 'flow': 'AMOUNT', 'sort': 4,
     'account_key': 'apple_id', 'amount': [100, 10000],
     'fields': [BILLER('Service'),
                {'key': 'apple_id', 'label': 'Apple Account email', 'type': 'email', 'required': True,
                 'hint': 'The balance is added to this Apple Account for App Store, iCloud+ and Apple Music.'}],
     'presets': [100, 250, 500, 1000, 2000, 5000]},
    {'tile': (17, 'Landline'), 'code': 'LANDLINE', 'group': 'TELECOM', 'name': 'Landline', 'emoji': '☎️', 'flow': 'FETCH', 'sort': 4,
     'account_key': 'account', 'amount': [1, 100000], 'fields': [BILLER('Operator'), ACCOUNT]},
    {'tile': (5, 'Broadband'), 'code': 'BROADBAND', 'group': 'TELECOM', 'name': 'Wi-Fi / Broadband', 'emoji': '🛜', 'flow': 'FETCH', 'sort': 3,
     'account_key': 'account', 'amount': [1, 100000], 'fields': [BILLER('Broadband provider'), ACCOUNT]},

    # ── Utilities ──
    {'tile': (1, 'Electricity'), 'code': 'ELECTRICITY', 'group': 'UTILITIES', 'name': 'Electricity Bill', 'emoji': '⚡', 'flow': 'FETCH', 'sort': 1,
     'account_key': 'account', 'amount': [1, 500000],
     'fields': [{'key': 'state', 'label': 'State', 'type': 'state', 'required': True}, BILLER('Electricity board'), ACCOUNT]},
    {'tile': (8, 'Credit Card Bill'), 'code': 'CREDIT_CARD', 'group': 'FINANCIAL', 'name': 'Credit Card Bill', 'emoji': '💳', 'flow': 'FETCH', 'sort': 1,
     'account_key': 'card_last4', 'amount': [1, 1000000],
     'fields': [BILLER('Card issuer'),
                {'key': 'card_last4', 'label': 'Last 4 digits of the card', 'type': 'digits4', 'required': True,
                 'hint': 'Never enter your full card number or CVV.'},
                {'key': 'registered_mobile', 'label': 'Mobile number registered with the card', 'type': 'mobile', 'required': True}]},
    {'tile': (18, 'Loan EMI'), 'code': 'LOAN_REPAYMENT', 'group': 'FINANCIAL', 'name': 'Loan Repayment', 'emoji': '🏦', 'flow': 'FETCH', 'sort': 2,
     'account_key': 'account', 'amount': [1, 5000000], 'fields': [BILLER('Lender'), ACCOUNT]},
    {'tile': (4, 'Gas Cylinder'), 'code': 'LPG', 'group': 'UTILITIES', 'name': 'LPG Gas Cylinder', 'emoji': '🛢️', 'flow': 'FETCH', 'sort': 3,
     'account_key': 'account', 'amount': [100, 10000], 'fields': [BILLER('Gas provider'), ACCOUNT]},

    {'tile': (3, 'Water'), 'code': 'WATER', 'group': 'UTILITIES', 'name': 'Water Bill', 'emoji': '🚰', 'flow': 'FETCH', 'sort': 2,
     'account_key': 'account', 'amount': [1, 200000], 'fields': [BILLER('Water board'), ACCOUNT]},
    {'tile': (9, 'Piped Gas'), 'code': 'PIPED_GAS', 'group': 'UTILITIES', 'name': 'Piped Gas', 'emoji': '🔥', 'flow': 'FETCH', 'sort': 4,
     'account_key': 'account', 'amount': [1, 200000], 'fields': [BILLER('Gas provider'), ACCOUNT]},

    # ── Vehicle ──
    {'tile': (19, 'FASTag'), 'code': 'FASTAG', 'group': 'OTHER', 'name': 'FASTag Recharge', 'emoji': '🛣️', 'flow': 'FETCH', 'sort': 2,
     'account_key': 'vehicle_number', 'amount': [100, 100000], 'amount_entered': True,
     'fields': [{'key': 'vehicle_number', 'label': 'Vehicle registration number', 'type': 'vehicle', 'required': True,
                 'placeholder': 'MH12AB1234'}, BILLER('FASTag issuer')]},
    {'tile': (20, 'Vehicle Challan'), 'code': 'ECHALLAN', 'group': 'OTHER', 'name': 'E-Challan', 'emoji': '🚨', 'flow': 'FETCH', 'sort': 3,
     'account_key': 'vehicle_number', 'amount': [1, 100000],
     'fields': [BILLER('Traffic authority'),
                {'key': 'vehicle_number', 'label': 'Vehicle registration number', 'type': 'vehicle', 'required': True,
                 'placeholder': 'MH12AB1234', 'max_len': 13, 'hint': 'Bike or car number, as on the RC.'},
                {'key': 'challan_number', 'label': 'Challan number', 'type': 'ref',
                 'hint': 'To pay one specific challan. Leave empty to fetch all pending challans.'}]},

    # ── House rent ──
    {'tile': (7, 'House Rent'), 'code': 'RENT', 'group': 'HOUSING', 'name': 'House Rent', 'emoji': '🏠', 'flow': 'AMOUNT', 'sort': 1,
     'account_key': 'payee', 'payee': True, 'amount': [500, 1000000], 'recurring': True,
     'fields': [{'key': 'landlord_name', 'label': "Landlord's name", 'type': 'name', 'required': True},
                *PAYEE,
                {'key': 'property_address', 'label': 'Property address', 'type': 'text', 'required': True, 'max_len': 200,
                 'placeholder': 'Flat, building, street, city'},
                {'key': 'landlord_pan', 'label': "Landlord's PAN", 'type': 'pan', 'required_over': 50000,
                 'hint': 'Required when the rent is above ₹50,000 a month (income-tax rules).'},
                {'key': 'due_day', 'label': 'Rent due on (day of month)', 'type': 'day', 'required': True}]},

    {'tile': (15, 'Maintenance'), 'code': 'MAINTENANCE', 'group': 'HOUSING', 'name': 'Maintenance Charges', 'emoji': '🏢',
     'flow': 'AMOUNT', 'sort': 2, 'account_key': 'payee', 'payee': True, 'amount': [100, 500000],
     'fields': [{'key': 'society_name', 'label': 'Society / association name', 'type': 'text', 'required': True, 'max_len': 120,
                 'placeholder': 'e.g. Green Meadows CHS'},
                {'key': 'flat_number', 'label': 'Flat / unit number', 'type': 'ref', 'required': True, 'placeholder': 'e.g. B-1204'},
                *PAYEE]},

    # ── Education ──
    {'tile': (11, 'School Fees'), 'code': 'SCHOOL_FEES', 'group': 'EDUCATION', 'name': 'School Fees', 'emoji': '🏫', 'flow': 'AMOUNT', 'sort': 1,
     'account_key': 'student_id', 'amount': [100, 1000000], 'payee': True,
     'fields': [{'key': 'institution_name', 'label': 'School name', 'type': 'text', 'required': True, 'max_len': 120},
                {'key': 'institution_city', 'label': 'City', 'type': 'name', 'required': True},
                {'key': 'student_name', 'label': "Student's name", 'type': 'name', 'required': True},
                {'key': 'student_class', 'label': 'Class / grade and section', 'type': 'text', 'required': True, 'max_len': 30,
                 'placeholder': 'e.g. Class 7 B'},
                {'key': 'student_id', 'label': 'Admission / student ID', 'type': 'ref', 'required': True},
                {'key': 'fee_type', 'label': 'Fee type', 'type': 'select', 'required': True,
                 'options': [['TUITION', 'Tuition fee'], ['ADMISSION', 'Admission fee'], ['EXAM', 'Exam fee'],
                             ['TRANSPORT', 'Transport / bus fee'], ['ACTIVITY', 'Activity / annual fee'], ['OTHER', 'Other fee']]},
                {'key': 'academic_term', 'label': 'Term / quarter', 'type': 'text', 'max_len': 40, 'placeholder': 'e.g. 2026–27, Term 2'},
                *PAYEE]},
    {'tile': (12, 'College Fees'), 'code': 'COLLEGE_FEES', 'group': 'EDUCATION', 'name': 'College Fees', 'emoji': '🎓', 'flow': 'AMOUNT', 'sort': 2,
     'account_key': 'student_id', 'amount': [100, 2000000], 'payee': True,
     'fields': [{'key': 'institution_name', 'label': 'College / university', 'type': 'text', 'required': True, 'max_len': 120},
                {'key': 'institution_city', 'label': 'City', 'type': 'name', 'required': True},
                {'key': 'student_name', 'label': "Student's name", 'type': 'name', 'required': True},
                {'key': 'course', 'label': 'Course', 'type': 'text', 'required': True, 'max_len': 60, 'placeholder': 'e.g. B.Tech Computer Science'},
                {'key': 'student_id', 'label': 'Roll / enrolment number', 'type': 'ref', 'required': True},
                {'key': 'fee_type', 'label': 'Fee type', 'type': 'select', 'required': True,
                 'options': [['TUITION', 'Tuition fee'], ['SEMESTER', 'Semester fee'], ['EXAM', 'Exam fee'],
                             ['HOSTEL', 'Hostel / mess fee'], ['ADMISSION', 'Admission fee'], ['OTHER', 'Other fee']]},
                {'key': 'academic_term', 'label': 'Year / semester', 'type': 'text', 'max_len': 40, 'placeholder': 'e.g. 2026–27, Semester 3'},
                *PAYEE]},
    {'tile': (22, 'Tuition Fees'), 'code': 'EDUCATION', 'group': 'EDUCATION', 'name': 'Tuition & Coaching Fees', 'emoji': '📚', 'flow': 'AMOUNT', 'sort': 3,
     'account_key': 'student_id', 'amount': [100, 2000000], 'payee': True,
     'fields': [{'key': 'institution_name', 'label': 'Tuition / coaching centre', 'type': 'text', 'required': True, 'max_len': 120},
                {'key': 'institution_city', 'label': 'City', 'type': 'name', 'required': True},
                {'key': 'student_name', 'label': "Student's name", 'type': 'name', 'required': True},
                {'key': 'student_id', 'label': 'Student ID / admission number', 'type': 'ref', 'required': True},
                {'key': 'fee_type', 'label': 'Fee type', 'type': 'select', 'required': True,
                 'options': [['TUITION', 'Tuition fee'], ['ADMISSION', 'Admission fee'], ['EXAM', 'Exam fee'],
                             ['HOSTEL', 'Hostel fee'], ['TRANSPORT', 'Transport fee'], ['OTHER', 'Other fee']]},
                {'key': 'academic_term', 'label': 'Term / semester', 'type': 'text', 'max_len': 40, 'placeholder': 'e.g. 2026–27, Semester 3'},
                *PAYEE]},

    {'tile': (24, 'Exam Fees'), 'code': 'EXAM_FEES', 'group': 'EDUCATION', 'name': 'Exam Fees', 'emoji': '📝', 'flow': 'AMOUNT', 'sort': 4,
     'account_key': 'student_id', 'amount': [50, 500000], 'payee': True,
     'fields': [{'key': 'institution_name', 'label': 'Exam board / university / institute', 'type': 'text', 'required': True, 'max_len': 120,
                 'placeholder': 'e.g. State Board of Secondary Education'},
                {'key': 'exam_name', 'label': 'Exam', 'type': 'text', 'required': True, 'max_len': 80,
                 'placeholder': 'e.g. Class 10 board exam, March 2027'},
                {'key': 'student_name', 'label': "Candidate's name", 'type': 'name', 'required': True},
                {'key': 'student_id', 'label': 'Roll / registration / application number', 'type': 'ref', 'required': True},
                *PAYEE]},

    # ── Entertainment ──
    {'tile': (14, 'OTT'), 'code': 'SUBSCRIPTION', 'group': 'ENTERTAINMENT', 'name': 'OTT & Subscriptions', 'emoji': '🍿', 'flow': 'AMOUNT', 'sort': 2,
     'account_key': 'account', 'amount': [10, 100000], 'recurring': True,
     'fields': [BILLER('Service'), ACCOUNT,
                {'key': 'frequency', 'label': 'Billing frequency', 'type': 'select', 'required': True, 'options': FREQUENCIES},
                {'key': 'next_renewal', 'label': 'Next renewal date', 'type': 'date', 'required': True}]},

    # ── Insurance & taxes ──
    {'tile': (25, 'Health Insurance'), 'code': 'HEALTH_INSURANCE', 'group': 'INSURANCE', 'name': 'Health Insurance', 'emoji': '🩺',
     'flow': 'FETCH', 'sort': 1, 'account_key': 'account', 'amount': [1, 2000000],
     'fields': [BILLER('Health insurer'), ACCOUNT,
                {'key': 'registered_mobile', 'label': 'Mobile number registered with the policy', 'type': 'mobile', 'required': True}]},
    {'tile': (13, 'Life Insurance'), 'code': 'INSURANCE', 'group': 'INSURANCE', 'name': 'Life Insurance', 'emoji': '🛡️',
     'flow': 'FETCH', 'sort': 2, 'account_key': 'account', 'amount': [1, 2000000],
     'fields': [BILLER('Life insurer'), ACCOUNT,
                {'key': 'registered_mobile', 'label': 'Mobile number registered with the policy', 'type': 'mobile', 'required': True}]},
    {'tile': (26, 'Vehicle Insurance'), 'code': 'VEHICLE_INSURANCE', 'group': 'INSURANCE', 'name': 'Vehicle Insurance', 'emoji': '🚗',
     'flow': 'FETCH', 'sort': 3, 'account_key': 'account', 'amount': [1, 500000],
     'fields': [BILLER('Insurer'), ACCOUNT,
                {'key': 'vehicle_number', 'label': 'Vehicle registration number', 'type': 'vehicle', 'max_len': 13,
                 'placeholder': 'MH12AB1234', 'hint': 'Optional — helps the insurer find the policy.'},
                {'key': 'registered_mobile', 'label': 'Mobile number registered with the policy', 'type': 'mobile', 'required': True}]},
    {'tile': (27, 'Donations'), 'code': 'DONATION', 'group': 'OTHER', 'name': 'Donations', 'emoji': '💝',
     'flow': 'AMOUNT', 'sort': 4, 'account_key': 'mobile', 'amount': [10, 1000000],
     'fields': [BILLER('Organisation'),
                {'key': 'donor_name', 'label': "Donor's name", 'type': 'name', 'required': True, 'hint': 'As it should appear on the receipt.'},
                MOBILE,
                {'key': 'donor_pan', 'label': "Donor's PAN", 'type': 'pan',
                 'hint': 'Optional — needed for an 80G tax-exemption receipt where the organisation offers one.'}],
     'presets': [101, 251, 501, 1001, 2100, 5100]},
    {'tile': (21, 'Municipal Tax'), 'code': 'PROPERTY_TAX', 'group': 'OTHER', 'name': 'Municipal / Property Tax', 'emoji': '🏛️',
     'flow': 'FETCH', 'sort': 1, 'account_key': 'account', 'amount': [1, 5000000], 'fields': [BILLER('Municipal corporation'), ACCOUNT]},
]

# ── Billers ─────────────────────────────────────────────────────────────────
GENERIC = r'[A-Za-z0-9/-]{4,25}'
POLICY = r'[A-Za-z0-9/-]{5,25}'
VEHICLE_RE = r'([A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}|\d{2}BH\d{4}[A-Z]{1,2})'

# (code, name, state, account label, account pattern, hint)
BILLERS = {
    'MOBILE_PREPAID': [('JIO', 'Jio'), ('AIRTEL', 'Airtel'), ('VI', 'Vi (Vodafone Idea)'), ('BSNL', 'BSNL')],
    'MOBILE_POSTPAID': [('JIO', 'Jio Postpaid'), ('AIRTEL', 'Airtel Postpaid'), ('VI', 'Vi Postpaid'),
                        ('BSNL', 'BSNL Postpaid'), ('MTNL', 'MTNL Postpaid')],
    'DTH': [('TATAPLAY', 'Tata Play', None, 'Subscriber ID', r'1\d{9}', '10 digits, starts with 1'),
            ('AIRTELDTH', 'Airtel Digital TV', None, 'Customer ID', r'3\d{9}', '10 digits, starts with 3'),
            ('DISHTV', 'Dish TV', None, 'Viewing card number or registered mobile', r'0\d{10}|[6-9]\d{9}', None),
            ('D2H', 'd2h', None, 'Subscriber ID or registered mobile', r'\d{8,12}', None),
            ('SUNDIRECT', 'Sun Direct', None, 'Smart card number', r'4\d{10}', '11 digits, starts with 4')],
    'CABLE_TV': [('HATHWAY', 'Hathway Digital'), ('DEN', 'DEN Networks'), ('GTPL', 'GTPL Hathway'),
                 ('ASIANET', 'Asianet Digital'), ('SITI', 'SITI Networks'), ('NXT', 'NXTDIGITAL')],
    'APPLE_STORE': [('APPLE', 'Apple Services (App Store, iCloud+, Apple Music)')],
    'BROADBAND': [('JIOFIBER', 'JioFiber', None, 'Service ID or registered mobile', GENERIC, None),
                  ('AIRTELFIBER', 'Airtel Xstream Fiber', None, 'Account / landline number', GENERIC, None),
                  ('ACT', 'ACT Fibernet', None, 'Account number', GENERIC, None),
                  ('BSNLFTTH', 'BSNL Bharat Fibre / Landline', None, 'Account number', GENERIC, None),
                  ('HATHWAYBB', 'Hathway Broadband', None, 'Customer ID', GENERIC, None),
                  ('EXCITEL', 'Excitel', None, 'Customer ID', GENERIC, None),
                  ('TATAPLAYFIBER', 'Tata Play Fiber', None, 'Subscriber ID', GENERIC, None),
                  ('SPECTRA', 'Spectra', None, 'Account ID', GENERIC, None)],
    'ELECTRICITY': [
        ('APEPDCL', 'APEPDCL (Eastern Power)', 'Andhra Pradesh', 'Service number', GENERIC, None),
        ('APSPDCL', 'APSPDCL (Southern Power)', 'Andhra Pradesh', 'Service number', GENERIC, None),
        ('APCPDCL', 'APCPDCL (Central Power)', 'Andhra Pradesh', 'Service number', GENERIC, None),
        ('TGSPDCL', 'TGSPDCL (Southern Power)', 'Telangana', 'Unique service number', GENERIC, None),
        ('TGNPDCL', 'TGNPDCL (Northern Power)', 'Telangana', 'Unique service number', GENERIC, None),
        ('BESCOM', 'BESCOM', 'Karnataka', 'Account ID', GENERIC, None),
        ('MESCOM', 'MESCOM', 'Karnataka', 'Account ID', GENERIC, None),
        ('HESCOM', 'HESCOM', 'Karnataka', 'Account ID', GENERIC, None),
        ('GESCOM', 'GESCOM', 'Karnataka', 'Account ID', GENERIC, None),
        ('CESCMYS', 'CESC Mysuru', 'Karnataka', 'Account ID', GENERIC, None),
        ('TNPDCL', 'TNPDCL (Tamil Nadu Power Distribution)', 'Tamil Nadu', 'Service number', GENERIC, None),
        ('KSEB', 'KSEB', 'Kerala', 'Consumer number', GENERIC, None),
        ('MSEDCL', 'MSEDCL (Mahavitaran)', 'Maharashtra', 'Consumer number', r'\d{12}', '12 digits'),
        ('ADANIMUM', 'Adani Electricity Mumbai', 'Maharashtra', 'Account number', GENERIC, None),
        ('BEST', 'BEST Mumbai', 'Maharashtra', 'Consumer number', GENERIC, None),
        ('TATAMUM', 'Tata Power Mumbai', 'Maharashtra', 'Consumer number', GENERIC, None),
        ('TORRENT', 'Torrent Power', 'Gujarat', 'Service number', GENERIC, None),
        ('UGVCL', 'UGVCL', 'Gujarat', 'Consumer number', GENERIC, None),
        ('MGVCL', 'MGVCL', 'Gujarat', 'Consumer number', GENERIC, None),
        ('DGVCL', 'DGVCL', 'Gujarat', 'Consumer number', GENERIC, None),
        ('PGVCL', 'PGVCL', 'Gujarat', 'Consumer number', GENERIC, None),
        ('BSESRAJ', 'BSES Rajdhani', 'Delhi', 'CA number', r'\d{9}', '9 digits'),
        ('BSESYAM', 'BSES Yamuna', 'Delhi', 'CA number', r'\d{9}', '9 digits'),
        ('TATADDL', 'Tata Power-DDL', 'Delhi', 'CA number', GENERIC, None),
        ('NDMC', 'NDMC Electricity', 'Delhi', 'Consumer number', GENERIC, None),
        ('PVVNL', 'PVVNL (Paschimanchal)', 'Uttar Pradesh', 'Account number', GENERIC, None),
        ('MVVNL', 'MVVNL (Madhyanchal)', 'Uttar Pradesh', 'Account number', GENERIC, None),
        ('DVVNL', 'DVVNL (Dakshinanchal)', 'Uttar Pradesh', 'Account number', GENERIC, None),
        ('PUVVNL', 'PuVVNL (Purvanchal)', 'Uttar Pradesh', 'Account number', GENERIC, None),
        ('NPCL', 'Noida Power Company', 'Uttar Pradesh', 'Consumer number', GENERIC, None),
        ('JVVNL', 'Jaipur Vidyut Vitran Nigam', 'Rajasthan', 'K number', r'\d{12}', '12 digits'),
        ('AVVNL', 'Ajmer Vidyut Vitran Nigam', 'Rajasthan', 'K number', r'\d{12}', '12 digits'),
        ('JDVVNL', 'Jodhpur Vidyut Vitran Nigam', 'Rajasthan', 'K number', r'\d{12}', '12 digits'),
        ('MPPKVVCL', 'MP Paschim Kshetra (Indore)', 'Madhya Pradesh', 'Consumer number', GENERIC, None),
        ('MPMKVVCL', 'MP Madhya Kshetra (Bhopal)', 'Madhya Pradesh', 'Consumer number', GENERIC, None),
        ('MPPOKVVCL', 'MP Poorv Kshetra (Jabalpur)', 'Madhya Pradesh', 'Consumer number', GENERIC, None),
        ('WBSEDCL', 'WBSEDCL', 'West Bengal', 'Consumer ID', GENERIC, None),
        ('CESC', 'CESC Kolkata', 'West Bengal', 'Customer ID', GENERIC, None),
        ('NBPDCL', 'NBPDCL (North Bihar)', 'Bihar', 'CA number', GENERIC, None),
        ('SBPDCL', 'SBPDCL (South Bihar)', 'Bihar', 'CA number', GENERIC, None),
        ('PSPCL', 'PSPCL', 'Punjab', 'Account number', GENERIC, None),
        ('UHBVN', 'UHBVN', 'Haryana', 'Account number', GENERIC, None),
        ('DHBVN', 'DHBVN', 'Haryana', 'Account number', GENERIC, None),
        ('TPCODL', 'TP Central Odisha', 'Odisha', 'Consumer ID', GENERIC, None),
        ('TPSODL', 'TP Southern Odisha', 'Odisha', 'Consumer ID', GENERIC, None),
        ('TPWODL', 'TP Western Odisha', 'Odisha', 'Consumer ID', GENERIC, None),
        ('TPNODL', 'TP Northern Odisha', 'Odisha', 'Consumer ID', GENERIC, None),
        ('APDCL', 'APDCL', 'Assam', 'Consumer ID', GENERIC, None),
        ('JBVNL', 'JBVNL', 'Jharkhand', 'Consumer number', GENERIC, None),
        ('CSPDCL', 'CSPDCL', 'Chhattisgarh', 'Business partner number', GENERIC, None),
        ('UPCL', 'UPCL', 'Uttarakhand', 'Service connection number', GENERIC, None),
        ('HPSEB', 'HPSEBL', 'Himachal Pradesh', 'Consumer ID', GENERIC, None),
        ('GOAED', 'Goa Electricity Department', 'Goa', 'Contract account number', GENERIC, None),
    ],
    'CREDIT_CARD': [(c, n) for c, n in [
        ('SBI', 'SBI Card'), ('HDFC', 'HDFC Bank'), ('ICICI', 'ICICI Bank'), ('AXIS', 'Axis Bank'),
        ('KOTAK', 'Kotak Mahindra Bank'), ('AMEX', 'American Express'), ('IDFC', 'IDFC FIRST Bank'),
        ('INDUSIND', 'IndusInd Bank'), ('YES', 'YES Bank'), ('AU', 'AU Small Finance Bank'), ('RBL', 'RBL Bank'),
        ('HSBC', 'HSBC India'), ('SC', 'Standard Chartered'), ('BOB', 'BOBCARD'), ('FEDERAL', 'Federal Bank')]],
    'LOAN_REPAYMENT': [(c, n, None, 'Loan account number', r'[A-Za-z0-9/-]{6,25}', None) for c, n in [
        ('HDFCLOAN', 'HDFC Bank Loans'), ('ICICILOAN', 'ICICI Bank Loans'), ('AXISLOAN', 'Axis Bank Loans'),
        ('KOTAKLOAN', 'Kotak Mahindra Bank Loans'), ('SBILOAN', 'State Bank of India Loans'),
        ('IDFCLOAN', 'IDFC FIRST Bank Loans'), ('TATACAP', 'Tata Capital'), ('ABFL', 'Aditya Birla Capital'),
        ('LTFIN', 'L&T Finance'), ('HEROFIN', 'Hero FinCorp'), ('MUTHOOT', 'Muthoot Finance'),
        ('MAHFIN', 'Mahindra Finance'), ('SHRIRAM', 'Shriram Finance'), ('POONAWALLA', 'Poonawalla Fincorp'),
        ('SMFG', 'SMFG India Credit'), ('HOMECREDIT', 'Home Credit India')]],
    'LPG': [(c, n, None, 'LPG ID (17 digits) or registered mobile', r'\d{17}|[6-9]\d{9}', None) for c, n in [
        ('INDANE', 'Indane Gas (Indian Oil)'), ('HPGAS', 'HP Gas'), ('BHARATGAS', 'Bharatgas')]],
    'FASTAG': [(c, n) for c, n in [
        ('ICICIFT', 'ICICI Bank FASTag'), ('HDFCFT', 'HDFC Bank FASTag'), ('SBIFT', 'SBI FASTag'),
        ('AXISFT', 'Axis Bank FASTag'), ('KOTAKFT', 'Kotak Mahindra Bank FASTag'), ('IDFCFT', 'IDFC FIRST Bank FASTag'),
        ('AIRTELFT', 'Airtel Payments Bank FASTag'), ('BOBFT', 'Bank of Baroda FASTag'),
        ('INDUSINDFT', 'IndusInd Bank FASTag'), ('EQUITASFT', 'Equitas Small Finance Bank FASTag')]],
    'ECHALLAN': [(c, n) for c, n in [
        ('PARIVAHAN', 'e-Challan (Parivahan, MoRTH)'), ('DELHITP', 'Delhi Traffic Police'),
        ('MAHATP', 'Maharashtra Traffic Police'), ('BLRTP', 'Bengaluru Traffic Police'),
        ('HYDTP', 'Hyderabad Traffic Police')]],
    'WATER': [(c, n, None, label, GENERIC, None) for c, n, label in [
        ('DJB', 'Delhi Jal Board', 'K number'), ('BWSSB', 'BWSSB Bengaluru', 'RR number'),
        ('HMWSSB', 'HMWSSB Hyderabad', 'CAN number'), ('CMWSSB', 'Chennai Metro Water', 'Consumer number'),
        ('PMCWATER', 'Pune Municipal Corporation – Water', 'Consumer number'),
        ('AMCWATER', 'Ahmedabad Municipal Corporation – Water', 'Tenement number'),
        ('MCGMWATER', 'Brihanmumbai Municipal Corporation – Water', 'Consumer number'),
        ('UJS', 'Uttarakhand Jal Sansthan', 'Consumer number'), ('PHEDRAJ', 'PHED Rajasthan', 'K number'),
        ('INDOREWATER', 'Indore Municipal Corporation – Water', 'Service number')]],
    'PIPED_GAS': [(c, n, None, label, GENERIC, None) for c, n, label in [
        ('MGL', 'Mahanagar Gas', 'CA number'), ('IGL', 'Indraprastha Gas', 'BP number'),
        ('GUJGAS', 'Gujarat Gas', 'Customer ID'), ('ADANIGAS', 'Adani Total Gas', 'Customer ID'),
        ('TORRENTGAS', 'Torrent Gas', 'BP number'), ('MNGL', 'Maharashtra Natural Gas', 'BP number'),
        ('BGL', 'Bhagyanagar Gas', 'Customer ID'), ('SABARMATI', 'Sabarmati Gas', 'Customer ID'),
        ('GAILGAS', 'GAIL Gas', 'Customer ID'), ('HPCLGAS', 'HP Oil Gas (City gas)', 'Customer ID')]],
    'INSURANCE': [(c, n, None, 'Policy number', POLICY, None) for c, n in [
        ('LIC', 'LIC of India'), ('HDFCLIFE', 'HDFC Life'), ('ICICIPRU', 'ICICI Prudential Life'), ('SBILIFE', 'SBI Life'),
        ('AXISMAX', 'Axis Max Life'), ('BAJAJLIFE', 'Bajaj Life'), ('TATAAIA', 'Tata AIA Life'), ('KOTAKLIFE', 'Kotak Life'),
        ('PNBMETLIFE', 'PNB MetLife'), ('CANARAHSBC', 'Canara HSBC Life')]],
    'HEALTH_INSURANCE': [(c, n, None, 'Policy number', POLICY, None) for c, n in [
        ('STARHEALTH', 'Star Health'), ('NIVABUPA', 'Niva Bupa Health'), ('CAREHEALTH', 'Care Health'),
        ('ABHEALTH', 'Aditya Birla Health'), ('MANIPALCIGNA', 'ManipalCigna Health'), ('HDFCERGOHEALTH', 'HDFC ERGO Health'),
        ('ICICILOMBARDHEALTH', 'ICICI Lombard Health'), ('NEWINDIAHEALTH', 'New India Assurance (Health)')]],
    'VEHICLE_INSURANCE': [(c, n, None, 'Policy number', POLICY, None) for c, n in [
        ('HDFCERGO', 'HDFC ERGO General'), ('ICICILOMBARD', 'ICICI Lombard General'), ('DIGIT', 'Go Digit General'),
        ('BAJAJGEN', 'Bajaj General'), ('TATAAIG', 'Tata AIG General'), ('NEWINDIA', 'New India Assurance'),
        ('SBIGEN', 'SBI General'), ('ACKO', 'Acko General')]],
    'EXAM_FEES': [('EXAM_FEES', 'Exam fees (to the board / institute)')],
    'DONATION': [(c, n, None, 'Registered mobile', r'[6-9]\d{9}', None) for c, n in [
        ('AKSHAYAPATRA', 'Akshaya Patra Foundation'), ('CRY', 'CRY – Child Rights and You'), ('HELPAGE', 'HelpAge India'),
        ('SMILE', 'Smile Foundation'), ('GOONJ', 'Goonj'), ('GIVEINDIA', 'GiveIndia'), ('UDAAN', 'Udaan India Foundation'),
        ('OTHERNGO', 'Other registered charity')]],
    'PROPERTY_TAX': [(c, n, None, label, GENERIC, None) for c, n, label in [
        ('GHMC', 'GHMC Hyderabad', 'PTIN'), ('BBMP', 'BBMP Bengaluru', 'Application / SAS number'),
        ('MCGM', 'Brihanmumbai Municipal Corporation', 'Property account number'),
        ('PMC', 'Pune Municipal Corporation', 'Property ID'), ('GCC', 'Greater Chennai Corporation', 'Assessment number'),
        ('MCD', 'Municipal Corporation of Delhi', 'Property ID (UPIC)'),
        ('AMC', 'Ahmedabad Municipal Corporation', 'Tenement number'), ('KMC', 'Kolkata Municipal Corporation', 'Assessee number'),
        ('LMC', 'Lucknow Municipal Corporation', 'House tax number'), ('GVMC', 'GVMC Visakhapatnam', 'Assessment number')]],
    'RENT': [('RENT', 'House rent (to your landlord)')],
    'MAINTENANCE': [('MAINTENANCE', 'Maintenance (to your society)')],
    'EDUCATION': [('EDUCATION', 'Fees (to your institution)')],
    'SCHOOL_FEES': [('SCHOOL_FEES', 'School fees (to the school)')],
    'COLLEGE_FEES': [('COLLEGE_FEES', 'College fees (to the college)')],
    'LANDLINE': [(c, n, None, label, GENERIC, None) for c, n, label in [
        ('BSNL', 'BSNL Landline', 'Phone number with STD code'), ('MTNL', 'MTNL Landline', 'Telephone number'),
        ('AIRTEL', 'Airtel Landline', 'Landline number with STD code'), ('TATATELE', 'Tata Tele Landline', 'Account number')]],
    'SUBSCRIPTION': [(c, n, None, label, GENERIC if label != 'Account email' else r'[^@\s]+@[^@\s]+\.[A-Za-z]{2,}', None)
                     for c, n, label in [
        ('NETFLIX', 'Netflix', 'Account email'), ('PRIMEVIDEO', 'Amazon Prime', 'Account email'),
        ('JIOHOTSTAR', 'JioHotstar', 'Registered mobile or email'), ('SPOTIFY', 'Spotify', 'Account email'),
        ('YTPREMIUM', 'YouTube Premium', 'Account email'), ('NEWSPAPER', 'Newspaper / magazine', 'Subscriber ID'),
        ('OTHER', 'Other subscription', 'Subscription / account ID')]],
}

ACCOUNT_DEFAULTS = {
    'CABLE_TV': ('Customer ID / VC number', GENERIC), 'CREDIT_CARD': ('Last 4 digits', r'\d{4}'),
    'FASTAG': ('Vehicle number', VEHICLE_RE), 'ECHALLAN': ('Vehicle number', VEHICLE_RE),
}


def biller_rows():
    """(category, code, name, state, account_label, account_pattern, account_hint, sort) for the seeder."""
    out = []
    for cat, rows in BILLERS.items():
        for i, r in enumerate(rows, start=1):
            code, name = r[0], r[1]
            state = r[2] if len(r) > 2 else None
            label, pattern = (r[3], r[4]) if len(r) > 4 else ACCOUNT_DEFAULTS.get(cat, ('Account number', GENERIC))
            hint = r[5] if len(r) > 5 else None
            out.append((cat, f'{cat}:{code}', name, state, label, pattern, hint, i))
    return out


CATEGORY_BY_CODE = {c['code']: c for c in CATEGORIES}
GROUP_BY_CODE = {g[0]: g for g in GROUPS}
