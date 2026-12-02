"""
Outgoing email: verification codes, login codes and notifications.

EMAIL_PROVIDER:
  smtp    — needs SMTP_HOST, SMTP_USER, SMTP_PASSWORD and SMTP_FROM_EMAIL (SMTP_FROM_NAME optional).
            Port 465 uses implicit TLS; any other port uses STARTTLS when SMTP_USE_TLS is true.
  console — DEVELOPMENT ONLY: writes verification codes to the backend console. Refused when
            APP_ENV=PROD. Login codes are never written anywhere, so login needs smtp.
  (empty) — not configured: email features are unavailable and the API says so.
"""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

from flask import current_app

logger = logging.getLogger('lendease.email')


def email_configured():
    c = current_app.config
    p = c.get('EMAIL_PROVIDER')
    if p == 'console':
        return c['APP_ENV'] != 'PROD'
    if p == 'smtp':
        return bool(c.get('SMTP_HOST') and c.get('SMTP_USERNAME') and c.get('SMTP_PASSWORD') and c.get('MAIL_FROM'))
    return False


def login_email_configured():
    """Login codes are only ever delivered by real email (never printed, even in development)."""
    return current_app.config.get('EMAIL_PROVIDER') == 'smtp' and email_configured()


def _message(to_email, subject):
    c = current_app.config
    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = formataddr((c.get('SMTP_FROM_NAME') or c['APP_NAME'], c['MAIL_FROM']))
    msg['To'] = to_email
    return msg


def _smtp_send(msg):
    """Send through the configured SMTP server. Returns True/False; never raises and never
    logs the message body (it may contain a code)."""
    c = current_app.config
    try:
        if int(c['SMTP_PORT']) == 465:
            with smtplib.SMTP_SSL(c['SMTP_HOST'], c['SMTP_PORT'], timeout=15,
                                  context=ssl.create_default_context()) as s:
                s.login(c['SMTP_USERNAME'], c['SMTP_PASSWORD'])
                s.send_message(msg)
        else:
            with smtplib.SMTP(c['SMTP_HOST'], c['SMTP_PORT'], timeout=15) as s:
                if c['SMTP_USE_TLS']:
                    s.starttls(context=ssl.create_default_context())
                s.login(c['SMTP_USERNAME'], c['SMTP_PASSWORD'])
                s.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as e:
        logger.error(f'SMTP send failed: {e.__class__.__name__}')
        return False


def send_email(to_email, subject, body):
    """Plain-text email via the configured provider. Returns True when sent (or written to the
    console in development). Never raises — notifications must not break the request."""
    c = current_app.config
    if not to_email or not email_configured():
        return False
    if c.get('EMAIL_PROVIDER') == 'console':
        current_app.logger.info(f'[DEV EMAIL] to {to_email}: {subject}')
        return True
    msg = _message(to_email, subject)
    msg.set_content(body)
    return _smtp_send(msg)


def send_verification_email(to_email, code):
    """Returns {'success': bool, 'provider': str}. Never logs the code except in console (dev) mode."""
    c = current_app.config
    provider = c.get('EMAIL_PROVIDER')
    if not email_configured():
        return {'success': False, 'provider': provider or 'none'}
    if provider == 'console':
        current_app.logger.warning(f'[DEV EMAIL] verification code for {to_email}: {code}  (console provider — not for production)')
        return {'success': True, 'provider': 'console'}

    msg = _message(to_email, f"{c['APP_NAME']} email verification code")
    minutes = c['OTP_TTL_SECONDS'] // 60
    msg.set_content(f"Your {c['APP_NAME']} verification code is {code}.\n\n"
                    f"It expires in {minutes} minutes. If you didn't request it, you can ignore this email.")
    return {'success': _smtp_send(msg), 'provider': 'smtp'}


