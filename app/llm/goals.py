"""Smart Planning by business goal (Phase 10B.0). Turns the Manager's checked facts into one plan a person can act on.

A goal chooses which departments are read; the assistant pipeline reads, checks and cites them as for any question. Everything below is a
fixed rule over those facts: an action is listed only when a fact calls for it, and a benefit only when the records or a simulation support it.
Nothing is ordered, started, bought or rostered here.
"""
import re
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from app import forecasting
from app.llm import assistant, compose
from app.llm import intent as reading
from app.llm.answers import Evidence
from app.llm.compose import View, count, day, have, join, num
from app.llm.intent import Ask, Intent, When
from app.llm.specialists import TimedEvent

Key = Literal["tonight", "tomorrow", "delays", "low_stock", "weekend", "staff", "business", "waste"]
# key: (title, the question it answers, topics read, whether the order of work belongs to it)
GOALS = {
    "tonight": ("Prepare for tonight's service", "Can we open tonight, and what has to be fixed first?", ("readiness", "suppliers"), True),
    "tomorrow": ("Plan tomorrow's preparation", "What should be bought and prepared for tomorrow?", ("prepare", "suppliers"), False),
    "delays": ("Reduce kitchen delays", "What is holding orders up, and what clears it?", ("delay",), True),
    "low_stock": ("Manage low stock", "What should be reordered first, and from whom?", ("reorder", "blocked_orders"), False),
    "weekend": ("Prepare for a busy weekend", "Can the kitchen cope with a rush, and what would run out?", ("prepare", "suppliers", "what_if"), False),
    "staff": ("Handle staff shortages", "Who is available, and is it enough?", ("staffing", "order_queue"), False),
    "business": ("Review business performance", "How have sales developed, and what sells best?", ("sales_today", "sales_trend", "top_items"), False),
    "waste": ("Reduce waste", "What is thrown away, and what should be used first?", ("waste", "reorder"), False),
}
# Free wording, most specific first.
RULES = [(key, re.compile(pattern, re.I)) for key, pattern in (
    ("waste", r"\b(?:wast\w*|spoil\w*|throw\w* (?:away|out)|leftovers?)\b"),
    ("staff", r"\b(?:staff\w*|shifts?|rota|roster\w*|short[- ]?handed|chefs?|cooks?|waiters?|team|cover|sick)\b"),
    ("weekend", r"\b(?:weekend|festival|party|big (?:day|night|event)|rush|busy|saturday|sunday)\b"),
    ("delays", r"\b(?:delay\w*|late|slow\w*|wait\w*|backlog|queue|stuck|faster|pil(?:e|ing) up|open orders|clear the)\b"),
    ("low_stock", r"\b(?:stock|ingredients?|reorder|re-order|buy|purchas\w*|suppl\w*|inventory|run(?:ning)? (?:out|low)|shopping)\b"),
    ("business", r"\b(?:sales|revenue|business|performance|sells?|best.?sell\w*|earn\w*|trend\w*|grow\w*)\b"),
    ("tomorrow", r"\b(?:tomorrow|next day|prep(?:are|aration)? (?:list|plan))\b"),
    ("tonight", r"\b(?:tonight|today|service|dinner|lunch|evening|open(?:ing)?|ready)\b"))]
FROM_TOPIC = {"shortages": "low_stock", "stock_level": "low_stock", "reorder": "low_stock", "suppliers": "low_stock", "recipes": "low_stock", "station_load": "delays", "order_queue": "delays",
              "blocked_orders": "delays", "order_plan": "delays", "delay": "delays", "staffing": "staff", "readiness": "tonight", "improve": "tonight", "overview": "tonight", "prepare": "tomorrow",
              "waste": "waste", "sales_today": "business", "sales_history": "business", "sales_trend": "business", "top_items": "business", "sales_forecast": "tomorrow"}
WORK = ("tonight", "delays", "low_stock")  # goals about the orders that are open now
OWN = "You decide and do this yourself; nothing is carried out for you."


class GoalCard(BaseModel):
    key: Key
    title: str
    question: str


class Concern(BaseModel):
    text: str
    urgent: bool  # it stops an order or breaks a minimum the restaurant set


class Step(BaseModel):
    action: str
    why: str
    benefit: str | None = None  # only what the records or a simulation support
    approval: str = OWN
    page: str | None = None  # route of the page where a person does it
    priority: Literal["now", "today", "later"] = "today"  # now: it stops an order or breaks a minimum; later: it improves the records
    who: Literal["Manager", "Kitchen"] = "Manager"  # whose work it usually is; L'Atelier assigns nothing


