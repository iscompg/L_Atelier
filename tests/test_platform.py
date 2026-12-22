"""Phase 9.4: platform administrators, controlled restaurant creation, invitations, requests, readiness and the audit log."""
import secrets

import pytest
from fastapi.testclient import TestClient

from app.auth import Credentials
from app.main import create_app
from app.platform import create_admin

PROFILE = {"name": "Second Kitchen", "location": "Pune", "cuisine": "Cafe", "operating_hours": "09:00-17:00"}
CSRF = {"X-Latelier-CSRF": "1"}


def creds(name):
    return {"username": name, "password": secrets.token_urlsafe(18)}


def sign_in(client, data):
    token = client.post("/auth/login", json=data).json()["access_token"]
    client.headers["Authorization"] = "Bearer " + token


@pytest.fixture
def admin(db_engine):
    data = creds("platform_admin")
    with db_engine.begin() as conn:
        create_admin(conn, Credentials(**data))
    return data


def audit(db_engine):
    with db_engine.connect() as conn:
        return [r[0] for r in conn.exec_driver_sql("SELECT action FROM platform_audit ORDER BY id").all()]


def test_only_administrators_create_restaurants(db_engine, owner_client, admin, monkeypatch):
    monkeypatch.delenv("ALLOW_REGISTRATION")
    with owner_client() as owner, TestClient(create_app(db_engine)) as anon:
        assert anon.post("/auth/register", json=creds("walk_in")).status_code == 403  # self-registration is off by default
        assert anon.post("/platform/restaurants", json={**PROFILE, "owner": {"user_id": 1}}).status_code == 401
        me = owner.get("/auth/me").json()
        assert me["platform_admin"] is False  # existing owners are not promoted
        assert owner.post("/platform/restaurants", json={**PROFILE, "owner": {"user_id": me["id"]}}).status_code == 403
        assert owner.get("/platform/restaurants").status_code == 403
        assert "refused_create_restaurant" in audit(db_engine)
        # An owner's own request is only a request.
        asked = owner.post("/restaurants", json=PROFILE)
        assert asked.status_code == 202 and asked.json()["status"] == "pending"
        assert owner.post("/restaurants", json=PROFILE).status_code == 409
        assert [m["id"] for m in owner.get("/auth/me").json()["memberships"]] == [1]
        with db_engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT count(*) FROM restaurants").scalar_one() == 1


def test_owners_cannot_escalate(db_engine, owner_client):
    with owner_client() as owner:
        uid = owner.get("/auth/me").json()["id"]
        assert owner.post("/auth/memberships", json={"user_id": uid, "role": "owner"}).status_code == 422
        assert owner.post("/auth/invitations", json={"username": "second_owner", "role": "owner"}).status_code == 422
        assert owner.post("/auth/memberships", json={"user_id": uid, "role": "platform_admin"}).status_code == 422
        assert owner.get("/auth/me").json()["platform_admin"] is False
    with db_engine.begin() as conn, pytest.raises(ValueError):
        create_admin(conn, Credentials(username="test_owner", password="x" * 16))  # never promotes an existing account


