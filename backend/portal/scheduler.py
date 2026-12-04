"""In-process daily job runner (due-date reminders).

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
