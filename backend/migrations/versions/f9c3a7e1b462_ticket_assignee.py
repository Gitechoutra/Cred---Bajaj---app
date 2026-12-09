"""Support tickets: the staff member a ticket is assigned to.

Revision ID: f9c3a7e1b462
Revises: e8b4c2d6f153
Create Date: 2026-12-09 10:00:00

"""
import sqlalchemy as sa
from alembic import op

revision = 'f9c3a7e1b462'
down_revision = 'e8b4c2d6f153'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('support_tickets') as t:
        t.add_column(sa.Column('assigned_to', sa.Integer(), nullable=True))
        t.add_column(sa.Column('assigned_at', sa.DateTime(), nullable=True))
        t.create_index('ix_support_tickets_assigned_to', ['assigned_to'], unique=False)
        t.create_foreign_key('fk_support_tickets_assigned_to', 'users', ['assigned_to'], ['user_id'])


def downgrade():
    with op.batch_alter_table('support_tickets') as t:
        t.drop_constraint('fk_support_tickets_assigned_to', type_='foreignkey')
        t.drop_index('ix_support_tickets_assigned_to')
        t.drop_column('assigned_at')
        t.drop_column('assigned_to')
