"""Capability checks and coverage for explicitly coordinated report requests."""
import re

_DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?"
_FUTURE = rf"(?:will|shall|going to|gonna|expect(?:ed|ing)?|next (?:{_DAY}|weekend|few|season)|(?:this )?coming (?:{_DAY}|week(?:end)?|month))"
_TRADE = (r"(?:busy|busier|busiest|quiet|sell|sales|revenue|demand|earn|takings|money|transactions?|"
          r"customers?|covers|footfall|run(?:ning)? out|run short)")
# These concepts require data or operations that none of the registered reports provide.
UNAVAILABLE = re.compile(
    r"\b(forecasts?|forecasting|predict(?:ion|ed)?s?|projections?|tomorrow|next (?:week|month|quarter|year)|"
    r"insurance|premiums?|payroll|wages?|salaries|profit(?:s|ability)?|margins?|customer (?:names?|emails?)|"
    r"(?:phone|mobile|contact|telephone) (?:numbers?|details?)|(?:home|e-?mail) address(?:es)?|"
    r"suppliers?|vendors?|pric(?:es?|ing)|cheap(?:er|est)?|cook(?:ing)? times?|customer (?:reviews?|ratings?|complaints?)|weather|"
    r"reservations?|bookings?|attendance|overtime|birthdays?|certificat(?:es?|ions?)|allergens?|calories|expiry|expir(?:es?|ed|ing)|"
    r"wastage|spoilage|electricity|utilit(?:y|ies)|expenses?|invoices?)\b|"
    # A trading outcome in the future is a forecast however it is worded.
    rf"\b{_FUTURE}\b[^?.;]*\b{_TRADE}\b|\b{_TRADE}\b[^?.;]*\b{_FUTURE}\b", re.I)
DEPARTMENTS = {
    "orders": r"\b(?:order|ticket)s?\s+(?:counts?|status(?:es)?|by status)\b",
    "staff": r"\b(?:staff(?:ing)?|roster|shift coverage)\b",
    "kitchen": r"\b(?:kitchen|stations?)\b",
    "inventory": r"\b(?:inventory|shortages?|stock levels?)\b",
    "sales": r"\b(?:sales|revenue|units sold|transactions?)\b",
    "demand": r"\b(?:demand|demand trend)\b",
}


def cover_parts(question, calls, registry, limit):
    parts = re.split(r"\s+(?:and|alongside|plus|together with|as well as)\s+|[;?]", question, flags=re.I)
    required = []
    sales_parts = []
    for part in parts:
        matches = [name for name, pattern in DEPARTMENTS.items() if re.search(pattern, part, re.I)]
        if matches == ["sales"]:
            sales_parts.append(part)
        if len(matches) == 1 and matches[0] not in required:
            required.append(matches[0])
    if calls[0][1] is None:
        return calls
    if len(sales_parts) == len(parts) and len(parts) >= 2:
        metrics = [metric for metric, pattern in
                   (("units", r"\bunits?\b"), ("revenue_inr", r"\brevenue\b"),
                    ("transactions", r"\btransactions?\b"), ("popular", r"\b(?:popular|top|best)\b"))
                   if re.search(pattern, question, re.I)]
        if len(metrics) >= 2 and all(re.search(r"\b(?:units?|revenue|transactions?|popular|top|best)\b", p, re.I)
                                     for p in sales_parts):
            return [("sales", registry["sales"].arguments(metrics=metrics))]
    if len(required) < 2 or len(required) > limit:
        return calls
    # A general health summary does not contain department-level detail.
    covered = [(n, a) for n, a in calls if n != "restaurant_health" or re.search(r"\bhealth\b", question, re.I)]
    present = {n for n, _ in covered}
    for name in required:
        if name not in present:
            covered.append((name, registry[name].arguments()))
    return covered if len(covered) <= limit else calls
