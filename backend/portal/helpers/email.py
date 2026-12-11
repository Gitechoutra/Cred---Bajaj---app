"""
Outgoing email: sign-up verification codes, email verification codes and notifications.

EMAIL_PROVIDER:
  smtp    — needs SMTP_HOST, SMTP_USER, SMTP_PASSWORD and SMTP_FROM_EMAIL (SMTP_FROM_NAME optional).
            Port 465 uses implicit TLS; any other port uses STARTTLS when SMTP_USE_TLS is true.
  console — DEVELOPMENT ONLY: writes verification codes to the backend console (and the API shows
            them on screen). Refused when APP_ENV=PROD.
  (empty) — not configured: email features are unavailable and the API says so.
"""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

from portal.settings import app_logger, config

logger = logging.getLogger('lendease.email')


def email_configured():
    c = config
    p = c.get('EMAIL_PROVIDER')
    if p == 'console':
        return c['APP_ENV'] != 'PROD'
    if p == 'smtp':
        return bool(c.get('SMTP_HOST') and c.get('SMTP_USERNAME') and c.get('SMTP_PASSWORD') and c.get('MAIL_FROM'))
    return False


def _message(to_email, subject):
    c = config
    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = formataddr((c.get('SMTP_FROM_NAME') or c['APP_NAME'], c['MAIL_FROM']))
    msg['To'] = to_email
    return msg


def _smtp_send(msg):
    """Send through the configured SMTP server. Returns True/False; never raises and never
    logs the message body (it may contain a code)."""
    c = config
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


def send_email(to_email, subject, body, html=None):
    """Plain-text email (plus an optional HTML version) via the configured provider. Returns True
    when sent (or written to the console in development). Never raises — notifications must not
    break the request."""
    c = config
    if not to_email or not email_configured():
        return False
    if c.get('EMAIL_PROVIDER') == 'console':
        app_logger.info(f'[DEV EMAIL] to {to_email}: {subject}')
        return True
    msg = _message(to_email, subject)
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype='html')
    return _smtp_send(msg)


def send_verification_email(to_email, code):
    """Returns {'success': bool, 'provider': str}. Never logs the code except in console (dev) mode."""
    c = config
    provider = c.get('EMAIL_PROVIDER')
    if not email_configured():
        return {'success': False, 'provider': provider or 'none'}
    if provider == 'console':
        app_logger.warning(f'[DEV EMAIL] verification code for {to_email}: {code}  (console provider — not for production)')
        return {'success': True, 'provider': 'console'}

    msg = _message(to_email, f"{c['APP_NAME']} email verification code")
    minutes = c['OTP_TTL_SECONDS'] // 60
    msg.set_content(f"Your {c['APP_NAME']} verification code is {code}.\n\n"
                    f"It expires in {minutes} minutes. If you didn't request it, you can ignore this email.")
    return {'success': _smtp_send(msg), 'provider': 'smtp'}


def send_signup_code_email(to_email, code, full_name=None):
    """The one-time code that verifies a new account's email address, as an HTML email with a
    plain-text alternative. Returns {'success': bool, 'provider': str}. The code is never logged,
    except by the development-only console provider."""
    c = config
    provider = c.get('EMAIL_PROVIDER')
    if not email_configured():
        return {'success': False, 'provider': provider or 'none'}
    if provider == 'console':
        app_logger.warning(f'[DEV EMAIL] sign-up code for {to_email}: {code}  (console provider — not for production)')
        return {'success': True, 'provider': 'console'}

    app = c['APP_NAME']
    minutes = c['SIGNUP_OTP_TTL_SECONDS'] // 60
    first = (full_name or '').split(' ')[0]
    greeting = f'Hi {first},' if first else 'Hi,'

    msg = _message(to_email, f'{code} is your {app} verification code')
    msg.set_content(
        f"{greeting}\n\nUse this code to verify your email address and finish creating your {app} account:\n\n"
        f"    {code}\n\n"
        f"It is valid for {minutes} minutes and can be used once.\n\n"
        f"Do not share this code with anyone. {app} will never ask you for it.\n"
        f"If you did not create an account, you can ignore this email.\n")
    msg.add_alternative(_signup_html(app, escape(greeting), code, minutes), subtype='html')
    return {'success': _smtp_send(msg), 'provider': 'smtp'}


