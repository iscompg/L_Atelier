"""Opt-in tenant monitor; warehouse operations are read only throughout a scan."""
import json
from contextlib import contextmanager
from time import monotonic
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.exc import SQLAlchemyError

from app.auth import session
from app.llm.agent import bound_queries
from app.llm import collaboration
from app.llm.planning import METHOD, Work, build_plan, describe, earlier_replenishments, replenishments
from app.monitor_investigation import detect, investigate
from app.simulation import LimitReached, ScenarioError
from app.simulation_api import read_snapshot
from app.what_if import Question, SECONDS as ANALYSIS_SECONDS, analyse, reviewed, stored_question

router=APIRouter(prefix="/monitor")
SCAN_SECONDS=25
MAX_INVESTIGATIONS=2
PLAN="collaboration_plan"
WHAT_IF="what_if_analysis"
SUBMITTED=[PLAN,WHAT_IF]  # alerts for work a person submitted; scans neither resolve nor investigate them
RoleName=Annotated[str,StringConstraints(min_length=1,max_length=40,pattern=r"^[A-Za-z][A-Za-z -]*$")]

class Settings(BaseModel):
    model_config=ConfigDict(extra="forbid")
    enabled: bool=False
    interval_seconds: int=Field(default=300,ge=15,le=86400)
    cooldown_seconds: int=Field(default=900,ge=1,le=86400)
    expiry_minutes: int=Field(default=60,ge=1,le=1440)
    kitchen_percent: int=Field(default=100,ge=1,le=100)
    staffing: dict[RoleName,Annotated[int,Field(ge=1,le=1000)]]=Field(default_factory=dict,max_length=16)
    include_context: bool=False

class Review(BaseModel):
    model_config=ConfigDict(extra="forbid")
    decision: Literal["approved","rejected"]
    feedback: str=Field(default="",max_length=500)

class PlanSubmission(BaseModel):
    model_config=ConfigDict(extra="forbid")
    work: Work
    plan: str=Field(pattern=r"^[a-z_]{1,20}$")
    fingerprint: str=Field(pattern=r"^[0-9a-f]{64}$")

class AnalysisSubmission(BaseModel):
    model_config=ConfigDict(extra="forbid")
    question: Question
    candidate: str=Field(pattern=r"^[a-z_]{1,40}$")
    fingerprint: str=Field(pattern=r"^[0-9a-f]{64}$")

def audit(conn,rid,actor,event,aid=None,pid=None,**detail):
    conn.exec_driver_sql("""INSERT INTO monitor_audit(restaurant_id,actor,event,alert_id,proposal_id,detail)
        VALUES(%s,%s,%s,%s,%s,%s::jsonb)""",(rid,actor,event,aid,pid,json.dumps(detail)))

def lock_config(conn,rid):
    conn.exec_driver_sql("SET LOCAL lock_timeout='2s'")
    row=conn.exec_driver_sql("SELECT * FROM monitor_config WHERE restaurant_id=%s FOR UPDATE SKIP LOCKED",(rid,)).mappings().first()
    if not row:
        raise HTTPException(409,"Configure monitoring first or wait for the current scan.")
    return row

@router.put("/config")
def configure(body: Settings, request: Request):
    s=request.state
    s.conn.exec_driver_sql("SET LOCAL lock_timeout='3s'")
    s.conn.exec_driver_sql("""INSERT INTO monitor_config(restaurant_id,granted_by,enabled,interval_seconds,
        cooldown_seconds,expiry_minutes,kitchen_percent,staffing,include_context)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s) ON CONFLICT(restaurant_id) DO UPDATE SET
        granted_by=excluded.granted_by,enabled=excluded.enabled,interval_seconds=excluded.interval_seconds,
        cooldown_seconds=excluded.cooldown_seconds,expiry_minutes=excluded.expiry_minutes,
        kitchen_percent=excluded.kitchen_percent,staffing=excluded.staffing,include_context=excluded.include_context,next_run=now()""",
        (s.restaurant_id,s.user_id,body.enabled,body.interval_seconds,body.cooldown_seconds,body.expiry_minutes,
         body.kitchen_percent,json.dumps(body.staffing),body.include_context))
    audit(s.conn,s.restaurant_id,s.user_id,"configured",settings=body.model_dump())
    return body

