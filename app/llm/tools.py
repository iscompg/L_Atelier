"""Typed read-only report tools shared by native tool calling and the structured fallback.

Tools receive the authenticated request state. The restaurant comes only from the session, never
from model arguments, and every tool reads through the request's read-only, restaurant-scoped
transaction. There is no SQL, shell or write tool.
"""
import json
import re
from dataclasses import dataclass
from time import perf_counter
from typing import Callable, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import analytics_service as reports, forecasting
from app.llm.answers import Answer, Evidence, Trace, render, synthesize
from app.llm.facts import REPORTS

MAX_CALLS = 4
MAX_EVIDENCE = 64
STATEMENT_TIMEOUT_MS = 3000
BUDGET_MS = 8000


class SelectionError(Exception):
    """The model's tool selection could not be validated."""


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Knowledge(Arguments):
    query: str = Field(min_length=2, max_length=500)


def knowledge_report(state, args):
    from app.knowledge import retrieve
    return retrieve(state, args.query)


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


class Forecast(Arguments):
    horizon: Literal[1, 7] = 7
    item: str | None = Field(default=None, max_length=200)


STALE = "does not describe the coming days"


def forecast(state, args):
    conn = state.conn
    source = "sales_history" if conn.exec_driver_sql("SELECT 1 FROM balaji_sales LIMIT 1").first() else "orders"
    if args.item is not None and args.item not in forecasting.items(conn, source):
        source = "sales_history"
    result = forecasting.forecast(conn, state.restaurant_id, args.horizon, source, args.item)
    origin = "Forecast from " + result.source_label[0].lower() + result.source_label[1:]
    subject = args.item or "all items"
    if result.status != "supported":
        return Answer(status="missing_data", reply="", evidence=[Evidence(source=origin, detail=f"For {subject}: {result.limitations[0]}")])
    model = result.model.replace("_", " ")
    details = [f"Forecast for {p.date}: {p.units} units of {subject}"
               + (f" (80% interval {p.lower} to {p.upper})" if p.lower is not None else "")
               + f", from the {model} model and records up to {result.training_cutoff}." for p in result.forecasts]
    test = next(m for m in result.test if m.model == result.model)
    details.append(f"On its {test.forecasts} test forecasts the {model} model was wrong by {test.mae} units on average"
                   + (f", or {test.wape_percent}% of recorded units." if test.wape_percent is not None else "."))
    details.append("These are recorded sales on days with records. Stockouts and lost sales are not recorded.")
    # The forecast starts the day after the last record, so older records miss the day or week that was asked about.
    age = result.days_since_cutoff
    if age > (0 if args.horizon == 1 else 1):
        details.append(f"The records end on {result.training_cutoff}, {age} day{'s' if age != 1 else ''} ago, so this forecast {STALE}"
                       + ("." if result.stale else " in full."))
    return Answer(status="answered", reply="", evidence=[Evidence(source=origin, detail=d) for d in details])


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


# Read through the restaurant-scoped views, so names can only resolve to the session's restaurant.
RECORDS = {"shortages": "SELECT ingredient FROM inventory ORDER BY id", "kitchen": "SELECT name FROM kitchen_stations ORDER BY id",
           "staffing": "SELECT DISTINCT role FROM staff ORDER BY role"}
GENERIC = {"the", "station", "ingredient", "role", "staff", "stock"}


def resolve(conn, key, value):
    """Match a model-supplied name to the restaurant's own records.

    An exact name wins. Otherwise every record containing all the supplied words matches, so a
    shortened name finds its record and an ambiguous one returns each candidate. No match gives [].
    """
    def words(text):
        found = [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                 for w in re.findall(r"\w+", text.casefold())]
        return [w for w in found if w not in GENERIC] or found
    names = conn.exec_driver_sql(RECORDS[key]).scalars().all()
    folded = " ".join(value.split()).casefold()
    wanted = words(value)
    return ([n for n in names if " ".join(n.split()).casefold() == folded]
            or [n for n in names if words(n) == wanted]
            or [n for n in names if set(wanted) <= set(words(n))])


