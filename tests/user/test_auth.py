"""Authentication tests: registration, email verification, login, tokens and password recovery."""

from datetime import timedelta

import pytest

from src.common.exceptions import TooManyRequestsError
from src.core.config import Settings
from src.core.security import create_token, utcnow
from src.user.exceptions import InvalidOTPError
from src.user.models import OTPPurpose
from src.user.schemas.auth import RegisterRequest
from src.user.services.auth_service import AuthService
from tests.conftest import USER, FakeEmailSender, login, register_and_verify

AUTH = "/api/v1/auth"
EMAIL = USER["email"]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------- protection


def test_protected_routes_require_a_token(anon_client):
    assert anon_client.get("/api/v1/projects").status_code == 401
    res = anon_client.get(f"{AUTH}/me")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "not_authenticated"
    assert res.headers["WWW-Authenticate"] == "Bearer"
    assert anon_client.get("/api/v1/health").status_code == 200  # stays public


def test_garbage_token_is_rejected(anon_client):
    assert anon_client.get(f"{AUTH}/me", headers=bearer("not-a-jwt")).status_code == 401


# ---------------------------------------------------------------- registration


def test_register_sends_code_and_verify_email(anon_client, outbox):
    res = anon_client.post(f"{AUTH}/register", json={**USER, "email": "Aline@Example.com"})
    assert res.status_code == 201
    body = res.json()
    assert body["email"] == EMAIL  # normalised to lower case
    assert body["is_verified"] is False
    assert "password" not in str(body) and "hashed" not in str(body)

    assert outbox.sent[-1]["to"] == EMAIL and "Verify" in outbox.sent[-1]["subject"]

    # Cannot log in before verifying.
    res = anon_client.post(f"{AUTH}/login", json={"email": EMAIL, "password": USER["password"]})
    assert res.status_code == 403 and res.json()["error"]["code"] == "email_not_verified"

    res = anon_client.post(f"{AUTH}/verify-email", json={"email": EMAIL, "code": outbox.last_code()})
    assert res.status_code == 200 and res.json()["is_verified"] is True
    assert login(anon_client)["token_type"] == "bearer"


def test_duplicate_email_is_rejected(anon_client, outbox):
    register_and_verify(anon_client, outbox)
    res = anon_client.post(f"{AUTH}/register", json={**USER, "email": "ALINE@example.com"})
    assert res.status_code == 409


@pytest.mark.parametrize("password", ["short1A", "alllowercase1", "ALLUPPERCASE1", "NoDigitsHere"])
def test_weak_passwords_are_rejected(anon_client, password):
    assert anon_client.post(f"{AUTH}/register", json={**USER, "password": password}).status_code == 422


def test_invalid_email_is_rejected(anon_client):
    assert anon_client.post(f"{AUTH}/register", json={**USER, "email": "not-an-email"}).status_code == 422


def test_wrong_code_counts_attempts_then_locks_code(anon_client, outbox):
    anon_client.post(f"{AUTH}/register", json=USER)
    good = outbox.last_code()
    bad = "000000" if good != "000000" else "111111"
    for left in (4, 3, 2, 1):
        res = anon_client.post(f"{AUTH}/verify-email", json={"email": EMAIL, "code": bad})
        assert res.status_code == 400 and f"{left} attempt" in res.json()["error"]["message"]
    anon_client.post(f"{AUTH}/verify-email", json={"email": EMAIL, "code": bad})
    # Even the right code no longer works after too many attempts.
    assert anon_client.post(f"{AUTH}/verify-email", json={"email": EMAIL, "code": good}).status_code == 400


def test_resend_otp_replaces_the_old_code(anon_client, outbox):
    anon_client.post(f"{AUTH}/register", json=USER)
    first = outbox.last_code()
    res = anon_client.post(f"{AUTH}/resend-otp", json={"email": EMAIL})
    assert res.status_code == 202
    second = outbox.last_code()
    if first != second:
        assert (
            anon_client.post(f"{AUTH}/verify-email", json={"email": EMAIL, "code": first}).status_code == 400
        )
    assert anon_client.post(f"{AUTH}/verify-email", json={"email": EMAIL, "code": second}).status_code == 200


def test_resend_for_unknown_email_looks_the_same(anon_client, outbox):
    res = anon_client.post(f"{AUTH}/resend-otp", json={"email": "nobody@example.com"})
    assert res.status_code == 202
    assert outbox.sent == []


# ---------------------------------------------------------------- login and tokens


def test_login_errors_do_not_reveal_which_part_is_wrong(anon_client, outbox):
    register_and_verify(anon_client, outbox)
    wrong_pw = anon_client.post(f"{AUTH}/login", json={"email": EMAIL, "password": "Wrong1234"})
    no_user = anon_client.post(f"{AUTH}/login", json={"email": "x@example.com", "password": "Wrong1234"})
    assert wrong_pw.status_code == no_user.status_code == 401
    strip = lambda body: {k: v for k, v in body["error"].items() if k != "request_id"}  # noqa: E731
    assert strip(wrong_pw.json()) == strip(no_user.json())


def test_account_locks_after_repeated_failures(anon_client, outbox):
    register_and_verify(anon_client, outbox)
    for _ in range(5):
        anon_client.post(f"{AUTH}/login", json={"email": EMAIL, "password": "Wrong1234"})
    res = anon_client.post(f"{AUTH}/login", json={"email": EMAIL, "password": USER["password"]})
    assert res.status_code == 429


