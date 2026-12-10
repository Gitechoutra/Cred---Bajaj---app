"""Credit card → own bank account transfers (Bills → Other Bills → Pay / Transfer).

bank_accounts   the customer's own bank accounts, verified by the transfer provider (account number
                encrypted, shown masked; the name the bank holds must match the customer's name)
card_transfers  every transfer: the linked credit card charged, the verified bank account credited,
                the bill it was made for, and the provider's server-confirmed status

A transfer is SUCCESS only when the provider confirmed it server-to-server (signed webhook or a
status call). It is never inferred from the browser, and nothing is recorded when no authorised
provider is configured.
"""

import sqlalchemy as sa
from sqlalchemy.orm import relationship

from portal.database import Base
from .base import CrudMixin, utcnow, new_public_id


class BankAccountStatus:
    VERIFIED = 'VERIFIED'          # the provider confirmed the account and the holder's name
    FAILED = 'FAILED'              # account not found, closed, or held in another name
    REMOVED = 'REMOVED'            # removed by the customer (kept for past transfers' receipts)


class TransferStatus:
    CREATED = 'CREATED'            # created at the provider, customer has not paid yet
    PROCESSING = 'PROCESSING'      # card charged / being credited to the bank account
    SUCCESS = 'SUCCESS'            # provider confirmed the bank account was credited
    FAILED = 'FAILED'              # declined, or the credit failed (provider reverses the charge)
    CANCELLED = 'CANCELLED'        # abandoned before any charge

    OPEN = [CREATED, PROCESSING]
    ALL = [CREATED, PROCESSING, SUCCESS, FAILED, CANCELLED]


class BankAccounts(CrudMixin, Base):
    __tablename__ = 'bank_accounts'
    __table_args__ = (sa.UniqueConstraint('user_id', 'account_hash', name='uq_bank_account_user_hash'),)

    bank_account_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)

    holder_name = sa.Column(sa.String(100), nullable=True)                 # as entered by the customer
    name_at_bank = sa.Column(sa.String(100), nullable=True)                # as returned by the provider
    account_number_encrypted = sa.Column(sa.Text, nullable=True)           # erased with the account
    account_hash = sa.Column(sa.String(64), nullable=False)                # blind index (duplicates)
    last4 = sa.Column(sa.String(4), nullable=False)
    ifsc = sa.Column(sa.String(11), nullable=False)
    bank_name = sa.Column(sa.String(100), nullable=True)

    status = sa.Column(sa.String(20), nullable=False, index=True)
    provider = sa.Column(sa.String(30), nullable=False)
    verification_ref = sa.Column(sa.String(80), nullable=True)
    failure_reason = sa.Column(sa.String(255), nullable=True)
    verified_at = sa.Column(sa.DateTime, nullable=True)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


class CardTransfers(CrudMixin, Base):
    __tablename__ = 'card_transfers'
    __table_args__ = (
        sa.UniqueConstraint('user_id', 'idempotency_key', name='uq_card_transfer_idempotency'),
        sa.CheckConstraint('amount > 0', name='ck_card_transfer_amount_pos'),
    )

    transfer_id = sa.Column(sa.Integer, primary_key=True, autoincrement=True)
    public_id = sa.Column(sa.String(32), unique=True, nullable=False, default=new_public_id)
    user_id = sa.Column(sa.Integer, sa.ForeignKey('users.user_id'), nullable=False, index=True)
    card_id = sa.Column(sa.Integer, sa.ForeignKey('linked_cards.card_id'), nullable=False, index=True)
    bank_account_id = sa.Column(sa.Integer, sa.ForeignKey('bank_accounts.bank_account_id'), nullable=False, index=True)
    saved_biller_id = sa.Column(sa.Integer, sa.ForeignKey('saved_billers.saved_biller_id', ondelete='SET NULL'),
                                nullable=True, index=True)

    # Snapshot of the bill at the time of the transfer (the saved bill may be edited or deleted later).
    bill_name = sa.Column(sa.String(120), nullable=True)
    bill_category = sa.Column(sa.String(30), nullable=True)

    amount = sa.Column(sa.Numeric(14, 2), nullable=False)                  # credited to the bank account
    fee = sa.Column(sa.Numeric(14, 2), nullable=False, default=0)
    total = sa.Column(sa.Numeric(14, 2), nullable=False)                   # charged to the card
    currency = sa.Column(sa.String(3), nullable=False, default='INR')
    # Money breakdown (helpers/fees.py): total = amount + fee + provider_charge + tax − discount.
    tax = sa.Column(sa.Numeric(14, 2), nullable=False, default=0, server_default='0')
    provider_charge = sa.Column(sa.Numeric(14, 2), nullable=False, default=0, server_default='0')
    discount = sa.Column(sa.Numeric(14, 2), nullable=False, default=0, server_default='0')
    fee_snapshot = sa.Column(sa.JSON, nullable=True)                      # the rule this was priced with

    provider = sa.Column(sa.String(30), nullable=False)
    provider_mode = sa.Column(sa.String(10), nullable=False, default='test')
    txn_ref = sa.Column(sa.String(40), unique=True, nullable=False)          # our reference = transaction ID
    provider_ref = sa.Column(sa.String(80), unique=True, nullable=True)
    status = sa.Column(sa.String(20), nullable=False, default=TransferStatus.CREATED, index=True)
    failure_reason = sa.Column(sa.String(255), nullable=True)
    bank_ref = sa.Column(sa.String(80), nullable=True)                     # UTR of the bank credit
    charged_card_last4 = sa.Column(sa.String(4), nullable=True)            # as reported by the provider
    verified_via = sa.Column(sa.String(30), nullable=True)                 # WEBHOOK | STATUS_CHECK

    idempotency_key = sa.Column(sa.String(64), nullable=False)
    created_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = sa.Column(sa.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    completed_at = sa.Column(sa.DateTime, nullable=True)
    last_reconciled_at = sa.Column(sa.DateTime, nullable=True)

    card = relationship('LinkedCards')
    bank_account = relationship('BankAccounts')
    saved_biller = relationship('SavedBillers')
