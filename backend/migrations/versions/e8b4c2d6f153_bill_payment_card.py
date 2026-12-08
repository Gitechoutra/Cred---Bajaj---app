"""Bill payments: the linked credit card the customer chose, and the card Cashfree charged.

Revision ID: e8b4c2d6f153
Revises: d1f6a8c3e297
Create Date: 2026-12-08 16:00:00

"""
import sqlalchemy as sa
from alembic import op

revision = 'e8b4c2d6f153'
down_revision = 'd1f6a8c3e297'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('bill_payments') as t:
        t.add_column(sa.Column('card_id', sa.Integer(), nullable=True))
        t.add_column(sa.Column('card_last4_used', sa.String(length=4), nullable=True))
        t.create_index('ix_bill_payments_card_id', ['card_id'], unique=False)
        t.create_foreign_key('fk_bill_payments_card_id', 'linked_cards', ['card_id'], ['card_id'])


def downgrade():
    with op.batch_alter_table('bill_payments') as t:
        t.drop_constraint('fk_bill_payments_card_id', type_='foreignkey')
        t.drop_index('ix_bill_payments_card_id')
        t.drop_column('card_last4_used')
        t.drop_column('card_id')
