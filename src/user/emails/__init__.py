"""Account email templates (HTML and plain text)."""

from src.user.emails.content import EmailContent
from src.user.emails.templates import (
    password_changed_email,
    password_reset_code_email,
    verification_code_email,
    welcome_email,
)

__all__ = [
    "EmailContent",
    "password_changed_email",
    "password_reset_code_email",
    "verification_code_email",
    "welcome_email",
]
