"""Every outside service the app uses or is ready to use, and how far along each one is.

    READY                working now with live credentials
    SANDBOX              working now in test mode (no real money / console delivery)
    INTEGRATION_PENDING  the code has a place for it (see `where`); a provider contract and adapter are needed
    UNSUPPORTED          not possible for a third-party app like this one

`env` names the settings an adapter needs — never their values. See README.md next to this file for
how to write an adapter (interface, errors, timeouts, retries, logging).
"""

from portal.settings import config

READY, SANDBOX, PENDING, UNSUPPORTED = 'READY', 'SANDBOX', 'INTEGRATION_PENDING', 'UNSUPPORTED'


def _has(*keys):
    return all(config.get(k) for k in keys)


def catalogue():
    from portal.helpers.cashfree import environment
    from portal.helpers.email import email_configured
    from portal.helpers.sms import sms_configured
    from portal.providers.bill_pay import registry as bills
    from portal.providers.card_transfer import registry as transfers

    def bill(*codes):
        return READY if any(bills.get_provider(c) for c in codes) else PENDING
    gateway = PENDING
    if _has('CASHFREE_APP_ID', 'CASHFREE_SECRET_KEY'):
        gateway = READY if environment() == 'production' else SANDBOX
    transfer = READY if transfers.get_provider() else PENDING
    bbps = 'portal/providers/bill_pay'
    base = 'portal/integrations/base.py'

    def row(key, name, status, where, env, note):
        return {'key': key, 'name': name, 'status': status, 'where': where, 'env': env, 'note': note}
    return [
        row('gateway', 'Payment gateway (Cashfree)', gateway, 'portal/helpers/cashfree.py', ['CASHFREE_APP_ID', 'CASHFREE_SECRET_KEY', 'CASHFREE_ENV'],
            'Collects card payments and makes refunds.'),
        row('bbps', 'BBPS bill payments', bill('ELECTRICITY'), bbps, ['BILLPAY_PROVIDER'], 'Pays billers. Needs a contract with a BBPS agent institution.'),
        row('recharge', 'Mobile recharge', bill('MOBILE_PREPAID'), bbps, ['BILLPAY_PROVIDER'], 'Plans and recharges, through the same adapter.'),
        row('dth', 'DTH and cable TV', bill('DTH', 'CABLE_TV'), bbps, ['BILLPAY_PROVIDER'], 'Through the same adapter.'),
        row('electricity', 'Electricity bills', bill('ELECTRICITY'), bbps, ['BILLPAY_PROVIDER'], 'Through the same adapter.'),
        row('rent', 'Rent payments', bill('RENT'), bbps, ['BILLPAY_PROVIDER'], 'Needs a payout partner that supports rent on card.'),
        row('education', 'Education fees', bill('SCHOOL_FEES', 'EDUCATION'), bbps, ['BILLPAY_PROVIDER'], 'Needs a payout partner that supports fees on card.'),
        row('bank_transfer', 'Card to own bank account', transfer, 'portal/providers/card_transfer', ['CARD_TRANSFER_PROVIDER'],
            'Needs a provider authorised for card-funded transfers.'),
        row('beneficiary', 'Bank account verification', transfer, 'portal/providers/card_transfer', ['CARD_TRANSFER_PROVIDER'],
            'Penny-drop check of the account holder, by the transfer provider.'),
        row('upi', 'UPI payments', UNSUPPORTED, 'frontend/src/app/utils/upi.js', [],
            'Only banks and licensed payment apps can move UPI money. Kredo opens the customer’s own UPI app and never claims the result.'),
        row('card_data', 'Credit card data', PENDING, base, ['CARD_DATA_PROVIDER'], 'Limits, outstanding and transactions from an issuer or Account Aggregator. Entered by hand today.'),
        row('statements', 'Card statements', PENDING, base, ['CARD_DATA_PROVIDER'], 'Statement fetch or parsing. Entered by hand today.'),
        row('bank_info', 'Bank account information', PENDING, base, ['ACCOUNT_AGGREGATOR_PROVIDER'], 'Through a licensed Account Aggregator, with the customer’s consent.'),
        row('bureau', 'Credit bureau', PENDING, base, ['CREDIT_BUREAU_PROVIDER'], 'Scores are typed in by the customer and shown as not verified.'),
        row('kyc', 'KYC', PENDING, base, ['KYC_PROVIDER'], 'PAN / Aadhaar checks through a licensed KYC agency. Not collected today.'),
        row('email', 'Email', READY if email_configured() and (config.get('EMAIL_PROVIDER') or '').lower() != 'console'
            else SANDBOX if email_configured() else PENDING, 'portal/helpers/email.py', ['EMAIL_PROVIDER', 'SMTP_HOST'], 'Verification codes, reminders and alerts.'),
        row('sms', 'SMS', READY if sms_configured() and (config.get('SMS_PROVIDER') or '').lower() != 'console'
            else SANDBOX if sms_configured() else PENDING, 'portal/helpers/sms.py', ['SMS_PROVIDER'], 'OTPs for linking cards.'),
    ]
