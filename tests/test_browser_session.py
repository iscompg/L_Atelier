"""Phase 9: the browser session cookie, CSRF protection, the registration switch and production checks."""
import pytest
from fastapi.testclient import TestClient

from app import settings
from app.auth import COOKIE
from app.main import create_app

CSRF = {"X-Latelier-CSRF": "1"}


def browser(db_engine):
    return TestClient(create_app(db_engine), base_url="https://testserver")


def test_cookie_session_is_httponly_and_unsafe_requests_need_the_header(db_engine, owner_credentials):
    with browser(db_engine) as client:
        assert client.post("/auth/browser-login", json=owner_credentials).status_code == 403  # login CSRF
        response = client.post("/auth/browser-login", json=owner_credentials, headers=CSRF)
        assert response.status_code == 200 and "access_token" not in response.text
        cookie = response.headers["set-cookie"].lower()
        assert all(flag in cookie for flag in ("httponly", "secure", "samesite=strict", "path=/", "max-age=28800"))
        assert client.get("/auth/me").json()["username"] == owner_credentials["username"]
        assert client.get("/orders").status_code == 200
        line = {"items": [{"menu_id": 1, "quantity": 1}]}
        assert client.post("/orders", json=line).status_code == 403  # a cross-site form cannot add the header
        assert client.post("/orders", json=line, headers=CSRF).status_code == 201
        assert client.post("/auth/logout").status_code == 403
        out = client.post("/auth/logout", headers=CSRF)
        assert out.status_code == 200 and COOKIE in out.headers["set-cookie"] and "max-age=0" in out.headers["set-cookie"].lower()
        assert client.get("/auth/me").status_code == 401


def test_a_stolen_cookie_value_is_useless_after_logout_and_bearer_clients_still_work(db_engine, owner_credentials, owner_client):
    with browser(db_engine) as client:
        client.post("/auth/browser-login", json=owner_credentials, headers=CSRF)
        token = client.cookies[COOKIE]
        client.post("/auth/logout", headers=CSRF)
    with browser(db_engine) as other:
        other.cookies.set(COOKIE, token)
        assert other.get("/auth/me").status_code == 401
    with owner_client() as bearer:  # the Streamlit dashboard and scripts are unchanged
        assert bearer.post("/orders", json={"items": [{"menu_id": 1, "quantity": 1}]}).status_code == 201


def test_registration_can_be_turned_off(db_engine, monkeypatch):
    with TestClient(create_app(db_engine)) as client:
        assert client.get("/auth/options").json() == {"registration": True}
        monkeypatch.setenv("ALLOW_REGISTRATION", "false")
        assert client.get("/auth/options").json() == {"registration": False}
        refused = client.post("/auth/register", json={"username": "newcomer", "password": "a long enough password"})
        assert refused.status_code == 403 and "turned off" in refused.json()["detail"]


def test_production_refuses_unsafe_settings(db_engine, monkeypatch, owner_client):
    monkeypatch.setenv("APP_ENV", "production")
    with db_engine.connect() as conn:
        found = settings.problems(conn)
    assert any("registration" in f for f in found) and any("database role" in f for f in found)  # the test role is a superuser
    with pytest.raises(RuntimeError, match="Unsafe production settings"):
        with TestClient(create_app(db_engine)):
            pass
    monkeypatch.setenv("APP_ENV", "development")
    with owner_client() as client:
        config = next(c for c in client.get("/diagnostics").json()["components"] if c["name"] == "Configuration")
        assert config["status"] == "ok" and config["detail"].startswith("Development mode.") and "registration" in config["detail"]


def test_memory_options_come_from_the_server(owner_client):
    with owner_client() as client:
        body = client.get("/memory/options").json()
        assert body["topics"]["orders"] == "order counts by status" and "{subject}" in body["options"]["goal"]["review"]
