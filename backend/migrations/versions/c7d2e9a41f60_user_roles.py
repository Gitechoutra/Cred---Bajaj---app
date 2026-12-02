"""User roles (USER / ADMIN / SUPPORT); mobile number optional for staff accounts

Revision ID: c7d2e9a41f60
Revises: a3c1f0d2b7e4
Create Date: 2026-12-02 16:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'c7d2e9a41f60'
down_revision = 'a3c1f0d2b7e4'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users') as t:
        t.add_column(sa.Column('role', sa.String(length=20), nullable=False, server_default='USER'))
        t.create_index('ix_users_role', ['role'], unique=False)
        t.alter_column('mobile_number', existing_type=sa.String(length=16), nullable=True)


def downgrade():
    # Staff accounts have no mobile number; remove them before making it required again.
    op.execute("DELETE FROM user_sessions WHERE user_id IN (SELECT user_id FROM users WHERE role <> 'USER')")
    op.execute("DELETE FROM audit_logs WHERE user_id IN (SELECT user_id FROM users WHERE role <> 'USER')")
    op.execute("DELETE FROM users WHERE role <> 'USER'")
    with op.batch_alter_table('users') as t:
        t.alter_column('mobile_number', existing_type=sa.String(length=16), nullable=False)
        t.drop_index('ix_users_role')
        t.drop_column('role')
