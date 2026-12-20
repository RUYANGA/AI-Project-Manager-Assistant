"""Account email templates, the multipart message format and when each email is sent."""

import re
from datetime import UTC, datetime

import pytest

from src.user.emails import (
    EmailContent,
    password_changed_email,
    password_reset_code_email,
    verification_code_email,
    welcome_email,
)
from src.user.services.email_service import build_message
from tests.conftest import USER, FakeEmailSender, login, register_and_verify

AUTH = "/api/v1/auth"
APP = "AI Project Manager Assistant"
CODE = "482913"


def all_templates(name: str = "Ada Lovelace") -> dict[str, EmailContent]:
    return {
        "verify": verification_code_email(app_name=APP, full_name=name, code=CODE, minutes=10),
        "reset": password_reset_code_email(app_name=APP, full_name=name, code=CODE, minutes=10),
        "welcome": welcome_email(app_name=APP, full_name=name),
        "changed": password_changed_email(
            app_name=APP, full_name=name, changed_at=datetime(2026, 12, 20, 9, 42, tzinfo=UTC)
        ),
    }


# ---------------------------------------------------------------- templates


@pytest.mark.parametrize("kind", ["verify", "reset"])
def test_code_emails_show_the_code_and_expiry_in_both_versions(kind):
    email = all_templates()[kind]
    for version in (email.text, email.html):
        assert CODE in version
        assert "10 minutes" in version
    assert f"    {CODE}" in email.text  # the code sits on its own line in plain text
    assert CODE not in email.subject  # kept off lock-screen notifications


def test_subjects():
    t = all_templates()
    assert t["verify"].subject == "Verify your email address"
    assert t["reset"].subject == "Reset your password"
    assert t["welcome"].subject == f"Welcome to {APP}"
    assert t["changed"].subject == "Your password was changed"


@pytest.mark.parametrize("kind", ["verify", "reset", "welcome", "changed"])
def test_every_email_is_complete_html_with_a_plain_text_twin(kind):
    email = all_templates()[kind]
    assert email.html.startswith("<!DOCTYPE html>")
    assert "Hi Ada," in email.html and "Hi Ada," in email.text  # greets by first name
    assert f"The {APP} team" in email.text
    assert 'name="color-scheme"' in email.html  # dark-mode aware
    assert not re.search(r"\$[a-z_]+", email.html), "a template placeholder was left unfilled"
    assert "<" not in email.text


def test_password_changed_email_states_when():
    email = all_templates()["changed"]
    assert "20 December 2026 at 09:42 UTC" in email.html
    assert "When: 20 December 2026 at 09:42 UTC" in email.text


def test_user_supplied_name_cannot_inject_markup():
    email = all_templates(name="<script>alert(1)</script>")["verify"]
    assert "<script>" not in email.html
    assert "&lt;script&gt;" in email.html


def test_blank_name_falls_back_to_a_polite_greeting():
    assert "Hi there," in all_templates(name="   ")["welcome"].text


# ---------------------------------------------------------------- message format


def test_build_message_is_multipart_with_text_then_html():
    email = all_templates()["verify"]
    message = build_message(
        sender="AI Project Manager <ruyangam25@gmail.com>",
        to="ada@example.com",
        subject=email.subject,
        body=email.text,
        html=email.html,
    )
    assert message.get_content_type() == "multipart/alternative"
    parts = [part.get_content_type() for part in message.iter_parts()]
    assert parts == ["text/plain", "text/html"]
    assert message["Message-ID"].endswith("@gmail.com>")
    assert message["Date"]


def test_build_message_without_html_is_plain_text():
    message = build_message(sender="a@example.com", to="b@example.com", subject="Hi", body="Hello")
    assert message.get_content_type() == "text/plain"


# ---------------------------------------------------------------- when emails are sent


def test_verification_sends_html_code_then_welcome(anon_client, outbox: FakeEmailSender):
    register_and_verify(anon_client, outbox)
    assert outbox.subjects(USER["email"]) == ["Verify your email address", f"Welcome to {APP}"]
    assert all(mail["html"].startswith("<!DOCTYPE html>") for mail in outbox.sent)


def test_password_reset_sends_security_notice(anon_client, outbox: FakeEmailSender):
    register_and_verify(anon_client, outbox)
    anon_client.post(f"{AUTH}/forgot-password", json={"email": USER["email"]})
    res = anon_client.post(f"{AUTH}/verify-otp", json={"email": USER["email"], "code": outbox.last_code()})
    new = {
        "reset_token": res.json()["reset_token"],
        "new_password": "NewSecret456",
        "confirm_password": "NewSecret456",
    }
    assert anon_client.post(f"{AUTH}/reset-password", json=new).status_code == 200
    assert outbox.subjects()[-1] == "Your password was changed"


def test_change_password_sends_security_notice(anon_client, outbox: FakeEmailSender):
    register_and_verify(anon_client, outbox)
    token = login(anon_client)["access_token"]
    payload = {
        "current_password": USER["password"],
        "new_password": "NewSecret456",
        "confirm_password": "NewSecret456",
    }
    res = anon_client.post(
        f"{AUTH}/change-password", json=payload, headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 200
    assert outbox.subjects()[-1] == "Your password was changed"


def test_wrong_current_password_sends_nothing(client, outbox: FakeEmailSender):
    before = len(outbox.sent)
    payload = {
        "current_password": "Wrong1234",
        "new_password": "NewSecret456",
        "confirm_password": "NewSecret456",
    }
    assert client.post(f"{AUTH}/change-password", json=payload).status_code == 401
    assert len(outbox.sent) == before