def send_new_device_code_email(to_email, code, full_name=None):
    """The one-time code for signing in from a device not seen before. Same delivery rules as the
    sign-up code. Returns {'success': bool, 'provider': str}."""
    c = config
    provider = c.get('EMAIL_PROVIDER')
    if not email_configured():
        return {'success': False, 'provider': provider or 'none'}
    if provider == 'console':
        app_logger.warning(f'[DEV EMAIL] new-device code for {to_email}: {code}  (console provider — not for production)')
        return {'success': True, 'provider': 'console'}

    app = c['APP_NAME']
    minutes = c['SIGNUP_OTP_TTL_SECONDS'] // 60
    first = (full_name or '').split(' ')[0]
    greeting = f'Hi {first},' if first else 'Hi,'

    msg = _message(to_email, f'{code} is your {app} sign-in code')
    msg.set_content(
        f"{greeting}\n\nUse this code to sign in to {app} on a new device:\n\n"
        f"    {code}\n\n"
        f"It is valid for {minutes} minutes and can be used once.\n\n"
        f"Do not share this code with anyone. {app} will never ask you for it.\n"
        f"If you are not signing in, someone knows your password: change it now.\n")
    msg.add_alternative(_code_html(
        app, escape(greeting), code, minutes, title=f'{escape(app)} sign-in code', eyebrow='New device',
        heading='Confirm it&rsquo;s you', intro=f'Enter this code to sign in to {escape(app)} on a new device.',
        footer="If you're not signing in, someone knows your password &mdash; change it now."), subtype='html')
    return {'success': _smtp_send(msg), 'provider': 'smtp'}


def send_password_reset_email(to_email, code, full_name=None):
    """The one-time code that lets a customer choose a new password. Same delivery rules as the
    sign-up code. Returns {'success': bool, 'provider': str}."""
    c = config
    provider = c.get('EMAIL_PROVIDER')
    if not email_configured():
        return {'success': False, 'provider': provider or 'none'}
    if provider == 'console':
        app_logger.warning(f'[DEV EMAIL] password reset code for {to_email}: {code}  (console provider — not for production)')
        return {'success': True, 'provider': 'console'}

    app = c['APP_NAME']
    minutes = c['PASSWORD_RESET_TTL_SECONDS'] // 60
    first = (full_name or '').split(' ')[0]
    greeting = f'Hi {first},' if first else 'Hi,'

    msg = _message(to_email, f'{code} is your {app} password reset code')
    msg.set_content(
        f"{greeting}\n\nUse this code to choose a new password for your {app} account:\n\n"
        f"    {code}\n\n"
        f"It is valid for {minutes} minutes and can be used once.\n\n"
        f"Do not share this code with anyone. {app} will never ask you for it.\n"
        f"If you did not ask to reset your password, you can ignore this email.\n")
    msg.add_alternative(_reset_html(app, escape(greeting), code, minutes), subtype='html')
    return {'success': _smtp_send(msg), 'provider': 'smtp'}


# ── HTML template ───────────────────────────────────────────────────────────
# Built for email clients, not browsers: table layout only, every background set three ways
# (bgcolor attribute + inline background-color + a class), explicit dark-mode colours
# (prefers-color-scheme for Apple Mail / iOS / Outlook apps, [data-ogsc]/[data-ogsb] for
# Outlook.com) so text can never end up white-on-white, an Outlook (mso) fixed-width wrapper,
# and the code repeated as plain text under the digit boxes.

