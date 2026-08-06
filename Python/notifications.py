"""
Email notifications for Career Exposure Network.

The application sends basic email notifications for verification status
changes, new session requests, accepted or declined requests, requested
changes, scheduling updates, and password resets.

Email failures are handled safely so an unavailable SMTP provider does not
interrupt the application's normal workflow.
"""

import os
import smtplib
from email.mime.text import MIMEText
from pathlib import Path

from dotenv import load_dotenv


# Load .env from the project root (parent of Python/), not just the cwd.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")


SMTP_HOST = os.environ.get("SMTP_HOST", "localhost")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USERNAME = os.environ.get("SMTP_USERNAME", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
FROM_ADDRESS = os.environ.get(
    "NOTIFICATIONS_FROM_ADDRESS",
    SMTP_USERNAME or "no-reply@careerexposurenetwork.org",
)


NOTIFICATION_TEMPLATES = {
    "verification_status_changed": {
        "subject": "Your verification status has been updated",
        "body": (
            "Hi {name},\n\n"
            "Your account verification status is now: {status}.\n"
        ),
    },
    "new_request": {
        "subject": "You have a new session request",
        "body": (
            "Hi {name},\n\n"
            "You've received a new session request for "
            "'{service_title}'.\n"
        ),
    },
    "request_accepted": {
        "subject": "Your session request was accepted",
        "body": (
            "Hi {name},\n\n"
            "Your request for '{service_title}' has been accepted.\n"
        ),
    },
    "request_declined": {
        "subject": "Your session request was declined",
        "body": (
            "Hi {name},\n\n"
            "Your request for '{service_title}' was declined.\n"
        ),
    },
    "request_changes_requested": {
        "subject": "Changes were requested for your session request",
        "body": (
            "Hi {name},\n\n"
            "The professional requested changes to your session request "
            "for '{service_title}'.\n"
        ),
    },
    "schedule_updated": {
        "subject": "Session schedule update",
        "body": (
            "Hi {name},\n\n"
            "There's an update to your scheduled session for "
            "'{service_title}'.\n"
        ),
    },
    "password_reset": {
        "subject": "Reset your Career Exposure Network password",
        "body": (
            "Hi {name},\n\n"
            "Here is the link to reset your password. "
            "This link will expire in one hour.\n\n"
            "{reset_url}\n\n"
            "If you didn't request a password reset, "
            "you can ignore this email.\n"
        ),
    },
}


def send_notification(
    to_email: str,
    template_name: str,
    **context,
) -> bool:
    """
    Send an email using one of the notification templates.

    Returns True when the email is sent successfully. Returns False when
    the template is invalid, required context is missing, or SMTP fails.
    Notification failures never interrupt the main application workflow.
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
                server.login(
                    SMTP_USERNAME,
                    SMTP_PASSWORD,
                )

            server.sendmail(
                FROM_ADDRESS,
                [to_email],
                message.as_string(),
            )

        return True

    except (smtplib.SMTPException, OSError):
        return False
