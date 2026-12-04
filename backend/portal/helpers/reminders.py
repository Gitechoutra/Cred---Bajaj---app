"""
Due-date reminders by email.

Every run (daily, see portal/scheduler.py, or `python manage.py send-reminders`) collects each
customer's upcoming dues — credit-card bills, saved bills (incl. rent and subscriptions), tracked
loans / EMIs and lender-linked loans — and sends ONE digest email listing the items that reached a
reminder point today:

    D5       2–5 days before the due date
    D1       the day before
    D0       on the due date
    OVERDUE  1–30 days after the due date (once)

Each (item, due date, reminder point) is sent at most once: a reminder_logs row is claimed with a
unique key before sending, so a second run, a second worker or a restart never duplicates it.
Customers choose in Settings → Notifications (all reminders, or cards / bills / loans).
"""

import html
from datetime import date

from sqlalchemy.exc import IntegrityError

from portal import db
from portal.helpers.card_bills import remaining
from portal.helpers.email import email_configured, send_email
from portal.helpers.emi import summarize, today_ist
from portal.helpers.validators import money
from portal.models.card_bills import CardBills, CardBillStatus
from portal.models.linked_cards import LinkedCardStatus
from portal.models.loan_accounts import LoanAccounts, LoanLinkStatus
from portal.models.reminders import ReminderLogs
from portal.models.users import UserRole, Users, UserStatus
from portal.settings import app_logger, config

ORDER = {'OVERDUE': 0, 'D0': 1, 'D1': 2, 'D5': 3}


def inr(v):
    """₹ amount with Indian digit grouping: 2540000 → ₹25,40,000.00"""
    whole, _, paise = money(v).partition('.')
    neg, whole = whole.startswith('-'), whole.lstrip('-')
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = ','.join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        whole = f'{head},{tail}'
    return f"{'-' if neg else ''}₹{whole}.{paise}"


def milestone(due: date, today: date):
    days = (due - today).days
    if 2 <= days <= 5:
        return 'D5'
    if days == 1:
        return 'D1'
    if days == 0:
        return 'D0'
    if -30 <= days <= -1:
        return 'OVERDUE'
    return None


def due_items(user, today: date):
    """Everything with a due date for this user, filtered by their reminder preferences."""
    from portal.models.bill_pay import SavedBillers
    from portal.models.tracked_loans import TrackedLoans, TrackedLoanStatus
    from portal.routes.bills.routes import CATEGORY_BY_CODE
    from portal.routes.tracked.routes import PRODUCTS
    items = []
    if user.remind_cards:
        for b in CardBills.query.filter_by(user_id=user.user_id, status=CardBillStatus.OPEN):
            card = b.card
            if card is None or card.status != LinkedCardStatus.LINKED:
                continue
            items.append({'type': 'CARD_BILL', 'ref': b.public_id, 'due': b.due_date, 'kind': 'Credit card bill',
                          'title': f'{card.provider.name} card •••• {card.last4}', 'amount': remaining(b),
                          'note': f'Minimum due {inr(b.minimum_due)}' if b.minimum_due else None,
                          'path': '/dashboard/cards'})
    if user.remind_bills:
        for s in SavedBillers.query.filter(SavedBillers.user_id == user.user_id, SavedBillers.next_due_date.isnot(None)):
            cat = CATEGORY_BY_CODE.get(s.category_code, {})
            items.append({'type': 'BILLER', 'ref': s.public_id, 'due': s.next_due_date, 'kind': cat.get('name', 'Bill'),
                          'title': s.nickname or s.biller_name or cat.get('name', 'Bill'), 'amount': s.amount,
                          'note': s.account_label, 'path': f"/dashboard/bill-pay/{s.category_code.lower()}?saved={s.public_id}"})
    if user.remind_loans:
        for t in TrackedLoans.query.filter(TrackedLoans.user_id == user.user_id, TrackedLoans.status != TrackedLoanStatus.CLOSED):
            emis = [p.paid_on for p in t.payments if p.kind == 'EMI']
            pres = [(p.paid_on, p.amount) for p in t.payments if p.kind == 'PREPAYMENT']
            sm = summarize(t.principal, t.annual_rate, t.emi_amount, t.first_emi_date, t.tenure_months, emis, pres, today=today)
            if sm['next_due_date'] is None:
                continue
            items.append({'type': 'TRACKED_LOAN', 'ref': t.public_id, 'due': sm['next_due_date'], 'kind': 'Loan EMI',
                          'title': t.nickname or PRODUCTS[t.category].get(t.product_key, 'Loan'),
                          'amount': sm['next_due_amount'], 'note': t.lender_name, 'path': f'/dashboard/tracked/{t.public_id}'})
        for l in LoanAccounts.query.filter(LoanAccounts.user_id == user.user_id, LoanAccounts.status == LoanLinkStatus.VERIFIED,
                                           LoanAccounts.next_due_date.isnot(None)):
            if (l.loan_status or '').upper() == 'CLOSED':
                continue
            items.append({'type': 'LOAN', 'ref': l.public_id, 'due': l.next_due_date, 'kind': 'Loan EMI',
                          'title': f'{l.product_name or "Loan"} {l.masked_number}', 'amount': l.emi_amount,
                          'note': l.provider.display_name if l.provider else None, 'path': f'/dashboard/emis/{l.public_id}'})
    return items