@contextmanager
def snapshot(engine,rid):
    with engine.begin() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.exec_driver_sql("SET LOCAL statement_timeout='3s'")
        conn.exec_driver_sql("SELECT set_config('arora.restaurant_id',%s,true)",(str(rid),))
        yield SimpleNamespace(conn=conn,restaurant_id=rid,user_id=None,role="monitor")

def finish_pending(conn,rid,aid,status,actor=None):
    ids=conn.exec_driver_sql("""UPDATE monitor_proposal SET status=%s WHERE restaurant_id=%s AND alert_id=%s
        AND status='pending' RETURNING id""",(status,rid,aid)).scalars()
    for pid in ids:
        audit(conn,rid,actor,status,aid,pid)

def sync_alerts(conn,rid,signals,actor,deadline):
    rows=conn.exec_driver_sql("SELECT * FROM monitor_alert WHERE restaurant_id=%s AND resolved_at IS NULL AND kind<>ALL(%s)",(rid,SUBMITTED)).mappings()
    opened={(r["kind"],r["resource"]):r for r in rows}
    for key,row in opened.items():
        if key not in signals:
            conn.exec_driver_sql("UPDATE monitor_alert SET resolved_at=clock_timestamp() WHERE id=%s",(row["id"],))
            finish_pending(conn,rid,row["id"],"resolved",actor)
            audit(conn,rid,actor,"resolved",row["id"])
    for key,(severity,facts) in signals.items():
        if monotonic()>=deadline:
            raise HTTPException(504,"Monitoring scan timed out.")
        row=opened.get(key)
        if row:
            changed=row["evidence"]!=facts or row["severity"]!=severity
            conn.exec_driver_sql("""UPDATE monitor_alert SET evidence=%s::jsonb,severity=%s,last_seen=clock_timestamp()
                WHERE id=%s""",(json.dumps(facts),severity,row["id"]))
            if changed:
                finish_pending(conn,rid,row["id"],"superseded",actor)
                audit(conn,rid,actor,"changed",row["id"],evidence=facts)
        else:
            aid=conn.exec_driver_sql("""INSERT INTO monitor_alert(restaurant_id,kind,resource,severity,evidence,next_review)
                VALUES(%s,%s,%s,%s,%s::jsonb,coalesce((SELECT next_review FROM monitor_alert
                WHERE restaurant_id=%s AND kind=%s AND resource=%s ORDER BY id DESC LIMIT 1),clock_timestamp())) RETURNING id""",
                (rid,*key,severity,json.dumps(facts),rid,*key)).scalar_one()
            audit(conn,rid,actor,"opened",aid,evidence=facts)
    expired=conn.exec_driver_sql("""UPDATE monitor_proposal SET status='expired' WHERE restaurant_id=%s AND
        status='pending' AND expires_at<=clock_timestamp() RETURNING id,alert_id""",(rid,)).all()
    for pid,aid in expired:
        audit(conn,rid,actor,"expired",aid,pid)

def scan(engine,conn,config,request=None):
    rid=config["restaurant_id"]
    actor=request.state.user_id if request else None
    deadline=monotonic()+SCAN_SECONDS
    def authority():
        if request:
            current=session(conn,request)
            if current.restaurant_id!=rid or current.user_id!=actor or current.role not in ("owner","manager"):
                raise HTTPException(403,"Monitoring access changed.")
        elif not config["enabled"] or not conn.exec_driver_sql("""SELECT EXISTS(SELECT FROM restaurant_memberships
                WHERE restaurant_id=%s AND user_id=%s AND role IN ('owner','manager'))""",(rid,config["granted_by"])).scalar_one():
            raise HTTPException(403,"Monitoring delegation unavailable.")
    authority()
    created=failed=0
    with snapshot(engine,rid) as scope, bound_queries(scope.conn,deadline):
        signals=detect(scope.conn,config)
        sync_alerts(conn,rid,signals,actor,deadline)
        # One pending proposal per episode. A decision remains final for identical evidence.
        candidates=conn.exec_driver_sql("""SELECT a.* FROM monitor_alert a WHERE restaurant_id=%s AND resolved_at IS NULL AND kind<>ALL(%s)
            AND next_review<=clock_timestamp() AND NOT EXISTS(SELECT FROM monitor_proposal p WHERE p.alert_id=a.id
            AND (p.status='pending' OR (p.status IN ('approved','rejected') AND p.evidence=a.evidence)))
            ORDER BY next_review,id LIMIT %s""",(rid,SUBMITTED,MAX_INVESTIGATIONS)).mappings().all()
        for row in candidates:
            if monotonic()>=deadline:
                break
            aid=row["id"]
            conn.exec_driver_sql("UPDATE monitor_alert SET next_review=clock_timestamp()+%s*interval '1 second' WHERE id=%s",
                                 (config["cooldown_seconds"],aid))
            try:
                with scope.conn.begin_nested():
                    result=investigate(scope,row["kind"],row["evidence"],config["include_context"],authority,
                                       min(deadline,monotonic()+12))
            except (HTTPException,SQLAlchemyError) as exc:
                if isinstance(exc,HTTPException) and exc.status_code in (401,403):
                    raise
                audit(conn,rid,actor,"investigation_failed",aid)
                failed+=1
                continue
            pid=conn.exec_driver_sql("""INSERT INTO monitor_proposal(restaurant_id,alert_id,action,evidence,trace,expires_at)
                VALUES(%s,%s,%s,%s::jsonb,%s::jsonb,clock_timestamp()+%s*interval '1 minute') RETURNING id""",
                (rid,aid,result["action"],json.dumps(row["evidence"]),json.dumps(result["trace"]),config["expiry_minutes"])).scalar_one()
            audit(conn,rid,actor,"proposed",aid,pid)
            created+=1
    authority()
    audit(conn,rid,actor,"scan",signals=len(signals),proposals=created,failed=failed)
    return {"signals":len(signals),"proposals":created,"failed":failed}