_EMAIL_CSS = """
body,table,td,a{-webkit-text-size-adjust:100%;-ms-text-size-adjust:100%}
table,td{mso-table-lspace:0pt;mso-table-rspace:0pt;border-collapse:separate}
body{margin:0!important;padding:0!important;width:100%!important}
a{color:#00614b}
@media only screen and (max-width:520px){
  .le-container{width:100%!important}
  .le-px{padding-left:22px!important;padding-right:22px!important}
  .le-digit{width:38px!important;height:50px!important;font-size:24px!important}
}
@media (prefers-color-scheme:dark){
  .le-page{background-color:#0a0f0d!important}
  .le-card{background-color:#141a18!important}
  .le-code{background-color:#1f2725!important;border-color:#3a4643!important;color:#f4f6f5!important}
  .le-strong{color:#f4f6f5!important}
  .le-body{color:#c9d1cf!important}
  .le-muted{color:#9aa5a3!important}
  .le-accent{color:#5cfcd1!important}
  .le-note{background-color:#2a2110!important;border-color:#4a3a14!important;color:#fcd34d!important}
  .le-rule{border-color:#2c3634!important}
}
[data-ogsc] .le-strong,[data-ogsc] .le-code{color:#f4f6f5!important}
[data-ogsc] .le-body{color:#c9d1cf!important}
[data-ogsc] .le-muted{color:#9aa5a3!important}
[data-ogsc] .le-accent{color:#5cfcd1!important}
[data-ogsc] .le-note{color:#fcd34d!important}
[data-ogsb] .le-page{background-color:#0a0f0d!important}
[data-ogsb] .le-card{background-color:#141a18!important}
[data-ogsb] .le-code{background-color:#1f2725!important}
[data-ogsb] .le-note{background-color:#2a2110!important}
"""

_FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
_MONO = "Menlo,Consolas,'Courier New',monospace"


def _code_digits(code):
    cells = []
    for n, d in enumerate(code):
        if n:
            cells.append('<td width="8" style="width:8px;font-size:0;line-height:0">&nbsp;</td>')
        cells.append(
            f'<td class="le-digit le-code" width="44" height="56" align="center" valign="middle" bgcolor="#f2f5f4" '
            f'style="width:44px;height:56px;background-color:#f2f5f4;border:1px solid #dfe6e3;border-radius:12px;'
            f'font-family:{_MONO};font-size:28px;font-weight:700;line-height:56px;color:#0b1210;'
            f'text-align:center">{d}</td>')
    return ''.join(cells)


def _signup_html(app, greeting, code, minutes):
    a = escape(app)
    return _code_html(
        app, greeting, code, minutes, title=f'{a} verification code', eyebrow='Email verification',
        heading='Verify your email',
        intro=f'Enter this code in the app to verify your email address and finish creating your {a} account.',
        footer="If you didn't create an account, you can ignore this email &mdash; no account is activated without this code.")


def _reset_html(app, greeting, code, minutes):
    a = escape(app)
    return _code_html(
        app, greeting, code, minutes, title=f'{a} password reset code', eyebrow='Password reset',
        heading='Reset your password',
        intro=f'Enter this code in the app to choose a new password for your {a} account.',
        footer="If you didn't ask to reset your password, you can ignore this email &mdash; your password stays "
               "the same unless this code is used.")


