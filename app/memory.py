"""Structured, opt-in memory. Only server-rendered vocabulary can reach durable storage."""
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app import knowledge

router = APIRouter(prefix="/memory")
TOPICS = {
    "orders":"order counts by status", "inventory":"ingredient shortages",
    "kitchen":"kitchen station capacity", "staff":"staff availability by shift",
    "sales":"historical sales revenue", "demand":"historical weekly demand",
    "handover":"the handover SOP",
}
OPTIONS = {
    "preference":{"first":"Review {subject} first.","detail":"Prefer a detailed breakdown of {subject}."},
    "goal":{"review":"Review {subject}.","monitor":"Monitor {subject} during handover."},
    "decision":{"reviewed":"The team recorded a review of {subject}.","deferred":"The team deferred review of {subject}."},
    "feedback":{"helpful":"The report on {subject} was useful.","needs_detail":"The report on {subject} needs more detail."},
}
# Tenant is always mandatory; authorship alone confers no cross-tenant access.
ACL = """restaurant_id=%s AND ((audience='personal' AND author=%s) OR
         (audience='management' AND %s IN ('owner','manager')) OR (audience='owner' AND %s='owner'))"""
FIELDS = "id,author,editor,audience,kind,topic,secondary,choice,revision,created_at,updated_at,approved_at,approved_by,expires_at"
ACTIVE = "approved_at IS NOT NULL AND expires_at>clock_timestamp()"

class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audience: Literal["personal","management","owner"]
    kind: Literal["preference","goal","decision","feedback"]
    topic: str = Field(max_length=20)
    secondary: str = Field(default="",max_length=20)
    choice: str = Field(max_length=20)
    days: int = Field(default=30,ge=1,le=365)

def scope(state):
    return state.restaurant_id,state.user_id,state.role,state.role

def describe(row):
    subject = TOPICS[row["topic"]]
    if row["secondary"]:
        subject += " and " + TOPICS[row["secondary"]]
    return OPTIONS[row["kind"]][row["choice"]].format(subject=subject)

def validate(draft, state):
    if draft.topic not in TOPICS or draft.choice not in OPTIONS[draft.kind] or (
        draft.secondary and (draft.kind!="goal" or draft.secondary not in TOPICS or draft.secondary==draft.topic)
    ):
        raise HTTPException(422,"Choose a supported memory template.")
    if draft.audience=="owner" and state.role!="owner" or draft.audience=="management" and state.role not in ("manager","owner"):
        raise HTTPException(403,"Role cannot manage this audience.")

def get_record(state, key, revision, lock=False):
    row = state.conn.exec_driver_sql("SELECT "+FIELDS+" FROM agent_memory WHERE "+ACL+" AND id=%s"+
                                    (" FOR UPDATE" if lock else ""),(*scope(state),key)).mappings().first()
    if row is None:
        raise HTTPException(404,"Memory unavailable.")
    if row["revision"] != revision:
        raise HTTPException(409,"Memory changed. Refresh before continuing.")
    return row

@router.get("/options")
def options():
    """Record types and reports a memory can name, with the sentence each choice produces."""
    return {"topics": TOPICS, "options": OPTIONS}

@router.get("")
def catalog(request: Request):
    state = request.state
    rows = state.conn.exec_driver_sql("SELECT "+FIELDS+",expires_at<=clock_timestamp() AS expired FROM agent_memory WHERE "+ACL+
                                      " ORDER BY updated_at DESC",scope(state)).mappings()
    return [{**r,"text":describe(r)} for r in rows]

@router.post("")
def create(body: Draft, request: Request):
    state = request.state
    validate(body,state)
    key = uuid4()
    try:
        state.conn.exec_driver_sql("""INSERT INTO agent_memory
          (id,restaurant_id,author,editor,audience,kind,topic,secondary,choice,expires_at)
          VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,now()+%s*interval '1 day')""",
          (key,state.restaurant_id,state.user_id,state.user_id,body.audience,body.kind,body.topic,body.secondary,body.choice,body.days))
    except IntegrityError:
        raise HTTPException(409,"Duplicate memory. Edit the existing record.") from None
    return {"id":key,"revision":1}