REWORKED=("The restaurant's records are the same, but this version of L'Atelier works the result out differently. Nothing was decided and the "
          "suggestion is still listed. Run it again, compare the two, then approve the new one and reject this one.")

def recompute(request,work,key,fingerprint,method=METHOD):
    """Plan again from current records in a read-only snapshot; only an identical plan may be reviewed.
    A plan stored by an earlier version is repeated with that version's rule for amounts to order."""
    s=request.state
    def authorize():
        current=session(s.conn,request)
        if (current.restaurant_id,current.user_id,current.role)!=(s.restaurant_id,s.user_id,s.role):
            raise HTTPException(403,"Restaurant access changed.")
    with snapshot(request.app.state.db,s.restaurant_id) as scope:
        scope.user_id,scope.role=s.user_id,s.role
        state=collaboration.collaborate(scope,work,authorize=authorize,deadline=monotonic()+collaboration.TIMEOUT)
    plans=state["plans"]
    if method<METHOD:
        plans=[build_plan(state["records"],state["items"],{x.proposal:x.quantity for x in p.start},p.key,p.description,state["unknowns"],
                          state["silent"],p.key=="protect_stock",earlier_replenishments) for p in plans]
    plan=next((p for p in plans if p.key==key and p.fingerprint==fingerprint),None)
    if plan is None:
        raise HTTPException(409,"Records changed. Plan again before review.")
    return plan,state

def repeat_analysis(request,question,fingerprint,stored=None):
    """Simulate again from current records; only an identical analysis may be submitted.
    For an approval, `stored` is what the reviewer sees: the same records must still give that content, in whichever version it was stored."""
    s=request.state
    with snapshot(request.app.state.db,s.restaurant_id) as scope:
        records=read_snapshot(scope.conn,s.restaurant_id)
    try:
        amounts=earlier_replenishments if stored and stored.get("method",1)<METHOD else replenishments
        result=analyse(records,question,monotonic()+ANALYSIS_SECONDS,amounts)
    except (ScenarioError,LimitReached):
        raise HTTPException(409,"The analysis can no longer be repeated. Run it again.") from None
    with request.app.state.db.connect() as live:  # the simulation takes time, so check access again
        current=session(live,request)
    if (current.restaurant_id,current.user_id,current.role)!=(s.restaurant_id,s.user_id,s.role):
        raise HTTPException(403,"Restaurant access changed.")
    if result.fingerprint!=fingerprint:
        if not stored or result.snapshot_fingerprint!=stored["snapshot_fingerprint"]:
            raise HTTPException(409,"Records changed. Run the analysis again before review.")
        now=result.model_dump(mode="json")
        same=next((c for c in now["candidates"] if c["key"]==stored["candidate"]["key"]),None)
        if same is None or reviewed(now["candidates"][0],same,now["recommendation"])!=reviewed(stored["baseline"],stored["candidate"],stored["recommendation"]):
            raise HTTPException(409,REWORKED)
    return result