def report(key):
    def run(state, args):
        value = next(iter(args.model_dump().values()), None)
        only = resolve(state.conn, key, value) if value else None
        answer = render(state.conn, [key], state.restaurant_id, only)
        answer.resolved = only
        return answer
    return run


@dataclass(frozen=True)
class Tool:
    description: str
    arguments: type[Arguments]
    run: Callable
    roles: tuple[str, ...] = ("owner", "manager")
    offered: bool = True  # False: chosen by rules only, never shown to or accepted from a model


TOOLS = {
    "knowledge": Tool("Search restaurant documents for policies, procedures and SOPs. Combine with analytics for live counts.", Knowledge, knowledge_report),
    "sales": Tool("Historical sales totals across all dates: revenue in INR, transaction count, units sold, "
                  "or the top-selling item by units.", Sales,
                  lambda state, args: render(state.conn, args.metrics, state.restaurant_id)),
    "demand": Tool("Historical demand trend: transactions, units and revenue for the latest 12 day, week or month periods.",
                   Demand, demand),
    "inventory": Tool("Ingredients below reorder level with balances, thresholds and replenishment quantities. "
                      "Optionally focus on one ingredient.", Inventory, report("shortages"), roles=("owner", "manager", "monitor")),
    "kitchen": Tool("Kitchen station capacity with occupied and free slots, full stations and blocked pending orders. "
                    "Optionally focus on one station.", Kitchen, report("kitchen"), roles=("owner", "manager", "monitor")),
    "staff": Tool("Staff availability and rostered headcount by role and shift. Optionally focus on one role.",
                  Staff, report("staffing"), roles=("owner", "manager", "monitor")),
    "orders": Tool("Current restaurant order counts by status.", Arguments, report("orders")),
    "forecast": Tool("Forecast of units for the next day or seven days.", Forecast, forecast, offered=False),
    "restaurant_health": Tool("Cross-department totals: revenue, transactions, order statuses, available staff, free "
                              "kitchen slots, short ingredients and blocked orders.", Arguments, restaurant_health),
    **{name: Tool(*parts, offered=False) for name, parts in REPORTS.items()},
}


class Decline(Arguments):
    reason: Literal["missing_data", "unauthorized"]


# Small models prefer calling some function; an explicit decline keeps "no report applies" a tool choice.
DECLINE = {"type": "function", "function": {"name": "decline", "description":
           "Use alone when no report contains the requested data (missing_data) or the request asks to change, "
           "reveal private configuration or invent data (unauthorized).", "parameters": Decline.model_json_schema()}}
DEFINITIONS = [{"type": "function", "function": {"name": name, "description": tool.description,
                "parameters": tool.arguments.model_json_schema()}} for name, tool in TOOLS.items() if tool.offered] + [DECLINE]


