import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database import User, add_first_team_lead, engine
from app.main import app

PASSWORD = "a-long-password"


@pytest.fixture
def developer(client):
    """A second browser, signed in as a developer the team lead added."""
    person = {"username": "dev1", "password": PASSWORD, "role": "developer"}
    assert client.post("/api/users", json=person).status_code == 201
    browser = TestClient(app)
    browser.post("/api/login", json={"username": "dev1", "password": PASSWORD})
    return browser


def add_release(client, title):
    return client.post("/api/releases", json={"title": title, "type": "bug fix"}).json()["id"]


def test_visitor_is_sent_to_sign_in(visitor):
    for page in ("/", "/history", "/account"):
        assert visitor.get(page).url.path == "/login"


@pytest.mark.parametrize("path", ["releases", "deployments", "metrics", "changes"])
def test_visitor_cannot_read_the_api(visitor, path):
    assert visitor.get(f"/api/{path}").status_code == 401


def test_visitor_cannot_change_anything(visitor):
    release = {"title": "Sneaky", "type": "bug fix"}
    person = {"username": "sneaky", "password": PASSWORD, "role": "team lead"}
    passwords = {"current_password": "x", "new_password": PASSWORD}
    assert visitor.post("/api/releases", json=release).status_code == 401
    assert visitor.patch("/api/releases/1", json={}).status_code == 401
    assert visitor.post("/api/users", json=person).status_code == 401
    assert visitor.post("/api/password", json=passwords).status_code == 401


@pytest.mark.parametrize("username", ["teamlead", "nobody"])
def test_wrong_details_are_refused(visitor, username):
    response = visitor.post("/api/login", json={"username": username, "password": "wrong"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Wrong username or password"


def test_forged_cookie_is_refused(visitor):
    visitor.cookies.set("session", "eyJ1c2VyX2lkIjogMX0=.fake.signature")
    assert visitor.get("/api/releases").status_code == 401


def test_sign_out(client):
    assert client.get("/api/releases").status_code == 200
    client.post("/api/logout")
    assert client.get("/api/releases").status_code == 401


def test_history_records_who_what_and_when(client):
    release = add_release(client, "Fix menu")
    client.patch(f"/api/releases/{release}", json={"status": "in progress"})
    client.patch(f"/api/releases/{release}", json={"design_approved": True})
    client.patch(f"/api/releases/{release}", json={"design_approved": True})  # No real change.
    changes = client.get("/api/changes").json()
    assert [(c["field"], c["old_value"], c["new_value"]) for c in changes] == [
        ("design approved", "no", "yes"),
        ("status", "planned", "in progress"),
        ("release", "", "created"),
    ]
    assert {c["username"] for c in changes} == {"teamlead"}
    assert {c["release_title"] for c in changes} == {"Fix menu"}
    assert all(c["changed_at"] for c in changes)


def test_refused_change_leaves_no_history(client):
    release = add_release(client, "Not approved")
    client.patch(f"/api/releases/{release}", json={"status": "released"})
    assert len(client.get("/api/changes").json()) == 1


def test_developer_sees_own_changes_and_team_lead_sees_all(client, developer):
    add_release(client, "From the lead")
    add_release(developer, "From the developer")
    assert [c["username"] for c in developer.get("/api/changes").json()] == ["dev1"]
    assert [c["username"] for c in client.get("/api/changes").json()] == ["dev1", "teamlead"]
    assert "From the lead" not in developer.get("/history").text
    assert "From the developer" in client.get("/history").text


def test_developer_cannot_add_people(developer):
    person = {"username": "dev2", "password": PASSWORD, "role": "team lead"}
    assert developer.post("/api/users", json=person).status_code == 403
    assert "Add person" not in developer.get("/account").text


def test_username_can_be_used_once(client, developer):
    person = {"username": "dev1", "password": PASSWORD, "role": "developer"}
    assert client.post("/api/users", json=person).status_code == 409


def test_change_password(client, developer):
    new = "another-long-password"
    wrong = {"current_password": "wrong", "new_password": new}
    assert developer.post("/api/password", json=wrong).status_code == 403
    right = {"current_password": PASSWORD, "new_password": new}
    assert developer.post("/api/password", json=right).status_code == 204
    for password, status in ((PASSWORD, 401), (new, 204)):
        details = {"username": "dev1", "password": password}
        assert developer.post("/api/login", json=details).status_code == status


def test_password_is_not_stored_and_first_account_is_made_once(client):
    with Session(engine) as db:
        add_first_team_lead(db)
        people = db.query(User).all()
    assert len(people) == 1
    assert "test-password" not in people[0].password_hash