def _code_html(app, greeting, code, minutes, *, title, eyebrow, heading, intro, footer):
    """One-time-code email (sign-up verification, password reset). `intro` / `footer` are trusted HTML."""
    app = escape(app)
    preheader = f'Your {title} is {code}. Valid for {minutes} minutes.'
    # Invisible padding after the preheader so inbox previews don't pull in body text.
    spacer = '&#8199;&#65279;&#847; ' * 40
    return f"""<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" lang="en">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="X-UA-Compatible" content="IE=edge">
<meta name="x-apple-disable-message-reformatting">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">
<title>{title}</title>
<!--[if mso]><noscript><xml><o:OfficeDocumentSettings><o:PixelsPerInch>96</o:PixelsPerInch></o:OfficeDocumentSettings></xml></noscript><![endif]-->
<style type="text/css">{_EMAIL_CSS}</style>
</head>
<body class="le-page" bgcolor="#eef1f0" style="margin:0;padding:0;width:100%;background-color:#eef1f0">
<div style="display:none;font-size:1px;line-height:1px;max-height:0;max-width:0;opacity:0;overflow:hidden;mso-hide:all;color:#eef1f0">{preheader}{spacer}</div>
<table role="presentation" class="le-page" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#eef1f0" style="width:100%;background-color:#eef1f0">
<tr><td align="center" style="padding:32px 12px">
<!--[if mso]><table role="presentation" width="480" cellpadding="0" cellspacing="0" border="0" align="center"><tr><td><![endif]-->
<table role="presentation" class="le-container le-card" width="480" cellpadding="0" cellspacing="0" border="0" bgcolor="#ffffff" style="width:480px;max-width:480px;background-color:#ffffff;border-radius:20px">

  <!-- Brand bar -->
  <tr><td class="le-px" bgcolor="#0b1210" style="background-color:#0b1210;padding:20px 28px;border-radius:20px 20px 0 0">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
      <td width="32" height="32" align="center" valign="middle" bgcolor="#00c594" style="width:32px;height:32px;background-color:#00c594;border-radius:9px;font-family:{_FONT};font-size:17px;font-weight:800;line-height:32px;color:#0b1210;text-align:center">{app[:1]}</td>
      <td style="padding-left:10px;font-family:{_FONT};font-size:19px;font-weight:800;letter-spacing:-0.2px;color:#ffffff">{app}</td>
    </tr></table>
  </td></tr>

  <!-- Heading -->
  <tr><td class="le-px" style="padding:32px 28px 4px;font-family:{_FONT}">
    <p class="le-accent" style="margin:0;font-family:{_FONT};font-size:12px;font-weight:700;letter-spacing:1.6px;text-transform:uppercase;color:#00825f">{eyebrow}</p>
    <h1 class="le-strong" style="margin:8px 0 0;font-family:{_FONT};font-size:24px;line-height:30px;font-weight:800;color:#0b1210">{heading}</h1>
    <p class="le-body" style="margin:14px 0 0;font-family:{_FONT};font-size:15px;line-height:24px;color:#46534f">{greeting}<br>{intro}</p>
  </td></tr>

  <!-- Code -->
  <tr><td align="center" style="padding:26px 16px 10px">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center"><tr>{_code_digits(code)}</tr></table>
  </td></tr>
  <tr><td class="le-px" align="center" style="padding:6px 28px 0;font-family:{_FONT}">
    <p class="le-muted" style="margin:0;font-family:{_FONT};font-size:13px;line-height:20px;color:#6b7674">Your code: <strong class="le-strong" style="font-family:{_MONO};font-size:15px;letter-spacing:3px;color:#0b1210">{code}</strong></p>
    <p class="le-body" style="margin:10px 0 0;font-family:{_FONT};font-size:14px;line-height:22px;color:#46534f">Valid for <strong class="le-strong" style="color:#0b1210">{minutes} minutes</strong> and can be used only once.</p>
  </td></tr>

  <!-- Warning -->
  <tr><td class="le-px" style="padding:24px 28px 8px">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
      <td class="le-note" bgcolor="#fff6e5" style="background-color:#fff6e5;border:1px solid #f5dfb0;border-radius:12px;padding:14px 16px;font-family:{_FONT};font-size:13px;line-height:20px;color:#6b4e12">
        <strong>Do not share this code with anyone.</strong> {app} will never call, text or email you to ask for it.
      </td>
    </tr></table>
  </td></tr>

  <!-- Footer -->
  <tr><td class="le-px" style="padding:16px 28px 30px">
    <p class="le-muted" style="margin:0;font-family:{_FONT};font-size:12px;line-height:19px;color:#6b7674">{footer} This is an automated message; please don't reply.</p>
  </td></tr>

</table>
<!--[if mso]></td></tr></table><![endif]-->
<p class="le-muted" style="margin:16px 0 0;font-family:{_FONT};font-size:11px;line-height:16px;color:#7a8783">&copy; {app}</p>
</td></tr>
</table>
</body>
</html>"""