class GoalPlan(BaseModel):
    status: Literal["planned", "clarify", "unauthorized"]
    goal: Key | None = None
    title: str = ""
    reply: str
    situation: list[str] = Field(default_factory=list)
    concerns: list[Concern] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)
    unknown: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    orders: bool = False  # the order of work belongs to this goal; /agents/collaborate plans it
    departments: list[str] = Field(default_factory=list)
    choices: list[GoalCard] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    agent_trace: list[TimedEvent] = Field(default_factory=list)


class GoalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: Key | None = None
    message: str | None = Field(default=None, min_length=1, max_length=1500, pattern=r"\S")


def cards():
    return [GoalCard(key=k, title=g[0], question=g[1]) for k, g in GOALS.items()]


def goal_of(message, topics=()):
    """The goal a sentence describes: a rule first, then what the assistant would read it as."""
    return next((k for k, p in RULES if p.search(message)), None) or next((FROM_TOPIC[t] for t in topics if t in FROM_TOPIC), None)


def period(key, today):
    if key == "tomorrow":
        return When(label="tomorrow", direction="future", start=today + timedelta(days=1), end=today + timedelta(days=1))
    if key == "weekend":
        return reading.times("the weekend", today)[0]
    return When(label="today", direction="now", start=today, end=today) if key in ("tonight", "staff") else None


def asks(key, today):
    when, out = period(key, today), []
    for topic in GOALS[key][2]:
        text = {"what_if": "What if we have a rush?", "staffing": "do we have enough staff"}.get(topic, GOALS[key][1])
        detail = {"sales_trend": {"period": "month"}, "top_items": {"order": "top", "by": "units", "size": 3}}.get(topic, {})
        out.append(Ask(text=text, topic=topic, when=when if topic in ("readiness", "prepare", "staffing") else None, detail=detail))
    return out


def forgotten(key, v):
    """A waiting order that is a day old or more was probably never closed. Plans about work and stock ask for a check first."""
    f = v.one("oldest")
    return f if f and f.values["minutes"] >= 1440 and key not in ("waste", "business", "staff") else None


def situation(key, v):
    out = []
    if t := v.one("today"):
        out.append(f"Today you have taken {compose.taken(t)}")
    elif v.one("no_today"):
        out.append("No orders have been taken today.")
    if (t := v.one("taken")) and t.values["orders"]:
        out.append(compose.no_sales(v))
    if v.one("orders"):
        out.append(compose.pending(v) + (" " + compose.longest(v) if v.one("oldest") and not forgotten(key, v) else ""))
    if (slots := v.one("slots")) and key != "tomorrow":
        out.append(f"{num(slots.values['free'])} of {num(slots.values['total'])} kitchen slots are free.")
    if total := v.one("stock_summary"):
        out.append(f"{num(total.values['short'])} of {num(total.values['total'])} ingredients are below their reorder level.")
    if roles := v.all("role"):
        out.append(join(f"{num(f.values['available'])} of {count(f.values['total'], f.subject)}" for f in roles) + " are marked available now.")
    if shifts := v.all("shift"):
        out.append(compose.rostered(shifts))
    if rows := v.all("forecast"):
        out.append("Expected demand, from past sales: " + join(f"about {num(f.values['units'])} units on {day(f.subject)}" for f in rows) + ".")
    if trend := v.all("trend"):
        last = trend[-1]
        out.append(f"The latest month with sales records, {compose.month(last.subject)}, had {compose.totals(last)}{' so far' if last.values['partial'] else ''}.")
    if items := v.all("product"):
        out.append("Best sellers on record: " + join(f"{f.subject} ({num(f.values['share'])}% of units)" for f in items) + ".")
    for f in v.all("waste"):
        out.append(f"{num(f.values['quantity'])} {f.values['unit']} of {f.subject} was recorded as thrown away in the last {num(f.values['days'])} days.")
    return out


