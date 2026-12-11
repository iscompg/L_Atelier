"""Render the selected read-only reports. Only database rows supply factual values."""
from typing import Literal

from pydantic import BaseModel, Field

from app import analytics_service as reports
from app.llm.prompts import VERSION

Status = Literal["answered", "missing_data", "unauthorized"]
Key = Literal["shortages", "kitchen", "staffing", "orders", "popular", "revenue_inr", "transactions", "units"]
DEMO = "Synthetic demo"
SALES = "Historical Balaji sales (all dates)"


class Evidence(BaseModel):
    source: Literal["Synthetic demo", "Historical Balaji sales (all dates)", "Restaurant operations", "Restaurant sales (all dates)"]
    detail: str


class Recommendation(BaseModel):
    action: str
    evidence_index: int = Field(ge=0)


class Trace(BaseModel):
    tool: str
    arguments: dict
    mode: Literal["native", "structured"]
    status: Status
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


def render(conn, keys, restaurant_id=1, only=None):
    evidence = []
    advice = []
    available = False

    def add(detail, source=DEMO, action=None):
        if action:
            advice.append(Recommendation(action=action, evidence_index=len(evidence)))
        if restaurant_id != 1:
            source = 'Restaurant operations' if source == DEMO else 'Restaurant sales (all dates)'
        evidence.append(Evidence(source=source, detail=detail))

    def subset(rows, field):
        # Optional entity filter from a validated tool argument; unmatched filters keep the full report.
        matched = [r for r in rows if only and only.lower() in r[field].lower()]
        return matched or rows

    dates = {"start_date": None, "end_date": None}
    totals = None
    for key in dict.fromkeys(keys):
        if key == "shortages":
            rows = reports.shortages(conn)
            available = True
            if not rows:
                add("No ingredients are below their reorder level.")
            for row in subset(rows, "ingredient"):
                name, unit = row["ingredient"], row["unit"]
                add(f"{name} has {row['quantity']} {unit} on hand against a reorder level of {row['reorder_level']} {unit}.",
                    action=f"Replenish {name} by {row['reorder_quantity']} {unit} to reach its reorder level.")
        elif key == "kitchen":
            stations = reports.kitchen(conn)
            blocked = reports.blocked_orders(conn)
            available |= bool(stations or blocked)
            if not stations:
                add("No kitchen station records are available.")
            for row in subset(stations, "name"):
                name = row["name"]
                action = f"Wait for capacity at {name} before starting another order there." if not row["remaining"] else None
                add(f"{name} is using {row['occupied']} of {row['capacity']} slots, with {row['remaining']} free.", action=action)
            if not blocked:
                add("No pending orders are currently flagged as blocked.")
            for row in blocked:
                reason = row["reason"].replace("_", " ")
                add(f"Order {row['order_id']} is blocked ({reason}): {row['resource']}.")
        elif key == "staffing":
            rows = reports.staffing(conn)
            available |= bool(rows)
            if not rows:
                add("No staff records are available.")
            for row in subset(rows, "role"):
                shift = f"{row['starts_at']} to {row['ends_at']}" if row["starts_at"] else "no shift recorded"
                add(f"For the {row['role']} role ({shift}), {row['available_snapshot']} of {row['staff_count']} staff are marked available.")
        elif key == "orders":
            counts = reports.order_status(conn)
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
                  evidence=evidence, recommendations=advice)


def synthesize(evidence, advice):
    paragraphs = []
    for source in dict.fromkeys(item.source for item in evidence):
        details = " ".join(item.detail for item in evidence if item.source == source)
        paragraphs.append(f"{source}: {details}")
    reply = "\n\n".join(paragraphs)
    if advice:
        reply += "\n\n" + " ".join(r.action for r in advice)
    return reply
