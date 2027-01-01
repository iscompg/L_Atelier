"""Conversational Manager (Phase 6.1): understand -> delegate -> verify -> word the answer. Read-only and bounded.

The question becomes typed asks (intent.py). Each ask names the departments and typed reports it needs (facts.py); the department
agents check and run them. An ask counts as complete only when the facts it needs are present for the names and dates it named, so a
report about something else can never complete it. The text is written from those facts (compose.py) and every figure is checked.
"""
import re
from datetime import timedelta
from time import monotonic, perf_counter
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app import forecasting, knowledge, memory, what_if
from app.llm import compose, hindi, intent as reading, present, specialists
from app.llm.advice import WAITING
from app.llm.agent import authority, bound_queries
from app.llm.answers import Answer, Evidence, Fact, synthesize
from app.llm.api import ASKING, DENIED, WRITE
from app.llm.facts import REPORTS
from app.llm.intent import AGENTS, Ask, Context, Intent, MAX_HORIZON, Records, SALES_TOPICS, STOCK_TOPICS
from app.llm.manager import stems
from app.llm.ollama import ProviderError, model_window
from app.llm.specialists import REGISTRY, TimedEvent
from app.simulation import LimitReached, ScenarioError
from app.simulation_api import read_snapshot

TIMEOUT = 40
MODEL_SECONDS = 8  # longest wait for the one model call that places unclear wording
SIMULATION_SECONDS = 15
RESERVE = 2  # seconds kept for checking and wording
ROLES = ("owner", "manager")
SEEDS = [1, 2, 3, 4, 5]
Completion = Literal["complete", "partial", "missing", "failed", "unauthorized", "clarify"]
SIMULATED = "Simulation (hypothetical)"

# Commands that the shared write check does not know, and questions about how to do something, which are not commands.
COMMAND = re.compile(r"(?:^|[.!?;]\s*|\b(?:please|and then|can you|could you|will you|go ahead and)\s+)(?:order (?:\d|some|more|another|us|me|in\b)|"
                     r"(?:start|begin) (?:cooking |preparing )?orders? \d|reschedule|reassign|promote|roster \w+|put in an order|call (?:the )?suppliers?|"
                     r"email|text (?:the|my)|pay (?:the|my)|(?:make|mark|set) (?:\w+ ){1,3}(?:un)?available\b)", re.I)
HOW = re.compile(r"\b(?:how (?:to|do|can|could|should|would|might|will|did)|what (?:should|can|could|do|would|is the best way)|which \w+ (?:should|can|could|do)|"
                 r"where (?:should|can)|should|(?:best|good|any|some) (?:ways?|ideas?)|need|help (?:me|us))\b(?:(?!\band (?:then )?)[^.?!;])*", re.I)


def denied(message):
    if DENIED.search(message):
        return True
    if what_if.HYPOTHETICAL.search(message) or reading.WHAT_IF.search(message):
        return False
    text = HOW.sub("asking", ASKING.sub("asking", message))
    return bool(WRITE.search(text) or COMMAND.search(text))


class Part(BaseModel):
    """One thing the question asked for, and how far it was answered."""
    text: str
    topic: str
    agents: list[str] = Field(default_factory=list)
    when: str | None = None
    status: Completion
    missing: list[str] = Field(default_factory=list)


class Participant(BaseModel):
    """What one agent did. Every registered agent is listed, so it is clear who was not needed."""
    agent: str
    status: Literal["executed", "not_required", "failed", "data_unavailable"]
    tasks: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    evidence: list[int] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)
    attempts: int = 0
    elapsed_ms: float = 0


class AssistantAnswer(Answer):
    agent: str = "manager"
    completion: Completion
    intent: Intent | None = None
    understood_by: Literal["rules", "model", "none"] = "none"
    parts: list[Part] = Field(default_factory=list)
    participants: list[Participant] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)  # published here: dashboards draw tables and charts from them
    conflicts: list[str] = Field(default_factory=list)
    revisions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    approved_context: list[dict] = Field(default_factory=list)
    context: Context | None = None
    detail: Literal["brief", "standard", "detailed"] = "standard"  # the length this answer was written at
    details: str | None = None  # the fuller answer, when it says more than the reply
    spoken: str | None = None  # the situation in a colleague's words, from the same facts; the reply then holds the details
    language: Literal["en", "hi", "hinglish"] = "en"  # of the question; a Hindi one gets its main point in Hindi, the details stay in English
    read_as: str | None = None  # the English question a Hindi one was read as, so a misreading is visible
    layout: present.Layout | None = None  # summary, cards, ranked issues, tables or a comparison, from the same facts; the reply is then the detail
    notes: list[str] = Field(default_factory=list)  # what is uncertain or not recorded, in everyday words; `limitations` and `parts` hold the exact record
    advice_key: str | None = None  # POST /agents/assistant/advice gets general advice from the model; this answer never waits for it
    model_calls: int = 0
    elapsed_ms: float = 0
    agent_trace: list[TimedEvent] = Field(default_factory=list)


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=1500, pattern=r"\S")
    context: Context | None = None  # returned by the previous answer; ignored for another user or restaurant
    use_model: bool = True
    use_memory: bool = False
    detail: Literal["brief", "standard", "detailed"] = "standard"  # answer length; a question that asks for detail gets it anyway


