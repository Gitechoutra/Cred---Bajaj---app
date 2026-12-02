"""Forgot password (password_resets) and account deletion (users.deleted_at)

Revision ID: d4b8f1c2e905
Revises: c7d2e9a41f60
Create Date: 2026-12-02 17:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'd4b8f1c2e905'
down_revision = 'c7d2e9a41f60'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'password_resets',
        sa.Column('reset_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=254), nullable=False),
        sa.Column('otp_hash', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('send_count', sa.Integer(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('last_sent_at', sa.DateTime(), nullable=False),
        sa.Column('used_at', sa.DateTime(), nullable=True),
        sa.Column('ip_address', sa.String(length=64), nullable=True),
        sa.Column('created_on', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('reset_id'),
        sa.UniqueConstraint('public_id'),
    )
    with op.batch_alter_table('password_resets') as t:
        t.create_index('ix_password_resets_user_id', ['user_id'], unique=False)
        t.create_index('ix_password_resets_created_on', ['created_on'], unique=False)
    with op.batch_alter_table('users') as t:
        t.add_column(sa.Column('deleted_at', sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table('users') as t:
        t.drop_column('deleted_at')
    op.drop_table('password_resets')
