"""Mobile verification (users.mobile_verified_at, otp_verifications.user_id) and optional card step
(users.card_step_skipped_at)

Revision ID: a9c4e2f7b1d6
Revises: f3b7d1e9a425
Create Date: 2026-12-04 10:00:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'a9c4e2f7b1d6'
down_revision = 'f3b7d1e9a425'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users') as t:
        t.add_column(sa.Column('mobile_verified_at', sa.DateTime(), nullable=True))
        t.add_column(sa.Column('card_step_skipped_at', sa.DateTime(), nullable=True))
    with op.batch_alter_table('otp_verifications') as t:
        t.add_column(sa.Column('user_id', sa.Integer(), nullable=True))
        t.create_foreign_key('fk_otp_verifications_user_id', 'users', ['user_id'], ['user_id'])
        t.create_index('ix_otp_verifications_user_id', ['user_id'], unique=False)
    # Users who linked a card already proved their mobile with that card's SMS OTP.
    op.execute("""
        UPDATE users SET mobile_verified_at = (
            SELECT MIN(lc.verified_at) FROM linked_cards lc WHERE lc.user_id = users.user_id)
        WHERE mobile_number IS NOT NULL
          AND EXISTS (SELECT 1 FROM linked_cards lc WHERE lc.user_id = users.user_id AND lc.verified_at IS NOT NULL)
    """)


def downgrade():
    with op.batch_alter_table('otp_verifications') as t:
        t.drop_index('ix_otp_verifications_user_id')
        t.drop_constraint('fk_otp_verifications_user_id', type_='foreignkey')
        t.drop_column('user_id')
    with op.batch_alter_table('users') as t:
        t.drop_column('card_step_skipped_at')
        t.drop_column('mobile_verified_at')
