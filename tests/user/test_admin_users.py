"""User management (CRUD) by administrators."""

from tests.conftest import ADMIN, USER

USERS = "/api/v1/admin/users"
NEW = {"email": "eric@example.com", "full_name": "Eric", "password": "Eric12345"}


def login_ok(c, email, password) -> bool:
    res = c.post(
        "/api/v1/auth/login", json={"email": email, "password": password}, headers={"Authorization": ""}
    )
    return bool(res.status_code == 200)


def admin_id(c, headers) -> int:
    return int(c.get("/api/v1/auth/me", headers=headers).json()["id"])


# ---------------------------------------------------------------- access control


def test_regular_user_cannot_manage_users(client):
    res = client.get(USERS)
    assert res.status_code == 403 and res.json()["error"]["code"] == "permission_denied"
    assert client.post(USERS, json=NEW).status_code == 403
    assert client.delete(f"{USERS}/1").status_code == 403


def test_anonymous_cannot_manage_users(anon_client):
    assert anon_client.get(USERS).status_code == 401


def test_users_cannot_make_themselves_admin(client):
    assert client.patch("/api/v1/auth/me", json={"role": "admin"}).status_code == 422
    assert client.post("/api/v1/auth/register", json={**NEW, "role": "admin"}).status_code == 422


# ---------------------------------------------------------------- CRUD


def test_create_get_list(anon_client, admin_headers):
    c, h = anon_client, admin_headers
    res = c.post(USERS, json={**NEW, "email": "Eric@Example.com"}, headers=h)
    assert res.status_code == 201
    user = res.json()
    assert user["email"] == "eric@example.com" and user["role"] == "user" and user["is_verified"] is True
    assert "hashed_password" not in user and "password" not in user

    assert login_ok(c, NEW["email"], NEW["password"])  # verified by default: can sign in at once
    assert c.get(f"{USERS}/{user['id']}", headers=h).json()["email"] == "eric@example.com"

    assert c.get(USERS, headers=h).json()["total"] == 2
    assert [u["email"] for u in c.get(USERS, params={"q": "eric"}, headers=h).json()["items"]] == [
        NEW["email"]
    ]
    assert [u["email"] for u in c.get(USERS, params={"role": "admin"}, headers=h).json()["items"]] == [
        ADMIN["email"]
    ]


def test_create_duplicate_and_invalid(anon_client, admin_headers):
    c, h = anon_client, admin_headers
    assert c.post(USERS, json=NEW, headers=h).status_code == 201
    assert c.post(USERS, json={**NEW, "email": "ERIC@example.com"}, headers=h).status_code == 409
    assert (
        c.post(USERS, json={**NEW, "email": "x@example.com", "password": "weak"}, headers=h).status_code
        == 422
    )
    assert (
        c.post(USERS, json={**NEW, "email": "y@example.com", "role": "superuser"}, headers=h).status_code
        == 422
    )


def test_update_fields_and_promote(anon_client, admin_headers):
    c, h = anon_client, admin_headers
    uid = c.post(USERS, json=NEW, headers=h).json()["id"]
    res = c.patch(f"{USERS}/{uid}", json={"full_name": "Eric N.", "role": "admin"}, headers=h)
    assert res.status_code == 200
    assert res.json()["full_name"] == "Eric N." and res.json()["role"] == "admin"


def test_admin_sets_password_signs_user_out(anon_client, admin_headers):
    c, h = anon_client, admin_headers
    uid = c.post(USERS, json=NEW, headers=h).json()["id"]
    token = c.post("/api/v1/auth/login", json={"email": NEW["email"], "password": NEW["password"]}).json()[
        "access_token"
    ]

    assert c.patch(f"{USERS}/{uid}", json={"password": "Changed123"}, headers=h).status_code == 200
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert not login_ok(c, NEW["email"], NEW["password"])
    assert login_ok(c, NEW["email"], "Changed123")


def test_deactivate_blocks_access(anon_client, admin_headers):
    c, h = anon_client, admin_headers
    uid = c.post(USERS, json=NEW, headers=h).json()["id"]
    token = c.post("/api/v1/auth/login", json={"email": NEW["email"], "password": NEW["password"]}).json()[
        "access_token"
    ]

    assert c.patch(f"{USERS}/{uid}", json={"is_active": False}, headers=h).status_code == 200
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert not login_ok(c, NEW["email"], NEW["password"])

    c.patch(f"{USERS}/{uid}", json={"is_active": True}, headers=h)
    assert login_ok(c, NEW["email"], NEW["password"])


def test_change_email_conflict(anon_client, admin_headers):
    c, h = anon_client, admin_headers
    uid = c.post(USERS, json=NEW, headers=h).json()["id"]
    assert c.patch(f"{USERS}/{uid}", json={"email": ADMIN["email"]}, headers=h).status_code == 409


def test_unlock_and_revoke_sessions(anon_client, admin_headers):
    c, h = anon_client, admin_headers
    uid = c.post(USERS, json=NEW, headers=h).json()["id"]
    for _ in range(5):
        c.post("/api/v1/auth/login", json={"email": NEW["email"], "password": "Wrong1234"})
    assert not login_ok(c, NEW["email"], NEW["password"])  # locked

    assert c.post(f"{USERS}/{uid}/unlock", headers=h).json()["locked_until"] is None
    token = c.post("/api/v1/auth/login", json={"email": NEW["email"], "password": NEW["password"]}).json()[
        "access_token"
    ]

    assert c.post(f"{USERS}/{uid}/revoke-sessions", headers=h).status_code == 200
    assert c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_delete_user(anon_client, admin_headers):
    c, h = anon_client, admin_headers
    uid = c.post(USERS, json=NEW, headers=h).json()["id"]
    assert c.delete(f"{USERS}/{uid}", headers=h).status_code == 204
    assert c.get(f"{USERS}/{uid}", headers=h).status_code == 404
    assert c.delete(f"{USERS}/{uid}", headers=h).status_code == 404
    assert not login_ok(c, NEW["email"], NEW["password"])


def test_delete_user_with_pending_codes(anon_client, admin_headers, outbox):
    c, h = anon_client, admin_headers
    c.post("/api/v1/auth/register", json=USER)  # creates an OTP row
    uid = c.get(USERS, params={"q": USER["email"]}, headers=h).json()["items"][0]["id"]
    assert c.delete(f"{USERS}/{uid}", headers=h).status_code == 204


# ---------------------------------------------------------------- admin lock-out protection


def test_admin_cannot_demote_deactivate_or_delete_self(anon_client, admin_headers):
    c, h = anon_client, admin_headers
    me = admin_id(c, h)
    assert c.patch(f"{USERS}/{me}", json={"role": "user"}, headers=h).status_code == 403
    assert c.patch(f"{USERS}/{me}", json={"is_active": False}, headers=h).status_code == 403
    assert c.delete(f"{USERS}/{me}", headers=h).status_code == 403
    assert c.patch(f"{USERS}/{me}", json={"full_name": "Boss"}, headers=h).status_code == 200


def test_other_admin_can_be_demoted_while_one_remains(anon_client, admin_headers):
    c, h = anon_client, admin_headers
    uid = c.post(USERS, json={**NEW, "role": "admin"}, headers=h).json()["id"]
    assert c.patch(f"{USERS}/{uid}", json={"role": "user"}, headers=h).status_code == 200