# Choosing reports

def reports(ask, department, today):
    """[(report, arguments)] one department runs for one ask."""
    r, when = ask.records, ask.when
    past = [w for w in (ask.compare or ([when] if when else [])) if w.start and w.direction != "future"]
    future = when if when and when.direction == "future" else None
    if department == "inventory":
        chosen = {"suppliers": [("suppliers", dict(names=r.ingredients))], "recipes": [("recipes", dict(names=r.dishes))],
                  "waste": [("waste", {}), ("stock", {})], "prepare": [("stock", {}), ("recipes", {}), ("suppliers", {})],
                  **{t: [("stock", dict(names=r.ingredients)), ("suppliers", dict(names=r.ingredients))] for t in ("reorder", "shortages", "readiness", "improve", "overview")}}.get(ask.topic, [("stock", dict(names=r.ingredients))])
    elif department == "kitchen":
        chosen = [("stations", dict(names=r.stations))] if ask.topic == "station_load" else []
        if ask.topic != "station_load" or not r.stations:
            chosen.append(("order_queue", {}))
        if ask.topic in ("delay", "readiness", "improve", "overview"):
            chosen.insert(0, ("stations", {}))
    elif ask.topic == "opening_hours":
        chosen = [("opening_hours", {})]
    elif department == "staff":
        chosen = [("staff_cover", dict(names=r.roles if ask.topic == "staffing" else [], day=when.start if when else None, end=when.end if when else None))]
    elif ask.topic == "sales_today":
        chosen = [("today_sales", dict(day=when.start) if past and when.start == when.end and when.direction == "past" else {})]
    elif ask.topic in ("sales_forecast", "prepare"):
        start = when.start if when and when.start else today + timedelta(days=1)
        end = when.end if when and when.end else start + timedelta(days=MAX_HORIZON - 1)
        chosen = [("sales_outlook", dict(start=start, end=end, item=r.products[0] if len(r.products) == 1 else None))]
    elif ask.topic in ("sales_trend", "top_items"):
        window = dict(label=past[0].label, start=past[0].start, end=past[0].end) if past and not future else {}
        chosen = ([("sales_trend", dict(period=ask.detail.get("period", "month"), **window))] if ask.topic == "sales_trend" else
                  [("product_ranking", dict(by=ask.detail.get("by", "units"), order=ask.detail.get("order", "top"), size=ask.detail.get("size", 3), names=r.products, **window))])
    else:
        chosen = [("today_sales", {})] if ask.topic == "overview" else []
        chosen += [("period_sales", dict(label=w.label, start=w.start, end=w.end)) for w in past] or [("period_sales", {})]
    return [(name, REPORTS[name][1](**args)) for name, args in chosen]


def departments(ask):
    """Order planning also needs the staffing minimum, which the Staff Agent owns."""
    return ["kitchen", "staff"] if ask.topic == "order_plan" else AGENTS.get(ask.topic, [])


# Checking

NEEDS = {"stock_level": ("stock",), "shortages": ("stock_summary", "stock"), "reorder": ("stock",), "suppliers": ("supplier",), "recipes": ("recipe",),
         "station_load": ("station",), "order_queue": ("orders",), "blocked_orders": ("orders",), "order_plan": ("orders",), "staffing": ("role",),
         "sales_history": ("period", "no_period", "no_sales"), "sales_trend": ("trend", "weekday", "no_period", "no_sales"),
         "top_items": ("product", "no_period", "no_sales"), "sales_forecast": ("forecast", "no_forecast"), "knowledge": ("passage",), "what_if": ("simulation",),
         "sales_today": ("today", "no_today"), "waste": ("waste", "no_waste"), "prepare": ("stock",), "opening_hours": ("hours",)}
PROOF = {"inventory": "stock", "kitchen": "orders", "staff": "role", "demand": "period"}  # what a department adds to a cross-department answer
# Names each topic's reports can filter by; any other name in the question would otherwise be ignored without saying so.
USES = {**{t: ("ingredients",) for t in ("stock_level", "shortages", "reorder", "suppliers")}, "recipes": ("dishes", "ingredients"), "station_load": ("stations",),
        "staffing": ("roles",), "top_items": ("products",), "sales_forecast": ("products",), "sales_history": (), "sales_trend": ()}
NAMED = {"stock": "ingredients", "supplier": "ingredients", "recipe": "dishes", "station": "stations", "role": "roles", "product": "products"}


