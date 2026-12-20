"""Every error, whatever its cause, uses the same JSON shape and carries a request id."""

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from src.common.exceptions import AppError, ConflictError, NotFoundError, ServiceUnavailableError
from src.main import create_app
from src.project.exceptions import ProjectNotFoundError


def assert_error_shape(res, status, code):
    assert res.status_code == status
    error = res.json()["error"]
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    assert error["request_id"] == res.headers["X-Request-ID"]
    return error


@pytest.fixture
def app_client():
    app = create_app()
    router = APIRouter()

    @router.get("/boom")
    def boom():
        raise RuntimeError("secret internal detail")

    @router.get("/db-down")
    def db_down():
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    @router.get("/custom")
    def custom():
        raise ConflictError("That slug is taken.", code="slug_taken", details={"slug": "abc"})

    app.include_router(router, prefix="/test")
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_app_error_shape(client):
    error = assert_error_shape(client.get("/api/v1/projects/999"), 404, "project_not_found")
    assert "details" not in error


def test_validation_error_lists_fields(client):
    error = assert_error_shape(client.post("/api/v1/projects", json={"name": ""}), 422, "validation_error")
    fields = {d["field"] for d in error["details"]}
    assert "name" in fields and "owner" not in fields  # the owner defaults to the caller


def test_invalid_json(client):
    res = client.post("/api/v1/projects", content=b'{"name": ', headers={"Content-Type": "application/json"})
    assert_error_shape(res, 422, "invalid_json")


def test_unknown_route_and_method(app_client):
    assert_error_shape(app_client.get("/api/v1/nope"), 404, "not_found")
    assert_error_shape(app_client.delete("/api/v1/health"), 405, "method_not_allowed")


def test_unexpected_error_is_masked_and_logged(app_client, caplog):
    error = assert_error_shape(app_client.get("/test/boom"), 500, "internal_error")
    assert "secret" not in error["message"]
    assert "secret internal detail" in caplog.text  # full detail stays in the server log


def test_database_down_is_503(app_client):
    error = assert_error_shape(app_client.get("/test/db-down"), 503, "database_unavailable")
    assert "connection refused" not in error["message"]


def test_code_and_details_override(app_client):
    error = assert_error_shape(app_client.get("/test/custom"), 409, "slug_taken")
    assert error["details"] == {"slug": "abc"}


def test_incoming_request_id_is_reused_if_safe(app_client):
    res = app_client.get("/api/v1/health", headers={"X-Request-ID": "abc-123"})
    assert res.headers["X-Request-ID"] == "abc-123"
    res = app_client.get("/api/v1/health", headers={"X-Request-ID": "bad id <script>"})
    assert res.headers["X-Request-ID"] != "bad id <script>"


def test_401_has_www_authenticate(anon_client):
    res = anon_client.get("/api/v1/auth/me")
    assert_error_shape(res, 401, "not_authenticated")
    assert res.headers["WWW-Authenticate"] == "Bearer"


def test_error_hierarchy_and_defaults():
    assert issubclass(ProjectNotFoundError, NotFoundError) and issubclass(NotFoundError, AppError)
    assert ProjectNotFoundError("x").status_code == 404
    assert ServiceUnavailableError().message  # default message
    e = ConflictError("x", code="custom")
    assert e.code == "custom" and ConflictError.code == "conflict"  # override is per instance


def test_openapi_documents_the_error_schema():
    schema = create_app().openapi()
    resp = schema["paths"]["/api/v1/projects/{project_id}"]["get"]["responses"]["404"]
    assert resp["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")
