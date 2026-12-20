"""REST API tests for /api/v1/projects."""

from src.project.schemas import ProjectCreate
from src.project.services import ProjectService
from tests.conftest import ADMIN, USER

BASE = "/api/v1/projects"
OTHER = "eric@example.com"


def test_health(client):
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"


def test_create_and_get(client):
    res = client.post(BASE, json={"name": "  Payroll  ", "deadline": "2027-01-15"})
    assert res.status_code == 201
    project = res.json()
    assert project["name"] == "Payroll"  # whitespace stripped
    assert project["owner"] == USER["email"]  # defaults to the signed-in user
    assert project["status"] == "planned"
    assert project["priority"] == "medium"
    assert project["is_overdue"] is False

    assert client.get(f"{BASE}/{project['id']}").json()["name"] == "Payroll"


def test_duplicate_name_is_rejected_case_insensitively(seeded):
    res = seeded.post(BASE, json={"name": "mobile money app"})
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "project_already_exists"


def test_invalid_input(client):
    assert client.post(BASE, json={"name": "", "owner": "A"}).status_code == 422
    assert client.post(BASE, json={"name": "X", "owner": "A", "progress": 150}).status_code == 422
    assert client.post(BASE, json={"name": "X", "owner": "A", "status": "done"}).status_code == 422
    assert client.post(BASE, json={"name": "X", "owner": "A", "hacker": 1}).status_code == 422


def test_list_and_filter(seeded):
    assert seeded.get(BASE).json()["total"] == 3
    mine = seeded.get(BASE, params={"owner": USER["email"].upper()}).json()
    assert mine["total"] == 3
    done = seeded.get(BASE, params={"status": "completed"}).json()
    assert [p["name"] for p in done["items"]] == ["Data Warehouse"]


def test_pagination(seeded):
    page = seeded.get(BASE, params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 3
    assert len(page["items"]) == 1


def test_search(seeded):
    names = [p["name"] for p in seeded.get(f"{BASE}/search", params={"q": "marketing"}).json()["items"]]
    assert names == ["Website Redesign"]


def test_update(seeded):
    pid = seeded.get(BASE, params={"status": "planned"}).json()["items"][0]["id"]
    res = seeded.patch(f"{BASE}/{pid}", json={"status": "completed"})
    assert res.status_code == 200
    assert res.json()["status"] == "completed"
    assert res.json()["progress"] == 100  # completing sets progress to 100


def test_update_rename_to_existing_name_conflicts(seeded):
    pid = seeded.get(BASE, params={"status": "planned"}).json()["items"][0]["id"]
    res = seeded.patch(f"{BASE}/{pid}", json={"name": "Data Warehouse"})
    assert res.status_code == 409


def test_not_found(client, admin_headers):
    assert client.get(f"{BASE}/999").status_code == 404
    assert client.patch(f"{BASE}/999", json={"owner": "x"}).status_code == 404
    assert client.delete(f"{BASE}/999", headers=admin_headers).status_code == 404


def test_only_admin_can_delete(seeded, admin_headers):
    pid = seeded.get(BASE).json()["items"][0]["id"]
    res = seeded.delete(f"{BASE}/{pid}")  # regular user
    assert res.status_code == 403 and res.json()["error"]["code"] == "permission_denied"
    assert seeded.delete(f"{BASE}/{pid}", headers=admin_headers).status_code == 204
    assert seeded.get(f"{BASE}/{pid}").status_code == 404


def test_statistics(seeded):
    stats = seeded.get(f"{BASE}/statistics").json()
    assert stats["total"] == 3
    assert stats["by_status"]["in_progress"] == 1
    assert stats["overdue_count"] == 1  # completed projects are never overdue
    assert stats["overdue"][0]["name"] == "Mobile Money App"
    assert stats["overdue"][0]["days_overdue"] == 19
    assert [p["name"] for p in stats["due_within_14_days"]] == ["Website Redesign"]
    assert stats["average_progress"] == round((60 + 0 + 100) / 3, 1)


# ---------------------------------------------------------------- privacy: members see only their own


def _someone_elses_project(db) -> int:
    project = ProjectService(db).create(ProjectCreate(name="Secret Plan", owner=OTHER, description="hidden"))
    return project.id


def test_members_never_see_other_peoples_projects(seeded, db):
    _someone_elses_project(db)

    listing = seeded.get(BASE).json()
    assert listing["total"] == 3 and "Secret Plan" not in [p["name"] for p in listing["items"]]
    assert seeded.get(BASE, params={"owner": OTHER}).json() == {"total": 0, "items": []}
    assert seeded.get(f"{BASE}/search", params={"q": "secret"}).json()["total"] == 0
    assert seeded.get(f"{BASE}/statistics").json()["total"] == 3


def test_other_peoples_projects_look_like_they_do_not_exist(seeded, db, admin_headers):
    pid = _someone_elses_project(db)
    for res in (
        seeded.get(f"{BASE}/{pid}"),
        seeded.patch(f"{BASE}/{pid}", json={"progress": 50}),
    ):
        assert res.status_code == 404 and res.json()["error"]["code"] == "project_not_found"
    assert seeded.get(f"{BASE}/{pid}", headers=admin_headers).json()["progress"] == 0  # unchanged


def test_member_cannot_create_a_project_for_someone_else(client):
    res = client.post(BASE, json={"name": "Payroll", "owner": OTHER})
    assert res.status_code == 403 and "only create projects that you own" in res.json()["error"]["message"]
    assert client.post(BASE, json={"name": "Payroll", "owner": USER["email"].upper()}).status_code == 201


def test_member_cannot_give_their_project_away(seeded):
    pid = seeded.get(BASE).json()["items"][0]["id"]
    res = seeded.patch(f"{BASE}/{pid}", json={"owner": OTHER})
    assert res.status_code == 403 and res.json()["error"]["code"] == "permission_denied"
    assert seeded.patch(f"{BASE}/{pid}", json={"owner": USER["email"]}).status_code == 200  # no change


def test_admin_sees_and_assigns_every_project(seeded, db, admin_headers):
    _someone_elses_project(db)
    assert seeded.get(BASE, headers=admin_headers).json()["total"] == 4

    own = seeded.post(BASE, json={"name": "Admin Work"}, headers=admin_headers).json()
    assert own["owner"] == ADMIN["email"]
    assigned = seeded.post(BASE, json={"name": "For Eric", "owner": OTHER}, headers=admin_headers).json()
    assert assigned["owner"] == OTHER
    moved = seeded.patch(f"{BASE}/{assigned['id']}", json={"owner": USER["email"]}, headers=admin_headers)
    assert moved.status_code == 200
    assert "For Eric" in [p["name"] for p in seeded.get(BASE).json()["items"]]  # now visible to Aline


def test_changing_a_users_email_moves_their_projects(seeded, admin_headers):
    users = seeded.get("/api/v1/admin/users", headers=admin_headers).json()["items"]
    aline = next(u for u in users if u["email"] == USER["email"])
    res = seeded.patch(
        f"/api/v1/admin/users/{aline['id']}", json={"email": "aline.new@example.com"}, headers=admin_headers
    )
    assert res.status_code == 200
    owners = {p["owner"] for p in seeded.get(BASE, headers=admin_headers).json()["items"]}
    assert owners == {"aline.new@example.com"}