def send_login_code_email(to_email, code, full_name=None):
    """The one-time login code, as an HTML email with a plain-text alternative.
    Returns True when the SMTP server accepted it. The code is never logged."""
    if not login_email_configured():
        return False
    c = current_app.config
    app = c['APP_NAME']
    minutes = c['LOGIN_OTP_TTL_SECONDS'] // 60
    first = (full_name or '').split(' ')[0]
    greeting = f'Hi {first},' if first else 'Hi,'

    msg = _message(to_email, f'{code} is your {app} login code')
    msg.set_content(
        f"{greeting}\n\nUse this code to finish signing in to {app}:\n\n    {code}\n\n"
        f"It is valid for {minutes} minutes and can be used once.\n\n"
        f"Do not share this code with anyone. {app} will never ask you for it.\n"
        f"If you did not try to sign in, change your password.\n")
    msg.add_alternative(_login_html(app, escape(greeting), code, minutes), subtype='html')
    return _smtp_send(msg)


def _login_html(app, greeting, code, minutes):
    app = escape(app)
    digits = ''.join(
        f'<td style="padding:0 4px"><div style="width:44px;height:56px;line-height:56px;border-radius:12px;'
        f'background:#f2f5f4;border:1px solid #dfe6e3;font:700 28px/56px Menlo,Consolas,monospace;'
        f'color:#0b1210;text-align:center">{d}</div></td>' for d in code)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light only"><title>{app} login code</title></head>
<body style="margin:0;padding:0;background:#eef1f0;-webkit-text-size-adjust:100%">
<div style="display:none;max-height:0;overflow:hidden">Your {app} login code is {code}. Valid for {minutes} minutes.</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef1f0">
<tr><td align="center" style="padding:32px 16px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:480px;background:#ffffff;border-radius:20px;overflow:hidden;font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif">
    <tr><td style="background:#0b1210;padding:22px 28px">
      <span style="display:inline-block;width:30px;height:30px;line-height:30px;border-radius:9px;background:#00c594;color:#0b1210;font-weight:800;font-size:16px;text-align:center;vertical-align:middle">{app[:1]}</span>
      <span style="color:#ffffff;font-size:18px;font-weight:800;letter-spacing:-0.2px;vertical-align:middle;margin-left:8px">{app}</span>
    </td></tr>
    <tr><td style="padding:32px 28px 8px">
      <p style="margin:0;color:#00a37b;font-size:12px;font-weight:700;letter-spacing:1.6px;text-transform:uppercase">Login verification</p>
      <h1 style="margin:8px 0 0;color:#0b1210;font-size:24px;line-height:1.25;font-weight:800">Your login code</h1>
      <p style="margin:14px 0 0;color:#46534f;font-size:15px;line-height:1.6">{greeting}<br>Enter this code to finish signing in to {app}.</p>
    </td></tr>
    <tr><td align="center" style="padding:24px 20px">
      <table role="presentation" cellpadding="0" cellspacing="0"><tr>{digits}</tr></table>
    </td></tr>
    <tr><td style="padding:0 28px">
      <p style="margin:0;color:#46534f;font-size:14px;line-height:1.6;text-align:center">Valid for <strong style="color:#0b1210">{minutes} minutes</strong> and can be used only once.</p>
    </td></tr>
    <tr><td style="padding:24px 28px 8px">
      <div style="background:#fff6e5;border:1px solid #f5dfb0;border-radius:12px;padding:14px 16px;color:#6b4e12;font-size:13px;line-height:1.55">
        <strong>Do not share this code with anyone.</strong> {app} will never call, text or email you to ask for it.
      </div>
    </td></tr>
    <tr><td style="padding:16px 28px 30px">
      <p style="margin:0;color:#7a8783;font-size:12px;line-height:1.6">If you didn't try to sign in, someone may know your password — change it as soon as you can. This is an automated message; please don't reply.</p>
    </td></tr>
  </table>
  <p style="margin:16px 0 0;color:#93a09c;font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-size:11px">&copy; {app}</p>
</td></tr></table>
</body></html>"""
