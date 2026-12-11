"""One request, one read-only database snapshot, no checkpoint or external tracing."""
import re
from contextlib import contextmanager
from dataclasses import dataclass
from time import monotonic
from typing import Literal, TypedDict

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, Field
from sqlalchemy import event
from sqlalchemy.exc import SQLAlchemyError

from app import knowledge
from app.auth import session
from app.llm.answers import Answer, Evidence, Recommendation, synthesize
from app.llm.coverage import UNAVAILABLE
from app.llm.routing import DOC, decompose, refine
from app.llm.ollama import Ollama, ProviderError, request_deadline
from app.llm.prompts import TOOL_PROMPT
from app.llm.tools import Arguments, Knowledge, MAX_CALLS, SelectionError, TOOLS, execute

MAX_ITERATIONS = 2
TIMEOUT = 30
Completion = Literal["complete", "partial", "missing", "failed", "unauthorized"]

class Event(BaseModel):
    node: str
    outcome: str
    subtask: str = ""
    tool: str = ""

class AgentAnswer(Answer):
    completion: Completion
    agent_trace: list[Event] = Field(default_factory=list)

@dataclass
class Step:
    part: int
    name: str
    args: Arguments
    mode: str

class State(TypedDict):
    goal: str
    subtasks: list[str]
    outcomes: list[str]
    plan: list[Step]
    results: dict[tuple[str,str], Answer]
    evidence: list[Evidence]
    events: list[Event]
    iteration: int
    attempts: int
    completion: Completion
    answer: AgentAnswer