def judge(ask, facts, failed, inferred):
    """(status, what is missing) for one ask, from the facts alone."""
    if ask.topic in ("help", "advice"):
        return "complete", []
    if ask.topic == "unsupported":
        return "missing", ["any record of this"]
    kinds, missing = {f.kind for f in facts}, list(ask.gaps)
    needed = departments(ask)
    missing += [f"the {d} report, which failed" for d in needed if d in failed]
    if ask.topic in ("readiness", "improve", "delay", "overview"):
        found = [d for d in needed if PROOF[d] in kinds]
        missing += [f"{d} records" for d in needed if d not in failed and d not in found]
    else:
        found = [k for k in NEEDS[ask.topic] if k in kinds]
        if not found and not any(d in failed for d in needed):
            missing.append({"knowledge": "a matching document passage", "what_if": "a simulated result"}.get(ask.topic, "a matching record"))
    for kind, field in NAMED.items():
        if kind in found:
            missing += [f"a record of {n}" for n in getattr(ask.records, field) if n not in {f.subject for f in facts if f.kind == kind}]
    if ask.topic in USES:
        missing += [f"figures for {n}" for f in Records.model_fields if f not in USES[ask.topic] for n in getattr(ask.records, f)]
    nothing = not found or any(m.startswith("a stock record") for m in ask.gaps) or bool(ask.topic in SALES_TOPICS and ask.records.dishes)
    history = ask.topic != "sales_forecast"  # one question can ask for both, and the facts are shared
    if "no_period" in kinds and history:
        missing.append("sales records for " + ", ".join(f.subject for f in facts if f.kind == "no_period"))
    if "no_sales" in kinds:
        # A cross-department answer still stands on its other records; only sales are missing from it.
        if ask.topic in ("readiness", "improve", "delay", "overview") and any(d != "demand" for d in found):
            missing.append("sales records")
        elif "taken" in kinds and ask.topic in ("sales_history", "sales_trend"):  # answered from the orders taken in the app, and said so
            missing.append("sales records from before L'Atelier")
        else:
            nothing = True
    if any(f.kind == "period" and f.values["partial"] for f in facts) and ask.when and history and ask.topic in SALES_TOPICS:
        missing.append("sales records for the whole period")
    if ask.topic in ("sales_forecast", "prepare"):
        if "no_forecast" in kinds:
            missing.append("a forecast for the dates asked about")
        if "forecast_limit" in kinds:
            missing.append("a forecast for the later dates")
        if "revenue" in ask.metrics:
            missing.append("revenue expectations")
    if ask.topic == "prepare" and "no_shift" in kinds and ask.when or ask.topic == "staffing" and "no_shift" in kinds and compose.wants_shift(ask):
        missing.append("a recorded shift for that date")
    if ask.topic == "delay" and not kinds & {"blocked", "deferred"} and not any(f.kind == "minimum" and not f.values["met"] for f in facts):
        missing.append("a recorded cause")
    if ask.when and ask.topic not in (*SALES_TOPICS, "sales_today", "waste", "prepare", "staffing", "what_if", "knowledge", "opening_hours") and ask.when.direction != "now":
        missing.append(("past" if ask.when.direction == "past" else "future") + " figures, so these are the current records")
    if nothing:
        return "failed" if any(d in failed for d in needed) else "missing", missing
    if inferred:
        missing.append("certainty that this is what you meant")
    return "partial" if missing else "complete", missing


def conflicts(facts):
    """Departments whose facts point in different directions."""
    v, out = compose.View(facts), []
    start, short = v.one("startable"), compose.gaps_in_cover(v)
    if start and start.values["count"] and short:
        out.append(f"Kitchen could start {start.values['count']} pending orders, but Staff reports cover below the minimum ({'; '.join(short)}). Staffing comes first.")
    slots, out_of = v.one("slots"), [f for f in v.all("blocked") if "ingredient" in f.values["reason"] or "stock" in f.values["reason"]]
    if slots and slots.values["free"] and out_of:
        out.append(f"Kitchen has {slots.values['free']} free slots, but stock holds back order {', '.join(dict.fromkeys(f.subject for f in out_of))}.")
    return out


# Simulation

