"""Pay several bills in one payment ("basket").

Every bill keeps its own bill_payments row (own receipt, biller payment and refund). The rows of one basket share the
gateway's order and payment ids, so those two columns stop being unique; they stay indexed. The app still refuses a
gateway payment id that belongs to a different order. No rows are changed or removed.

Revision ID: d4a8e2f6b913
Revises: c9f2a5d7e130
Create Date: 2026-12-22 15:00:00

"""
import sqlalchemy as sa
from alembic import op

revision = 'd4a8e2f6b913'
down_revision = 'c9f2a5d7e130'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('bill_payments', sa.Column('basket_ref', sa.String(40), nullable=True))
    op.add_column('bill_payments', sa.Column('charged_total', sa.Numeric(14, 2), nullable=True))
    op.create_index('ix_bill_payments_basket_ref', 'bill_payments', ['basket_ref'])
    op.create_index('ix_bill_payments_provider_order_id', 'bill_payments', ['provider_order_id'])
    op.create_index('ix_bill_payments_provider_payment_id', 'bill_payments', ['provider_payment_id'])
    op.drop_constraint('provider_order_id', 'bill_payments', type_='unique')
    op.drop_constraint('provider_payment_id', 'bill_payments', type_='unique')


def downgrade():
    # Fails if a basket was paid (its rows share ids): those rows must be kept, so that is deliberate.
    op.create_unique_constraint('provider_payment_id', 'bill_payments', ['provider_payment_id'])
    op.create_unique_constraint('provider_order_id', 'bill_payments', ['provider_order_id'])
    op.drop_index('ix_bill_payments_provider_payment_id', 'bill_payments')
    op.drop_index('ix_bill_payments_provider_order_id', 'bill_payments')
    op.drop_index('ix_bill_payments_basket_ref', 'bill_payments')
    op.drop_column('bill_payments', 'charged_total')
    op.drop_column('bill_payments', 'basket_ref')
