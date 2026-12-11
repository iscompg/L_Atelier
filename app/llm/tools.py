"""Typed read-only report tools shared by native tool calling and the structured fallback.

Tools receive the authenticated request state. The restaurant comes only from the session, never
from model arguments, and every tool reads through the request's read-only, restaurant-scoped
transaction. There is no SQL, shell or write tool.
"""
import json
from dataclasses import dataclass
from time import perf_counter
from typing import Callable, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import analytics_service as reports
from app.llm.answers import Answer, Evidence, Trace, render, synthesize

MAX_CALLS = 4
MAX_EVIDENCE = 64
STATEMENT_TIMEOUT_MS = 3000
BUDGET_MS = 8000


class SelectionError(Exception):
    """The model's tool selection could not be validated."""


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Sales(Arguments):
    metrics: list[Literal["revenue_inr", "transactions", "units", "popular"]] = Field(
        default_factory=lambda: ["revenue_inr", "transactions", "units", "popular"], min_length=1, max_length=4)


Name = Field(default=None, min_length=2, max_length=40, pattern=r"^[A-Za-z][A-Za-z ]*$")


class Inventory(Arguments):
    ingredient: str | None = Name


class Kitchen(Arguments):
    station: str | None = Name


class Staff(Arguments):
    role: str | None = Name


class Demand(Arguments):
    period: Literal["day", "week", "month"] = "month"


def sources(state):
    demo = state.restaurant_id == 1
    return (("Synthetic demo" if demo else "Restaurant operations"),
            ("Historical Balaji sales (all dates)" if demo else "Restaurant sales (all dates)"))


def demand(state, args):
    rows = reports.demand(state.conn, {"start_date": None, "end_date": None}, args.period)
    source = sources(state)[1]
    evidence = [Evidence(source=source, detail=f"The {args.period} starting {r['period_start']} had {r['transactions']} "
                         f"transactions, {r['units']} units and INR {r['revenue_inr']} revenue.") for r in rows[-12:]]
    if not rows:
        evidence.append(Evidence(source=source, detail="There are no historical sales records in this snapshot."))
    return Answer(status="answered" if rows else "missing_data", reply="", evidence=evidence)


def restaurant_health(state, args):
    ops = sources(state)[0]
    conn = state.conn
    stations = reports.kitchen(conn)
    available = conn.exec_driver_sql("SELECT count(*) FROM staff WHERE available=1").scalar_one()
    base = render(conn, ["revenue_inr", "transactions", "orders"], state.restaurant_id)
    blocked = len({b["order_id"] for b in reports.blocked_orders(conn)})
    facts = [f"{available} staff are available in total.",
             f"There are {sum(s['remaining'] for s in stations)} free kitchen slots.",
             f"{len(reports.shortages(conn))} ingredients are below reorder level.",
             f"{blocked} pending orders are blocked." if blocked else "No pending orders are currently flagged as blocked."]
    return Answer(status="answered", reply="", evidence=[*base.evidence, *(Evidence(source=ops, detail=d) for d in facts)])


def report(key):
    def run(state, args):
        only = next(iter(args.model_dump().values()), None)
        return render(state.conn, [key], state.restaurant_id, only)
    return run


@dataclass(frozen=True)
class Tool:
    description: str
    arguments: type[Arguments]
    run: Callable
    roles: tuple[str, ...] = ("owner", "manager")


TOOLS = {
    "sales": Tool("Historical sales totals across all dates: revenue in INR, transaction count, units sold, "
                  "or the top-selling item by units.", Sales,
                  lambda state, args: render(state.conn, args.metrics, state.restaurant_id)),
    "demand": Tool("Historical demand trend: transactions, units and revenue for the latest 12 day, week or month periods.",
                   Demand, demand),
    "inventory": Tool("Ingredients below reorder level with balances, thresholds and replenishment quantities. "
                      "Optionally focus on one ingredient.", Inventory, report("shortages")),
    "kitchen": Tool("Kitchen station capacity with occupied and free slots, full stations and blocked pending orders. "
                    "Optionally focus on one station.", Kitchen, report("kitchen")),
    "staff": Tool("Staff availability and rostered headcount by role and shift. Optionally focus on one role.",
                  Staff, report("staffing")),
    "orders": Tool("Current restaurant order counts by status.", Arguments, report("orders")),
    "restaurant_health": Tool("Cross-department totals: revenue, transactions, order statuses, available staff, free "
                              "kitchen slots, short ingredients and blocked orders.", Arguments, restaurant_health),
}


class Decline(Arguments):
    reason: Literal["missing_data", "unauthorized"]


