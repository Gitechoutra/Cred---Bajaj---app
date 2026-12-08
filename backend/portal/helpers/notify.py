"""Email alerts controlled by the user's notification preferences (Settings → Notifications).
Sent only to a verified email address; failures are logged and never break the request."""

from portal.settings import app_logger, config

from portal.helpers.email import send_email


def _deliver(user, subject, body):
    if not (user and user.email and user.email_verified_at):
        return False
    try:
        return send_email(user.email, f"{config['APP_NAME']}: {subject}", body)
    except Exception:
        app_logger.warning('[notify] email alert failed')
        return False


def login_alert(user, user_agent):
    if not user.login_alerts:
        return False
    return _deliver(user, 'New sign-in to your account',
                    f'Your account was signed in to from: {(user_agent or "an unknown device")[:120]}. '
                    "If this wasn't you, sign out other devices in Settings → Security and contact support.")
