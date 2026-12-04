"""Merge the two branches added in parallel on top of a9c4e2f7b1d6:
card-to-bank transfers (b5e1c7d3f902) and card bills / reminders / support (b2d8f4a6c913).

No schema change: it only joins the two histories so there is a single head again, whichever
of the two a database already has.

Revision ID: c8a3e5f1d704
Revises: b2d8f4a6c913, b5e1c7d3f902
Create Date: 2026-12-04 15:00:00

"""

revision = 'c8a3e5f1d704'
down_revision = ('b2d8f4a6c913', 'b5e1c7d3f902')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
