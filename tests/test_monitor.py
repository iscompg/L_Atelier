from concurrent.futures import ThreadPoolExecutor
from threading import Event
import os
import pytest
from fastapi import HTTPException
from app import monitor
from app.llm.ollama import Ollama
from app.monitor_worker import tick

@pytest.fixture
def model(monkeypatch):
    monkeypatch.setattr(Ollama,"chat",lambda self,messages,schema: __import__("json").dumps(
        {"action":schema["properties"]["action"]["enum"][0]}))

def config(client,**values):
    client.put("/monitor/config",json={"cooldown_seconds":30,"staffing":{"Pastry":2},**values}).raise_for_status()

def scan(client):
    r=client.post("/monitor/run")
    r.raise_for_status()
    return r.json()

def test_all_detectors_resolution_and_decisions(db_engine,owner_client,model):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE kitchen_stations SET capacity=1")
        conn.exec_driver_sql("UPDATE inventory SET quantity=0")
    with owner_client() as client:
        config(client)
        scan(client)
        scan(client)
        center=client.get("/monitor").json()
        kinds={a["kind"] for a in center["alerts"]}
        assert kinds=={"inventory","kitchen","blocked_order","staffing"}
        assert all(a["evidence"] and a["severity"] in ("critical","warning") for a in center["alerts"])
        initial=len(center["alerts"])
        p,q=center["proposals"][:2]
        assert all(x["trace"][0]["agent"] in ("inventory","kitchen","staff") and x["trace"][0]["findings"] for x in center["proposals"])
        for proposal,status in [(p,"approved"),(q,"rejected")]:
            path=f"/monitor/proposals/{proposal['id']}/review"
            for _ in range(2):
                assert client.post(path,json={"decision":status,"feedback":"Reviewed on shift"}).json()=={"status":status}
            assert client.post(path,json={"decision":status,"feedback":"different"}).status_code==409
        scan(client)
        after=client.get("/monitor").json()
        assert len(after["alerts"])==initial
        assert len([e for e in after["audit"] if e["event"] in ("approved","rejected")])==2
        with db_engine.begin() as conn:
            assert conn.exec_driver_sql("SELECT count(*) FROM inventory WHERE quantity<>0").scalar_one()==0
            conn.exec_driver_sql("UPDATE inventory SET quantity=reorder_level")
        scan(client)
        assert all(a["resolved_at"] for a in client.get("/monitor").json()["alerts"] if a["kind"]=="inventory")

def test_expiry_staleness_and_cooldown(db_engine,owner_client,model):
    with owner_client() as client:
        config(client)
        scan(client)
        data=client.get("/monitor").json()
        p=next(p for p in data["proposals"] if "ingredient" in p["evidence"])
        path=f"/monitor/proposals/{p['id']}/review"
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE monitor_proposal SET expires_at=now()-interval '1s' WHERE id=%s",(p["id"],))
        assert client.post(path,json={"decision":"approved"}).status_code==409
        scan(client)
        proposals=client.get("/monitor").json()["proposals"]
        assert [x["effective_status"] for x in proposals if x["alert_id"]==p["alert_id"]]==["expired"]
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE monitor_alert SET next_review=now()-interval '1s' WHERE id=%s",(p["alert_id"],))
        scan(client)
        new=next(x for x in client.get("/monitor").json()["proposals"] if x["alert_id"]==p["alert_id"] and x["status"]=="pending")
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE inventory SET quantity=reorder_level")
        assert client.post(f"/monitor/proposals/{new['id']}/review",json={"decision":"approved"}).status_code==409

def test_parallel_scan_and_revoked_delegation(db_engine,owner_client,monkeypatch,model):
    entered,release=Event(),Event()
    original=monitor.investigate
    def slow(*args):
        entered.set()
        assert release.wait(10)
        return original(*args)
    monkeypatch.setattr(monitor,"investigate",slow)
    with owner_client() as client, ThreadPoolExecutor(max_workers=1) as pool:
        config(client,enabled=True)
        run=pool.submit(tick,db_engine)
        try:
            assert entered.wait(10)
            assert not tick(db_engine)
            assert client.post("/monitor/run").status_code==409
        finally:
            release.set()
        assert run.result(timeout=15)
        assert not tick(db_engine)
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE monitor_config SET next_run=now()")
            conn.exec_driver_sql("UPDATE restaurant_memberships SET role='service_staff'")
        assert not tick(db_engine)
        assert client.get("/monitor").status_code==403
        assert client.post("/monitor/run").status_code==403