@contextmanager
def bound_queries(conn, deadline):
    def limit_statement(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith(("SELECT", "WITH")):
            remaining = int((deadline - monotonic()) * 1000)
            if remaining < 1:
                raise HTTPException(504, "Agent deadline reached.")
            cursor.execute(f"SET LOCAL statement_timeout = {min(remaining, 3000)}")
    event.listen(conn, "before_cursor_execute", limit_statement)
    try:
        yield
    finally:
        event.remove(conn, "before_cursor_execute", limit_statement)


def authority(request, roles=("owner","manager")):
    scope = request.state

    def authorize():
        # Recheck the session in a fresh snapshot so a membership or tenant switch invalidates this run.
        with request.app.state.db.connect() as live:
            current = session(live, request)
        if (current.restaurant_id,current.user_id,current.role) != (scope.restaurant_id,scope.user_id,scope.role) or current.role not in roles:
            raise HTTPException(403, "Restaurant access changed.")
        bound = scope.conn.exec_driver_sql("SELECT current_setting('arora.restaurant_id'),current_setting('transaction_read_only')").one()
        if bound != (str(scope.restaurant_id),"on"):
            raise HTTPException(403, "Invalid analytics scope.")
    return authorize


def run(request, goal, select, unavailable, denied, *, checkpoint=None, recovered=None):
    saved_plan = dict(recovered or {})
    scope = request.state
    deadline = monotonic() + TIMEOUT
    authorize = authority(request)

    def planner(s):
        authorize()
        events = list(s["events"])
        parts = s["subtasks"] or decompose(s["goal"])
        outcomes = list(s["outcomes"]) or ["pending"] * len(parts)
        plan = []
        iteration = s["iteration"] + 1
        if denied:
            outcomes = ["unauthorized"] * len(parts)
        else:
            docs = knowledge.visible(scope)
            for i, part in enumerate(parts):
                if outcomes[i] not in ("pending","retry"):
                    continue
                if i >= MAX_CALLS or monotonic() >= deadline:
                    outcomes[i] = "limit"
                    continue
                if UNAVAILABLE.search(part) and not DOC.search(part):
                    outcomes[i] = "missing"
                    continue
                restored = saved_plan.get(str(i)) if iteration == 1 else None
                if restored and all(n in TOOLS and n != "knowledge" for n in restored):
                    calls, mode = [(n, TOOLS[n].arguments()) for n in restored], "coverage"
                elif DOC.search(part):
                    calls, mode = [("knowledge", Knowledge(query=part[:500]))], "coverage"
                else:
                    instruction = TOOL_PROMPT + " Select reports only for the current subtask."
                    if iteration > 1:
                        instruction += " Previous selection or execution failed. Reassess the available reports."
                    messages = [{"role":"system","content":instruction},{"role":"user","content":part}]
                    try:
                        mode, calls = select(Ollama(), messages, knowledge=docs)
                    except (ProviderError, SelectionError):
                        outcomes[i] = "retry"
                        continue
                if calls[0][1] is None:
                    outcomes[i] = "unauthorized" if calls[0][0] == "unauthorized" else "missing"
                    continue
                selected = calls
                calls = refine(part, calls, TOOLS)
                outcomes[i] = "planned"
                for name,args in calls:
                    plan.append(Step(i,name,args,mode if (name,args) in selected else "coverage"))
                    events.append(Event(node="planner",subtask=part,tool=name,outcome=f"round {iteration}"))
        events.extend(Event(node="planner",subtask=p,outcome=o) for p,o in zip(parts,outcomes) if o != "planned")
        if checkpoint:
            for part_index in range(len(parts)):
                steps = [p for p in plan if p.part == part_index]
                if steps:
                    saved_plan.pop(str(part_index), None)
                    if all(p.name != "knowledge" and p.args == TOOLS[p.name].arguments() for p in steps):
                        saved_plan[str(part_index)] = [p.name for p in steps]
            checkpoint("planner", [p.name for p in plan], outcomes, saved_plan)
        return dict(subtasks=parts,outcomes=outcomes,plan=plan,iteration=iteration,events=events)

    def executor(s):
        authorize()
        results, events, outcomes = dict(s["results"]), list(s["events"]), list(s["outcomes"])
        attempts = s["attempts"]
        for step in s["plan"]:
            key = (step.name, step.args.model_dump_json())
            outcome = "reused"
            if key not in results:
                if attempts >= MAX_CALLS or monotonic() >= deadline:
                    outcome = "limit"
                else:
                    attempts += 1
                    try:
                        with scope.conn.begin_nested(), bound_queries(scope.conn, deadline):
                            report = execute(scope, step.mode, [(step.name,step.args)], remaining_ms=int((deadline-monotonic())*1000))
                        if monotonic() >= deadline:
                            outcome = "limit"
                        else:
                            results[key] = report
                            outcome = report.status
                    except (HTTPException, SQLAlchemyError) as exc:
                        if isinstance(exc, HTTPException) and exc.status_code in (401,403):
                            raise
                        outcome = "retry"
                if outcome in ("limit","retry"):
                    outcomes[step.part] = outcome
            events.append(Event(node="executor",subtask=s["subtasks"][step.part],tool=step.name,outcome=outcome))
        if checkpoint:
            checkpoint("executor", [name for name,_ in results], outcomes, saved_plan)
        return dict(results=results,events=events,outcomes=outcomes,attempts=attempts)

    def verifier(s):
        authorize()
        events, outcomes = list(s["events"]), list(s["outcomes"])
        for i, outcome in enumerate(outcomes):
            if outcome == "planned":
                reports = [s["results"][(p.name,p.args.model_dump_json())] for p in s["plan"] if p.part == i]
                valid = [r.status == "answered" and bool(r.evidence) for r in reports]
                outcomes[i] = "complete" if all(valid) else "partial" if any(valid) else "missing"
            events.append(Event(node="verifier",subtask=s["subtasks"][i],outcome=outcomes[i]))
        evidence = []
        for report in s["results"].values():
            if report.reply != synthesize(report.evidence,report.recommendations):
                raise HTTPException(502,"Evidence verification failed.")
            for item in report.evidence:
                if item.source == "Restaurant document" and not item.citation:
                    raise HTTPException(502,"Document citation missing.")
                if item not in evidence:
                    evidence.append(item)
        if checkpoint:
            checkpoint("verifier", [name for name,_ in s["results"]], outcomes, saved_plan)
        return dict(outcomes=outcomes,events=events,evidence=evidence)

    def route(s):
        if "retry" in s["outcomes"] and s["iteration"] < MAX_ITERATIONS and s["attempts"] < MAX_CALLS and monotonic() < deadline:
            return "planner"
        return "synthesis"

    def synthesis(s):
        authorize()
        outcomes = s["outcomes"]
        reports = list(s["results"].values())
        evidence = s["evidence"]
        complete = all(o == "complete" for o in outcomes)
        has_answer = any(r.status == "answered" for r in reports)
        if denied or all(o == "unauthorized" for o in outcomes):
            completion, base = "unauthorized", unavailable("unauthorized")
        elif not has_answer:
            completion = "failed" if any(o in ("retry","limit") for o in outcomes) else "missing"
            base = unavailable("missing_data")
            if completion == "failed":
                base.reply = "The requested reports could not be completed within the execution limits."
            elif evidence:
                base.evidence,base.reply = evidence,synthesize(evidence,[])
        else:
            completion = "complete" if complete else "partial"
            advice = []
            for report in reports:
                for rec in report.recommendations:
                    linked = Recommendation(action=rec.action,evidence_index=evidence.index(report.evidence[rec.evidence_index]))
                    if linked not in advice:
                        advice.append(linked)
            base = Answer(status="answered",reply=synthesize(evidence,advice),evidence=evidence,recommendations=advice)
            if not complete:
                base.reply += "\n\nIncomplete subtasks: " + "; ".join(p for p,o in zip(s["subtasks"],outcomes) if o != "complete")
        base.traces = [t for r in reports for t in r.traces]
        events = [*s["events"],Event(node="synthesis",outcome=completion)]
        return dict(completion=completion,answer=AgentAnswer(**base.model_dump(),completion=completion,agent_trace=events))

    graph = StateGraph(State)
    for node in (planner,executor,verifier,synthesis):
        graph.add_node(node.__name__,node)
    graph.add_edge(START,"planner")
    graph.add_edge("planner","executor")
    graph.add_edge("executor","verifier")
    graph.add_conditional_edges("verifier",route,["planner","synthesis"])
    graph.add_edge("synthesis",END)
    token = request_deadline.set(deadline)
    try:
        with tracing_context(enabled=False):
            return graph.compile().invoke(dict(goal=goal,subtasks=[],outcomes=[],plan=[],results={},
                evidence=[],events=[],iteration=0,attempts=0),config={"recursion_limit":10})["answer"]
    finally:
        request_deadline.reset(token)
