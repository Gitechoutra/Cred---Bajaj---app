"""Password login with an emailed one-time code

Revision ID: d8f3a1c6e702
Revises: c5e8b2a4d913
Create Date: 2026-12-02 15:00:00

users gains a nullable password_hash / password_set_at (existing rows keep NULL until a
password is set with `flask set-password`). login_challenges holds one row per login
attempt: the hashed code, its expiry, attempts and sends.
"""
from alembic import op
import sqlalchemy as sa


revision = 'd8f3a1c6e702'
down_revision = 'c5e8b2a4d913'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users', schema=None) as t:
        t.add_column(sa.Column('password_hash', sa.String(length=255), nullable=True))
        t.add_column(sa.Column('password_set_at', sa.DateTime(), nullable=True))

    op.create_table(
        'login_challenges',
        sa.Column('challenge_id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('public_id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=254), nullable=False),
        sa.Column('otp_hash', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('send_count', sa.Integer(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('last_sent_at', sa.DateTime(), nullable=False),
        sa.Column('verified_at', sa.DateTime(), nullable=True),
        sa.Column('ip_address', sa.String(length=64), nullable=True),
        sa.Column('created_on', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id']),
        sa.PrimaryKeyConstraint('challenge_id'),
        sa.UniqueConstraint('public_id'),
    )
    with op.batch_alter_table('login_challenges', schema=None) as t:
        t.create_index(t.f('ix_login_challenges_user_id'), ['user_id'], unique=False)
        t.create_index(t.f('ix_login_challenges_created_on'), ['created_on'], unique=False)


def downgrade():
    with op.batch_alter_table('login_challenges', schema=None) as t:
        t.drop_index(t.f('ix_login_challenges_created_on'))
        t.drop_index(t.f('ix_login_challenges_user_id'))
    op.drop_table('login_challenges')
    with op.batch_alter_table('users', schema=None) as t:
        t.drop_column('password_set_at')
        t.drop_column('password_hash')
