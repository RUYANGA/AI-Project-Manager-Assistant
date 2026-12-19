"""EmailSender implementations: SMTP when configured, otherwise the message is written to the log."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from src.core.config import Settings
from src.user.interfaces import EmailSender

logger = logging.getLogger(__name__)


class ConsoleEmailSender:
    """Development fallback: prints the email (and so the OTP) to the server log."""

    def send(self, to: str, subject: str, body: str) -> None:
        logger.warning("EMAIL (not sent, SMTP_HOST is not set)\nTo: %s\nSubject: %s\n\n%s", to, subject, body)


class SMTPEmailSender:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send(self, to: str, subject: str, body: str) -> None:
        s = self.settings
        if not s.smtp_host:
            logger.error("SMTPEmailSender used without SMTP_HOST; email to %s not sent", to)
            return
        message = EmailMessage()
        message["From"] = s.email_from
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
                if s.smtp_use_tls:
                    smtp.starttls()
                if s.smtp_username and s.smtp_password:
                    smtp.login(s.smtp_username, s.smtp_password.get_secret_value())
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError):
            # Never fail the request (or reveal whether the email exists) because mail is down.
            logger.exception("Could not send email to %s", to)


def build_email_sender(settings: Settings) -> EmailSender:
    return SMTPEmailSender(settings) if settings.smtp_host else ConsoleEmailSender()
