import base64
import io
import os
import secrets

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.main import create_app
from conftest import make_restaurant
from app.llm.ollama import Ollama


def account(client):
    data = {"username":"u_"+secrets.token_hex(6),"password":secrets.token_urlsafe(24)}
    uid = client.post("/auth/register",json=data).json()["user_id"]
    token = client.post("/auth/login",json=data).json()["access_token"]
    client.headers["Authorization"] = "Bearer "+token
    return uid


def restaurant(client, name):
    """A new restaurant for the client's account, created as a platform administrator would."""
    return make_restaurant(client.app.state.db, client, name)


def batch(client, dataset, rows, action="commit", rename=False):
    config = client.get("/setup/configuration").json()
    fields = config["datasets"][dataset]
    headers = ["Input "+k if rename else k for k in fields]
    payload = {"headers":headers,"mapping":dict(zip(fields,headers)),
               "restaurant_id":config["restaurant"]["id"],"rows":rows}
    r = client.post(f"/setup/imports/{dataset}/{action}",json=payload)
    r.raise_for_status()
    return r.json()


def test_independent_restaurants(db_engine, monkeypatch):
    monkeypatch.setattr(Ollama,"native",lambda *a:[{"name":"inventory","arguments":{}}])
    with TestClient(create_app(db_engine)) as first, TestClient(create_app(db_engine)) as second:
        account(first)
        uid = account(second)
        a,b = restaurant(first,"One"), restaurant(second,"Two")
        assert a!=b
        for client in (first,second):
            assert client.get("/menu").json()==[]
            assert client.get("/analytics/historical/sales").json()["transactions"]==0
            assert client.get("/auth/me").json()["memberships"][0]["role"]=="owner"
        assert first.post("/auth/restaurant",json={"restaurant_id":b}).status_code==403
        assert batch(first,"stations",[["1","Stove","2"]])["status"]=="applied"
        assert batch(first,"menu",[["1","Soup","5000","5","1"]])["status"]=="applied"
        low = [["1","Carrots","kg","1.5","3"]]
        assert batch(first,"inventory",low,"preview",True)["status"]=="ready"
        assert first.get("/inventory").json()==[]
        assert batch(first,"inventory",low,rename=True)["status"]=="applied"
        assert batch(first,"inventory",low,rename=True)["status"]=="already_applied"
        assert batch(first,"recipes",[["1","1","0.3"]])["status"]=="applied"
        assert batch(first,"staff",[["1","Chef","cook","1"]])["status"]=="applied"
        assert batch(first,"tables",[["1","4"]])["status"]=="applied"
        assert first.get("/operations/recipes").json()["records"][0]["ingredient"]=="Carrots"
        assert batch(second,"inventory",[["1","Peas","kg","1","2"]])["status"]=="applied"
        reply = second.post("/ai/chat",json={"message":"What is low?"}).json()["reply"]
        assert "Peas" in reply and "Carrots" not in reply and "Restaurant operations" in reply
        assert len(first.get("/setup/imports").json())==6
        assert len(second.get("/setup/imports").json())==1
        first.post("/auth/memberships",json={"user_id":uid,"role":"service_staff"}).raise_for_status()
        second.post("/auth/restaurant",json={"restaurant_id":a}).raise_for_status()
        assert second.get("/setup/imports").status_code==403
        assert second.post("/setup/imports/tables/commit",json={}).status_code==403


def test_whole_batch_rollback(owner_client):
    with owner_client() as client:
        restaurant(client,"Rollback")
        result = batch(client,"stations",[["1","Stove","2"],["2","Stove","3"],["3","=formula","3"]])
        assert result["status"]=="rejected" and [e["row"] for e in result["errors"]]==[3,4]
        assert client.get("/operations/stations").json()["records"]==[]
        assert batch(client,"menu",[["1","Soup","100","1","999"]])["status"]=="rejected"
        assert client.get("/menu").json()==[]
        assert all(r["status"]=="rejected" for r in client.get("/setup/imports").json())


