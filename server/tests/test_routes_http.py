from fastapi.testclient import TestClient

from pocketclaude.main import app

client = TestClient(app)


def test_head_root_preflight_ok():
    resp = client.head("/")
    assert resp.status_code == 200


def test_head_api_hello_ok():
    resp = client.head("/api/hello")
    assert resp.status_code == 200


def test_unknown_post_returns_404_with_body():
    resp = client.post("/v1/complete", json={"x": 1})
    assert resp.status_code == 404
    assert resp.json() == {"detail": "not found"}


def test_healthz_reports_version():
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["version"] == "0.2.1"


def test_options_preflight_allowed():
    resp = client.options("/v1/messages")
    assert resp.status_code == 204
