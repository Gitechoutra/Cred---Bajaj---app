"""Safer payments and sign-in: how a bill is paid, confirmed cards, sign-in codes for new devices.

Only adds columns and one table; nothing existing is changed or removed.

Revision ID: c9f2a5d7e130
Revises: b6e1d4c8f027
Create Date: 2026-12-11 10:00:00

"""
import sqlalchemy as sa
from alembic import op

revision = 'c9f2a5d7e130'
down_revision = 'b6e1d4c8f027'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('bill_payments', sa.Column('pay_from', sa.String(8), nullable=True))
    op.add_column('linked_cards', sa.Column('confirmed_at', sa.DateTime(), nullable=True))
    op.add_column('login_challenges', sa.Column('purpose', sa.String(12), nullable=False, server_default='SIGNUP'))
    op.create_table(
        'trusted_devices',
        sa.Column('trusted_device_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False),
        sa.Column('user_agent', sa.String(255), nullable=True),
        sa.Column('last_used_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('created_on', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('trusted_device_id'),
        sa.UniqueConstraint('user_id', 'token_hash', name='uq_trusted_device'),
    )


def downgrade():
    op.drop_table('trusted_devices')
    op.drop_column('login_challenges', 'purpose')
    op.drop_column('linked_cards', 'confirmed_at')
    op.drop_column('bill_payments', 'pay_from')