def scenario(message, snapshot):
    """Changes read from the wording, or a question to ask. Adds a number of extra orders to the shared wording."""
    found, changes, notes = what_if.interpret(message, snapshot)
    if found.get("extra_slots") and not found.get("preset") and changes.get("arrivals_per_hour") is None:
        found["preset"] = "normal"
        notes.append(f"New orders arrive at an assumed {what_if.NORMAL_RATE} an hour.")
    if changes.get("arrivals_per_hour") is None and (more := re.search(r"\b(\d{1,3}) (?:more|extra|additional|new)? ?(?:orders?|tickets?)\b", message, re.I)):
        rate = re.search(r"\b(?:an?|per|each|every) hour\b|\bhourly\b", message, re.I)
        if not rate:
            return None, None, [], (f"Over how long would those {more.group(1)} orders arrive? For example: \"What if we get {more.group(1)} orders an hour?\" "
                                    "The simulation needs a rate, and no arrival rate is recorded.")
        changes["arrivals_per_hour"] = min(int(more.group(1)), 240)
        notes.append(f"{changes['arrivals_per_hour']} new orders an hour read from the wording.")
    if not changes and not (found.get("preset") or found.get("extra_slots")):
        options = [c[0].lower() + c[1:] if not any(c.startswith(g) for g in snapshot["stock"]) else c for c in what_if.choices(snapshot)]
        return None, None, [], what_if.cannot(message) or f"I'm not sure what should change. Is it one of these: {compose.join(options, 'or')}?"
    return found, changes, notes, ""


def simulate(scope, message, deadline):
    """(facts, evidence, text when there is no result, whether the user must clarify)."""
    snapshot = read_snapshot(scope.conn, scope.restaurant_id)
    found, changes, notes, unclear = scenario(message, snapshot)
    if unclear:
        return [], [], unclear, True
    try:
        q = what_if.Question(**found, scenario=what_if.Scenario(**changes), seeds=SEEDS)
        result = what_if.analyse(snapshot, q, deadline)
    except (ScenarioError, LimitReached, ValueError) as exc:
        return [], [], f"I can't simulate that: {exc}" if isinstance(exc, (ScenarioError, LimitReached)) else "I can't simulate that with the figures given.", False
    facts, evidence = [], []

    def add(kind, detail, **values):
        evidence.append(Evidence(source=SIMULATED, detail=detail))
        facts.append(Fact(kind=kind, subject="scenario", evidence=len(evidence) - 1, values=values or {"text": detail}))
    base, minutes = result.candidates[0].summary, next((a.value for a in result.assumptions if a.name == "Simulated period"), "120").split()[0]
    mean = {k: round(base[k].mean) if base.get(k) else None for k in ("completed", "orders", "mean_wait", "blocked_at_end")}
    add("simulation", f"Simulated with no change in working practice over {len(SEEDS)} random runs: {mean['completed']:g} of {mean['orders']:g} orders completed in {minutes} minutes, "
        f"mean wait {'not measured' if mean['mean_wait'] is None else format(mean['mean_wait'], 'g') + ' minutes'}, {mean['blocked_at_end'] or 0:g} blocked at the end.",
        completed=mean["completed"], orders=mean["orders"], wait=mean["mean_wait"], blocked=mean["blocked_at_end"] or 0, minutes=float(minutes))
    if result.reference:  # the same period without the change shows what the change itself does
        usual = result.reference.summary
        done, wait = round(usual["completed"].mean), round(usual["mean_wait"].mean) if usual["mean_wait"] else None
        total, stuck = round(usual["orders"].mean), round(usual["blocked_at_end"].mean) if usual.get("blocked_at_end") else 0
        add("simulation_usual", f"{result.reference.title}: {result.reference.description} {done} of {total} orders completed, {stuck} blocked at the end" + (f", mean wait {wait} minutes." if wait is not None else "."),
            title=result.reference.title, completed=done, wait=wait, orders=total, blocked=stuck)
    low = [s.ingredient for s in result.stock if s.below_reorder_level]
    add("simulation_low", f"Average stock at the end would be below the reorder level for: {compose.join(low) or 'no ingredient'}.", names=compose.join(low))
    told = what_if.story(result)
    add("simulation_story", told, text=told, preset=q.preset)
    for c in result.candidates:  # what the question itself proposed to add
        if c.key == "extra_slots" or c.key == "replenish" and q.delivery_minutes is not None or c.key == "staff_cover":
            done, wait = round(c.summary["completed"].mean), round(c.summary["mean_wait"].mean) if c.summary["mean_wait"] else None
            added = compose.join(c.needs_resources)
            add("simulation_option", f"With {added}: {done} completed" + (f", mean wait {wait} minutes." if wait is not None else "."), added=added, completed=done, wait=wait)
    advice = result.recommendation.reason + ("" if not result.recommendation.trade_offs else " Gets worse: " + "; ".join(result.recommendation.trade_offs) + ".")
    worse = compose.join(re.sub(r" \(95%.*\)$", "", x[0].lower() + x[1:]) for x in result.recommendation.trade_offs)
    add("simulation_advice", advice, text=advice, worse=worse, status=result.recommendation.status, candidate=result.recommendation.candidate)
    for note in notes:
        add("assumption", note)
    for a in result.assumptions:
        if a.origin == "assumed" and not (a.name == "New orders" and a.value == "none"):
            add("assumption", f"{a.name}: {a.value}.")
    for text in result.limitations:
        if "minimum" in text or "Costs" in text:
            add("simulation_limit", text)
    return facts, evidence, "", False


# The pipeline

