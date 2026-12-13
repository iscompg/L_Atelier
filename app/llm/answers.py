"""Render the selected read-only reports. Only database rows supply factual values."""
from typing import Literal

from pydantic import BaseModel, Field

from app import analytics_service as reports
from app.llm.prompts import VERSION

Status = Literal["answered", "missing_data", "unauthorized"]
Key = Literal["shortages", "kitchen", "staffing", "orders", "popular", "revenue_inr", "transactions", "units"]
DEMO = "Synthetic demo"
SALES = "Historical Balaji sales (all dates)"


class Citation(BaseModel):
    document_id: int
    name: str
    sha256: str
    section: int
    chunk: int


class Evidence(BaseModel):
    citation: Citation | None = None
    source: Literal["Synthetic demo", "Historical Balaji sales (all dates)", "Restaurant operations", "Restaurant sales (all dates)", "Restaurant document", "Knowledge base",
                    "Forecast from historical Balaji sales", "Forecast from restaurant sales history",
                    "Forecast from synthetic demo orders", "Forecast from restaurant orders",
                    "Simulation (hypothetical)"]
    detail: str


class Recommendation(BaseModel):
    action: str
    evidence_index: int = Field(ge=0)


class Fact(BaseModel):
    """One evidence line as typed values, so answers are worded and checked without parsing text."""
    kind: str
    subject: str
    values: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    evidence: int


class Trace(BaseModel):
    tool: str
    arguments: dict
    resolved: list[str] | None = None  # restaurant records the entity filter matched
    mode: Literal["native", "structured", "coverage"]
    status: Status
    outcome: Literal["records", "empty", "unavailable"] = "records"
    evidence_count: int
    truncated: bool
    latency_ms: float


class Answer(BaseModel):
    status: Status
    reply: str
    evidence: list[Evidence] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    traces: list[Trace] = Field(default_factory=list)
    prompt_version: str = VERSION
    empty: bool = False
    resolved: list[str] | None = Field(default=None, exclude=True)  # tool-internal; published in Trace
    facts: list[Fact] = Field(default_factory=list, exclude=True)  # internal; published by the conversational Manager


def render(conn, keys, restaurant_id=1, only=None):
    evidence = []
    advice = []
    available = False
    empty = False

    def add(detail, source=DEMO, action=None):
        if action:
            advice.append(Recommendation(action=action, evidence_index=len(evidence)))
        if restaurant_id != 1:
            source = 'Restaurant operations' if source == DEMO else 'Restaurant sales (all dates)'
        evidence.append(Evidence(source=source, detail=detail))

    # `only` holds restaurant record names already resolved by the tool; None means no filter.
    def subset(rows, field):
        return [r for r in rows if only is None or r[field] in only]

    dates = {"start_date": None, "end_date": None}
    totals = None
    for key in dict.fromkeys(keys):
        if key == "shortages":
            rows = subset(reports.shortages(conn), "ingredient")
            available = True
            if not rows:
                empty = True
                add("No matching ingredient appears in the shortage report." if only is not None else "No ingredients are below their reorder level.")
            for row in rows:
                name, unit = row["ingredient"], row["unit"]
                add(f"{name} has {row['quantity']} {unit} on hand against a reorder level of {row['reorder_level']} {unit}.",
                    action=f"Replenish {name} by {row['reorder_quantity']} {unit} to reach its reorder level.")
        elif key == "kitchen":
            stations = subset(reports.kitchen(conn), "name")
            blocked = reports.blocked_orders(conn)
            if only is not None:
                blocked = [r for r in blocked if r["reason"] == "station_full" and r["resource"] in only]
            if not stations and only is not None:
                empty = available = True
                add("No matching kitchen station appears in the report.")
                continue
            available |= bool(stations or blocked)
            if not stations:
                add("No kitchen station records are available.")
            for row in stations:
                name = row["name"]
                action = f"Wait for capacity at {name} before starting another order there." if not row["remaining"] else None
                add(f"{name} is using {row['occupied']} of {row['capacity']} slots, with {row['remaining']} free.", action=action)
            if not blocked and only is None:
                add("No pending orders are currently flagged as blocked.")
            for row in blocked:
                reason = row["reason"].replace("_", " ")
                add(f"Order {row['order_id']} is blocked ({reason}): {row['resource']}.")
        elif key == "staffing":
            rows = subset(reports.staffing(conn), "role")
            if not rows and only is not None:
                empty = available = True
                add("No matching role appears in the staffing report.")
                continue
            available |= bool(rows)
            if not rows:
                add("No staff records are available.")
            for row in rows:
                shift = f"{row['starts_at']} to {row['ends_at']}" if row["starts_at"] else "no shift recorded"
                add(f"For the {row['role']} role ({shift}), {row['available_snapshot']} of {row['staff_count']} staff are marked available.")
        elif key == "orders":
            counts = reports.order_status(conn)
            empty = not any(counts.values())
            available = True
            add("Order counts by status are " + ", ".join(f"{counts.get(s, 0)} {s}" for s in
                ("pending", "preparing", "completed", "cancelled")) + ".")
        elif key == "popular":
            rows = reports.popular(conn, dates)
            available |= bool(rows)
            if not rows:
                add("There are no sales records to rank.", SALES)
            for row in rows:
                if row["units"] == rows[0]["units"]:
                    add(f"{row['item_name']} leads by quantity sold at {row['units']} units.", SALES)
        else:
            if totals is None:
                totals = reports.sales(conn, dates)
            available |= bool(totals["transactions"])
            if not totals["transactions"]:
                add("There are no historical sales records in this snapshot.", SALES)
                continue
            label = {"revenue_inr": "Total revenue was INR", "units": "Total units sold:", "transactions": "Recorded transactions:"}[key]
            add(f"{label} {totals[key]}.", SALES)
    return Answer(status="answered" if available else "missing_data", reply=synthesize(evidence, advice),
                  evidence=evidence, recommendations=advice, empty=empty)


def synthesize(evidence, advice):
    paragraphs = []
    for source in dict.fromkeys(item.source for item in evidence):
        details = " ".join(item.detail for item in evidence if item.source == source)
        paragraphs.append(f"{source}: {details}")
    reply = "\n\n".join(paragraphs)
    if advice:
        reply += "\n\n" + " ".join(r.action for r in advice)
    return reply
