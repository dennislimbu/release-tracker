import pytest

KEY = {"X-API-Key": "test-key"}
DEPLOYMENT = {
    "version": "1.0.1",
    "environment": "production",
    "status": "succeeded",
    "committed_at": "2026-01-01T09:00:00Z",
}


def add_release(client, title="Fix login error", type="bug fix"):
    return client.post("/api/releases", json={"title": title, "type": type})


def test_health_and_readiness(client):
    assert client.get("/healthz").json()["status"] == "ok"
    assert client.get("/readyz").status_code == 200


@pytest.mark.parametrize("type", ["bug fix", "improvement", "documentation"])
def test_create_each_type_of_release(client, type):
    response = add_release(client, type=type)
    assert response.status_code == 201
    assert response.json()["status"] == "planned"
    assert len(client.get("/api/releases").json()) == 1


@pytest.mark.parametrize(
    "body", [{}, {"title": "ab", "type": "bug fix"}, {"title": "abc", "type": "x"}]
)
def test_bad_release_is_rejected(client, body):
    assert client.post("/api/releases", json=body).status_code == 422


@pytest.mark.parametrize("approvals", [{}, {"design_approved": True}, {"frontend_approved": True}])
def test_release_needs_both_teams(client, approvals):
    url = f"/api/releases/{add_release(client).json()['id']}"
    assert client.patch(url, json={"status": "released", **approvals}).status_code == 409
    saved = client.get("/api/releases").json()[0]
    assert saved["status"] == "planned"
    assert not saved["design_approved"] and not saved["frontend_approved"]


def test_approval_cannot_be_withdrawn_after_release(client):
    url = f"/api/releases/{add_release(client).json()['id']}"
    done = {"status": "released", "design_approved": True, "frontend_approved": True}
    assert client.patch(url, json=done).json()["status"] == "released"
    assert client.patch(url, json={"design_approved": False}).status_code == 409


def test_update_unknown_release(client):
    assert client.patch("/api/releases/999", json={"status": "planned"}).status_code == 404


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong"}])
def test_deployment_needs_the_key(client, headers):
    assert client.post("/api/deployments", json=DEPLOYMENT, headers=headers).status_code == 401


def test_deployments_are_refused_when_no_key_is_configured(client, monkeypatch):
    monkeypatch.delenv("API_KEY")
    response = client.post("/api/deployments", json=DEPLOYMENT, headers={"X-API-Key": ""})
    assert response.status_code == 401


def test_repeated_report_counts_once_but_rollback_counts_again(client):
    def report(version):
        body = {**DEPLOYMENT, "version": version}
        return client.post("/api/deployments", json=body, headers=KEY).status_code

    assert [report(v) for v in ("1.0.1", "1.0.1", "1.0.2", "1.0.1")] == [201, 200, 201, 201]
    assert client.get("/api/metrics").json()["total_deployments"] == 3


def test_dashboard_shows_data_and_escapes_it(client):
    add_release(client, title="<script>alert(1)</script>")
    client.post("/api/deployments", json=DEPLOYMENT, headers=KEY)
    page = client.get("/")
    assert "1.0.1" in page.text
    assert "<script>alert(1)" not in page.text
    assert "default-src 'self'" in page.headers["Content-Security-Policy"]
