"""Remove Bajaj Finance: the Insta EMI Card issuer and the Bajaj Finance lender

Revision ID: c5e8b2a4d913
Revises: a3c1f0d2b7e4
Create Date: 2026-12-02 13:00:00

Data only, no schema change. Rows that belong to Bajaj Finance alone are deleted:
link attempts, linked cards / loans with no payments, and the two master-data rows.
A Bajaj card or loan that has payments is kept for the payment history but unlinked
(card REMOVED, loan UNLINKED), and its master-data row is then kept but hidden.
Other cards, loans and payments are not touched.

Downgrade does nothing: deleted rows cannot be restored, and the seeders no longer
list Bajaj Finance.
"""
from alembic import op
import sqlalchemy as sa


revision = 'c5e8b2a4d913'
down_revision = 'a3c1f0d2b7e4'
branch_labels = None
depends_on = None


def _scalar(conn, sql, **params):
    return conn.execute(sa.text(sql), params).scalar()


def _remove_card_provider(conn):
    pid = _scalar(conn, "SELECT provider_id FROM card_providers WHERE code = 'BAJAJ'")
    if pid is None:
        return
    conn.execute(sa.text('DELETE FROM card_link_attempts WHERE provider_id = :pid'), {'pid': pid})

    cards = conn.execute(sa.text('SELECT card_id, user_id, is_primary FROM linked_cards WHERE provider_id = :pid'),
                         {'pid': pid}).fetchall()
    for card_id, user_id, is_primary in cards:
        paid = _scalar(conn, 'SELECT COUNT(*) FROM loan_payments WHERE linked_card_id = :cid', cid=card_id)
        if paid:
            conn.execute(sa.text("UPDATE linked_cards SET status = 'REMOVED', is_primary = :f WHERE card_id = :cid"),
                         {'f': False, 'cid': card_id})
        else:
            conn.execute(sa.text('DELETE FROM linked_cards WHERE card_id = :cid'), {'cid': card_id})
        if is_primary:
            # Same rule as removing a card in the app: the oldest remaining card becomes primary.
            nxt = _scalar(conn, "SELECT card_id FROM linked_cards WHERE user_id = :uid AND status = 'LINKED' "
                                'ORDER BY created_on, card_id LIMIT 1', uid=user_id)
            if nxt is not None:
                conn.execute(sa.text('UPDATE linked_cards SET is_primary = :t WHERE card_id = :cid'),
                             {'t': True, 'cid': nxt})

    if _scalar(conn, 'SELECT COUNT(*) FROM linked_cards WHERE provider_id = :pid', pid=pid):
        conn.execute(sa.text("UPDATE card_providers SET status = 'INACTIVE' WHERE provider_id = :pid"), {'pid': pid})
    else:
        conn.execute(sa.text('DELETE FROM card_providers WHERE provider_id = :pid'), {'pid': pid})


def _remove_loan_provider(conn):
    pid = _scalar(conn, "SELECT provider_id FROM loan_providers WHERE code = 'BAJAJ_FINANCE'")
    if pid is None:
        return
    conn.execute(sa.text('DELETE FROM loan_link_attempts WHERE provider_id = :pid'), {'pid': pid})

    loans = conn.execute(sa.text('SELECT loan_id FROM loan_accounts WHERE provider_id = :pid'), {'pid': pid}).fetchall()
    for (loan_id,) in loans:
        if _scalar(conn, 'SELECT COUNT(*) FROM loan_payments WHERE loan_id = :lid', lid=loan_id):
            conn.execute(sa.text("UPDATE loan_accounts SET status = 'UNLINKED' WHERE loan_id = :lid"), {'lid': loan_id})
        else:
            conn.execute(sa.text('DELETE FROM loan_accounts WHERE loan_id = :lid'), {'lid': loan_id})

    if _scalar(conn, 'SELECT COUNT(*) FROM loan_accounts WHERE provider_id = :pid', pid=pid):
        conn.execute(sa.text('UPDATE loan_providers SET is_active = :f WHERE provider_id = :pid'),
                     {'f': False, 'pid': pid})
    else:
        conn.execute(sa.text('DELETE FROM loan_providers WHERE provider_id = :pid'), {'pid': pid})


def upgrade():
    conn = op.get_bind()
    _remove_card_provider(conn)
    _remove_loan_provider(conn)


def downgrade():
    pass