@pytest.mark.parametrize("fmt",["csv","xlsx"])
def test_upload_mapping(owner_client,fmt):
    with owner_client() as client:
        restaurant(client,"Upload")
        if fmt=="csv":
            data=b"Table number,Chairs\n1,6\n"
        else:
            book=Workbook()
            book.active.append(["Table number","Chairs"])
            book.active.append([1,6])
            buf=io.BytesIO()
            book.save(buf)
            data=buf.getvalue()
        parsed=client.post("/setup/file",json={"format":fmt,"content":base64.b64encode(data).decode()}).json()
        rid=client.get("/auth/me").json()["restaurant_id"]
        body={**parsed,"mapping":{"id":"Table number","seats":"Chairs"},"restaurant_id":rid}
        assert client.post("/setup/imports/tables/preview",json=body).json()["preview"]==[{"id":1,"seats":6}]
        assert client.post("/setup/imports/tables/commit",json=body).json()["status"]=="applied"
        body["restaurant_id"]=1
        assert client.post("/setup/imports/tables/commit",json=body).status_code==409


@pytest.mark.skipif(os.getenv("RUN_LIVE_OLLAMA")!="1",reason="Live Ollama")
def test_live_onboarded_ai(owner_client):
    with owner_client() as client:
        restaurant(client,"Live")
        batch(client,"inventory",[["1","Cocoa","kg","1","2"]])
        result=client.post("/ai/chat",json={"message":"Which ingredients are below reorder level?"}).json()
        assert "Cocoa" in result["reply"] and "Paneer" not in result["reply"]
        assert {e["source"] for e in result["evidence"]}=={"Restaurant operations"}


def test_registration_and_first_restaurant_ui(db_engine,monkeypatch):
    from streamlit.testing.v1 import AppTest
    from app.db import ROOT
    from dashboard import api

    with TestClient(create_app(db_engine)) as client:
        monkeypatch.setattr(api.httpx,"request",client.request)
        monkeypatch.setenv("RESTAURANT_API_URL","http://testserver")
        ui=AppTest.from_file(ROOT/"dashboard/main.py",default_timeout=30).run()
        password=secrets.token_urlsafe(24)
        def fill(label,val):
            next(el for el in ui.text_input if el.label==label).set_value(val)
        def click(label):
            next(el for el in ui.button if el.label==label).click().run()
        fill("New username","new_owner")
        fill("New password (12 or more characters)",password)
        click("Register")
        fill("Username","new_owner")
        fill("Password",password)
        click("Sign in")
        for label,val in [("Restaurant name","First Kitchen"),("Location","Delhi"),
                          ("Cuisine","Indian"),("Operating hours (local time)","09:00-18:00")]:
            fill(label,val)
        click("Send request")
        assert not ui.exception and not ui.error and any("waiting for a platform administrator" in m.value for m in ui.success)
        with db_engine.begin() as conn:  # nothing exists until an administrator approves; approve as the console would
            assert conn.exec_driver_sql("SELECT count(*) FROM restaurants WHERE name='First Kitchen'").scalar_one()==0
            conn.exec_driver_sql("""INSERT INTO restaurants(name,location,cuisine,operating_hours) SELECT name,location,cuisine,operating_hours
                FROM restaurant_requests WHERE status='pending'""")
            conn.exec_driver_sql("""INSERT INTO restaurant_memberships SELECT q.user_id, r.id, 'owner' FROM restaurant_requests q
                JOIN restaurants r ON r.name=q.name WHERE q.status='pending'""")
        ui.run()
        assert not ui.exception and not ui.error and ui.session_state["active_scope"][2]=="owner"
        ui.switch_page("pages/restaurant_setup.py").run()
        assert not ui.exception and not ui.error
        fill("id","1")
        fill("name","Grill")
        fill("capacity","2")
        click("Validate and preview")
        click("Save configuration")
        assert not ui.error and not ui.exception
        with db_engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT count(*) FROM import_audit WHERE status='applied'").scalar_one()==1


def test_formula_rejected(owner_client):
    with owner_client() as client:
        book=Workbook()
        book.active.append(["id","seats"])
        book.active.append([1,"=1+1"])
        buf=io.BytesIO()
        book.save(buf)
        result=client.post("/setup/file",json={"format":"xlsx","content":base64.b64encode(buf.getvalue()).decode()})
        assert result.status_code==422 and "Row 2" in result.json()["detail"]
