"""Fixed detectors and a bounded, read-only LangGraph investigation."""
import json
from collections import defaultdict
from time import monotonic
from typing import TypedDict

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from app import analytics_service as reports, knowledge, memory
from app.llm.ollama import Ollama, ProviderError, model_window, request_deadline
from app.llm import specialists

REPORT = {"inventory":"inventory","kitchen":"kitchen","blocked_order":"kitchen","staffing":"staff"}
CONTEXT_SECONDS = 4  # longest embedding call for the optional SOP lookup
RESERVE = 3  # seconds of the investigation the model cannot use, kept for the fallback and verification
ACTIONS = {
    "inventory": ("Review replenishment for the reported shortfall.", "Verify the ingredient balance against the reorder level."),
    "kitchen": ("Review station capacity before assigning further orders.", "Review the station workload with the shift lead."),
    "blocked_order": ("Review the blocking resources before starting the order.", "Ask the shift lead to review the blocked order."),
    "staffing": ("Review coverage for the affected role.", "Review available staff against the configured minimum."),
}

def detect(conn, config):
    signals = {}
    def add(kind,key,severity,**facts):
        signals[(kind,str(key))] = (severity,facts)
        if len(signals)>256:
            raise HTTPException(503,"Monitoring snapshot exceeds the 256-event budget.")
    for r in conn.exec_driver_sql("""SELECT id,ingredient,unit,quantity,reorder_level FROM inventory
            WHERE quantity<reorder_level ORDER BY id LIMIT 257""").mappings():
        add("inventory",r["id"],"critical" if r["quantity"]==0 else "warning",
            ingredient=r["ingredient"],unit=r["unit"],balance=str(r["quantity"]),threshold=str(r["reorder_level"]),
            shortfall=str(r["reorder_level"]-r["quantity"]))
    for r in reports.kitchen(conn):
        if r["occupied"]*100 >= config["kitchen_percent"]*r["capacity"]:
            add("kitchen",r["id"],"critical" if r["occupied"]>=r["capacity"] else "warning",
                station=r["name"],occupied=r["occupied"],capacity=r["capacity"],threshold_percent=config["kitchen_percent"])
    blocked = defaultdict(list)
    for r in reports.blocked_orders(conn):
        blocked[r["order_id"]].append(dict(reason=r["reason"],resource=r["resource"]))
    for order,reasons in blocked.items():
        add("blocked_order",order,"critical",order_id=order,blockers=reasons[:16],blocker_count=len(reasons))
    available = dict(conn.exec_driver_sql("SELECT role,count(*) FILTER(WHERE available=1) FROM staff GROUP BY role").all())
    for role,minimum in config["staffing"].items():
        actual = available.get(role,0)
        if actual < minimum:
            add("staffing",role,"critical" if actual==0 else "warning",role=role,available=actual,minimum=minimum)
    return signals

def observation(kind, facts):
    if kind=="inventory":
        return f"{facts['ingredient']}: {facts['balance']} {facts['unit']} on hand, {facts['shortfall']} {facts['unit']} below reorder level."
    if kind=="kitchen":
        return f"{facts['station']}: {facts['occupied']} of {facts['capacity']} slots occupied."
    if kind=="staffing":
        return f"{facts['role']}: {facts['available']} available against a configured minimum of {facts['minimum']}."
    return f"Order {facts['order_id']} has {facts['blocker_count']} reported blocking conditions."


class Investigation(TypedDict,total=False):
    trace: list
    action: str

def investigate(scope, kind, facts, context_enabled, authorize, deadline):
    """The graph has no generic tool dispatcher or write handle; reports come from the specialist agent."""
    name = REPORT[kind]
    def guard():
        authorize()
        binding=scope.conn.exec_driver_sql("SELECT current_setting('arora.restaurant_id'),current_setting('transaction_read_only')").one()
        if scope.role!="monitor" or binding!=(str(scope.restaurant_id),"on"):
            raise HTTPException(403,"Invalid monitor scope.")
        if monotonic()>=deadline:
            raise HTTPException(504,"Investigation deadline reached.")
    def inspect(state):
        guard()
        # The department's specialist agent produces the report and typed findings without a model call.
        report = specialists.investigate(scope,specialists.REGISTRY[name],f"{kind} event review",
                                         authorize=guard,deadline=deadline,use_model=False)
        # Missing or partial reports still yield a proposal, as before Phase 5A; only real errors fail.
        if report.completion=="failed":
            raise HTTPException(503,"Specialist investigation failed.")
        trace = [dict(node="report",tool=name,agent=report.agent,outcome=report.status,evidence_count=len(report.evidence),
                      findings=[f.model_dump(include={"kind","severity","statement"}) for f in report.findings][:16])]
        if context_enabled:
            # Only team SOPs and explicitly delegated active management memories. Store references only.
            doc, searched = None, "searched"
            try:
                with model_window(min(monotonic()+CONTEXT_SECONDS,deadline-RESERVE)):
                    if knowledge.ready(scope.conn):
                        doc = knowledge.retrieve(scope, name+" operational review procedure")
            except HTTPException:  # Context is optional; a slow or failed embedding never blocks the proposal.
                searched = "unavailable"
            citations = [e.citation.document_id for e in doc.evidence if e.citation] if doc else []
            notes = scope.conn.exec_driver_sql("""SELECT id,revision FROM agent_memory WHERE restaurant_id=%s
                AND audience='management' AND topic=%s AND """+memory.ACTIVE+
                " ORDER BY updated_at DESC LIMIT 3",(scope.restaurant_id,name)).all()
            trace.append(dict(node="context",outcome=searched,documents=citations,memories=[dict(id=str(r.id),revision=r.revision) for r in notes]))
        return {"trace":trace}
    def propose(state):
        guard()
        choices=ACTIONS[kind]
        schema={"type":"object","properties":{"action":{"enum":list(choices)}},"required":["action"],"additionalProperties":False}
        # Operational names and retrieved text never enter the prompt.
        numeric={k:v for k,v in facts.items() if type(v) in (int,float)}
        messages=[{"role":"system","content":"Select one human review action for the detected event. Return the requested JSON."},
                  {"role":"user","content":json.dumps({"event":kind,"measurements":numeric,"options":choices})}]
        try:
            with model_window(deadline-RESERVE):
                action=json.loads(Ollama().chat(messages,schema))["action"]
            if action not in choices:
                raise ValueError
            source="ollama"
        except (ProviderError,ValueError,TypeError,KeyError):
            action,source=choices[0],"deterministic fallback"
        return {"action":action,"trace":[*state["trace"],dict(node="propose",selection=source)]}
    def verify(state):
        guard()
        if not facts or state["action"] not in ACTIONS[kind]:
            raise HTTPException(502,"Invalid monitoring proposal.")
        return {"action":observation(kind,facts)+" "+state["action"],
                "trace":[*state["trace"],dict(node="verify",outcome="matched detector evidence")]}
    graph=StateGraph(Investigation)
    for node in (inspect,propose,verify):
        graph.add_node(node.__name__,node)
    graph.add_edge(START,"inspect")
    graph.add_edge("inspect","propose")
    graph.add_edge("propose","verify")
    graph.add_edge("verify",END)
    token=request_deadline.set(deadline)
    try:
        with tracing_context(enabled=False):
            return graph.compile().invoke({"trace":[]},config={"recursion_limit":5})
    finally:
        request_deadline.reset(token)