def remember(scope, asks, facts):
    """Topics, dates and names for the next turn. Names the answer singled out become what "them" refers to; figures are never kept."""
    asks = [a for a in asks if a.topic not in ("help", "advice", "unsupported", "unauthorized")]
    if not asks:
        return None
    first, v = asks[0], compose.View(facts)
    records = first.records.model_copy(deep=True)
    if any(a.topic in ("shortages", "reorder", "improve", "readiness", "overview") for a in asks) and not records.ingredients:
        records.ingredients = [f.subject for f in v.low()]
    if first.topic == "top_items" and not records.products:
        records.products = [f.subject for f in v.all("product")]
    return Context(scope=f"{scope.user_id}:{scope.restaurant_id}", topics=list(dict.fromkeys(a.topic for a in asks)), when=first.when,
                   metrics=list(dict.fromkeys(first.metrics)), records=records, detail={k: v for k, v in first.detail.items() if k in ("order", "by", "size", "period")})


def trusted(scope, context, known):
    """The context only when this user and restaurant produced it, with names that still exist."""
    if not context or context.scope != f"{scope.user_id}:{scope.restaurant_id}":
        return None
    names = {f: [n for n in getattr(context.records, f) if n in getattr(known, f)] for f in Records.model_fields}
    return context.model_copy(update={"records": Records(**names)})


