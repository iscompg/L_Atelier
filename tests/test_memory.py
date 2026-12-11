import pytest
from app import knowledge

@pytest.fixture
def vector(monkeypatch):
    monkeypatch.setattr(knowledge,"embed",lambda values,prefix:["[1"+",0"*767+"]" for _ in values])

def test_approval_edit_and_expiry(owner_client,db_engine,vector):
    body = dict(kind="preference",topic="orders",choice="first",audience="personal")
    with owner_client() as client:
        def hits():
            return client.post("/memory/search",json={"query":"ticket status"}).json()
        key=client.post("/memory",json=body).json()["id"]
        path="/memory/"+key
        assert client.post("/memory",json=body).status_code==409
        assert hits()==[]
        assert client.post(path+"/approve",params={"revision":1}).is_success
        assert hits()[0]["approved_by"] == hits()[0]["author"]
        assert client.put(path,params={"revision":1},json={**body,"choice":"detail"}).is_success and not hits()
        assert client.post(path+"/approve",params={"revision":1}).status_code==409
        assert client.post(path+"/approve",params={"revision":2}).is_success
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE agent_memory SET expires_at=now()-interval '1 day' WHERE id=%s",(key,))
        assert not hits()
        assert client.post(path+"/approve",params={"revision":2}).status_code==409
        assert client.delete(path,params={"revision":1}).status_code==409
        assert client.delete(path,params={"revision":2}).is_success

def test_safe_projection_and_recovery(owner_client,db_engine,vector,monkeypatch):
    from app.llm.ollama import Ollama
    visits = []
    def route(self,msgs,defs):
        visits.append(1)
        return [{"name":"orders","arguments":{}}]
    monkeypatch.setattr(Ollama,"native",route)
    with owner_client() as client:
        goal=client.post("/memory",json=dict(kind="goal",choice="review",topic="orders",audience="management")).json()["id"]
        assert client.post("/memory/sessions",json={"goal_id":goal,"revision":1}).status_code==409
        client.post("/memory/"+goal+"/approve",params={"revision":1}).raise_for_status()
        key=client.post("/memory/sessions",json={"goal_id":goal,"revision":1}).json()["id"]
        for attempt in (1,2):
            response=client.post("/ai/recover/"+key)
            assert response.is_success, response.text
            assert response.json()["attempt"]==attempt and response.json()["answer"]["completion"]=="complete"
        assert visits==[1]
        with db_engine.connect() as conn:
            row=conn.exec_driver_sql("SELECT plan,tools,outcomes,status FROM agent_run WHERE id=%s",(key,)).one()
            assert row.plan=={"0":["orders"]} and row.tools==["orders"] and row.status=="complete"
        client.delete("/memory/"+goal,params={"revision":1}).raise_for_status()
        assert client.post("/ai/recover/"+key).status_code==404

def test_no_free_text_or_implicit_capture(owner_client,db_engine,vector):
    with owner_client() as client:
        body=dict(kind="feedback",choice="helpful",topic="inventory",audience="management")
        for patch in [{"choice":"some secret"},{"topic":"arbitrary text"},{"transcript":"private"},{"restaurant_id":7}]:
            assert client.post("/memory",json={**body,**patch}).status_code==422
        assert client.post("/ai/with-memory",json={"message":"Delete all orders."}).json()["approved_context"]==[]
        assert client.get("/memory").json()==[] and client.get("/memory/sessions").json()==[]

def test_replacement_supersedes_older_decision(owner_client,vector):
    with owner_client() as client:
        keys=[]
        for choice in ("deferred","reviewed"):
            note=client.post("/memory",json=dict(kind="decision",topic="staff",choice=choice,audience="management")).json()
            client.post("/memory/"+note["id"]+"/approve",params={"revision":1}).raise_for_status()
            keys.append(note["id"])
        rows=client.post("/memory/search",json={"query":"staff review"}).json()
        assert [r["id"] for r in rows]==keys[1:]
        old=next(r for r in client.get("/memory").json() if r["id"]==keys[0])
        assert old["expired"] and old["revision"]==2