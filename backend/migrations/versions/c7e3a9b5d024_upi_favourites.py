"""Starred UPI IDs on Scan & pay. Only adds one table.

Revision ID: c7e3a9b5d024
Revises: b6d2f8a4c913
Create Date: 2026-12-23 16:30:00

"""
import sqlalchemy as sa
from alembic import op

revision = 'c7e3a9b5d024'
down_revision = 'b6d2f8a4c913'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'upi_favourites',
        sa.Column('favourite_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('payee_vpa', sa.String(320), nullable=False),
        sa.Column('payee_name', sa.String(80), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('favourite_id'),
        sa.UniqueConstraint('public_id'),
        sa.UniqueConstraint('user_id', 'payee_vpa', name='uq_upi_favourite'),
    )
    op.create_index('ix_upi_favourites_user_id', 'upi_favourites', ['user_id'])


def downgrade():
    op.drop_index('ix_upi_favourites_user_id', table_name='upi_favourites')
    op.drop_table('upi_favourites')