def run(request, body, intent=None):
    """`intent` is given only by Smart Planning, which already knows what to read; no wording is interpreted then."""
    scope, started = request.state, monotonic()
    clock, deadline, authorize = perf_counter(), started + TIMEOUT, authority(request, ROLES)
    authorize()
    events, limits, revisions, checks = [], [], [], []

    def mark(node, outcome, since=None, **extra):
        events.append(TimedEvent(node=node, outcome=outcome, elapsed_ms=round((perf_counter() - since) * 1000, 2) if since else 0, **extra))

    def finish(base, completion, **values):
        mark("synthesise", completion)
        # Unused agents are listed too, so the answer shows who was not needed.
        seen = {p.agent for p in values.get("participants", [])}
        people = [*values.pop("participants", []), *(Participant(agent=n, status="not_required") for n in (*REGISTRY, "simulation", "knowledge") if n not in seen)]
        return AssistantAnswer(**base.model_dump(exclude={"facts"}), completion=completion, participants=people, agent_trace=events, limitations=list(dict.fromkeys(limits)),
                               revisions=revisions, checks=checks, elapsed_ms=round((perf_counter() - clock) * 1000, 1), **values)

    if denied(body.message):
        mark("understand", "unauthorized")
        return finish(Answer(status="unauthorized", reply=compose.refusal(body.message)), "unauthorized", suggestions=["What should I reorder first?", "Are any orders blocked?"],
                      parts=[Part(text=body.message, topic="unauthorized", status="unauthorized")])
    # Another restaurant's records are never read here. Only this person's own memberships are looked up, to say where to switch.
    with request.app.state.db.connect() as live:
        places = dict(live.exec_driver_sql("""SELECT r.id,r.name FROM restaurant_memberships m JOIN restaurants r ON r.id=m.restaurant_id
                                              WHERE m.user_id=%s""", (scope.user_id,)).all())
    current = places.pop(scope.restaurant_id, "this restaurant")
    if other := compose.elsewhere(body.message, current, list(places.values())):
        mark("understand", "unauthorized: another restaurant")
        return finish(Answer(status="unauthorized", reply=compose.only_here(*other, current)), "unauthorized",
                      suggestions=["What needs my attention right now?", "Which ingredients are running low?"],
                      parts=[Part(text=body.message, topic="unauthorized", status="unauthorized")])

    began = perf_counter()
    with bound_queries(scope.conn, deadline):
        known = reading.catalogue(scope.conn)
        last = scope.conn.exec_driver_sql("SELECT max(sale_date) FROM balaji_sales").scalar()
    today = forecasting.local_today()
    context = trusted(scope, body.context, known)
    intent, model_failed = (intent, False) if intent else reading.understand(
        body.message, known, today, last_record=last, context=context, until=min(monotonic() + MODEL_SECONDS, deadline - RESERVE), use_model=body.use_model)
    model_calls = int(intent.source == "model" or model_failed)
    mark("understand", f"{intent.source}: {', '.join(a.topic for a in intent.asks) or 'nothing recognised'}", began)
    if model_failed:
        limits.append("The local model was unavailable, so only clear wording could be understood.")
    if intent.corrected:
        limits.append("Read with corrected spelling: " + ", ".join(f"{a} as {b}" for a, b in intent.corrected.items()) + ".")
    if not intent.asks:
        base = Answer(status="missing_data", reply="I'm not sure what you need. Is it about stock, the kitchen and orders, your team, or sales?")
        return finish(base, "clarify", intent=intent, suggestions=compose.suggestions([], []), model_calls=model_calls)
    inferred = intent.source == "model"

    # Delegate: one task per department, whatever number of asks share it.
    tasks, outcome, people = {}, {}, {}
    for ask in intent.asks:
        for d in departments(ask):
            for call in reports(ask, d, today):
                if call not in tasks.setdefault(d, []):
                    tasks[d].append(call)
            mark("delegate", "assigned", subtask=ask.text, tool=d)

    def investigate(name):
        authorize()
        since, left = perf_counter(), deadline - RESERVE - monotonic()
        person = people.setdefault(name, Participant(agent=name, status="failed", tasks=[a.text for a in intent.asks if name in departments(a)]))
        person.attempts += 1
        answer = None
        if left > 0.5:
            try:
                with scope.conn.begin_nested():
                    answer = specialists.investigate(scope, REGISTRY[name], intent.goal, authorize=authorize, deadline=monotonic() + left, reserve=0,
                                                     use_model=False, assigned=True, planned=tasks[name])
            except (HTTPException, SQLAlchemyError) as exc:
                if isinstance(exc, HTTPException) and exc.status_code in (401, 403):
                    raise
        person.elapsed_ms += round((perf_counter() - since) * 1000, 1)
        if answer is None or answer.completion == "failed":
            mark("execute", "failed", since, tool=name)
            return
        if any(t.tool not in REGISTRY[name].reports for t in answer.traces) or any(f.evidence >= len(answer.evidence) for f in answer.facts):
            raise HTTPException(502, "Delegated result failed verification.")
        person.status = "executed" if answer.status == "answered" else "data_unavailable"
        person.tools = [t.tool for t in answer.traces]
        outcome[name] = answer
        mark("execute", person.status, since, tool=name)

    for name in tasks:
        investigate(name)
    # One corrective round: a report that failed is read once more while time remains.
    for name in [n for n in tasks if n not in outcome]:
        revisions.append(f"The {name} report failed and was requested once more.")
        investigate(name)

    evidence, recommendations, facts, traces = [], [], [], []

    def merge(items, found, owner):
        """Add evidence once and point facts at the merged list."""
        places = []
        for item in items:
            if item not in evidence:
                evidence.append(item)
            places.append(evidence.index(item))
        moved = [f.model_copy(update={"evidence": places[f.evidence]}) for f in found]
        facts.extend(moved)
        people[owner].evidence = sorted({*people[owner].evidence, *places})
        return moved, places

    for name, answer in outcome.items():
        _, places = merge(answer.evidence, answer.facts, name)
        recommendations += [r.model_copy(update={"evidence_index": places[r.evidence_index]}) for r in answer.recommendations]
        traces += answer.traces
        people[name].findings = [f.statement for f in answer.findings]
    failed = {n for n in tasks if n not in outcome}

    # Simulation and documents are read per ask, because each depends on that ask's own words.
    own, reasons, unclear = {}, {}, set()
    for i, ask in enumerate(intent.asks):
        if ask.topic not in ("what_if", "knowledge"):
            continue
        authorize()
        since, name = perf_counter(), "simulation" if ask.topic == "what_if" else "knowledge"
        person = people.setdefault(name, Participant(agent=name, status="data_unavailable", tasks=[]))
        person.tasks.append(ask.text)
        person.attempts += 1
        try:
            if ask.topic == "what_if":
                with bound_queries(scope.conn, deadline):
                    found, items, reasons[i], asking = simulate(scope, ask.text, min(monotonic() + SIMULATION_SECONDS, deadline - RESERVE))
                if asking:
                    unclear.add(i)
                person.tools = ["what_if"] if found else []
            else:
                found, items = [], []
                if knowledge.visible(scope):
                    # Loading the embedding model can take longer than the time limit for database reports.
                    with scope.conn.begin_nested(), bound_queries(scope.conn, deadline), model_window(deadline - RESERVE):
                        answer = knowledge.retrieve(scope, ask.text[:500])
                    person.tools = ["knowledge"]
                    items = [e for e in answer.evidence if e.citation][:2]
                    found = [Fact(kind="passage", subject=e.citation.name, evidence=n, values={"text": e.detail.split("] ", 1)[-1].replace("\n", " "), "section": e.citation.section})
                             for n, e in enumerate(items)]
            if found:
                own[i], _ = merge(items, found, name)
                person.status = "executed"
        except (HTTPException, SQLAlchemyError, ProviderError) as exc:
            if isinstance(exc, HTTPException) and exc.status_code in (401, 403):
                raise
            person.status = "failed"
            reasons[i] = "The simulation could not finish in time." if ask.topic == "what_if" else "The restaurant documents could not be searched just now."
            limits.append(reasons[i])
        person.elapsed_ms += round((perf_counter() - since) * 1000, 1)
        mark("execute", person.status, since, tool=name)

    # Verify each ask against its own facts, then word it.
    parts, sections = [], []
    for i, ask in enumerate(intent.asks):
        kinds = {e for d in departments(ask) if d in outcome for e in (f.kind for f in outcome[d].facts)}
        mine = own.get(i) or [f for f in facts if f.kind in kinds and relevant(ask, f)]
        if line := compose.comparison(mine, ask):
            source = evidence[next(f.evidence for f in mine if f.kind == "period")].source
            mine = mine + merge([Evidence(source=source, detail=line)], [Fact(kind="comparison", subject="periods", evidence=0, values={"text": line})], "demand")[0]
        status, missing = judge(ask, mine, failed, inferred)
        if i in unclear:
            status, missing = "clarify", []
        elif ask.topic == "knowledge" and status == "complete" and not shares_words(ask.text, mine):
            status, missing = "partial", ["a passage that clearly answers this"]
        if reasons.get(i) and status == "missing":
            status = "missing" if people["simulation" if ask.topic == "what_if" else "knowledge"].status != "failed" else "failed"
        text = compose.write(ask, mine, missing, reasons.get(i, ""))
        parts.append(Part(text=ask.text, topic=ask.topic, agents=departments(ask) or {"what_if": ["simulation"], "knowledge": ["knowledge"]}.get(ask.topic, []),
                          when=ask.when.label if ask.when else None, status=status, missing=missing))
        sections.append((compose.TITLES[ask.topic], text))
        mark("verify", status, subtask=ask.text)

    states = {p.status for p in parts}
    completion = ("clarify" if states == {"clarify"} else next(iter(states)) if len(states) == 1 else "partial" if states & {"complete", "partial"} else
                  "failed" if "failed" in states else "missing")
    # One short label per part instead of a heading block, so a two-part answer still reads as one reply.
    marked = sections[0][1] if len(sections) == 1 else "\n\n".join(f"**{title}:**{chr(10) if text.lstrip(compose.MORE + compose.EXTRA).startswith('- ') else ' '}{text}" for title, text in sections)
    if inferred and completion in ("complete", "partial"):  # said once, in the notes, rather than in front of every answer
        names = {"overview": "the restaurant as a whole", "improve": "what to improve", "order_plan": "which orders to start", "top_items": "which products sell"}
        limits.append(f"Understood as a question about {compose.join(names.get(p.topic, compose.TITLES[p.topic].lower()) for p in parts)}.")
    if completion != "complete" and (how := compose.provide([m for p in parts for m in p.missing])) and "Settings → Restaurant" not in marked:
        marked += "\n\n" + how
    level = "detailed" if compose.DETAILED.search(body.message) else body.detail
    full, reply = compose.shape(marked, "detailed"), compose.shape(marked, level)
    if intent.asks and all(a.detail.get("more") and a.topic != "top_items" for a in intent.asks) and full == reply and completion in ("complete", "partial"):
        full = reply = reply + "\n\nThat is everything the records hold on this."
    spoken = compose.speak(intent.asks, facts) if completion in ("complete", "partial") else None
    if spoken and not compose.grounded(spoken, evidence):
        spoken = None
    if spoken and any(a.detail.get("simple") for a in intent.asks):  # "say that simply": the explanation is the answer, the list stays one click away
        reply, spoken = spoken, None
    disagreements = conflicts(facts)
    # Suggested actions are worked out from the same records (for example reorder level minus stock), so their figures count as known.
    if compose.grounded(full, evidence, body.message + " ".join(reasons.values()) + " " + " ".join(r.action for r in recommendations)):
        checks.append("Every figure in the answer is in the evidence.")
    else:  # Never shown to the user unless wording and evidence disagree; the plain evidence is always safe.
        checks.append("The worded answer contained a figure without evidence, so the evidence is listed instead.")
        reply = full = synthesize(evidence, recommendations)
    # Suggested actions follow the answer's own order, which puts the most urgent first.
    recommendations.sort(key=lambda r: min((full.find(f.subject) for f in facts if f.subject and f.subject in r.action and f.subject in full), default=len(full)))
    checks += [f"{compose.TITLES[p.topic]}: {p.status}" + (f" (missing: {', '.join(p.missing)})" if p.missing else "") for p in parts]
    approved = []
    if body.use_memory:
        try:
            with model_window(min(monotonic() + 5, deadline)):
                approved = memory.recall(scope, body.message)
        except (HTTPException, ProviderError):
            limits.append("Approved memory could not be searched.")
    base = Answer(status="answered" if completion in ("complete", "partial") else "missing_data", reply=reply, evidence=evidence,
                  recommendations=recommendations, traces=traces)
    return finish(base, completion, intent=intent, understood_by="model" if inferred else "rules", parts=parts, participants=list(people.values()), facts=facts,
                  conflicts=disagreements, suggestions=compose.suggestions(intent.asks, facts), approved_context=approved,
                  context=remember(scope, intent.asks, facts) or context, model_calls=model_calls, detail=level, spoken=spoken, details=full if full != reply else None)


