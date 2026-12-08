"""Calendar helpers shared by cards and bills: Indian dates and month arithmetic."""

import calendar
from datetime import date, datetime, timedelta, timezone

IST = timedelta(hours=5, minutes=30)


def today_ist():
    """Today's date in India — due dates are Indian calendar dates."""
    return (datetime.now(timezone.utc) + IST).date()


def add_months(start: date, months: int) -> date:
    """start + months, keeping the day of month (clamped to the month's last day:
    31 Jan + 1 month = 28/29 Feb)."""
    m = start.month - 1 + months
    y, m = start.year + m // 12, m % 12 + 1
    return date(y, m, min(start.day, calendar.monthrange(y, m)[1]))