def queue(request,config,kind,resource,evidence,action,trace,event,**detail):
    """One pending proposal per submitted item. It is stored for review and never carried out."""
    s=request.state
    evidence=json.dumps(evidence)
    aid=s.conn.exec_driver_sql("""SELECT id FROM monitor_alert WHERE restaurant_id=%s AND kind=%s AND resource=%s
        AND resolved_at IS NULL""",(s.restaurant_id,kind,resource)).scalar()
    if aid is None:
        aid=s.conn.exec_driver_sql("""INSERT INTO monitor_alert(restaurant_id,kind,resource,severity,evidence)
            VALUES(%s,%s,%s,'info',%s::jsonb) RETURNING id""",(s.restaurant_id,kind,resource,evidence)).scalar_one()
    s.conn.exec_driver_sql("""UPDATE monitor_proposal SET status='expired' WHERE restaurant_id=%s AND alert_id=%s
        AND status='pending' AND expires_at<=clock_timestamp()""",(s.restaurant_id,aid))
    pid=s.conn.exec_driver_sql("SELECT id FROM monitor_proposal WHERE restaurant_id=%s AND alert_id=%s AND status='pending'",
                               (s.restaurant_id,aid)).scalar()
    if pid is None:
        pid=s.conn.exec_driver_sql("""INSERT INTO monitor_proposal(restaurant_id,alert_id,action,evidence,trace,expires_at)
            VALUES(%s,%s,%s,%s::jsonb,%s::jsonb,clock_timestamp()+%s*interval '1 minute') RETURNING id""",
            (s.restaurant_id,aid,action,evidence,json.dumps(trace),config["expiry_minutes"])).scalar_one()
        audit(s.conn,s.restaurant_id,s.user_id,event,aid,pid,**detail)
    return {"proposal":pid,"status":"pending"}

@router.post("/what-if")
def submit_analysis(body: AnalysisSubmission, request: Request):
    """Queue one simulated alternative for human review."""
    config=lock_config(request.state.conn,request.state.restaurant_id)
    result=repeat_analysis(request,body.question,body.fingerprint)
    chosen=next((c for c in result.candidates if c.key==body.candidate and c.key!="no_change"),None)
    if chosen is None:
        raise HTTPException(409,"Choose one of the simulated alternatives.")
    if chosen.feasibility=="infeasible":
        raise HTTPException(409,"This alternative breaks a recorded limit and cannot be submitted.")
    action=(f"Consider: {chosen.title}. {chosen.description} Simulated over {result.question.scenario.minutes} minutes; feasibility: {chosen.feasibility}."
        +(f" Needs resources the restaurant does not have now: {'; '.join(chosen.needs_resources)}." if chosen.needs_resources else "")
        +(" The analysis recommends this alternative." if result.recommendation.status=="recommended" and result.recommendation.candidate==chosen.key
          else " The analysis does not recommend it without human review."))
    evidence=dict(method=METHOD,question=result.question.model_dump(mode="json"),fingerprint=result.fingerprint,snapshot_fingerprint=result.snapshot_fingerprint,
        baseline=result.candidates[0].model_dump(mode="json"),candidate=chosen.model_dump(mode="json"),recommendation=result.recommendation.model_dump(mode="json"))
    trace=[dict(node="assumptions",items=[a.model_dump(mode="json") for a in result.assumptions]),dict(node="limitations",items=result.limitations)]
    return queue(request,config,WHAT_IF,f"{chosen.key}:{result.fingerprint}",evidence,action,trace,"what_if_submitted",
                 candidate=chosen.key,feasibility=chosen.feasibility)

@router.post("/plans")
def submit_plan(body: PlanSubmission, request: Request):
    """Queue a collaboration plan for human review. It is stored as a proposal and never carried out."""
    s=request.state
    config=lock_config(s.conn,s.restaurant_id)
    plan,state=recompute(request,body.work,body.plan,body.fingerprint)
    if plan.feasibility=="infeasible":
        raise HTTPException(409,"This plan breaks a recorded limit and cannot be submitted.")
    if not (plan.start or plan.replenish or plan.review_cover):
        raise HTTPException(409,"This plan has no action to review.")
    trace=[dict(node=k,items=[x.model_dump(mode="json") for x in v]) for k,v in
           (("conflicts",state["conflicts"].values()),("revisions",state["revisions"]),("evidence",state["evidence"]))]
    return queue(request,config,PLAN,plan.fingerprint,dict(method=METHOD,work=body.work.model_dump(),plan=plan.model_dump()),describe(plan),trace,
                 "plan_submitted",plan=plan.key,feasibility=plan.feasibility)

