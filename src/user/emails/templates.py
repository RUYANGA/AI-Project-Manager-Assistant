"""The account emails users receive. Each returns subject, plain text and HTML."""

from datetime import datetime

from src.user.emails.content import EmailContent
from src.user.emails.layout import EmailLayout, render_html, render_text

IGNORE_IF_NOT_YOU = (
    "If you did not request this, you can safely ignore this email. Your account stays secure."
)
NEVER_SHARE = "Never share this code with anyone. Our team will never ask you for it."


def _build(subject: str, layout: EmailLayout) -> EmailContent:
    return EmailContent(subject=subject, text=render_text(layout), html=render_html(layout))


def _first_name(full_name: str) -> str:
    return full_name.strip().split()[0] if full_name.strip() else "there"


def _format_when(moment: datetime) -> str:
    return moment.strftime("%d %B %Y at %H:%M UTC")


def verification_code_email(*, app_name: str, full_name: str, code: str, minutes: int) -> EmailContent:
    return _build(
        "Verify your email address",
        EmailLayout(
            app_name=app_name,
            preheader=f"Your verification code is {code}. It expires in {minutes} minutes.",
            heading="Confirm your email address",
            greeting=f"Hi {_first_name(full_name)},",
            paragraphs=(
                f"Welcome to {app_name}! Enter the code below to verify your email address "
                "and finish setting up your account.",
            ),
            code=code,
            code_caption=f"This code expires in {minutes} minutes.",
            note=f"{NEVER_SHARE} {IGNORE_IF_NOT_YOU}",
        ),
    )


def password_reset_code_email(*, app_name: str, full_name: str, code: str, minutes: int) -> EmailContent:
    return _build(
        "Reset your password",
        EmailLayout(
            app_name=app_name,
            preheader=f"Your password reset code is {code}. It expires in {minutes} minutes.",
            heading="Reset your password",
            greeting=f"Hi {_first_name(full_name)},",
            paragraphs=(
                f"We received a request to reset the password for your {app_name} account. "
                "Enter this code to choose a new password.",
            ),
            code=code,
            code_caption=f"This code expires in {minutes} minutes.",
            note=f"{NEVER_SHARE} If you did not ask to reset your password, ignore this email: "
            "your password will not change.",
        ),
    )


def welcome_email(*, app_name: str, full_name: str) -> EmailContent:
    return _build(
        f"Welcome to {app_name}",
        EmailLayout(
            app_name=app_name,
            preheader="Your email is verified and your account is ready.",
            heading="You're all set",
            greeting=f"Hi {_first_name(full_name)},",
            paragraphs=(
                "Your email address is verified and your account is ready to use.",
                "You can now sign in, keep track of your projects, and ask the AI assistant "
                "about deadlines, priorities and progress, in the language you prefer.",
            ),
            sign_off="Welcome aboard",
        ),
    )


def password_changed_email(*, app_name: str, full_name: str, changed_at: datetime) -> EmailContent:
    return _build(
        "Your password was changed",
        EmailLayout(
            app_name=app_name,
            preheader="The password for your account was just changed.",
            heading="Your password was changed",
            greeting=f"Hi {_first_name(full_name)},",
            paragraphs=(
                f"The password for your {app_name} account was changed successfully. "
                "For your security, you have been signed out on your other devices.",
            ),
            details=(("When", _format_when(changed_at)),),
            note="If you did not make this change, reset your password right away using "
            '"Forgot password" and contact your administrator.',
        ),
    )