def concerns(key, v):
    out = []
    if key != "business":
        for f in v.low() if key not in ("waste", "staff") else []:
            stops = not f.values["quantity"] or v.lacking(f.subject)
            out.append(Concern(text=compose.low_line(f, v), urgent=stops))
        out += [Concern(text=x, urgent=True) for x in compose.waiting(v) if key in WORK]
        out += [Concern(text=f"**Team**: {x}.", urgent=True) for x in compose.gaps_in_cover(v)]
        held = {f.values["resource"] for f in v.all("blocked")}
        out += [Concern(text=f"**{f.subject}** is full.", urgent=False) for f in v.all("station") if not f.values["free"] and f.subject not in held]
        out += [Concern(text=f"No {f.subject} is marked available.", urgent=False) for f in v.all("role") if not f.values["available"] and not v.all("minimum", [f.subject])]
    if (rush := v.one("simulation")) and rush.values["orders"]:
        p = rush.values
        out.append(Concern(text=f"**In a simulated rush**, about {num(p['completed'])} of {num(p['orders'])} orders would be finished in {num(p['minutes'] / 60)} hours.", urgent=p["completed"] < .75 * p["orders"]))
    if (c := v.one("trend_change")) and c.values["change"] < 0:
        out.append(Concern(text=f"Revenue in {compose.month(c.subject)} was {num(abs(c.values['change']))}% lower than the month before.", urgent=False))
    return sorted(out, key=lambda c: not c.urgent)


def steps(key, v):
    """Actions in the order a person should do them."""
    out, supplier = [], lambda name: v.one("supplier", [name])
    if key != "business":
        if old := forgotten(key, v):
            out.append(Step(action=f"Check whether order {old.subject} is still needed, and cancel it if it is not.", why=f"It has been open for {old.values['long']}, since {old.values['since']}.",
                            benefit="An order nobody closed keeps its place in every plan and in the amounts to buy.", page="orders", priority="now"))
        if key in ("staff", "tonight", "delays", "tomorrow", "weekend"):
            for f in v.all("minimum"):
                if not f.values["met"]:
                    need = f.values["minimum"] - f.values["available"]
                    out.append(Step(action=f"Find cover for {count(need, f.subject)}.", why=f"{num(f.values['available'])} available, and the minimum you set is {num(f.values['minimum'])}.",
                                    benefit="Meets the staffing minimum you set.", page="staff", priority="now"))
        for f in v.buy() if key not in ("waste", "staff") else []:
            s = supplier(f.subject)
            out.append(Step(action=f"Order {compose.amount(f)} of {f.subject}" + (f" from {s.values['supplier']}." if s else "."),
                            why=compose.after_orders(f, v) + ".",
                            benefit=f"{'Covers open orders and keeps' if v.one('stock_need', [f.subject]) else 'Brings'} {f.subject} {'at' if v.one('stock_need', [f.subject]) else 'back to'} its reorder level." + (f" {s.values['supplier']} usually delivers in {s.values['lead']}" + (", so it will not be here tonight." if key == "tonight" and s.values["days"] else ".") if s else ""),
                            approval="You place the order with the supplier, then record the delivery on the Inventory page.", page="inventory",
                            priority="now" if not f.values["quantity"] or v.lacking(f.subject) else "today"))
        for text, order in zip(compose.fixes(v) if key in WORK else [], dict.fromkeys(f.subject for f in [*sorted(v.all("blocked"), key=lambda f: f.values["reason"] != "insufficient_stock"), *v.all("deferred")])):
            what = text.split("**: ", 1)[1]
            reason = next((x.split("**: ", 1)[1] for x in compose.waiting(v) if x.startswith(f"**Order {order}**")), "it cannot start yet.")
            out.append(Step(action=f"For order {order}: {what}", why=compose.upper(reason), page="kitchen", priority="now", who="Kitchen"))
        if key in ("tonight", "delays") and (s := v.one("startable")) and s.values["count"]:
            short = any(not f.values["met"] for f in v.all("minimum"))  # below the minimum team, starting is a person's decision
            fresh, old = compose.to_start(v)
            listed = fresh or old
            which = f"{compose.orders_named(listed)}{', oldest first' if len(listed) > 1 else ''}." + (f" {compose.still_needed(old)}" if fresh and old else " Check first that it is still needed." if old else "")
            out.append(Step(action=("Once cover is settled, start " if short else "Start ") + which, why="Recorded stock and free kitchen slots cover them now" + (", but the team is below the minimum you set." if short else "."),
                            benefit=f"{count(s.values['count'], 'waiting order')} can move into preparation.", approval="Kitchen staff start each order on the Kitchen page.", page="kitchen", priority="now", who="Kitchen"))
        if v.one("no_minimum") and key in ("staff", "tonight"):
            out.append(Step(action="Set how many staff each role needs.", why="No minimum is set, so L'Atelier cannot tell whether cover is enough.", page="operations", priority="later"))
    if (low := v.one("simulation_low")) and low.values["names"]:
        out.append(Step(action=f"For a busy weekend, buy extra {low.values['names']} on top of the reorder level.", why="In the simulated rush, stock would end below the reorder level.",
                        benefit="Lowers the risk of running out in a rush.", page="inventory"))
    if key == "waste":
        if plenty := [f for f in v.all("stock") if f.values["level"] and f.values["quantity"] >= 2 * f.values["level"]]:
            out.insert(0, Step(action="Use up first, and do not reorder yet: " + join(f.subject for f in plenty) + ".",
                               why="You hold at least twice the reorder level: " + join(f"{have(f)} of {f.subject}" for f in plenty) + ".", page="inventory"))
        if v.one("no_waste"):
            out.append(Step(action="Record what is thrown away for a week or two.", why="No waste has been recorded in the last 30 days, so its causes are not visible.",
                            benefit="Shows which ingredients are lost and why.", page="inventory", priority="later", who="Kitchen"))
    if key == "business":
        if top := v.one("product"):
            out.append(Step(action=f"Keep {top.subject} always available.", why=f"It is your best seller on record, with {num(top.values['share'])}% of units sold.", page="sales", priority="later"))
        # Only when the records have really fallen behind.
        if v.one("no_sales") or (v.all("trend") and (forecasting.local_today() - date.fromisoformat(v.all("trend")[-1].values["until"])).days > 3):
            out.append(Step(action="Import your most recent sales.", why="Sales reviews and Expected Sales only see the records that were imported.", benefit="Makes trends and the forecast current.", page="setup", priority="later"))
    return out