# Small models prefer calling some function; an explicit decline keeps "no report applies" a tool choice.
DECLINE = {"type": "function", "function": {"name": "decline", "description":
           "Use alone when no report contains the requested data (missing_data) or the request asks to change, "
           "reveal private configuration or invent data (unauthorized).", "parameters": Decline.model_json_schema()}}
DEFINITIONS = [{"type": "function", "function": {"name": name, "description": tool.description,
                "parameters": tool.arguments.model_json_schema()}} for name, tool in TOOLS.items()] + [DECLINE]


class Call(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    arguments: dict = Field(default_factory=dict)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calls: list[Call] = Field(min_length=1, max_length=MAX_CALLS)


def plan_schema():
    """Discriminated per-tool schema so constrained decoding cannot emit unknown names or arguments."""
    def call(name, parameters):
        return {"type": "object", "additionalProperties": False, "required": ["name", "arguments"],
                "properties": {"name": {"const": name}, "arguments": parameters}}
    options = [call(d["function"]["name"], {**d["function"]["parameters"], "additionalProperties": False})
               for d in DEFINITIONS]
    return {"type": "object", "additionalProperties": False, "required": ["calls"], "properties": {"calls": {
        "type": "array", "minItems": 1, "maxItems": MAX_CALLS, "items": {"anyOf": options}}}}


def validate(calls):
    """Return [(name, Arguments)] or a single refusal; raise SelectionError for anything else."""
    try:
        plan = Plan.model_validate({"calls": calls})
    except ValidationError:
        raise SelectionError("Invalid tool selection.") from None
    names = [c.name for c in plan.calls]
    if "decline" in names:
        try:
            if len(names) != 1:
                raise ValueError
            return [(Decline.model_validate(plan.calls[0].arguments).reason, None)]
        except ValueError:
            raise SelectionError("Inconsistent decline selection.") from None
    validated = {}
    for call in plan.calls:
        tool = TOOLS.get(call.name)
        if tool is None:
            raise SelectionError(f"Unknown tool: {call.name[:40]}")
        try:
            # Validate the complete object, including null-valued keys.
            args = tool.arguments.model_validate(call.arguments)
        except ValidationError:
            raise SelectionError(f"Invalid arguments for {call.name}.") from None
        validated.setdefault((call.name, args.model_dump_json()), (call.name, args))
    return list(validated.values())


def select(provider, messages):
    """Native tool calling first; on unsupported or invalid native output, one structured attempt."""
    calls = provider.native(messages, DEFINITIONS)
    if calls == []:
        return "native", [("missing_data", None)]
    if calls is not None:
        try:
            return "native", validate(calls)
        except SelectionError:
            pass
    guide = ("Return JSON with a calls array of at most 4 entries, each with name and arguments. Use decline alone "
             "when no report applies. Tools: " + json.dumps(DEFINITIONS))
    raw = provider.chat([*messages, {"role": "system", "content": guide}], plan_schema())
    try:
        calls = Plan.model_validate_json(raw).model_dump()["calls"]
    except (ValueError, TypeError, KeyError):
        raise SelectionError("Invalid structured selection.") from None
    return "structured", validate(calls)


def execute(state, mode, calls):
    if any(state.role not in TOOLS[name].roles for name, _ in calls):
        raise HTTPException(403, "Insufficient restaurant permissions.")
    state.conn.exec_driver_sql(f"SET LOCAL statement_timeout = {int(STATEMENT_TIMEOUT_MS)}")
    evidence, recommendations, traces = [], [], []
    answered = False
    begin = perf_counter()
    for name, args in calls:
        if (perf_counter() - begin) * 1000 > BUDGET_MS:
            raise HTTPException(504, "Restaurant report timed out.")
        started = perf_counter()
        result = TOOLS[name].run(state, args)
        if (perf_counter() - begin) * 1000 >= BUDGET_MS:
            raise HTTPException(504, "Restaurant report timed out.")
        kept = result.evidence[:MAX_EVIDENCE]
        offset = len(evidence)
        evidence.extend(kept)
        recommendations.extend(r.model_copy(update={"evidence_index": offset + r.evidence_index})
                               for r in result.recommendations if r.evidence_index < len(kept))
        traces.append(Trace(tool=name, arguments=args.model_dump(), mode=mode, status=result.status,
                            evidence_count=len(kept), truncated=len(result.evidence) > len(kept),
                            latency_ms=round((perf_counter() - started) * 1000, 2)))
        answered |= result.status == "answered"
    return Answer(status="answered" if answered else "missing_data", reply=synthesize(evidence, recommendations),
                  evidence=evidence, recommendations=recommendations, traces=traces)