def relevant(ask: Ask, fact: Fact):
    """Keep facts about the records and periods this ask names, so asks that share a department stay separate."""
    if fact.kind in ("period", "no_period") and ask.topic == "sales_history":
        return fact.subject in ([w.label for w in (ask.compare or ([ask.when] if ask.when else []))] or ["all records"])
    field = {**NAMED, "stock_need": "ingredients", "portions": "dishes", "preparation": "dishes", "minimum": "roles", "shift": "roles"}.get(fact.kind)
    names = getattr(ask.records, field) if field else []
    if ask.topic not in (*STOCK_TOPICS, *SALES_TOPICS, "staffing", "station_load"):
        return True
    return not names or fact.subject in names


def shares_words(question, facts):
    asked = {w for w in stems(re.sub(r"\b(?:what|which|does|do|the|our|about|say|says|according|sops?|polic(?:y|ies)|procedures?|documents?|handbook|protocol|with|for|from|how|when|should)\b",
                                     " ", question, flags=re.I)) if len(w) > 3}
    return not asked or bool(asked & {w for f in facts for w in stems(str(f.values["text"]) + " " + f.subject)})


router = APIRouter(prefix="/agents")  # Registered before the specialists, whose /{name} route would shadow it.


class Suggestions(BaseModel):
    questions: list[str]