def _when(m, due):
    return {'D5': f"due on {due:%d %b}", 'D1': 'due tomorrow', 'D0': 'due today', 'OVERDUE': f"overdue since {due:%d %b}"}[m]


def _email(user, rows):
    app = config['APP_NAME']
    base = config.get('FRONTEND_URL', '').rstrip('/')
    overdue = sum(1 for r in rows if r['milestone'] == 'OVERDUE')
    subject = (f'{app}: {overdue} payment{"s" if overdue > 1 else ""} overdue' if overdue
               else f'{app}: {len(rows)} payment{"s" if len(rows) > 1 else ""} due soon')
    first = (user.full_name or '').split(' ')[0] or 'there'
    lines = [f'Hi {first},', '', 'Here is what needs paying:', '']
    for r in rows:
        amt = f" — {inr(r['amount'])}" if r['amount'] else ''
        lines.append(f"• {r['title']} ({r['kind']}): {_when(r['milestone'], r['due'])}{amt}")
    lines += ['', f'Open {app}: {base}/dashboard', '',
              'You get these because due-date reminders are on. Turn them off in Settings → Notifications.']
    e = html.escape
    rows_html = ''.join(
        f'<tr><td style="padding:12px 0;border-bottom:1px solid #E6ECEA">'
        f'<div style="font-weight:700;color:#0A0F0D">{e(r["title"])}</div>'
        f'<div style="font-size:13px;color:#5B6B66">{e(r["kind"])}{" · " + e(r["note"]) if r.get("note") else ""}</div></td>'
        f'<td style="padding:12px 0;border-bottom:1px solid #E6ECEA;text-align:right;white-space:nowrap">'
        f'<div style="font-weight:700;color:#0A0F0D">{e(inr(r["amount"])) if r["amount"] else ""}</div>'
        f'<div style="font-size:13px;color:{"#B42318" if r["milestone"] == "OVERDUE" else "#5B6B66"}">{e(_when(r["milestone"], r["due"]))}</div>'
        f'</td></tr>' for r in rows)
    body_html = (
        f'<!doctype html><html><body style="margin:0;background:#F4F7F6;font-family:Arial,Helvetica,sans-serif">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F4F7F6;padding:24px 12px">'
        f'<tr><td align="center"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="max-width:520px;background:#FFFFFF;border-radius:16px;padding:28px">'
        f'<tr><td><div style="font-size:20px;font-weight:800;color:#0A0F0D">{e(app)}</div>'
        f'<p style="font-size:16px;color:#0A0F0D;margin:20px 0 4px">Hi {e(first)},</p>'
        f'<p style="font-size:15px;color:#3C4A45;margin:0 0 12px">Here is what needs paying:</p>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{rows_html}</table>'
        f'<p style="margin:24px 0"><a href="{e(base)}/dashboard" style="background:#00C594;color:#0A0F0D;'
        f'text-decoration:none;font-weight:700;padding:12px 20px;border-radius:12px;display:inline-block">Open {e(app)}</a></p>'
        f'<p style="font-size:12px;color:#8A9893">You get these because due-date reminders are on. '
        f'Turn them off in Settings → Notifications.</p></td></tr></table></td></tr></table></body></html>')
    return subject, '\n'.join(lines), body_html


def remind_user(user, today: date = None, dry_run=False):
    """Send this user's digest. Returns the number of reminders sent (or that would be sent)."""
    today = today or today_ist()
    due = []
    for it in due_items(user, today):
        m = milestone(it['due'], today)
        if m:
            due.append({**it, 'milestone': m})
    if not due:
        return 0
    if dry_run:
        return len(due)
    claimed = []
    for it in due:
        log = ReminderLogs(user_id=user.user_id, item_type=it['type'], item_ref=it['ref'][:40], due_date=it['due'],
                           milestone=it['milestone'], channel='EMAIL', status='PENDING')
        try:
            with db.session.begin_nested():
                db.session.add(log)
            claimed.append((it, log))
        except IntegrityError:
            pass                                   # already sent for this item / due date / point
    if not claimed:
        db.session.commit()
        return 0
    rows = sorted((it for it, _ in claimed), key=lambda r: (ORDER[r['milestone']], r['due']))
    subject, text, body_html = _email(user, rows)
    sent = send_email(user.email, subject, text, html=body_html)
    for _, log in claimed:
        if sent:
            log.status = 'SENT'
        else:
            db.session.delete(log)                 # not sent: release it so the next run retries
    db.session.commit()
    return len(claimed) if sent else 0


def run_reminders(today: date = None, dry_run=False):
    """One pass over every customer. Returns counts."""
    today = today or today_ist()
    stats = {'users': 0, 'reminders': 0, 'errors': 0}
    if not email_configured():
        app_logger.warning('[reminders] email is not configured — skipped')
        return {**stats, 'skipped': 'email not configured'}
    users = (Users.query.filter(Users.role == UserRole.USER, Users.status == UserStatus.ACTIVE,
                                Users.reminders_enabled.is_(True), Users.email_verified_at.isnot(None),
                                Users.email.isnot(None)).all())
    for u in users:
        try:
            n = remind_user(u, today, dry_run)
            if n:
                stats['users'] += 1
                stats['reminders'] += n
        except Exception:                                     # noqa: BLE001  one customer never stops the run
            db.session.rollback()
            stats['errors'] += 1
            app_logger.exception('[reminders] failed for one customer')
    return stats
