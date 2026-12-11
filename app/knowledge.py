"""Knowledge base API. All reads and writes use authenticated scope on the same transaction."""
import base64
import binascii
import hashlib
import json
import math
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.document_text import chunks, extract
from app.llm.ollama import Ollama, ProviderError
from app.llm.answers import Answer, Citation, Evidence, synthesize

router = APIRouter(prefix="/knowledge")
MODEL = "nomic-embed-text"
ACL = """d.restaurant_id=%s AND (d.audience='team' OR %s='owner'
         OR (d.audience='management' AND %s='manager'))"""

class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=100)
    content: str = Field(max_length=1398104)
    audience: Literal["team", "management", "owner"]

def scope(state):
    return (state.restaurant_id, state.role, state.role)

def ready(conn):
    return conn.exec_driver_sql("SELECT to_regclass('kb_chunk') IS NOT NULL").scalar_one()

def require_index(conn):
    if not ready(conn):
        raise HTTPException(503, "Knowledge index unavailable. Install pgvector and run app.knowledge_index.")

def visible(state):
    if not ready(state.conn):
        return False
    return state.conn.exec_driver_sql("SELECT EXISTS(SELECT FROM kb_document d WHERE " + ACL + ")", scope(state)).scalar_one()

def embed(inputs, prefix):
    try:
        result = Ollama().request("/api/embed", {"model": MODEL, "input": [prefix + s for s in inputs], "truncate": False})
    except ProviderError as exc:
        raise HTTPException(exc.status, "Local embedding service unavailable.") from None
    vectors = result.get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != len(inputs) or any(
        not isinstance(v, list) or len(v) != 768 or not all(type(x) in (int,float) and math.isfinite(x) for x in v)
        or not any(v) for v in vectors
    ):
        raise HTTPException(502, "Invalid local embeddings.")
    return [json.dumps(v) for v in vectors]

def index(state, doc_id, sections):
    pieces = chunks(sections)
    state.conn.exec_driver_sql("DELETE FROM kb_chunk WHERE restaurant_id=%s AND document_id=%s", (state.restaurant_id, doc_id))
    for start in range(0, len(pieces), 16):
        batch = pieces[start:start+16]
        vectors = embed([body for _, body in batch], "search_document: ")
        params = [(state.restaurant_id, doc_id, start+i+1, section, body, v)
                  for i, ((section, body), v) in enumerate(zip(batch, vectors))]
        state.conn.exec_driver_sql("INSERT INTO kb_chunk VALUES (%s,%s,%s,%s,%s,%s::public.vector)", params)
    state.conn.exec_driver_sql("UPDATE kb_document SET indexed_at=now() WHERE restaurant_id=%s AND id=%s",(state.restaurant_id,doc_id))
    return {"id": doc_id, "chunks":len(pieces)}

@router.get("")
def documents(request: Request):
    state = request.state
    rows = state.conn.exec_driver_sql("SELECT id,name,audience,created_at,indexed_at,digest FROM kb_document d WHERE " +
                                      ACL + " ORDER BY id DESC", scope(state)).mappings()
    return {"ready":ready(state.conn), "documents":[dict(r) for r in rows]}

@router.post("")
def upload(body: Upload, request: Request):
    state = request.state
    require_index(state.conn)
    if body.audience == "owner" and state.role != "owner":
        raise HTTPException(403, "Owner access required.")
    try:
        raw = base64.b64decode(body.content, validate=True)
    except (ValueError,binascii.Error):
        raise HTTPException(422, "Invalid file encoding.") from None
    sections = extract(body.name, raw)
    doc_id = state.conn.exec_driver_sql("""INSERT INTO kb_document(restaurant_id,name,audience,sections,digest)
        VALUES(%s,%s,%s,%s::jsonb,%s) ON CONFLICT(restaurant_id,digest,audience) DO NOTHING RETURNING id""",
        (state.restaurant_id,body.name,body.audience,json.dumps(sections),hashlib.sha256(raw).hexdigest())).scalar()
    if doc_id is None:
        raise HTTPException(409, "Document already indexed.")
    return index(state, doc_id, sections)

def locked(state, doc_id):
    row = state.conn.exec_driver_sql("SELECT sections FROM kb_document d WHERE " + ACL + " AND id=%s FOR UPDATE",
                                     (*scope(state),doc_id)).first()
    if row is None:
        raise HTTPException(404, "Document unavailable.")
    return row.sections

@router.post("/{doc_id}/reindex")
def reindex(doc_id: int, request: Request):
    state = request.state
    require_index(state.conn)
    return index(state, doc_id, locked(state, doc_id))

@router.delete("/{doc_id}")
def delete(doc_id: int, request: Request):
    state = request.state
    locked(state, doc_id)
    state.conn.exec_driver_sql("DELETE FROM kb_document WHERE restaurant_id=%s AND id=%s",(state.restaurant_id,doc_id))
    return {"deleted":doc_id}

def retrieve(state, query):
    require_index(state.conn)
    rows = []
    if visible(state):
        vector, = embed([query], "search_query: ")
        rows = state.conn.exec_driver_sql("""SELECT d.id,d.name,d.digest,c.section,c.ordinal,c.passage,
            c.embedding OPERATOR(public.<=>) %s::public.vector AS distance
            FROM kb_document d JOIN kb_chunk c ON (d.restaurant_id,d.id)=(c.restaurant_id,c.document_id)
            WHERE """ + ACL + """ AND c.embedding OPERATOR(public.<=>) %s::public.vector <= 0.40
            ORDER BY distance,d.id,c.ordinal LIMIT 3""",(vector,*scope(state),vector)).mappings().all()
    evidence = [Evidence(source="Restaurant document", detail=f"[{r.name}, section {r.section}, chunk {r.ordinal}] {r.passage}",
                citation=Citation(document_id=r.id, name=r.name, sha256=r.digest, section=r.section, chunk=r.ordinal))
                for r in rows]
    if not evidence:
        evidence = [Evidence(source="Knowledge base", detail="No matching restaurant document passage was found.")]
    return Answer(status="answered" if rows else "missing_data", reply=synthesize(evidence, []), evidence=evidence)

@router.get("/search")
def search(request: Request, query: str = Query(min_length=2,max_length=500)):
    return retrieve(request.state, query)
