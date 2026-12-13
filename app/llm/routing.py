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
    "sales": r"\b(?:sales|revenue|turnover|takings|transactions?|units sold|top.selling)\b",
}
METRICS = {"revenue_inr":r"\b(?:revenue|turnover|takings|income|earnings)\b|\b(?:money|how much)\b.*\b(?:taken?|took|ma[dk]e|earn(?:ed)?|brought in)\b|\bwhat\b.*\b(?:we|it|restaurant) (?:earn(?:ed)?|ma[dk]e|taken?)\b",
           "transactions":r"\btransactions?\b",
           "units":r"\bunits?\b","popular":r"\b(?:popular|best.selling|top.selling)\b"}

_ITEM = r"(?:items?|dish(?:es)?|products?|meals?|drinks?|sellers?)"
_BEST = r"(?:most|best|top|popular|number one|leading|favou?rite|highest)"
RANKING = re.compile(rf"\b{_ITEM}\b.*\b{_BEST}\b|\b{_BEST}\b.*\b{_ITEM}\b", re.I)
PERIODIC = re.compile(r"\b(?:demand|trends?|daily|weekly|monthly|days?|weeks?|months?|periods?|over time|recent(?:ly)?)\b", re.I)
TOTAL = re.compile(r"\b(?:totals?|overall|all.time|altogether|so far|since|ever|to date)\b", re.I)

ORDER_STATUS = re.compile(
    r"\border (?:status(?:es)?|counts?|volumes?|numbers|totals?|queue|backlog)\b|\b(?:volumes?|amount|total) of (?:\w+ )?orders\b|"
    r"\b(?:orders|tickets)\b[^?.;]*\b(?:status(?:es)?|counts?|breakdown|in progress|completed|finished|cancelled|preparing|being prepared|open)\b|"
    r"\b(?:status(?:es)?|counts?|number|breakdown|how many|completed|finished|cancelled|preparing|open|active|outstanding)\b[^?.;]*\b(?:orders|tickets)\b", re.I)

def sales_metrics(text):
    """All-time metrics named in the text. Each clause is read alone, so a ranking by units is not also a units total."""
    found = []
    for clause in BOUNDARY.split(text):
        named = ["popular"] if RANKING.search(clause) else [m for m,p in METRICS.items() if re.search(p,clause,re.I)]
        if not named and TOTAL.search(clause) and re.search(r"\bsales\b",clause,re.I):
            named = ["revenue_inr","transactions","units"]
        found += [m for m in named if m not in found]
    return [m for m in METRICS if m in found]

_PERIOD = {"day": r"\b(?:daily|days?)\b", "week": r"\b(?:weekly|weeks?)\b", "month": r"\b(?:monthly|months?)\b"}
_SPLIT = re.compile(r"\b(?:by|per|each|every)\s+(?:the\s+)?((?:days?|weeks?|months?)(?:\s*(?:,|and|or|&)\s*(?:by\s+|per\s+)?(?:days?|weeks?|months?))*)\b", re.I)

def periods(text):
    """Periods the text breaks sales down by. "Last month's sales by day" asks for days, not months."""
    explicit = " ".join(m.group(1) for m in _SPLIT.finditer(text)) + " " + " ".join(re.findall(r"\b(?:daily|weekly|monthly)\b",text,re.I))
    for source in (explicit,text):
        named = [p for p,pattern in _PERIOD.items() if re.search(pattern,source,re.I)]
        if named:
            return named
    return []

def trend_metrics(text):
    """All-time metrics asked for alongside a trend: a ranking, or a clause about totals with no period."""
    clauses = [c for c in BOUNDARY.split(text) if RANKING.search(c) or (TOTAL.search(c) and not PERIODIC.search(c))]
    return [m for m in METRICS if any(m in sales_metrics(c) for c in clauses)]

# A supported forecast request: units sold within the next seven days. Anything else it mentions (revenue, months,
# weather, an unknown dish) leaves the request to the unavailable-topic rules.
_AHEAD = re.compile(r"\b(?:forecast(?:s|ed|ing)?|predict(?:s|ed|ions?)?|projections?|expect(?:ed|ing)?|will|shall|going to|likely|"
                    r"tomorrow(?:'s)?|next day(?:'s)?|(?:next|(?:this )?coming) week(?:'s)?|(?:next|coming) (?:(?:seven|7) )?days)\b", re.I)
_SOLD = re.compile(r"\b(?:sales|demand|units|sell|sold)\b", re.I)
_PLAIN = set("""a an and about are at be can could daily day days demand do for from give have how i in is it many me my next number of on
    our over please restaurant restaurant's s sales sell show sold tell that the there this to total units us we what what's would you""".split())

def forecast_request(text, items=()):
    """(horizon in days, item or None) when the whole text asks only for a supported kind of forecast, else None."""
    item = next((i for i in sorted(items,key=len,reverse=True) if re.search(rf"\b{re.escape(i)}s?\b",text,re.I)),None)
    rest = re.sub(rf"\b{re.escape(item)}s?\b"," ",text,flags=re.I) if item else text
    if not _AHEAD.search(rest) or not _SOLD.search(rest):
        return None
    if set(re.findall(r"[a-z0-9']+",_AHEAD.sub(" ",rest).lower())) - _PLAIN:
        return None
    days = re.search(r"\btomorrow|\bnext day\b",rest,re.I) and not re.search(r"\bweek|\bdays\b",rest,re.I)
    return (1 if days else 7),item

def split_forecast(text, items=()):
    """A supported forecast request and the rest of the text."""
    if whole := forecast_request(text,items):
        return whole,""
    parts = BOUNDARY.split(text)
    asked = [r for p in parts if (r := forecast_request(p,items))]
    if not asked:
        return None,text
    return max(asked,key=lambda r: r[0]),"; ".join(p for p in parts if not forecast_request(p,items))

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
    if (required <= {"sales"} and not PERIODIC.search(part) and sales_metrics(part)
            and all(args is not None and name in ("sales","demand") for name,args in calls)):
        return [("sales",registry["sales"].arguments(metrics=sales_metrics(part)))]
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
    if required == {"sales"} and len(sales_metrics(part)) > 1:
        return [("sales",registry["sales"].arguments(metrics=sales_metrics(part)))]
    return chosen or calls