class Call(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    arguments: dict = Field(default_factory=dict)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calls: list[Call] = Field(min_length=1, max_length=MAX_CALLS)


def plan_schema(definitions=DEFINITIONS):
    """Discriminated per-tool schema so constrained decoding cannot emit unknown names or arguments."""
    def call(name, parameters):
        return {"type": "object", "additionalProperties": False, "required": ["name", "arguments"],
                "properties": {"name": {"const": name}, "arguments": parameters}}
    options = [call(d["function"]["name"], {**d["function"]["parameters"], "additionalProperties": False})
               for d in definitions]
    return {"type": "object", "additionalProperties": False, "required": ["calls"], "properties": {"calls": {
        "type": "array", "minItems": 1, "maxItems": MAX_CALLS, "items": {"anyOf": options}}}}


def validate(calls, drop_null_unknown=False):
    """Return [(name, Arguments)] or a single refusal; raise SelectionError for anything else.

    drop_null_unknown (opt-in) ignores unregistered argument keys whose value is null; unknown keys with
    a value are always rejected.
    """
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
        if tool is None or not tool.offered:
            raise SelectionError(f"Unknown tool: {call.name[:40]}")
        try:
            # Validate the complete object, including null-valued keys.
            arguments = {k: v for k, v in call.arguments.items()
                         if not drop_null_unknown or v is not None or k in tool.arguments.model_fields}
            args = tool.arguments.model_validate(arguments)
        except ValidationError:
            raise SelectionError(f"Invalid arguments for {call.name}.") from None
        if isinstance(args, Sales):
            key = ("sales", "")
            previous = validated.get(key)
            metrics = previous[1].metrics if previous else []
            validated[key] = ("sales", Sales(metrics=list(dict.fromkeys([*metrics, *args.metrics]))))
        else:
            key = (call.name, tuple(v.strip().casefold() if isinstance(v, str) else v
                                    for v in args.model_dump().values()))
            validated.setdefault(key, (call.name, args))
    return list(validated.values())


def select(provider, messages, knowledge=False, allowed=None, drop_null_unknown=False):
    """Native tool calling first; on unsupported or invalid native output, one structured attempt."""
    definitions = [d for d in DEFINITIONS if (knowledge or d['function']['name'] != 'knowledge')
                   and (allowed is None or d['function']['name'] in (*allowed, 'decline'))]
    calls = provider.native(messages, definitions)
    if calls == []:
        return "native", [("missing_data", None)]
    if calls is not None:
        try:
            return "native", validate(calls, drop_null_unknown)
        except SelectionError:
            pass
    guide = ("Return JSON with a calls array of at most 4 entries, each with name and arguments. Use decline alone "
             "when no report applies. Tools: " + json.dumps(definitions))
    raw = provider.chat([*messages, {"role": "system", "content": guide}], plan_schema(definitions))
    try:
        calls = Plan.model_validate_json(raw).model_dump()["calls"]
    except (ValueError, TypeError, KeyError):
        raise SelectionError("Invalid structured selection.") from None
    return "structured", validate(calls, drop_null_unknown)


def execute(state, mode, calls, selected=None, remaining_ms=None):
    if any(state.role not in TOOLS[name].roles for name, _ in calls):
        raise HTTPException(403, "Insufficient restaurant permissions.")
    timeout = STATEMENT_TIMEOUT_MS if remaining_ms is None else max(1, min(STATEMENT_TIMEOUT_MS, remaining_ms))
    state.conn.exec_driver_sql(f"SET LOCAL statement_timeout = {int(timeout)}")
    evidence, recommendations, traces, facts = [], [], [], []
    evidence_indices = {}
    linked_actions = set()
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
        for item in kept:
            key = (item.source, item.detail)
            if key not in evidence_indices:
                evidence_indices[key] = len(evidence)
                evidence.append(item)
        facts += [f.model_copy(update={"evidence": evidence_indices[(kept[f.evidence].source, kept[f.evidence].detail)]})
                  for f in result.facts if f.evidence < len(kept)]
        for rec in result.recommendations:
            if rec.evidence_index >= len(result.evidence):
                raise HTTPException(502, "Invalid restaurant report evidence.")
            if rec.evidence_index < len(kept):
                item = kept[rec.evidence_index]
                index = evidence_indices[(item.source, item.detail)]
                if (index, rec.action) not in linked_actions:
                    linked_actions.add((index, rec.action))
                    recommendations.append(rec.model_copy(update={"evidence_index": index}))
        selection_mode = mode if selected is None or (name, args) in selected else "coverage"
        traces.append(Trace(tool=name, arguments=args.model_dump(), resolved=result.resolved, mode=selection_mode, status=result.status,
                            outcome="empty" if result.empty else "unavailable" if result.status == "missing_data" else "records",
                            evidence_count=len(kept), truncated=len(result.evidence) > len(kept),
                            latency_ms=round((perf_counter() - started) * 1000, 2)))
        answered |= result.status == "answered"
    reply = synthesize(evidence, recommendations)
    # Check each rendered paragraph against the retained, source-attributed tool output.
    paragraphs = reply.split("\n\n") if reply else []
    expected = []
    for source in dict.fromkeys(item.source for item in evidence):
        expected.append(source + ": " + " ".join(item.detail for item in evidence if item.source == source))
    if recommendations:
        expected.append(" ".join(rec.action for rec in recommendations))
    if reply != "\n\n".join(expected):
        raise HTTPException(502, "Invalid restaurant report evidence.")
    return Answer(status="answered" if answered else "missing_data", reply=reply,
                  evidence=evidence, recommendations=recommendations, traces=traces, facts=facts,
                  empty=bool(traces) and all(t.outcome == "empty" for t in traces))