def test_admin_onboards_a_restaurant_and_its_owner_activates(db_engine, owner_client, admin):
    with TestClient(create_app(db_engine)) as console, TestClient(create_app(db_engine)) as newcomer, owner_client() as other_owner:
        sign_in(console, admin)
        assert console.get("/auth/me").json()["platform_admin"] is True
        made = console.post("/platform/restaurants", json={**PROFILE, "owner": {"username": "Owner_B"}}).json()
        rid, invitation = made["restaurant_id"], made["invitation"]
        assert invitation["role"] == "owner" and invitation["username"] == "owner_b" and invitation["activation_path"].endswith(invitation["token"])
        listed = {r["id"]: r for r in console.get("/platform/restaurants").json()}
        assert listed[rid]["owners"] == [] and listed[rid]["open_invitations"] == 1 and "orders" not in listed[rid]
        # The administrator sees no restaurant's records, and cannot select one.
        for path in ("/orders", "/menu", "/inventory", "/analytics/summary", "/knowledge"):
            assert console.get(path).status_code == 403, path
        assert console.post("/auth/restaurant", json={"restaurant_id": rid}).status_code == 403
        # Activation: the link holder chooses a password; the token works once.
        bad = newcomer.post("/auth/invitations/inspect", json={"token": "A" * 43}, headers=CSRF)
        assert bad.status_code == 404
        seen = newcomer.post("/auth/invitations/inspect", json={"token": invitation["token"]}, headers=CSRF).json()
        assert seen == {**seen, "restaurant": "Second Kitchen", "role": "owner", "username": "owner_b", "existing_account": False}
        assert newcomer.post("/auth/invitations/accept", json={"token": invitation["token"], "password": "short"}, headers=CSRF).status_code == 422
        password = secrets.token_urlsafe(18)
        assert newcomer.post("/auth/invitations/accept", json={"token": invitation["token"], "password": password}, headers=CSRF).is_success
        assert newcomer.post("/auth/invitations/accept", json={"token": invitation["token"], "password": password}, headers=CSRF).status_code == 404
        sign_in(newcomer, {"username": "owner_b", "password": password})
        me = newcomer.get("/auth/me").json()
        assert me["memberships"] == [{"id": rid, "name": "Second Kitchen", "role": "owner"}] and me["restaurant_id"] == rid
        # Isolation: the new owner sees an empty restaurant and cannot reach restaurant 1; the first owner cannot reach the new one.
        assert newcomer.get("/menu").json() == [] and newcomer.get("/orders").json() == []
        assert newcomer.post("/auth/restaurant", json={"restaurant_id": 1}).status_code == 403
        assert other_owner.post("/auth/restaurant", json={"restaurant_id": rid}).status_code == 403
        # Readiness says what is missing in plain words; the owner completes the details.
        ready = newcomer.get("/setup/readiness").json()
        assert ready["ready"] is False and "Menu" in ready["missing"] and next(i for i in ready["items"] if i["key"] == "profile")["ready"]
        assert newcomer.put("/setup/profile", json={**PROFILE, "cuisine": "Bakery"}).is_success
        # The owner invites a cook, who activates and gets kitchen access only.
        cook = newcomer.post("/auth/invitations", json={"username": "cook_b", "role": "kitchen_staff"}).json()
        assert [(i["username"], i["accepted_at"] is not None) for i in newcomer.get("/auth/invitations").json()] == [("cook_b", False), ("owner_b", True)]
    with TestClient(create_app(db_engine)) as staff:
        pw = secrets.token_urlsafe(18)
        assert staff.post("/auth/invitations/accept", json={"token": cook["token"], "password": pw}, headers=CSRF).is_success
        sign_in(staff, {"username": "cook_b", "password": pw})
        assert staff.get("/orders").is_success and staff.get("/analytics/historical/sales").status_code == 403
        assert staff.put("/setup/profile", json=PROFILE).status_code == 403 and staff.get("/auth/invitations").status_code == 403
    actions = audit(db_engine)
    assert {"create_restaurant", "invite_owner", "list_restaurants", "owner_activated", "admin_created"} <= set(actions)


def test_requests_wait_for_approval(db_engine, admin):
    with TestClient(create_app(db_engine)) as user, TestClient(create_app(db_engine)) as console:
        data = creds("hopeful")
        user.post("/auth/register", json=data).raise_for_status()
        sign_in(user, data)
        first = user.post("/restaurants", json=PROFILE).json()["request_id"]
        assert user.get("/orders").status_code == 403 and user.get("/auth/me").json()["memberships"] == []
        sign_in(console, admin)
        assert console.post(f"/platform/requests/{first}", json={"decision": "reject", "note": "Duplicate"}).json()["status"] == "rejected"
        assert console.post(f"/platform/requests/{first}", json={"decision": "approve"}).status_code == 409
        second = user.post("/restaurants", json={**PROFILE, "name": "Hopeful Cafe"}).json()["request_id"]
        approved = console.post(f"/platform/requests/{second}", json={"decision": "approve"}).json()
        assert approved["status"] == "approved"
        assert [(r["status"], r["note"]) for r in user.get("/restaurants/requests").json()] == [("approved", None), ("rejected", "Duplicate")]
        assert user.get("/auth/me").json()["memberships"] == [{"id": approved["restaurant_id"], "name": "Hopeful Cafe", "role": "owner"}]
        assert {"approve_request", "reject_request", "assign_owner"} <= {e["action"] for e in console.get("/platform/audit").json()}


def test_demo_setup_refuses_production_and_the_configured_database(monkeypatch):
    """The demonstration script stops before connecting anywhere when pointed at the configured database or run in production."""
    import importlib.util
    from app.db import ROOT
    spec = importlib.util.spec_from_file_location("demo_setup", ROOT / "scripts" / "demo_setup.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    monkeypatch.setenv("DB_NAME", "configured_db")
    with pytest.raises(SystemExit, match="configured database"):
        demo.guard("configured_db")
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(SystemExit, match="production"):
        demo.guard("latelier_demo")
    monkeypatch.setenv("APP_ENV", "development")
    demo.guard("latelier_demo")
    assert {a[0] for a in demo.ACCOUNTS} == {"demo_admin", "demo_owner_a", "demo_manager_a", "demo_kitchen_a", "demo_waiter_a", "demo_owner_b", "demo_manager_b", "demo_outsider"}
