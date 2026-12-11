"""Routing uses only the user's goal and the public report capabilities."""
import re
from app.llm.coverage import DEPARTMENTS, UNAVAILABLE

DOC = re.compile(r"\b(?:sops?|polic(?:y|ies)|procedures?|handbook|protocol|documents?)\b", re.I)
BOUNDARY = re.compile(r"\s+(?:and then|then|alongside|as well as|together with|followed by|and|plus|versus|vs\.?)\s+|[;,?]\s*(?=\S)", re.I)
ACTION = re.compile(r"^(?:please\s+)?(?:show|list|report|check|summari[sz]e|give|find|what|which|how|compare)\b", re.I)
SIGNALS = {**DEPARTMENTS,
    "orders": r"\b(?:tickets?|orders?)\b",
    "inventory": r"\b(?:inventory|stock|shortages?|ingredients?|replenish\w*|reorder\w*)\b",
    "staff": r"\b(?:staff(?:ing)?|roster|shifts?|headcount)\b",
    "kitchen": r"\b(?:kitchen|stations?|slots?)\b",
    "sales": r"\b(?:sales|revenue|transactions?|units sold|top.selling)\b",
}
METRICS = {"revenue_inr":r"\brevenue\b","transactions":r"\btransactions?\b",
           "units":r"\bunits?\b","popular":r"\b(?:popular|best.selling|top.selling)\b"}

def domains(text):
    if DOC.search(text):
        return {"knowledge"}
    if UNAVAILABLE.search(text):
        return {"missing"}
    return {key for key, pattern in SIGNALS.items() if re.search(pattern,text,re.I)}

def decompose(goal):
    parts = []
    for fragment in BOUNDARY.split(goal):
        fragment = fragment.strip()
        if not fragment:
            continue
        current = domains(fragment)
        if parts:
            previous = domains(parts[-1])
            if (current and previous and current != previous) or ACTION.match(fragment):
                parts.append(fragment)
            else:
                parts[-1] += " and " + fragment
        else:
            parts.append(fragment)
    return parts or [goal]

def needs_plan(goal):
    parts = decompose(goal)
    if len(parts) > 1:
        return True
    # Include uncoordinated cross-department requests (e.g. "compare staffing with kitchen capacity").
    return len(domains(goal)) > 1 and bool(re.search(r"\b(compare|both|across|with|versus)\b",goal,re.I))

def refine(part, calls, registry):
    """Keep validated filters and replace general summaries only for explicit report requests."""
    required = domains(part)
    if not required or required & {"knowledge","missing"} or calls[0][1] is None:
        return calls
    if re.search(r"\b(?:health|overall)\b",part,re.I):
        return calls
    chosen = [(name,args) for name,args in calls if name in required]
    for name in SIGNALS:
        if name not in required or any(n == name for n,_ in chosen):
            continue
        # Avoid widening an entity-filtered request when selection failed.
        if re.search(r"\b(?:named|only|specifically|role of)\b",part,re.I):
            return calls
        chosen.append((name,registry[name].arguments()))
    if required == {"sales"}:
        metrics = [m for m,p in METRICS.items() if re.search(p,part,re.I)]
        if len(metrics) > 1:
            return [("sales",registry["sales"].arguments(metrics=metrics))]
    return chosen or calls
