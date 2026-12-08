"""Tracked loans: the loan type's own details (property value, price / down payment, gold, moratorium …).

Revision ID: a7e3d9c1b582
Revises: c8a3e5f1d704
Create Date: 2026-12-08 12:00:00

"""
import sqlalchemy as sa
from alembic import op

revision = 'a7e3d9c1b582'
down_revision = 'c8a3e5f1d704'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('tracked_loans', sa.Column('details_json', sa.Text(), nullable=True))


def downgrade():
    op.drop_column('tracked_loans', 'details_json')