def unknown(key, v, parts):
    out = list(dict.fromkeys(compose.setup(v)))
    if none := v.one("no_forecast"):
        out.append("Expected demand is not known" + (f": sales records end on {day(none.values['last'])}." if none.values["reason"] == "stale" else ": there are not enough sales records."))
    if key in ("tonight", "weekend"):
        out.append("How many guests or bookings to expect is not recorded.")
    if key == "waste":
        out.append("Expiry dates are not recorded.")
    if key == "business":
        out.append("Costs and profit are not recorded.")
    failed = [p.topic for p in parts if p.status == "failed"]
    return out + ([f"One report could not be read: {join(compose.TITLES[t].lower() for t in failed)}. Try again."] if failed else [])


def headline(title, bad, todo):
    urgent = sum(c.urgent for c in bad)
    if urgent:
        return f"{count(urgent, 'thing')} need{'s' if urgent == 1 else ''} attention first. {count(len(todo), 'step')} recommended."
    return f"Nothing blocks you right now. {count(len(todo), 'step')} recommended." if todo else "Nothing in the records needs action for this goal."


router = APIRouter(prefix="/agents")  # registered before the specialists, whose /{name} route would shadow it


@router.get("/goals", response_model=list[GoalCard])
def goals(request: Request):
    assistant.authority(request, assistant.ROLES)()
    return cards()


@router.post("/goals", response_model=GoalPlan)
def plan(body: GoalRequest, request: Request):
    assistant.authority(request, assistant.ROLES)()
    if body.message and assistant.denied(body.message):
        return GoalPlan(status="unauthorized", reply=compose.refusal(body.message))
    today, key, asked = forecasting.local_today(), body.goal, body.message
    if key is None and asked:
        fixed, _ = reading.correct(asked, reading.catalogue(request.state.conn))
        key = goal_of(fixed)
        if key is None:
            read, _ = reading.understand(asked, reading.catalogue(request.state.conn), today, until=assistant.monotonic() + assistant.MODEL_SECONDS)
            key = goal_of("", [a.topic for a in read.asks])
    if key is None:
        return GoalPlan(status="clarify", reply="Which of these is closest to what you want to achieve?", choices=cards())
    title = GOALS[key][0]
    answer = assistant.run(request, assistant.AssistantRequest(message=GOALS[key][1], use_model=False), intent=Intent(goal=title, asks=asks(key, today)))
    if answer.completion == "unauthorized":
        return GoalPlan(status="unauthorized", reply=answer.reply)
    v = View(answer.facts)
    bad, todo = concerns(key, v), steps(key, v)
    return GoalPlan(status="planned", goal=key, title=title, reply=headline(title, bad, todo), situation=situation(key, v), concerns=bad, steps=todo, unknown=unknown(key, v, answer.parts),
                    evidence=answer.evidence, orders=GOALS[key][3], departments=[p.agent for p in answer.participants if p.status != "not_required"], limitations=answer.limitations,
                    agent_trace=answer.agent_trace)