@router.put("/{key}")
def edit(key: UUID, revision: int, body: Draft, request: Request):
    state = request.state
    validate(body,state)
    row = get_record(state,key,revision,True)
    if body.audience != row["audience"]:
        raise HTTPException(422,"Create a separate record to change its audience.")
    try:
        state.conn.exec_driver_sql("""UPDATE agent_memory SET editor=%s,kind=%s,topic=%s,secondary=%s,choice=%s,
            expires_at=now()+%s*interval '1 day',approved_at=NULL,approved_by=NULL,embedding=NULL,
            updated_at=now(),revision=revision+1 WHERE id=%s AND restaurant_id=%s""",
            (state.user_id,body.kind,body.topic,body.secondary,body.choice,body.days,key,state.restaurant_id))
    except IntegrityError:
        raise HTTPException(409,"Duplicate memory.") from None
    return {"id":key,"revision":revision+1}

@router.post("/{key}/approve")
def approve(key: UUID, revision: int, request: Request):
    state = request.state
    # Serialize approvals for one logical memory, including two concurrent first approvals.
    before = get_record(state,key,revision)
    owner = before["author"] if before["audience"]=="personal" else 0
    slot = (state.restaurant_id,before["audience"],owner,before["kind"],before["topic"],before["secondary"])
    state.conn.exec_driver_sql("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",("|".join(map(str,slot)),))
    row = get_record(state,key,revision,True)
    if not state.conn.exec_driver_sql("SELECT %s::timestamptz>clock_timestamp()",(row["expires_at"],)).scalar_one():
        raise HTTPException(409,"Renew expired memory before approval.")
    if row["approved_at"] is None:
        vector, = knowledge.embed([describe(row)],"search_document: ")
        state.conn.exec_driver_sql("""UPDATE agent_memory SET expires_at=clock_timestamp(),updated_at=now(),
            editor=%s,revision=revision+1 WHERE restaurant_id=%s AND audience=%s AND
            (audience<>'personal' OR author=%s) AND kind=%s AND topic=%s AND secondary=%s AND id<>%s AND """
            +ACTIVE,(state.user_id,*slot,key))
        state.conn.exec_driver_sql("""UPDATE agent_memory SET embedding=%s::public.vector,approved_by=%s,
            approved_at=now(),updated_at=now() WHERE id=%s AND restaurant_id=%s""",(vector,state.user_id,key,state.restaurant_id))
    return {"id":key,"revision":revision}

@router.delete("/{key}")
def delete(key: UUID, revision: int, request: Request):
    state = request.state
    get_record(state,key,revision,True)
    state.conn.exec_driver_sql("DELETE FROM agent_memory WHERE id=%s AND restaurant_id=%s",(key,state.restaurant_id))
    return {"deleted":key}

def recall(state, query):
    eligible = " FROM agent_memory WHERE "+ACL+" AND "+ACTIVE
    if not state.conn.exec_driver_sql("SELECT EXISTS(SELECT 1"+eligible+")",scope(state)).scalar_one():
        return []
    vector, = knowledge.embed([query[:500]],"search_query: ")
    distance = "embedding OPERATOR(public.<=>) %s::public.vector"
    rows = state.conn.exec_driver_sql("SELECT "+FIELDS+","+distance+" AS distance"+eligible+
          " AND "+distance+"<=0.4 ORDER BY distance,updated_at DESC,id LIMIT 3",(vector,*scope(state),vector)).mappings()
    return [{**r,"text":describe(r)} for r in rows]

class Search(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2,max_length=500)

@router.post("/search")
def search(body: Search, request: Request):
    return recall(request.state,body.query)
