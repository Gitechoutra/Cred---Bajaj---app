"""The payment gateway behind bill payments.

PAYMENT_GATEWAY chooses who collects NEW payments (razorpay | cashfree). Every payment remembers its own gateway
(bill_payments.provider): checking, cancelling and refunding always go back to the one that took the money, so the
two never share ids or checks and changing the setting cannot strand an older payment.
"""

from decimal import Decimal, InvalidOperation

from portal.helpers import cashfree as cf
from portal.helpers import razorpay_gateway as rz
from portal.helpers.gateway_base import GatewayError
from portal.helpers.validators import money
from portal.settings import config, app_logger

BANK_METHODS = 'upi,nb,dc'                                            # Cashfree checkout codes


def _amount(v):
    try:
        return Decimal(str(v)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _unexpected(label):
    app_logger.error(f'[gateway] {label} returned an unexpected order')
    return GatewayError('Payment provider returned an unexpected order.')


class Cashfree:
    code, label, hint = 'CASHFREE', 'Cashfree', 'CASHFREE_APP_ID / CASHFREE_SECRET_KEY / CASHFREE_ENV'
    where, env = 'portal/helpers/cashfree.py', ['CASHFREE_APP_ID', 'CASHFREE_SECRET_KEY', 'CASHFREE_ENV']

    @staticmethod
    def configured():
        return bool(config.get('CASHFREE_APP_ID') and config.get('CASHFREE_SECRET_KEY'))

    @staticmethod
    def environment():
        return cf.environment()

    @classmethod
    def _checkout(cls, txn, session_id):
        return {'provider': cls.code, 'environment': cls.environment(), 'order_id': txn.provider_order_id,
                'payment_session_id': session_id, 'amount': money(txn.total), 'currency': txn.currency}

    @classmethod
    def create(cls, txn, user, *, note, tags, key, return_path):
        order = cf.create_order(
            order_id=txn.provider_order_id, amount=txn.total, customer_id=user.public_id,
            phone=(user.mobile_number or '')[-10:], email=user.email, name=user.full_name, note=note, tags=tags,
            idempotency_key=cf.idempotency_uuid(user.public_id, 'bill:' + key), return_path=return_path,
            payment_methods=BANK_METHODS if txn.pay_from == 'BANK' else None)
        if order.get('order_id') != txn.provider_order_id or _amount(order.get('order_amount')) != txn.total \
                or not order.get('payment_session_id'):
            raise _unexpected(cls.label)
        return cls._checkout(txn, order['payment_session_id'])

    @classmethod
    def resume(cls, txn, user, note):
        order = cf.fetch_order(txn.provider_order_id)
        return cls._checkout(txn, order.get('payment_session_id') if order.get('order_status') == 'ACTIVE' else None)

    @classmethod
    def closed(cls, txn):
        return cls._checkout(txn, None)

    @staticmethod
    def payments(txn):
        return cf.fetch_order_payments(txn.provider_order_id)

    @staticmethod
    def refund(txn, *, refund_id, amount, note):
        """(the gateway's refund id, SUCCESS | PENDING | FAILED | …)"""
        res = cf.create_refund(txn.provider_order_id, refund_id=refund_id, amount=amount, note=note) or {}
        return res.get('cf_refund_id'), res.get('refund_status')

    @staticmethod
    def refund_status(r):
        return (cf.fetch_refund(r.payment.provider_order_id, r.refund_id) or {}).get('refund_status')


class Razorpay:
    code, label, hint = 'RAZORPAY', 'Razorpay', 'RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET / PAYMENT_MODE'
    where, env = 'portal/helpers/razorpay_gateway.py', ['RAZORPAY_KEY_ID', 'RAZORPAY_KEY_SECRET', 'RAZORPAY_WEBHOOK_SECRET']

    configured = staticmethod(rz.configured)

    @staticmethod
    def environment():
        return 'production' if rz.mode() == 'live' else 'sandbox'

    @classmethod
    def _checkout(cls, txn, options):
        return {'provider': cls.code, 'environment': cls.environment(), 'order_id': txn.provider_order_id,
                'payment_session_id': None, 'options': options, 'amount': money(txn.total), 'currency': txn.currency}

    @classmethod
    def _open(cls, txn, user, note):
        return cls._checkout(txn, rz.checkout_options(
            order_id=txn.provider_order_id, amount=txn.total, description=note, name=user.full_name, email=user.email,
            phone=(user.mobile_number or '')[-10:], pay_from=txn.pay_from))

    @classmethod
    def create(cls, txn, user, *, note, tags, key, return_path):
        order = rz.create_order(receipt=txn.receipt_number, amount=txn.total, notes=tags)
        if not str(order.get('id') or '').startswith('order_') or order.get('amount') != rz.paise(txn.total) \
                or order.get('currency') != txn.currency:
            raise _unexpected(cls.label)
        txn.provider_order_id = order['id'][:64]                       # Razorpay names its own orders
        return cls._open(txn, user, note)

    @classmethod
    def resume(cls, txn, user, note):
        return cls._open(txn, user, note) if rz.fetch_order(txn.provider_order_id).get('status') == 'created' else cls.closed(txn)

    @classmethod
    def closed(cls, txn):
        return cls._checkout(txn, None)

    @staticmethod
    def payments(txn):
        return rz.fetch_order_payments(txn.provider_order_id)

    @staticmethod
    def refund(txn, *, refund_id, amount, note):
        res = rz.create_refund(txn.provider_payment_id, refund_id=refund_id, amount=amount, note=note)
        return res.get('id'), rz.REFUND_STATUS.get(res.get('status'))

    @staticmethod
    def refund_status(r):
        res = rz.fetch_refund(r.payment.provider_payment_id, r.refund_id, r.provider_ref)
        return rz.REFUND_STATUS.get(res.get('status'))


GATEWAYS = {g.code: g for g in (Cashfree, Razorpay)}


def active():
    """Who collects new payments."""
    return GATEWAYS.get(str(config.get('PAYMENT_GATEWAY') or '').upper(), Cashfree)


def for_payment(txn):
    """The gateway this payment was made with."""
    return GATEWAYS[txn.provider]


def status():
    g = active()
    ok, env = g.configured(), g.environment()
    return {'configured': ok, 'environment': env if ok else None, 'mode': ('live' if env == 'production' else 'test') if ok else None,
            'provider': g.code, 'label': g.label}
