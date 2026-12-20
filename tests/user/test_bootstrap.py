"""The first admin of a new deployment is created from INITIAL_ADMIN_* settings."""

import logging

import pytest

from src.core.config import Settings
from src.core.security import hash_password
from src.user.models import User, UserRole
from src.user.repositories import UserRepository
from src.user.services.bootstrap import BootstrapResult, ensure_initial_admin

EMAIL = "Owner@Example.com"
PASSWORD = "Sample-Boot5trap"


def settings(**overrides) -> Settings:
    values = {
        "initial_admin_email": EMAIL,
        "initial_admin_password": PASSWORD,
        "initial_admin_name": "Merci RUYANGA",
        **overrides,
    }
    return Settings(_env_file=None, **values)


@pytest.mark.parametrize(
    "overrides",
    [{"initial_admin_email": None}, {"initial_admin_password": None}, {"initial_admin_password": ""}],
)
def test_nothing_happens_when_not_configured(db, overrides):
    assert ensure_initial_admin(db, settings(**overrides)) is BootstrapResult.NOT_CONFIGURED
    assert UserRepository(db).list()[0] == 0


def test_creates_a_verified_admin_that_can_sign_in(db, anon_client):
    assert ensure_initial_admin(db, settings()) is BootstrapResult.CREATED

    user = UserRepository(db).get_by_email("owner@example.com")
    assert user is not None
    assert (user.role, user.is_active, user.is_verified) == (UserRole.ADMIN, True, True)
    assert user.full_name == "Merci RUYANGA" and user.hashed_password != PASSWORD

    res = anon_client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert res.status_code == 200 and res.json()["access_token"]


def test_restarts_never_change_an_existing_account(db):
    db.add(
        User(email="owner@example.com", full_name="Changed Later", hashed_password=hash_password("Other123x"))
    )
    db.commit()

    assert ensure_initial_admin(db, settings()) is BootstrapResult.ALREADY_EXISTS
    user = UserRepository(db).get_by_email("owner@example.com")
    assert user is not None and user.full_name == "Changed Later" and user.role == UserRole.USER


def test_running_twice_creates_one_admin(db):
    assert ensure_initial_admin(db, settings()) is BootstrapResult.CREATED
    assert ensure_initial_admin(db, settings()) is BootstrapResult.ALREADY_EXISTS
    assert UserRepository(db).list()[0] == 1


@pytest.mark.parametrize(
    ("overrides", "setting"),
    [
        ({"initial_admin_email": "not-an-email"}, "INITIAL_ADMIN_EMAIL"),
        ({"initial_admin_email": "a@b"}, "INITIAL_ADMIN_EMAIL"),
        ({"initial_admin_password": "short"}, "INITIAL_ADMIN_PASSWORD"),
        ({"initial_admin_password": "alllowercase1"}, "INITIAL_ADMIN_PASSWORD"),
    ],
)
def test_invalid_settings_are_reported_and_nothing_is_created(db, caplog, overrides, setting):
    with caplog.at_level(logging.ERROR):
        assert ensure_initial_admin(db, settings(**overrides)) is BootstrapResult.INVALID
    assert setting in caplog.text
    assert UserRepository(db).list()[0] == 0


def test_the_password_is_never_logged(db, caplog):
    with caplog.at_level(logging.DEBUG):
        ensure_initial_admin(db, settings())
        ensure_initial_admin(db, settings())
        ensure_initial_admin(db, settings(initial_admin_email="x@example.com", initial_admin_password="weak"))
    assert PASSWORD not in caplog.text and "weak" not in caplog.text.replace("too weak", "")
