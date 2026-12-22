import secrets

import pytest
from fastapi.testclient import TestClient

from app.auth import Credentials, bootstrap
from app.llm.ollama import Ollama
from app.main import create_app


def credentials(name):
    return {"username":name,"password":secrets.token_urlsafe(24)}


def signin(client, data):
    response = client.post("/auth/login", json=data)
    assert response.status_code == 200
    client.headers["Authorization"] = "Bearer " + response.json()["access_token"]


def test_auth_lifecycle(db_engine, owner_credentials):
    with TestClient(create_app(db_engine)) as client:
        for method, path in [("GET","/menu"),("GET","/analytics/health"),("GET","/ai/health"),
                             ("POST","/ai/chat"),("GET","/auth/me"),("GET","/operations/stations")]:
            assert client.request(method,path,json={"message":"Revenue?"}).status_code == 401
        data = credentials("employee")
        assert client.post("/auth/register",json={**data,"role":"owner"}).status_code == 422
        assert client.post("/auth/register",json=data).status_code == 201
        with db_engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT password_hash LIKE '$argon2id$%%' FROM users WHERE username='employee'").scalar()
        assert client.post("/auth/login",json={**data,"password":"incorrect"}).status_code == 401
        signin(client,data)
        assert client.get("/auth/me").json()["memberships"] == []
        assert client.post("/auth/restaurant",json={"restaurant_id":1}).status_code == 403
        assert client.get("/menu",headers={"X-Role":"owner","X-Restaurant-ID":"1"}).status_code == 403
        assert client.post("/auth/logout").is_success
        assert client.get("/auth/me").status_code == 401
        signin(client,owner_credentials)
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE auth_sessions SET expires_at=now()-interval '1 second'")
        assert client.get("/ai/health").status_code == 401
        with pytest.raises(ValueError), db_engine.begin() as conn:
            bootstrap(conn, Credentials(**credentials("another_owner")))


def test_switch_scope_and_live_memberships(db_engine, owner_client, monkeypatch):
    monkeypatch.setattr(Ollama,"native",lambda *args:[{"name":"inventory","arguments":{}}])
    with owner_client() as client:
        uid = client.get("/auth/me").json()["id"]
        with db_engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO restaurants(name) VALUES ('Second')")
            conn.exec_driver_sql("INSERT INTO tenant_inventory VALUES (1,'Second only','kg',1,3,2)")
            conn.exec_driver_sql("INSERT INTO tenant_menu VALUES (1,'Second dish',50,1,2)")
        assert client.post("/auth/restaurant",json={"restaurant_id":2}).status_code == 403
        assert "Paneer" in client.get("/inventory?restaurant_id=2").text
        with db_engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,2,'manager')",(uid,))
        assert client.post("/auth/restaurant",json={"restaurant_id":2}).is_success
        assert client.get("/auth/me").json()["restaurant_id"] == 2
        assert client.get("/analytics/summary").json()["total_orders"] == 0
        response = client.post("/ai/chat",json={"message":"Any shortages?"}).json()
        assert "Second only" in response["reply"] and "Paneer" not in response["reply"]
        response = client.post("/orders",json={"items":[{"menu_id":1,"quantity":2}]})
        assert response.status_code == 201 and response.json()["total_paise"] == 100
        assert client.patch("/orders/3/status",json={"status":"cancelled"}).status_code == 404
        assert client.post("/auth/memberships",json={"user_id":uid,"role":"manager"}).status_code == 403
        with db_engine.begin() as conn:
            conn.exec_driver_sql("DELETE FROM restaurant_memberships WHERE user_id=%s AND restaurant_id=2",(uid,))
        assert client.get("/orders").status_code == 403
        assert client.post("/auth/restaurant",json={"restaurant_id":1}).is_success
        assert client.get("/analytics/summary").json()["total_orders"] == 4


@pytest.mark.parametrize("role",["manager","kitchen_staff","service_staff"])
def test_role_permissions(db_engine, owner_client, role):
    with owner_client() as owner, TestClient(create_app(db_engine)) as client:
        data = credentials(role)
        uid = client.post("/auth/register",json=data).json()["user_id"]
        assert owner.post("/auth/memberships",json={"user_id":uid,"role":"owner"}).status_code == 422
        assert owner.post("/auth/memberships",json={"user_id":uid,"role":role}).is_success
        signin(client,data)
        assert client.post("/auth/memberships",json={"user_id":uid,"role":"manager"}).status_code == 403
        assert client.get("/analytics/historical/sales").status_code == (200 if role=="manager" else 403)
        assert client.get("/orders").is_success
        seeded = {o["id"]: o["items"] for o in client.get("/orders").json()}  # every role sees what each ticket holds
        assert seeded[1] == [{"menu_id":1,"name":"Paneer Tikka","quantity":2},{"menu_id":3,"name":"Jeera Rice","quantity":2}]
        response = client.post("/orders",json={"items":[{"menu_id":1,"quantity":1}]})
        assert response.status_code == (403 if role=="kitchen_staff" else 201)
        if role != "manager":
            assert client.post("/ai/chat",json={"message":"Sales?"}).status_code == 403
            forbidden = "preparing" if role=="service_staff" else "cancelled"
            assert client.patch("/orders/3/status",json={"status":forbidden}).status_code == 403
            permitted = "cancelled" if role=="service_staff" else "preparing"
            assert client.patch("/orders/3/status",json={"status":permitted}).is_success