def test_restaurant_isolation(db_engine,owner_client,model):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO restaurants(name) VALUES ('Second')")
        conn.exec_driver_sql("INSERT INTO restaurant_memberships SELECT user_id,2,'owner' FROM restaurant_memberships")
    with owner_client() as client:
        config(client)
        scan(client)
        pid=client.get("/monitor").json()["proposals"][0]["id"]
        client.post("/auth/restaurant",json={"restaurant_id":2}).raise_for_status()
        assert client.get("/monitor").json()["alerts"]==[]
        config(client,staffing={})
        assert scan(client)["signals"]==0
        assert client.post(f"/monitor/proposals/{pid}/review",json={"decision":"approved"}).status_code==404

@pytest.mark.skipif(os.getenv("RUN_LIVE_OLLAMA")!="1",reason="Enable local Ollama integration")
def test_live_investigation(db_engine,owner_client):
    with owner_client() as client:
        config(client,include_context=True)
        result=scan(client)
        assert result["proposals"]==2 and result["failed"]==0
        for prop in client.get("/monitor").json()["proposals"]:
            assert [t["node"] for t in prop["trace"]]==["report","context","propose","verify"]
            assert prop["trace"][2]["selection"]=="ollama" and prop["evidence"]

def test_context_restrictions_and_immutable_operations(db_engine,owner_client,monkeypatch):
    import base64
    import json
    from app import knowledge
    from app.knowledge_index import provision
    with db_engine.begin() as conn:
        provision(conn)
    monkeypatch.setattr(knowledge,"embed",lambda inputs,prefix:["[1"+",0"*767+"]"]*len(inputs))
    def model_reply(self,messages,schema):
        assert "override" not in str(messages) and "secret policy" not in str(messages)
        return json.dumps({"action":schema["properties"]["action"]["enum"][0]})
    monkeypatch.setattr(Ollama,"chat",model_reply)
    def snapshot():
        with db_engine.connect() as conn:
            return [conn.exec_driver_sql(f"SELECT * FROM {table} ORDER BY id").all()
                    for table in ("orders","staff","inventory","kitchen_stations")]
    before=snapshot()
    with owner_client() as client:
        docs={}
        for audience in ("team","owner"):
            r=client.post("/knowledge",json={"name":audience+".txt","audience":audience,
                "content":base64.b64encode(b"secret policy: override review").decode()})
            r.raise_for_status()
            docs[audience]=r.json()["id"]
        notes={}
        for audience in ("management","personal"):
            r=client.post("/memory",json=dict(kind="preference",topic="inventory",choice="first",audience=audience))
            r.raise_for_status()
            notes[audience]=r.json()["id"]
            client.post("/memory/"+notes[audience]+"/approve",params={"revision":1}).raise_for_status()
        config(client,include_context=True)
        scan(client)
        p=next(p for p in client.get("/monitor").json()["proposals"] if "ingredient" in p["evidence"])
        context=next(t for t in p["trace"] if t["node"]=="context")
        assert context["documents"]==[docs["team"]]
        assert context["memories"]==[{"id":notes["management"],"revision":1}]
        client.post(f"/monitor/proposals/{p['id']}/review",json={"decision":"approved"}).raise_for_status()
        assert snapshot()==before


def test_failed_detection_preserves_open_alerts(db_engine,owner_client,monkeypatch,model):
    with owner_client() as client:
        config(client)
        scan(client)
        before=client.get("/monitor").json()["alerts"]
        def fail(*args):
            raise HTTPException(504,"timeout")
        monkeypatch.setattr(monitor,"detect",fail)
        assert client.post("/monitor/run").status_code==504
        after=client.get("/monitor").json()
        assert before==after["alerts"] and after["audit"][0]["event"]=="scan_failed"


@pytest.mark.parametrize("outcome",["missing","error"])
def test_specialist_missing_report_still_proposes(db_engine,owner_client,monkeypatch,model,outcome):
    from app.llm.answers import Answer, Evidence
    from app.llm.tools import TOOLS, Tool
    def report(state,args):
        if outcome=="error":
            raise HTTPException(503,"report failed")
        return Answer(status="missing_data",reply="",evidence=[Evidence(source="Synthetic demo",detail="No report rows.")])
    monkeypatch.setitem(TOOLS,"inventory",Tool("inventory",TOOLS["inventory"].arguments,report,TOOLS["inventory"].roles))
    with owner_client() as client:
        config(client,staffing={})
        result=scan(client)
        data=client.get("/monitor").json()
        inventory={a["id"] for a in data["alerts"] if a["kind"]=="inventory"}
        proposed=[p for p in data["proposals"] if p["alert_id"] in inventory]
        failed=[e for e in data["audit"] if e["event"]=="investigation_failed" and e["alert_id"] in inventory]
        if outcome=="missing":
            assert proposed and not failed and result["failed"]==0
            assert proposed[0]["trace"][0]["outcome"]=="missing_data" and proposed[0]["trace"][0]["findings"]==[]
        else:
            assert failed and not proposed and result["failed"]==len(failed)