@router.post("/run")
def trigger(request: Request):
    s=request.state
    config=lock_config(s.conn,s.restaurant_id)
    try:
        with s.conn.begin_nested():
            return scan(request.app.state.db,s.conn,config,request)
    except (SQLAlchemyError,HTTPException) as exc:
        if isinstance(exc,HTTPException) and exc.status_code in (401,403):
            raise
        status=exc.status_code if isinstance(exc,HTTPException) else 503
        audit(s.conn,s.restaurant_id,s.user_id,"scan_failed",error=type(exc).__name__)
        return JSONResponse({"detail":"Monitoring scan could not be completed."},status_code=status)

@router.get("")
def center(request: Request):
    s=request.state
    def items(sql):
        return [dict(r) for r in s.conn.exec_driver_sql(sql,(s.restaurant_id,)).mappings()]
    config=items("SELECT * FROM monitor_config WHERE restaurant_id=%s")
    return {"config":config[0] if config else None,
            "alerts":items("SELECT * FROM monitor_alert WHERE restaurant_id=%s ORDER BY (resolved_at IS NULL) DESC,last_seen DESC,id DESC LIMIT 256"),
            "proposals":items("""SELECT p.*,CASE WHEN p.status='pending' AND p.expires_at<=clock_timestamp()
                THEN 'expired' ELSE p.status END AS effective_status FROM monitor_proposal p
                WHERE restaurant_id=%s ORDER BY id DESC LIMIT 256"""),
            "audit":items("SELECT * FROM monitor_audit WHERE restaurant_id=%s ORDER BY id DESC LIMIT 100")}

@router.post("/proposals/{pid}/review")
def review(pid: int, body: Review, request: Request):
    s=request.state
    config=lock_config(s.conn,s.restaurant_id)
    row=s.conn.exec_driver_sql("""SELECT p.*,a.kind,a.resource,a.resolved_at FROM monitor_proposal p JOIN monitor_alert a
        ON (a.restaurant_id,a.id)=(p.restaurant_id,p.alert_id) WHERE p.restaurant_id=%s AND p.id=%s FOR UPDATE OF p""",
        (s.restaurant_id,pid)).mappings().first()
    if not row:
        raise HTTPException(404,"Proposal unavailable.")
    if row["status"]==body.decision and row["reviewer"]==s.user_id and row["feedback"]==body.feedback:
        return {"status":body.decision}
    if row["status"]!="pending" or row["resolved_at"]:
        raise HTTPException(409,"Proposal is no longer pending.")
    if body.decision=="approved" and row["kind"]==PLAN:
        stored=row["evidence"]
        recompute(request,Work.model_validate(stored["work"]),stored["plan"]["key"],stored["plan"]["fingerprint"],stored.get("method",1))
    elif body.decision=="approved" and row["kind"]==WHAT_IF:
        stored=row["evidence"]
        repeat_analysis(request,stored_question(stored["question"]),stored["fingerprint"],stored)
    elif body.decision=="approved":
        with snapshot(request.app.state.db,s.restaurant_id) as scope:
            current=detect(scope.conn,config).get((row["kind"],row["resource"]))
        if not current or current[1]!=row["evidence"]:
            raise HTTPException(409,"Evidence changed. Run monitoring again.")
    updated=s.conn.exec_driver_sql("""UPDATE monitor_proposal SET status=%s,reviewer=%s,reviewed_at=clock_timestamp(),
        feedback=%s WHERE id=%s AND restaurant_id=%s AND expires_at>clock_timestamp() RETURNING id""",
        (body.decision,s.user_id,body.feedback,pid,s.restaurant_id)).scalar()
    if not updated:
        raise HTTPException(409,"Proposal expired.")
    if row["kind"] in SUBMITTED:
        s.conn.exec_driver_sql("UPDATE monitor_alert SET resolved_at=clock_timestamp() WHERE restaurant_id=%s AND id=%s",
                               (s.restaurant_id,row["alert_id"]))
    audit(s.conn,s.restaurant_id,s.user_id,body.decision,row["alert_id"],pid,feedback=body.feedback)
    return {"status":body.decision}