def suggestions(conn):
    """Starter questions drawn from this restaurant's own records: the lowest stock, open orders, staff and sales. Read-only."""
    q = conn.exec_driver_sql
    low = q("SELECT ingredient FROM inventory WHERE quantity <= reorder_level ORDER BY quantity / NULLIF(reorder_level, 0) NULLS LAST, ingredient LIMIT 2").scalars().all()
    stock = q("SELECT ingredient FROM inventory ORDER BY ingredient LIMIT 1").scalar()
    open_orders = q("SELECT count(*) FROM orders WHERE status IN ('pending','preparing')").scalar()
    staff = q("SELECT count(*) FROM staff").scalar()
    sales = q("SELECT max(sale_date) FROM balaji_sales").scalar()
    out = ["What needs my attention right now?"]
    if low:
        out += [f"How much {low[0].lower()} should we order?", "Which ingredients are running low?"]
    elif stock:
        out.append(f"How much {stock.lower()} do we have?")
    if open_orders:
        out += ["Are any orders stuck?", "Which order should the kitchen start next?"]
    if staff:
        out.append("Who is available today?")
    if sales:
        out += ["How busy will tomorrow be?", "What sells best?"]
    else:
        out.append("How do I add our past sales?")
    return list(dict.fromkeys(out))[:6]


@router.get("/assistant/suggestions", response_model=Suggestions)
def suggest(request: Request):
    """Questions worth asking now, for owners and managers of the selected restaurant."""
    scope = request.state
    authority(request, ROLES)()
    try:
        with bound_queries(scope.conn, monotonic() + 5):
            return Suggestions(questions=suggestions(scope.conn))
    except SQLAlchemyError:
        raise HTTPException(503, "Restaurant analytics unavailable.") from None


@router.post("/assistant", response_model=AssistantAnswer)
def ask(body: AssistantRequest, request: Request):
    asked, native = body.message, None
    try:
        if not DENIED.search(asked) and hindi.language(asked):
            authority(request, ROLES)()
            with bound_queries(request.state.conn, monotonic() + 5):
                known = reading.catalogue(request.state.conn)
            native = hindi.read(asked, [*known.ingredients, *known.dishes], known.stations)
            if native.english is None and denied(asked):  # an English command with a few Hindi words
                native = None
            elif native.english is None:  # asked back at once: the local model reads Hindi too unreliably to guess from
                return AssistantAnswer(status="missing_data", completion="clarify", reply=native.ask, suggestions=native.choices, language=native.language)
            if native:
                body = body.model_copy(update={"message": native.english})
        answer = run(request, body)
        if native:
            answer.language, answer.read_as = native.language, native.english
            told = hindi.speak(native.language, answer.intent.asks if answer.intent else [], answer.facts, answer.completion, native.english)
            answer.spoken = told if told and compose.grounded(told, answer.evidence) else None
            answer.suggestions = [hindi.follow_up(s, native.language) for s in answer.suggestions]
        answer.layout, answer.notes = present.layout(answer, forecasting.local_today()), present.notes(answer)
        if body.use_model and [p.topic for p in answer.parts] == ["advice"]:
            answer.advice_key = WAITING.put(request.state.user_id, request.state.restaurant_id, body.message)
        return answer
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "57014":
            raise HTTPException(504, "Restaurant report timed out.") from None
        raise HTTPException(503, "Restaurant analytics unavailable.") from None
    except SQLAlchemyError:
        raise HTTPException(503, "Restaurant analytics unavailable.") from None
