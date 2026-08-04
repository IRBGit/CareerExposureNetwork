"""
Email notifications via smtplib.

The brief calls for "basic email notifications... for account verification
status changes, new requests, accepted sessions, declined sessions, and
schedule updates."

This is a standalone module -- app.py doesn't call it yet, so adding this
file can't break anything currently working. Wiring it in later just means
calling send_notification(...) at the right point in each route (e.g. right
after a SessionRequest status changes).
"""

import smtplib
import os
from email.mime.text import MIMEText


SMTP_HOST = os.environ.get("SMTP_HOST", "localhost")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USERNAME = os.environ.get("SMTP_USERNAME", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
FROM_ADDRESS = os.environ.get("NOTIFICATIONS_FROM_ADDRESS", "no-reply@careerexposurenetwork.org")


NOTIFICATION_TEMPLATES = {
    "verification_status_changed": {
        "subject": "Your verification status has been updated",
        "body": "Hi {name},\n\nYour account verification status is now: {status}.\n",
    },
    "new_request": {
        "subject": "You have a new session request",
        "body": "Hi {name},\n\nYou've received a new session request for '{service_title}'.\n",
    },
    "request_accepted": {
        "subject": "Your session request was accepted",
        "body": "Hi {name},\n\nYour request for '{service_title}' has been accepted.\n",
    },
    "request_declined": {
        "subject": "Your session request was declined",
        "body": "Hi {name},\n\nYour request for '{service_title}' was declined.\n",
    },
    "schedule_updated": {
        "subject": "Session schedule update",
        "body": "Hi {name},\n\nThere's an update to your scheduled session for '{service_title}'.\n",
    },
    "password_reset": {
        "subject": "Reset your Career Exposure Network password",
        "body": (
            "Hi {name},\n\n"
            "Here is the link to reset your password. "
            "This link will expire in one hour.\n\n"
            "{reset_url}\n\n"
            "If you didn't request a password reset, you can ignore this email.\n"
        ),
    },
}


def send_notification(to_email: str, template_name: str, **context) -> bool:
    """
    Send a notification email using one of the templates above.
    Returns True on success, False on failure (never raises -- a failed
    email should never crash a request/registration/login flow).

    Example:
        send_notification(user.email, "request_accepted", name=user.name, service_title=service.title)
    """
    template = NOTIFICATION_TEMPLATES.get(template_name)
    if template is None:
        return False

    try:
        body = template["body"].format(**context)
        subject = template["subject"]
    except KeyError:
        return False

    message = MIMEText(body)
    message["Subject"] = subject
    message["From"] = FROM_ADDRESS
    message["To"] = to_email

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            if SMTP_USERNAME:
                server.login(SMTP_USERNAME, SMTP_PASSWORD)
            server.sendmail(FROM_ADDRESS, [to_email], message.as_string())
        return True
    except (smtplib.SMTPException, OSError):
        # Swallow errors deliberately: a broken mail server should never
        # take down registration, login, or the request workflow.
        return False
