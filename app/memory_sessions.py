"""Persist only a user's approved goal reference and a bounded projection of graph progress."""
import json
from types import SimpleNamespace
from uuid import UUID, uuid4
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from app import memory
from app.auth import session
from app.llm import agent

router = APIRouter()

class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal_id: UUID
    revision: int

RUN_FIELDS = "id,goal_id,goal_revision,attempt,status,node,tools,outcomes,updated_at,expires_at"
RUN_SCOPE = "restaurant_id=%s AND user_id=%s AND expires_at>clock_timestamp()"

@router.post("/memory/sessions")
def start(body: Start, request: Request):
    state = request.state
    row = memory.get_record(state,body.goal_id,body.revision,True)
    if row["kind"]!="goal" or not row["approved_at"]:
        raise HTTPException(409,"An approved operational goal is required.")
    key = uuid4()
    created = state.conn.exec_driver_sql("""INSERT INTO agent_run(id,restaurant_id,user_id,goal_id,goal_revision,expires_at)
        SELECT %s,%s,%s,id,revision,least(expires_at,now()+interval '30 days') FROM agent_memory
        WHERE id=%s AND restaurant_id=%s AND """+memory.ACTIVE+" RETURNING id",
        (key,state.restaurant_id,state.user_id,body.goal_id,state.restaurant_id)).scalar()
    if not created:
        raise HTTPException(409,"Goal has expired.")
    return {"id":key}

@router.get("/memory/sessions")
def sessions(request: Request):
    s = request.state
    rows = s.conn.exec_driver_sql("SELECT "+RUN_FIELDS+" FROM agent_run WHERE "+RUN_SCOPE+
        " AND goal_id IN (SELECT id FROM agent_memory WHERE "+memory.ACL+") ORDER BY updated_at DESC",
        (s.restaurant_id,s.user_id,*memory.scope(s))).mappings()
    return [dict(r) for r in rows]

@router.post("/ai/recover/{key}")
def recover(key: UUID, request: Request):
    from app.llm.api import select, unavailable
    original = request.state
    def checked(conn):
        s = session(conn,request)
        if (s.user_id,s.restaurant_id,s.role)!=(original.user_id,original.restaurant_id,original.role) or s.role not in ("owner","manager"):
            raise HTTPException(403,"Restaurant access changed.")
        # A fresh transaction: select the restaurant again, as authorize() does, or row-level security shows nothing.
        conn.exec_driver_sql("SELECT set_config('arora.restaurant_id',%s,true)",(str(s.restaurant_id),))
        return SimpleNamespace(user_id=s.user_id,restaurant_id=s.restaurant_id,role=s.role,conn=conn)

    def load(conn):
        state = checked(conn)
        row = conn.exec_driver_sql("SELECT *,lease_until>clock_timestamp() AS busy FROM agent_run WHERE id=%s AND "+
            RUN_SCOPE+" FOR UPDATE",(key,state.restaurant_id,state.user_id)).mappings().first()
        if not row:
            raise HTTPException(404,"Session unavailable.")
        goal = memory.get_record(state,row["goal_id"],row["goal_revision"])
        if not conn.exec_driver_sql("SELECT EXISTS(SELECT FROM agent_memory WHERE "+memory.ACL+
                " AND id=%s AND "+memory.ACTIVE+")",(*memory.scope(state),goal["id"])).scalar_one():
            raise HTTPException(409,"Goal is stale.")
        return state,row,goal

    with request.app.state.db.begin() as conn:
        state,row,goal = load(conn)
        if row["busy"]:
            raise HTTPException(409,"Session is already running.")
        attempt = row["attempt"]+1
        previous = row["plan"]
        conn.exec_driver_sql("""UPDATE agent_run SET attempt=%s,status='running',lease_until=now()+interval '60 seconds',
            updated_at=now() WHERE id=%s""",(attempt,key))
        text = memory.describe(goal)

    def save(node, tools, outcomes, plan, status="running"):
        with request.app.state.db.begin() as conn:
            state,row,_ = load(conn)
            if row["attempt"]!=attempt:
                raise HTTPException(409,"Session has a newer execution.")
            conn.exec_driver_sql("""UPDATE agent_run SET node=%s,tools=%s,outcomes=%s,plan=%s::jsonb,status=%s,
                updated_at=now(),lease_until=CASE WHEN %s='running' THEN now()+interval '60 seconds' END WHERE id=%s""",
                (node,tools,outcomes,json.dumps(plan),status,status,key))
            if node=="synthesis":
                return memory.recall(state,text)

    progress = dict(node="planner",tools=[],outcomes=[],plan=previous)
    def checkpoint(node, tools, outcomes, plan):
        progress.update(node=node,tools=tools,outcomes=outcomes,plan=plan)
        save(**progress)
    try:
        answer = agent.run(request,text,select,unavailable,False,checkpoint=checkpoint,recovered=previous)
        progress["node"] = "synthesis"
        context = save(**progress,status=answer.completion)
    except Exception:
        progress["node"] = "interrupted"
        save(**progress,status="interrupted")
        raise
    return {"session_id":key,"attempt":attempt,"answer":answer,"approved_context":context}