def test_me_and_update_profile(client):
    me = client.get(f"{AUTH}/me").json()
    assert me["email"] == EMAIL and me["last_login_at"] is not None
    res = client.patch(f"{AUTH}/me", json={"full_name": "  Aline U.  "})
    assert res.status_code == 200 and res.json()["full_name"] == "Aline U."
    assert client.patch(f"{AUTH}/me", json={"email": "new@example.com"}).status_code == 422


def test_refresh_token(anon_client, outbox):
    register_and_verify(anon_client, outbox)
    tokens = login(anon_client)
    res = anon_client.post(f"{AUTH}/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert res.status_code == 200
    assert anon_client.get(f"{AUTH}/me", headers=bearer(res.json()["access_token"])).status_code == 200


def test_token_types_cannot_be_swapped(anon_client, outbox):
    register_and_verify(anon_client, outbox)
    tokens = login(anon_client)
    assert anon_client.get(f"{AUTH}/me", headers=bearer(tokens["refresh_token"])).status_code == 401
    res = anon_client.post(f"{AUTH}/refresh", json={"refresh_token": tokens["access_token"]})
    assert res.status_code == 401


def test_expired_token_is_rejected(anon_client, outbox):
    register_and_verify(anon_client, outbox)
    expired = create_token(1, "access", 0, timedelta(seconds=-1))
    res = anon_client.get(f"{AUTH}/me", headers=bearer(expired))
    assert res.status_code == 401 and "expired" in res.json()["error"]["message"]


def test_logout_revokes_all_tokens(anon_client, outbox):
    register_and_verify(anon_client, outbox)
    tokens = login(anon_client)
    assert anon_client.post(f"{AUTH}/logout", headers=bearer(tokens["access_token"])).status_code == 200
    assert anon_client.get(f"{AUTH}/me", headers=bearer(tokens["access_token"])).status_code == 401
    assert (
        anon_client.post(f"{AUTH}/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )


# ---------------------------------------------------------------- password recovery


def test_full_password_reset_flow(anon_client, outbox):
    register_and_verify(anon_client, outbox)
    old_tokens = login(anon_client)

    assert anon_client.post(f"{AUTH}/forgot-password", json={"email": EMAIL}).status_code == 202
    assert "Reset" in outbox.sent[-1]["subject"]

    res = anon_client.post(f"{AUTH}/verify-otp", json={"email": EMAIL, "code": outbox.last_code()})
    assert res.status_code == 200
    reset_token = res.json()["reset_token"]

    new = {"reset_token": reset_token, "new_password": "NewSecret456", "confirm_password": "NewSecret456"}
    assert anon_client.post(f"{AUTH}/reset-password", json=new).status_code == 200

    # Reset token is single-use, old sessions are signed out, old password no longer works.
    assert anon_client.post(f"{AUTH}/reset-password", json=new).status_code == 401
    assert anon_client.get(f"{AUTH}/me", headers=bearer(old_tokens["access_token"])).status_code == 401
    assert (
        anon_client.post(f"{AUTH}/login", json={"email": EMAIL, "password": USER["password"]}).status_code
        == 401
    )
    assert login(anon_client, password="NewSecret456")


def test_forgot_password_for_unknown_email_looks_the_same(anon_client, outbox):
    res = anon_client.post(f"{AUTH}/forgot-password", json={"email": "nobody@example.com"})
    assert res.status_code == 202 and outbox.sent == []


def test_verify_email_code_cannot_reset_password(anon_client, outbox):
    anon_client.post(f"{AUTH}/register", json=USER)
    res = anon_client.post(f"{AUTH}/verify-otp", json={"email": EMAIL, "code": outbox.last_code()})
    assert res.status_code == 400


def test_reset_password_requires_matching_confirmation(anon_client):
    payload = {"reset_token": "x", "new_password": "NewSecret456", "confirm_password": "Different456"}
    assert anon_client.post(f"{AUTH}/reset-password", json=payload).status_code == 422


def test_change_password(client):
    payload = {
        "current_password": "Wrong1234",
        "new_password": "NewSecret456",
        "confirm_password": "NewSecret456",
    }
    assert client.post(f"{AUTH}/change-password", json=payload).status_code == 401

    payload["current_password"] = USER["password"]
    res = client.post(f"{AUTH}/change-password", json=payload)
    assert res.status_code == 200
    # The old token is revoked; the returned one works.
    assert client.get(f"{AUTH}/me").status_code == 401
    assert client.get(f"{AUTH}/me", headers=bearer(res.json()["access_token"])).status_code == 200


# ---------------------------------------------------------------- service rules (time-based)


class Clock:
    def __init__(self) -> None:
        self.now = utcnow()

    def __call__(self):
        return self.now


def test_resend_cooldown_and_code_expiry(db):
    clock, outbox = Clock(), FakeEmailSender()
    settings = Settings(_env_file=None, otp_resend_cooldown_seconds=60, otp_expire_minutes=10)
    service = AuthService(db, outbox, settings, now=clock)
    service.register(RegisterRequest(**USER))

    user = service.repo.get_by_email(EMAIL)
    assert user is not None
    with pytest.raises(TooManyRequestsError):
        service._send_otp(user, OTPPurpose.VERIFY_EMAIL)
    service.resend_otp(EMAIL, OTPPurpose.VERIFY_EMAIL)  # public resend stays silent
    assert len(outbox.sent) == 1

    clock.now += timedelta(minutes=11)
    with pytest.raises(InvalidOTPError):
        service.verify_email(EMAIL, outbox.last_code())
