"""REST API tests for /api/v1/projects."""

BASE = "/api/v1/projects"


def test_health(client):
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"


def test_create_and_get(client):
    res = client.post(BASE, json={"name": "  Payroll  ", "owner": "Jean", "deadline": "2027-01-15"})
    assert res.status_code == 201
    project = res.json()
    assert project["name"] == "Payroll"  # whitespace stripped
    assert project["status"] == "planned"
    assert project["priority"] == "medium"
    assert project["is_overdue"] is False

    assert client.get(f"{BASE}/{project['id']}").json()["name"] == "Payroll"


def test_duplicate_name_is_rejected_case_insensitively(seeded):
    res = seeded.post(BASE, json={"name": "mobile money app", "owner": "Bob"})
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "project_already_exists"


def test_invalid_input(client):
    assert client.post(BASE, json={"name": "", "owner": "A"}).status_code == 422
    assert client.post(BASE, json={"name": "X", "owner": "A", "progress": 150}).status_code == 422
    assert client.post(BASE, json={"name": "X", "owner": "A", "status": "done"}).status_code == 422
    assert client.post(BASE, json={"name": "X", "owner": "A", "hacker": 1}).status_code == 422


def test_list_and_filter(seeded):
    assert seeded.get(BASE).json()["total"] == 3
    aline = seeded.get(BASE, params={"owner": "aline"}).json()
    assert aline["total"] == 2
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
