"""In-process job runners: daily due-date reminders, and the support-desk sweep (every minute).

Started with the API (portal/__init__.py lifespan) when REMINDERS_ENABLED is on. It runs once a day
at REMINDER_HOUR_IST (and once shortly after start-up, so a restart late in the day still sends
today's reminders). Reminders are de-duplicated in the database, so several API workers — or an
extra cron run of `python manage.py send-reminders` — never send the same reminder twice.
"""

import threading
from datetime import datetime, timedelta, timezone

from portal import db
from portal.settings import app_logger, config

IST = timezone(timedelta(hours=5, minutes=30))
_stop = threading.Event()
_thread = None


def _seconds_until(hour):
    now = datetime.now(IST)
    nxt = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds()


def _run_once():
    from portal.helpers.reminders import run_reminders
    try:
        stats = run_reminders()
        app_logger.info(f'[reminders] run finished: {stats}')
    except Exception:                                   # noqa: BLE001  the loop must survive
        app_logger.exception('[reminders] run failed')
    finally:
        db.session.remove()


def _loop(hour):
    if not _stop.wait(60):                              # let the app finish starting
        if datetime.now(IST).hour >= hour:
            _run_once()
    while not _stop.wait(_seconds_until(hour)):
        _run_once()


def start():
    global _thread
    if not config.get('REMINDERS_ENABLED') or (_thread and _thread.is_alive()):
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, args=(int(config.get('REMINDER_HOUR_IST', 9)),),
                               name='kredo-reminders', daemon=True)
    _thread.start()
    app_logger.info(f"[reminders] scheduler started (daily at {config.get('REMINDER_HOUR_IST', 9)}:00 IST)")


def stop():
    _stop.set()


# ── support desk: SLA breaches, overlooked tickets, payment-failure tickets (every minute) ──

_desk_stop = threading.Event()
_desk_thread = None


def _desk_loop(every):
    from portal.helpers.desk import sweep_if_due
    while not _desk_stop.wait(every):
        try:
            sweep_if_due(min_interval=every // 2)
        finally:
            db.session.remove()


def start_desk(every=60):
    """Started with the API (not in TESTING). The same sweep also runs on desk requests, at most every 30 s."""
    global _desk_thread
    if config.get('TESTING') or (_desk_thread and _desk_thread.is_alive()):
        return
    _desk_stop.clear()
    _desk_thread = threading.Thread(target=_desk_loop, args=(every,), name='kredo-desk', daemon=True)
    _desk_thread.start()
    app_logger.info('[desk] SLA / escalation sweep started (every minute)')


def stop_desk():
    _desk_stop.set()


# ── payments: reconciliation with the providers (every 15 minutes) ──

_recon_stop = threading.Event()
_recon_thread = None


def _recon_loop(every):
    while not _recon_stop.wait(every):
        try:
            from portal.helpers.reconcile import run
            r = run()
            if r.updated or r.errors:
                app_logger.info(f'[reconcile] checked {r.checked}, updated {r.updated}, errors {r.errors}')
        except Exception:                               # noqa: BLE001  the loop must survive
            app_logger.exception('[reconcile] run failed')
        finally:
            db.session.remove()
        try:
            from portal.helpers.autopay import run_autopay
            a = run_autopay()                           # each cycle of each rule is handled once
            if a['handled'] or a['errors']:
                app_logger.info(f'[autopay] {a}')
        except Exception:                               # noqa: BLE001
            app_logger.exception('[autopay] run failed')
        finally:
            db.session.remove()


def start_reconcile(every=900):
    global _recon_thread
    if config.get('TESTING') or (_recon_thread and _recon_thread.is_alive()):
        return
    _recon_stop.clear()
    _recon_thread = threading.Thread(target=_recon_loop, args=(every,), name='kredo-reconcile', daemon=True)
    _recon_thread.start()


def stop_reconcile():
    _recon_stop.set()
