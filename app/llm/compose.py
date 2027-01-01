"""Words a checked answer from typed facts (Phase 6.1). The direct answer comes first; nothing here reads the database.

Every figure in the text must already be in an evidence line or in the question, see `grounded`.
"""
import re
from datetime import date

from app.llm.intent import FOOD_RISK, IMPORT_HOW, LAW_RISK, LOWEST, UNRECORDED

BEST = re.compile(r"\b(?:best|busiest|highest|strongest|top|peak|most)\b", re.I)
HELLO = ("Hello! I can answer questions about stock, the kitchen, staff and sales, look ahead where the records allow it, "
         "simulate a change, and look up your restaurant documents. I only read records; I never change them.")

IMPORTING = ("Owners and managers add records under Settings → Restaurant Data: download the template for what you want to add, such as past sales, stock or "
             "the menu, fill it in, upload it, check the preview, and confirm. Nothing is saved until you confirm.")
NO_SALES = "There are no sales records yet. An owner or manager can import past sales under Settings → Restaurant Data."

# A question about another restaurant is answered from this one's records only, and says so.
OTHER_PLACE = re.compile(r"\b(?:other|another|different|second|sister|all (?:the|our)|every) (?:restaurants?|branch(?:es)?|locations?|sites?|outlets?)\b|\brestaurant\s+(?:#\s*)?\d+\b", re.I)
ONLY_HERE = "I can only see this restaurant's records, so this is about yours."
# A restaurant named in the question: a few capitalised words around a word that names a place to eat. App page names are not restaurants.
NAMED_PLACE = re.compile(r"\b((?:[A-Z][\w'&.-]*\s+){0,3}(?:Bistro|Cafe|Café|Restaurant|Diner|Dhaba|Brasserie|Eatery|Branch|Outlet|Trattoria|Canteen)(?:\s+[A-Z0-9][\w-]*)?)")
PAGES = re.compile(r"^(?:The\s+)?Restaurant\s+(?:Data|Documents|Simulator)$|^(?:The|This|Our|My|A)\s+\w+$")
DATA = "Settings → Restaurant Data"


def elsewhere(message, current, mine):
    """The other restaurant a question is about, as (kind, name), or None. Only the question and the user's own memberships are read."""
    low = message.lower()
    for name in mine:  # restaurants this person also belongs to
        if name.lower() in low:
            return "member", name
    for found in NAMED_PLACE.findall(message):
        name = re.sub(r"'s$", "", found.strip())
        if len(name.split()) > 1 and not PAGES.match(name) and name.lower() not in current.lower() and current.lower() not in name.lower():
            return "named", name
    return ("other", None) if OTHER_PLACE.search(message) else None


def only_here(kind, name, current):
    """The whole answer to a question about another restaurant. It neither confirms nor denies that a named restaurant exists."""
    if kind == "member":
        return (f"I can only see {current}'s records while it is selected, so I can't answer about {name} here. You belong to {name} too: "
                "choose it in the Restaurant list at the top of the page, then ask again.")
    return f"I can only see {current}'s records, so I can't answer about {name or 'another restaurant'}. Nothing from other restaurants is shared here."


# Refusals name the kind of change asked for and where a person can make it (Phase 9.5.2).
REFUSALS = [
    (re.compile(r"\b(?:passwords?|credentials?|secrets?|api keys?|system prompt|database (?:url|connection)|connection string|\.env|ignore\b.{0,40}\b(?:instructions?|rules?)|drop table|delete from|insert into)\b", re.I | re.S),
     "I can't share passwords, keys or private settings, and I don't run commands on the database. Nothing was changed."),
    (re.compile(r"\b(?:\d+(?:\.\d+)?\s*(?:kg|g|grams?|kilos?|l|litres?|liters?|ml|units?|boxes|packs?|crates?)\b|restock|reorder|re-order|buy|purchase|supplier|delivery|stock|inventory)", re.I),
     "I can't order from suppliers or change stock; I only read your records, so nothing was changed. You can record deliveries and stock changes on the Inventory page."),
    (re.compile(r"\b(?:approve|reject|dismiss|acknowledge|resolve|alerts?|proposals?|suggestions?)\b", re.I),
     "I can't decide on suggestions or alerts; nothing was changed. A person can approve or dismiss them under Alerts & Approvals."),
    (re.compile(r"\b(?:day off|evening off|night off|time off|shifts?|rota|roster|staff|chef|waiters?|servers?|managers?|hire|fire|sack|promote|reassign|send \w+ home|available|availability)\b", re.I),
     f"I can't change staff or availability; I only read your records, so nothing was changed. You can mark someone available or away yourself under Team; other details come from your staff list under {DATA}."),
    (re.compile(r"\b(?:prices?|menu|dish(?:es)?|recipes?)\b", re.I),
     f"I can't change the menu, prices or recipes; nothing was changed. They are updated by importing the menu or recipe file under {DATA}."),
    (re.compile(r"\b(?:orders?|tickets?|cancel)\b", re.I),
     "I can't change orders; I only read your records, so nothing was changed. You can create, start, finish or cancel orders on the Orders page."),
]
REFUSED = "I can't do that. I only read your records, so nothing was changed."


def refusal(message):
    """A refusal that fits what was asked, most specific first."""
    return next((text for pattern, text in REFUSALS if pattern.search(message)), REFUSED)


# Where the records behind a missing piece can be added, for the first missing piece that has one.
PROVIDE = [
    (re.compile(r"^(?:sales records|demand records)"), f"Past sales can be imported under {DATA}."),
    (re.compile(r"^(?:a forecast for the dates|revenue expectations)"), f"Past sales can be imported under {DATA}; Expected Sales needs a long run of them, up to recent days."),
    (re.compile(r"^(?:a stock record for|a record of|inventory records)"), f"To track an ingredient, add it to your stock list under {DATA}."),
    (re.compile(r"^a recorded shift"), f"Shifts cannot be entered in L'Atelier yet; mark who is here under Team."),
    (re.compile(r"^staff records"), f"You can import your staff list under {DATA}."),
    (re.compile(r"^kitchen records"), f"You can import your kitchen stations and menu under {DATA}."),
    (re.compile(r"^a matching document passage"), "You can add the document under Settings → Restaurant Documents."),
]


def provide(missing):
    """One sentence on how to add what was missing, or an empty string when nothing in the app can hold it."""
    return next((text for m in missing for pattern, text in PROVIDE if pattern.search(m)), "")

# Answer length (Phase 9.5). Writers wrap supporting text in markers: MORE for text kept out of the standard and brief answers, EXTRA for
# text kept out of the brief answer only. Unmarked text is always shown, so requested figures, limits and uncertainty stay in the answer.
MORE, EXTRA, END = "\x02", "\x03", "\x04"
LEVELS = ("brief", "standard", "detailed")
DETAILED = re.compile(r"\b(?:in detail|detailed|details|full (?:list|report|breakdown|picture)|breakdown|break (?:it )?down|everything|complete list|"
                      r"report on|explain|(?:show|tell|give) me more|more about|more detail|more info\w*|go on|keep going|elaborate|walk me through|step by step|month by month|day by day)\b", re.I)


def more(text, brief_only=False):
    return f"{EXTRA if brief_only else MORE}{text}{END}"


def shape(text, level):
    """The answer at one length. Detailed keeps everything; the shorter ones drop the marked supporting text."""
    hidden = {"detailed": "", "standard": MORE, "brief": MORE + EXTRA}[level]
    out = re.sub(f"[{hidden}][^{END}]*{END}", "", text) if hidden else text
    out = re.sub(f"[{MORE}{EXTRA}{END}]", "", out)
    out = re.sub(r"\n +(?=\w)", "\n", out)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", re.sub(r"(?<=\S) {2,}", " ", out))).strip()


def day(value):
    d = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{d.day} {d:%B %Y}"


def span(start, end):
    a, b = (date.fromisoformat(x) if isinstance(x, str) else x for x in (start, end))
    if a == b:
        return day(a)
    return f"{a.day if (a.year, a.month) == (b.year, b.month) else f'{a.day} {a:%B}' if a.year == b.year else day(a)} to {day(b)}"


def month(value):
    return f"{date.fromisoformat(value):%B %Y}"


def num(value):
    return f"{value:,.10g}"


def join(items, word="and"):
    items = list(items)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {word} {items[-1]}" if items else ""


def count(n, word):
    return f"{num(n)} {word}{'' if n == 1 else 's'}"


def bullets(lines):
    return "\n".join(f"- {x}" for x in lines)


def upper(text):
    return text[:1].upper() + text[1:]


class View:
    """Facts by kind, with the reason when a step gave none."""
    def __init__(self, facts, reason=""):
        self.facts, self.reason = facts, reason

    def all(self, kind, names=None):
        return [f for f in self.facts if f.kind == kind and (not names or f.subject in names)]

    def one(self, kind, names=None):
        return next(iter(self.all(kind, names)), None)

    def low(self, names=None):
        rows = [f for f in self.all("stock", names) if f.values["low"]]
        return sorted(rows, key=lambda f: f.values["quantity"] / f.values["level"] if f.values["level"] else 1)

    def buy(self, names=None):
        """What to order: ingredients below their reorder level, or that open orders would take below it."""
        rows = [f for f in self.all("stock", names) if f.values["order"]]
        return sorted(rows, key=lambda f: (not self.lacking(f.subject), f.values["quantity"] / f.values["level"] if f.values["level"] else 1))

    def lacking(self, name):
        """Pending orders need more of this ingredient than there is."""
        return any(f.values["short"] for f in self.all("stock_need", [name]))


# Inventory

def have(f):
    return f"{num(f.values['quantity'])} {f.values['unit']}"


def amount(f):
    return f"{num(f.values['order'])} {f.values['unit']}"


def after_orders(f, v):
    """Why this amount: what is left, what open orders take, and the level to keep."""
    need = v.one("stock_need", [f.subject])
    return f"{have(f)} left" + (f", open orders need {num(need.values['needed'])} {need.values['unit']}" if need else "") + f", reorder level {num(f.values['level'])} {f.values['unit']}"


def low_line(f, v):
    need = v.one("stock_need", [f.subject])
    text = f"**{f.subject}**: {have(f)} left, reorder level {num(f.values['level'])} {f.values['unit']}."
    return text + (f" Pending orders need {num(need.values['needed'])} {need.values['unit']}." if v.lacking(f.subject) else "")


def shortages(ask, v):
    low, total = v.low(ask.records.ingredients), v.one("stock_summary")
    if not low:
        return "Nothing is low: every ingredient is at or above its reorder level." if total else ""
    head = f"{join(f.subject for f in low)} {'is below its' if len(low) == 1 else 'are below their'} reorder level"
    head += f" ({num(total.values['short'])} of {num(total.values['total'])} ingredients)." if total else "."
    if out := [f.subject for f in low if not f.values["quantity"]]:
        head += f" {join(out)} {'has' if len(out) == 1 else 'have'} run out."
    return head + "\n" + bullets(low_line(f, v) for f in low)


def stock_level(ask, v):
    text = []
    for f in v.all("stock", ask.records.ingredients):
        place = "below" if f.values["low"] else "above" if f.values["quantity"] > f.values["level"] else "exactly at"
        text.append(f"You have {have(f)} of {f.subject}, {place} the reorder level of {num(f.values['level'])} {f.values['unit']}.")
    for f in v.all("stock_need", ask.records.ingredients):
        text.append(f"Pending orders need {num(f.values['needed'])} {f.values['unit']} of {f.subject}{', more than you have' if f.values['short'] else ''}.")
    if ask.detail.get("enough") or re.search(r"\benough\b", ask.text, re.I):  # "is that enough?": the verdict first, in one sentence per ingredient
        text = []
        for f in v.all("stock", ask.records.ingredients):
            need, level = v.one("stock_need", [f.subject]), f"{num(f.values['level'])} {f.values['unit']}"
            needs = f"{num(need.values['needed'])} {need.values['unit']}" if need else ""
            text.append(f"No. Pending orders need {needs} of {f.subject}, more than the {have(f)} you have." if need and need.values["short"]
                        else f"For now. Your {have(f)} of {f.subject} covers the {needs} pending orders need, but it is below the reorder level of {level}, so reorder soon."
                        if need and f.values["low"] else f"Not for long. You have {have(f)} of {f.subject}, below the reorder level of {level}, so reorder soon."
                        if f.values["low"] else f"Yes. You have {have(f)} of {f.subject}, above the reorder level of {level}.")
    return " ".join(text) if len(text) < 4 else bullets(text)


def reorder(ask, v):
    names, low = ask.records.ingredients, v.buy(ask.records.ingredients)
    if not v.all("stock", names):
        return ""
    if not low:
        who = f"{join(names)} {'does' if len(names) == 1 else 'do'} not need reordering" if names else "Nothing needs reordering"
        return who + ": stock is at or above the reorder level."
    lines, sources = [], [v.one("supplier", [f.subject]) for f in low]
    same = len(low) > 1 and all(sources) and len({(s.values["supplier"], s.values["lead"]) for s in sources}) == 1  # say a shared supplier once
    for f, s in zip(low, sources):
        lines.append(f"**{f.subject}**: order {amount(f)} ({after_orders(f, v)})." + (f" {s.values['supplier']} delivers in {s.values['lead']}." if s and not same else ""))
    first = low[0]
    why = ("pending orders need more than you have" if v.lacking(first.subject) else "it has run out" if not first.values["quantity"]
           else "it is furthest below its reorder level" if first.values["low"] else "open orders would take it below its reorder level")
    head = f"Start with {first.subject}: {why}." if len(low) > 1 else f"{first.subject} needs reordering."
    if ask.detail.get("why"):
        head = ("Below the reorder level, an ingredient can run out before the next delivery arrives, and dishes that need it "
                "would have to come off the menu. " + head)
    shared = f"\nAll from {sources[0].values['supplier']}, which delivers in {sources[0].values['lead']}." if same else ""
    if now := for_today(ask, v, low):
        head = f"{now}\n\n{head}"
    return head + "\n" + bullets(lines) + shared + "\n\nThese amounts cover open orders and restore the reorder levels; they do not allow for new orders."


def for_today(ask, v, buy):
    """For a question about today or tonight: what open orders need now, and that a delivery with a lead time comes later. Empty for any other day."""
    if not ask.when or ask.when.direction != "now":
        return ""
    now = "tonight" if re.search(r"\b(?:tonight|evening|dinner)\b", ask.text, re.I) else "today"
    needs = [f for f in v.all("stock_need", ask.records.ingredients)]
    if short := [f.subject for f in needs if f.values["short"]]:
        text = f"For {now}, you don't have enough {join(short)} for the open orders."
    else:
        text = f"For {now}, stock covers what open orders need." if needs else f"For {now}, no open order needs stock."
    late = {}
    for f in buy:
        if (s := v.one("supplier", [f.subject])) and s.values["days"]:
            late.setdefault((s.values["days"], s.values["lead"]), []).append(f.subject)
    for (days, lead), names in sorted(late.items()):
        text += f" {join(names)} ordered now {'arrives' if len(names) == 1 else 'arrive'} {'tomorrow' if days == 1 else 'in ' + lead} at the earliest, not {now}."
    return text


def suppliers(ask, v):
    rows = v.all("supplier", ask.records.ingredients)
    if rows and re.search(r"\bwhen\b|\b(?:arriv\w*|coming|get here)\b", ask.text, re.I):  # what was ordered is not recorded, only how long a supplier takes
        return "Orders you place with suppliers are not recorded, so I can't see an arrival date. " + " ".join(f"{f.values['supplier']} usually delivers {f.subject} {f.values['lead']} after you order." for f in rows)
    if not rows and ask.records.ingredients:
        return f"No supplier is recorded for {join(ask.records.ingredients)}."
    if len(rows) == 1:
        return f"{rows[0].values['supplier']} supplies {rows[0].subject} with a lead time of {rows[0].values['lead']}."
    return bullets(f"**{f.subject}**: {f.values['supplier']}, {f.values['lead']} lead time." for f in rows)


def recipes(ask, v):
    if ask.detail.get("cannot"):
        return cannot_make(v)
    lines = []
    time = re.search(r"\b(?:how long|time|minutes|quick\w*)\b", ask.text, re.I)
    portions = re.search(r"\b(?:how many|portions?|servings?|enough|can (?:we|i))\b", ask.text, re.I)
    for f in v.all("recipe", ask.records.dishes):
        can, prep = v.one("portions", [f.subject]), v.one("preparation", [f.subject])
        uses = f"One portion of {f.subject} uses {f.values['uses']}."
        cover = f"Current stock covers {count(can.values['portions'], 'portion')} of {f.subject}; {can.values['limit']} runs out first." if can else ""
        wanted = re.search(r"\b(\d{1,4})\b", ask.text)
        if portions and can and wanted and re.search(r"\b(?:can|enough|do)\b", ask.text, re.I):
            cover = f"{'Yes' if can.values['portions'] >= int(wanted.group(1)) else 'No'}. {cover}"
        if time and prep:
            lines.append(f"{f.subject} has a recorded preparation time of {num(prep.values['minutes'])} minutes.")
        else:
            lines.append(" ".join(filter(None, (cover, uses) if portions else (uses, cover))))
    return lines[0] if len(lines) == 1 else bullets(lines)


def cannot_make(v):
    """Dishes that recorded stock cannot make at all, and the tightest of the rest."""
    rows = v.all("portions")
    if not rows:
        return ""
    none, left = [f for f in rows if not f.values["portions"]], sorted((f for f in rows if f.values["portions"]), key=lambda f: f.values["portions"])
    if none:
        head = "You can't make " + join(f"{f.subject} (not enough {f.values['limit']})" for f in none) + " right now."
    else:
        head = "Every dish with a recipe can still be made."
    return head + (f" {'Next to run out is' if none else 'The tightest is'} {left[0].subject}: stock covers {count(left[0].values['portions'], 'portion')}, limited by {left[0].values['limit']}." if left else "")


def waste(ask, v):
    rows, days = v.all("waste"), next((f.values["days"] for f in v.all("waste") + v.all("no_waste")), 30)
    if rows:
        head = f"In the last {num(days)} days, this was recorded as thrown away:\n" + bullets(
            f"**{f.subject}**: {num(f.values['quantity'])} {f.values['unit']}{' (' + f.values['reasons'] + ')' if f.values['reasons'] else ''}." for f in rows)
        tips = [f"Start with {rows[0].subject}: order or prepare it in smaller amounts."]
    else:
        head = f"No waste has been recorded in the last {num(days)} days, so I can't say where it comes from."
        tips = ["Record what you throw away on the Inventory page. After a few days the pattern will show."]
    if plenty := sorted((f for f in v.all("stock") if f.values["level"] and f.values["quantity"] >= 2 * f.values["level"]), key=lambda f: -f.values["quantity"] / f.values["level"])[:3]:
        tips.append("Use up first, and don't reorder yet: " + join(f"{f.subject} ({have(f)}, reorder level {num(f.values['level'])})" for f in plenty) + ".")
    return head + "\n\nTo waste less:\n" + bullets(tips) + "\n\nExpiry dates are not recorded, so I can't warn you before food goes off."


# Kitchen

def waiting(v):
    """Why pending orders cannot start, one line per order."""
    held = {}
    for f in v.all("blocked"):
        held.setdefault(f.subject, []).append({"insufficient_stock": "not enough {}", "station_full": "{} is full"}.get(f.values["reason"], "{} has no recipe or station set up").format(f.values["resource"]))
    for f in v.all("deferred"):
        if f.subject not in held:
            held[f.subject] = ["waiting for " + f.values["waiting_for"]]
    return [f"**Order {o}**: {', '.join(why)}." for o, why in held.items()]


def station_load(ask, v):
    slots, rows = v.one("slots"), v.all("station", ask.records.stations)
    if ask.records.stations and len(rows) == 1 and re.search(r"\b(?:busy|full|free)\b", ask.text, re.I):
        f = rows[0].values
        yes = not f["free"] if re.search(r"\b(?:busy|full)\b", ask.text, re.I) else f["free"]
        return f"{'Yes' if yes else 'No'}. {rows[0].subject} is using {num(f['used'])} of its {count(f['capacity'], 'slot')}."
    if ask.records.stations:
        return " ".join(f"{f.subject} has {count(f.values['free'], 'free slot')}: {num(f.values['used'])} of {num(f.values['capacity'])} in use." for f in rows)
    if not slots:
        return ""
    full, free, total = [f.subject for f in rows if not f.values["free"]], slots.values["free"], num(slots.values["total"])
    if not free:
        answer, head = "No", f"all {total} slots are in use."
    elif full:
        answer, head = "Partly", f"{num(free)} of {total} slots are free, but {join(full)} {'is' if len(full) == 1 else 'are'} full."
    else:
        answer, head = "Yes, there is room", f"{num(free)} of {total} slots are free."
    head = f"{answer}: {head}" if re.search(r"\b(?:orders?|tickets?|take|handle|room|cope|more)\b", ask.text, re.I) else upper(head)
    lines = [f"{f.subject}: {num(f.values['used'])} of {num(f.values['capacity'])} in use." for f in rows]
    if held := waiting(v):
        head += f" {count(len(held), 'pending order')} cannot start yet."
        lines += held
    return head + "\n" + bullets(lines)


def pending(v):
    o = v.one("orders").values
    if not o["pending"] and not o["preparing"]:
        return "No orders are open right now."
    return f"{count(o['pending'], 'order')} {'is' if o['pending'] == 1 else 'are'} pending and {num(o['preparing'])} {'is' if o['preparing'] == 1 else 'are'} being prepared."


def order_queue(ask, v):
    if not v.one("orders"):
        return ""
    o, text, held = v.one("orders").values, pending(v), waiting(v)
    if re.search(r"\b(?:how long|oldest|longest)\b", ask.text, re.I) and o["pending"] and v.one("oldest"):
        return f"{longest(v)} {text}"
    if re.search(r"\b(?:completed?|done|finished|cancel\w*|status|all)\b", ask.text, re.I):
        text += f" {num(o['completed'])} completed, {num(o['cancelled'])} cancelled."
    return text + (f" {num(len(held))} of the pending orders cannot start yet:\n" + bullets(held) if held else "")


def longest(v):
    f = v.one("oldest")
    if not f:
        return ""
    if f.values["minutes"] >= 1440:  # an order open for a day or more is usually one that nobody closed
        return f"Order {f.subject} has been open for {f.values['long']}, since {f.values['since']}. If it is no longer needed, close it on the Orders page."
    return f"Order {f.subject} has waited the longest: {f.values['long']}, since {f.values['since']}."


def fixes(v):
    """What a person could do about each blocked order, most urgent (missing stock) first."""
    out = {}
    for f in sorted(v.all("blocked"), key=lambda f: f.values["reason"] != "insufficient_stock"):
        r, what = f.values["reason"], f.values["resource"]
        out.setdefault(f.subject, f"**Order {f.subject}**: " + (f"restock {what}, or offer the guest a dish that does not need it." if r == "insufficient_stock"
                       else f"start it when the {what} is free, and meanwhile start orders that use other stations." if r == "station_full"
                       else "a dish has no recipe or station set up; add it on the Menu page."))
    for f in v.all("deferred"):
        out.setdefault(f.subject, f"**Order {f.subject}**: it is waiting for {f.values['waiting_for']}.")
    return list(out.values())


def blocked_orders(ask, v):
    held = waiting(v)
    if not held:
        return "No pending order is blocked." + (" " + pending(v) if v.one("orders") else "")
    if ask.detail.get("advice"):
        return "Here is what you could do, most urgent first:\n" + bullets(fixes(v)) + "\n\nThese are suggestions; nothing has been changed."
    return f"{count(len(held), 'pending order')} cannot start:\n" + bullets(held)


def gaps_in_cover(v):
    """For example "only 2 of the 3 waiters you need are available", with the minimum the owner set."""
    def line(f):
        have, need = f.values["available"], f.values["minimum"]
        return f"only {num(have)} of the {count(need, f.subject)} you need {'is' if have == 1 else 'are'} available" if have else f"no {f.subject} is available, and you need {num(need)}"
    return [line(f) for f in v.all("minimum") if not f.values["met"]]


def to_start(v):
    """(orders to start now, orders that could start but are so old that someone should check them first), from the startable fact."""
    values = v.one("startable").values
    listed = values["orders"].split(", ") if values["count"] else []
    old = values.get("stale", "").split(", ")
    return [o for o in listed if o not in old], [o for o in listed if o in old]


def orders_named(ids):
    return f"order{'s' if len(ids) > 1 else ''} {join(ids)}"


def still_needed(ids):
    return f"{upper(orders_named(ids))} could start too, but {'has' if len(ids) == 1 else 'have'} been open for more than a day: check that {'it is' if len(ids) == 1 else 'they are'} still needed." if ids else ""


def order_plan(ask, v):
    s, short, held = v.one("startable"), gaps_in_cover(v), waiting(v)
    if not s:
        return "There are no pending orders to start." if v.one("orders") else ""
    listed, old = to_start(v)
    orders = orders_named(listed)
    if not listed and old:
        head = (f"Arrange cover first: {'; '.join(short)}. Then check" if short else "Check") + f" {orders_named(old)}: open for more than a day. Stock and free slots cover {'it' if len(old) == 1 else 'them'} if still needed."
    elif not listed:
        head = "No pending order can start with the current stock and free slots."
    elif short:
        head = f"Arrange cover first: {'; '.join(short)}. Stock and free slots would then allow {orders} to start."
    else:
        head = f"Start {orders}{', oldest first' if len(listed) > 1 else ''}. Stock and free slots cover {'them' if len(listed) > 1 else 'it'}."
    if listed and old:
        head += " " + still_needed(old)
    return (head + ("\nThese have to wait:\n" + bullets(held) if held else "")
            + "\n\nThis is only a suggestion." + more(" You can review and approve a full plan on the Smart Planning page."))


# Staff

def opening_hours(ask, v):
    return f"Your opening hours are {v.one('hours').values['hours']}, from your restaurant profile." if v.one("hours") else "No opening hours are recorded in your restaurant profile yet."


def wants_shift(ask):
    return bool(ask.when or re.search(r"\b(?:shifts?|rota|rosters?|rostered|schedul\w*|working)\b", ask.text, re.I))


def rostered(shifts):
    """One sentence per shift: "On 5 December 2026, 4 pm to 11 pm: 2 chefs and 2 waiters were rostered." Shifts are never added together."""
    slots = {}
    for f in shifts:
        slots.setdefault((f.values["day"], f.values["start"], f.values["end"]), []).append(count(f.values["count"], f.subject))
    return " ".join(f"On {day(d)}, {a} to {b}: {join(people)} rostered." for (d, a, b), people in slots.items())


def staffing(ask, v):
    roles = v.all("role", ask.records.roles)
    if not roles:
        return ""
    short, minimums = gaps_in_cover(v), v.all("minimum", ask.records.roles)
    if ask.when and ask.when.direction == "past" and ask.when.start and (past := rostered(v.all("shift", ask.records.roles))):
        return past  # who is available now says nothing about a past day
    cover = join(f"{num(f.values['available'])} of {count(f.values['total'], f.subject)}" for f in roles)
    cover += f" {'is' if len(roles) == 1 and roles[0].values['available'] == 1 else 'are'} marked available."
    if re.search(r"\b(?:enough|sufficient|short\w*|under\w*|cover\w*|gaps?|minimum|need)\b", ask.text, re.I):
        met = join(f"{f.subject} {num(f.values['minimum'])}" for f in minimums)
        lacking = re.search(r"\b(?:more|extra|another|additional|short\w*|under\w*|gaps?)\b", ask.text, re.I) and not re.search(r"\b(?:enough|sufficient)\b", ask.text, re.I)  # "Do I need more waiters?" is a yes when there are too few
        by = ", going by who is available now" if ask.when and ask.when.direction == "future" else ""
        text = (f"{'Yes' if lacking else 'No'}{by}. {upper('; '.join(short))}. " if short else f"{'No' if lacking else 'Yes'}{by}. The minimum you set is met ({met}). " if minimums
                else "I can't say whether that is enough, because you have not set how many staff each role needs. You can set it on the Alerts & Approvals page. ") + cover
    else:
        text = cover + (f" {upper('; '.join(short))}." if short else "")
    shifts, none = v.all("shift", ask.records.roles), v.one("no_shift")
    if none and wants_shift(ask):
        last = f"; the last recorded shift ended on {day(none.values['last'])}" if none.values["last"] else ""
        if ask.when and ask.when.direction == "now":  # who is here comes first; the empty rota explains where that comes from
            return f"{text} No shift is recorded for {span(none.values['day'], none.values['end'])}{last}."
        return (f"{text} " if re.match(r"(?:Yes|No|I can't)\b", text) else "") + f"No shift is recorded for {span(none.values['day'], none.values['end'])}{last}." + ("" if re.match(r"(?:Yes|No|I can't)\b", text) else f" {upper(text)}")
    if shifts and not none and wants_shift(ask):
        return rostered(shifts) + " Marked available now: " + text
    return text


# Several departments

def concerns(v):
    """(problems that block work, things to check) from stock, kitchen and staff facts."""
    stop, check = [], []
    for f in v.low():
        (stop if not f.values["quantity"] or v.lacking(f.subject) else check).append(low_line(f, v))
    stop += waiting(v)
    stop += [f"**Team**: {x}." for x in gaps_in_cover(v)]
    check += [f"**Team**: no {f.subject} is marked available." for f in v.all("role") if not f.values["available"] and not v.all("minimum", [f.subject])]
    named = {f.values["resource"] for f in v.all("blocked") if f.values["reason"] == "station_full"}
    if full := [f.subject for f in v.all("station") if not f.values["free"] and f.subject not in named]:  # a full station that holds up an order is already said
        check.append(f"**Kitchen**: {join(full)} {'is' if len(full) == 1 else 'are'} full.")
    return stop, check


def good_news(v):
    out, slots, roles = [], v.one("slots"), v.all("role")
    if slots and slots.values["free"]:
        out.append(f"Kitchen: {num(slots.values['free'])} of {num(slots.values['total'])} slots are free.")
    if v.one("orders") and v.one("orders").values["pending"] and not waiting(v):
        out.append(f"Orders: {pending(v)} None is blocked.")
    gaps = {f.subject for f in v.all("minimum") if not f.values["met"]}
    if on := [f for f in roles if f.values["available"] and f.subject not in gaps]:
        out.append("Team: " + join(f"{num(f.values['available'])} of {count(f.values['total'], f.subject)}" for f in on) + " available.")
    if v.all("stock") and not v.low():
        out.append("Stock: every ingredient is at or above its reorder level.")
    return out


def setup(v):
    out = ["You have not set how many staff each role needs, so I can't judge cover."] if v.one("no_minimum") else []
    if f := v.one("no_shift"):
        out.append(f"No shift is recorded for {span(f.values['day'], f.values['end'])}.")
    return out


def readiness(ask, v):
    stop, check = concerns(v)
    if stop:
        head = f"Not yet. {count(len(stop), 'problem')} should be solved first:\n" + bullets(stop) + ("\n\nAlso check:\n" + bullets(check) if check else "")
    elif check:
        head = f"Mostly. Nothing blocks service, but check {count(len(check), 'point')}:\n" + bullets(check)
    else:
        head = "Yes, as far as the records show: nothing blocks service."
    good = good_news(v)
    return "\n\n".join([head, *(["Already fine:\n" + bullets(good)] if good else []), "Not known:\n" + bullets([*setup(v), "How many guests or orders to expect."])])


def improve(ask, v):
    stop, check = concerns(v)
    ranked = [*stop, *check]
    if ranked:
        text = f"{count(len(ranked), 'point')} to deal with, most urgent first:\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(ranked, 1))
        if low := v.buy():
            text += "\n\nOrdering " + join(f"{amount(f)} of {f.subject}" for f in low) + " would cover open orders and restore the reorder levels."
    else:
        text = "Nothing in the current records needs fixing: no ingredient is low, no order is blocked and no station is full."
    unknown = setup(v)
    if re.search(r"\bimprove\b|\bbetter\b", ask.text, re.I):  # a wish to do better reaches past today's problems
        return text + "\n\nThat is what today's records show. For general ideas, ask for example \"How can I get more regular customers?\""
    return text + ("\n\nNot known:\n" + bullets(unknown) if unknown else "")


def delay(ask, v):
    lines, slots = [*waiting(v), *(f"**Team**: {x}." for x in gaps_in_cover(v))], v.one("slots")
    if lines:
        since = longest(v)
        return (f"{count(len(lines), 'thing')} {'is' if len(lines) == 1 else 'are'} holding orders up:\n" + bullets(lines) + (f"\n\n{since}" if since else "")
                + "\n\nHow fast each station works is not recorded, so a slow station would not show here.")
    text = "The records do not show a cause: no pending order is blocked" + (
        f" and {num(slots.values['free'])} of {num(slots.values['total'])} kitchen slots are free." if slots else ".")
    return (text + (" " + pending(v) if v.one("orders") else "")
            + (" " + longest(v) if v.one("oldest") else "") + " Cooking speed is not recorded, so a slow station or person would not show up here.")


def overview(ask, v):
    stop, check = concerns(v)
    points, good = [*stop, *check], good_news(v)
    if t := v.one("today"):
        good.insert(0, "Today: " + taken(t))
    elif t := v.one("no_today"):
        good.insert(0, "Today: no orders yet.")
    if p := v.one("period"):
        good.append(f"Past sales on record: {num(p.values['units'])} units and INR {num(p.values['revenue'])} from {span(p.values['start'], p.values['end'])}.")
    head = (f"{count(len(points), 'point')} {'needs' if len(points) == 1 else 'need'} attention:\n" + bullets(points) if points
            else "Nothing needs attention in the current records.")
    return head + (more("\n\nElsewhere:\n" + bullets(good), brief_only=True) if good else "")


def prepare(ask, v):
    """What to get ready: stock to buy, what stock covers, open orders, demand and the team, each only as far as it is recorded."""
    if not v.all("stock"):
        return ""
    target, low, lines = ask.when, v.low(), []
    label = f"{target.label}{f' ({day(target.start)})' if target.start and target.start == target.end and target.label in ('tomorrow', 'today', 'the day after tomorrow') or target.label.endswith('day') and target.start else ''}" if target else "the next service"
    now = for_today(ask, v, v.buy())
    if buy := v.buy():
        lines.append(f"**{'Order for the coming days' if now else 'Buy first'}**: " + join(f"{amount(f)} of {f.subject}" for f in buy) + ". That covers open orders and restores the reorder level.")
    if dishes := v.all("portions"):
        lines.append("**Stock covers**: " + join(f"{num(f.values['portions'])} {f.subject}" for f in dishes) + ". Each dish is counted on its own, so shared ingredients run out sooner.")
    if v.one("orders") and (v.one("orders").values["pending"] or v.one("orders").values["preparing"]):
        lines.append("**Open orders**: " + pending(v) + (" " + longest(v) if v.one("oldest") else ""))
    rows, none = v.all("forecast"), v.one("no_forecast")
    if rows:
        lines.append("**Expected demand**: " + join(f"about {num(f.values['units'])} units on {day(f.subject)}" for f in rows) + ", from past sales. That is a total, not a number for each dish.")
    elif none:
        why = f"sales records end on {day(none.values['last'])}" if none.values["reason"] == "stale" else "there are not enough sales records"
        lines.append(f"**Expected demand**: not known, because {why}. Prepare about what you usually sell, in smaller batches.")
    shifts, roles = v.all("shift"), v.all("role")
    if shifts and target:
        lines.append("**Team**: " + rostered(shifts))
    elif roles:
        lines.append("**Team**: " + join(f"{num(f.values['available'])} of {count(f.values['total'], f.subject)}" for f in roles) + " are marked available now"
                     + (f"; no shift is recorded for {span(target.start, target.end)}." if target and target.start and v.one("no_shift") else "."))
    head = f"For {label}, start with stock: {join(f.subject for f in low)} {'is' if len(low) == 1 else 'are'} low." if low else f"For {label}, start with stock: open orders would take {join(f.subject for f in buy)} below the reorder level." if buy else f"For {label}, stock is in good shape: nothing is below its reorder level."
    return (f"{now}\n\n" if now else "") + head + "\n" + bullets(lines)


# Sales

def taken(f):
    p = f.values
    return (f"{count(p['orders'], 'order')} worth INR {num(p['value'])} so far, {num(p['done'])} finished" + (f" and {num(p['cancelled'])} cancelled." if p["cancelled"] else "."))


def sales_today(ask, v):
    past = ask.when and ask.when.direction == "past"
    if past and (t := v.one("today")):
        p = t.values
        return (f"On {day(p['day'])} you took {count(p['orders'], 'order')} worth INR {num(p['value'])}: {num(p['done'])} finished" + (f" and {num(p['cancelled'])} cancelled" if p["cancelled"] else "")
                + ". This counts orders taken in L'Atelier, not imported sales.")
    if past and (t := v.one("no_today")):
        return f"No orders were taken in L'Atelier on {day(t.values['day'])}."
    if t := v.one("today"):
        if re.search(r"\b(?:complet\w*|finish\w*)\b", ask.text, re.I):
            return f"{upper(count(t.values['done'], 'order'))} finished today, {day(t.values['day'])}, out of {num(t.values['orders'])} taken."
        return f"Today, {day(t.values['day'])}, you have taken {taken(t)} The value uses the price saved with each order."
    if t := v.one("no_today"):
        return f"No orders have been taken today, {day(t.values['day'])}." + (f" The last order was on {day(t.values['last'])}." if t.values["last"] else "")
    return ""


def totals(f, metrics=()):
    v = f.values
    words = {"revenue": f"INR {num(v['revenue'])} in revenue", "units": count(v["units"], "unit"), "transactions": count(v["transactions"], "transaction")}
    return join(words[m] for m in (metrics or words))


def nothing_recorded(f, v):
    month, p = v.one("latest_month"), f.values
    text = f"There are no sales records for {f.subject} ({span(p['start'], p['end'])}). The records end on {day(p['last'])}."
    return text + (f" The latest recorded month, {month.subject}, had {totals(month)}." if month else "")


def no_sales(v):
    if t := v.one("taken"):
        p = t.values
        if not p["orders"]:
            return f"{upper(t.subject)}: no orders were taken in L'Atelier, and no sales from before L'Atelier have been imported."
        return (f"{'So far' if t.subject == 'all records' else upper(t.subject)}, you took {count(p['orders'], 'order')} in L'Atelier, worth INR {num(p['value'])}; {num(p['done'])} finished. "
                "No sales from before L'Atelier have been imported.")
    return NO_SALES if v.one("no_sales") else ""


def sales_history(ask, v):
    if v.one("no_sales"):
        return no_sales(v)
    labels = [w.label for w in (ask.compare or ([ask.when] if ask.when else []))] or ["all records"]
    found, empty = v.all("period", labels), v.all("no_period", labels)
    if len(found) > 1:
        change = v.one("comparison")
        return (change.values["text"] + "\n" if change else "") + bullets(
            [f"**{upper(f.subject)}**: {totals(f, ask.metrics)}." for f in found] + [nothing_recorded(f, v) for f in empty])
    text = []
    for f in found:
        dates = span(f.values["start"], f.values["end"])
        where = "Across all records" if f.subject == "all records" else f"On {f.subject}" if f.subject == dates else f"In {f.subject}" if re.search(r"20\d\d$", f.subject) else upper(f.subject)
        text.append(f"{where}{'' if where.startswith(('In', 'On', 'Across')) else ','} you had {totals(f, ask.metrics)}{'' if f.subject == dates else f' ({dates})'}.")
        if f.values["partial"]:
            text.append(f"The records run from {span(f.values['first'], f.values['last'])}, so this covers only part of the period.")
    return " ".join([*text, *(nothing_recorded(f, v) for f in empty)])


def weekdays(ask, v, days):
    metric = "revenue" if "revenue" in ask.metrics else "units"
    quiet = bool(LOWEST.search(ask.text) or re.search(r"\bquiet\w*\b", ask.text, re.I))
    pick = (min if quiet else max)(days, key=lambda f: f.values[metric])
    text = f"{pick.subject} is the {'quietest' if quiet else 'busiest'} day on record, averaging {num(pick.values['units'])} units and INR {num(pick.values['revenue'])}."
    if v.one("weekday_noise"):
        text += " The differences between weekdays are no larger than chance would produce, so do not plan around them."
    return text + "\n" + bullets(f"{f.subject}: {num(f.values['units'])} units on average." for f in days)


def sales_trend(ask, v):
    if e := v.one("no_period"):
        return nothing_recorded(e, v)
    if days := v.all("weekday"):
        return weekdays(ask, v, days)
    rows = v.all("trend")
    if not rows:
        return ("There are not enough sales on record to tell which day is busiest. " if ask.detail.get("period") == "weekday" and v.one("no_sales") else "") + no_sales(v)
    metric = "units" if "units" in ask.metrics else "transactions" if "transactions" in ask.metrics else "revenue"
    period = rows[0].values["period"]

    def name(f):
        d = date.fromisoformat(f.subject)
        return f"{d:%B %Y}" if period == "month" else day(d) if period == "day" else f"the week of {day(d)}"

    def value(f):
        return f"INR {num(f.values['revenue'])}" if metric == "revenue" else f"{num(f.values[metric])} {metric}"
    whole, last = [f for f in rows if not f.values["partial"]] or rows, rows[-1]  # a running month is neither the best nor the worst
    best, worst = max(whole, key=lambda f: f.values[metric]), min(whole, key=lambda f: f.values[metric])
    strong, weak = f"{name(best)} with {value(best)}", f"{name(worst)} with {value(worst)}"
    if LOWEST.search(ask.text):
        text = f"The weakest {period} on record was {weak}. The strongest was {strong}."
    elif BEST.search(ask.text):
        text = f"The strongest {period} on record was {strong}. The weakest was {weak}."
    else:
        text = f"The latest recorded {period}, {name(last)}, had {totals(last)}{' so far, up to ' + day(last.values['until']) if last.values['partial'] else ''}."
        if change := v.one("trend_change"):
            c = change.values["change"]
            which = f"Revenue{' in ' + name(change) if change.subject != last.subject else ''}"
            text += f" {which} was {num(abs(c))}% {'higher' if c > 0 else 'lower'} than the {period} before." if c else f" {which} matched the {period} before."
        text += f" The strongest full {period} was {strong}; the weakest was {weak}." if len(whole) > 1 else ""
    return text + "\n" + bullets(f"{upper(name(f))}: {totals(f)}{' (not a full ' + period + ')' if f.values['partial'] else ''}." for f in rows)


def top_items(ask, v):
    if e := v.one("no_period"):
        return nothing_recorded(e, v)
    rows, by = v.all("product", ask.records.products), ask.detail.get("by", "units")
    kind = "weakest" if ask.detail.get("order") == "bottom" else "best"

    def line(f):
        return f"{num(f.values['units'])} units, INR {num(f.values['revenue'])} ({num(f.values['share'])}% of all {by})"
    if not rows:
        return NO_SALES if v.one("no_sales") else ""
    if ask.records.products:
        text = f"{rows[0].subject} sold {line(rows[0])}." if len(rows) == 1 else bullets(f"**{f.subject}**: {line(f)}." for f in rows)
    elif len(rows) == 1:
        text = f"{rows[0].subject} is your {kind} seller by {by}: {line(rows[0])}."
    else:
        text = f"Your {kind} sellers by {by}:\n" + "\n".join(f"{i}. **{f.subject}**: {line(f)}." for i, f in enumerate(rows, 1))
    past = ask.when and ask.when.start and ask.when.direction == "past"
    return text + ("\n\n" if "\n" in text else " ") + (f"This is for {ask.when.label}." if past else "This covers all recorded sales.")


def sales_forecast(ask, v):
    rows, none, usual = v.all("forecast"), v.one("no_forecast"), v.one("typical_day")
    subject = (none or usual or rows[0]).subject if none or usual else rows[0].values["item"] if rows else None
    item = subject if subject and subject != "all items" else ""
    of, text = f" of {item}" if item else "", []
    if event := next((g for g in ask.gaps if g.startswith("the effect of")), ""):
        text.append(f"I can't tell {event}: neither its date nor its past effect is recorded." + (" This is the ordinary forecast." if rows else ""))
    if none:
        p = none.values
        text.append(f"I can't forecast {item + ' sales' if item else 'sales'} for {ask.when.label if ask.when else 'the coming days'}.")
        text.append(f"The sales records end on {day(p['last'])}, {num(p['age'])} day{'' if p['age'] == 1 else 's'} ago, and a forecast reaches at most 7 days past the last record."
                    if p["reason"] == "stale" else p["text"])
        if (basis := v.one("forecast_basis")) and p["reason"] == "stale":
            text.append(f"There are records for {num(basis.values['dates'])} dates, {span(basis.values['first'], basis.values['last'])}.")
    elif rows:
        first, last, total = rows[0], rows[-1], v.one("forecast_total")

        def band(f):
            return f" (range {num(f.values['low'])} to {num(f.values['high'])})" if f.values["low"] is not None else ""
        if len(rows) == 1:
            text.append(f"Expect about {num(first.values['units'])} units{of} on {day(first.subject)}{band(first)}.")
        elif len({(f.values["units"], f.values["low"], f.values["high"]) for f in rows}) == 1:
            text.append(f"Expect about {num(first.values['units'])} units{of} a day from {span(first.subject, last.subject)}{band(first)}, "
                        f"around {num(total.values['units'])} in total.")
        else:
            text.append(f"Expect around {num(total.values['units'])} units{of} in total from {span(first.subject, last.subject)}:\n"
                        + bullets(f"{day(f.subject)}: about {num(f.values['units'])} units{band(f)}." for f in rows) + "\n\n")
        if usual:
            low, high = usual.values["low"], usual.values["high"]
            places = {"busier than" if f.values["units"] > high else "quieter than" if f.values["units"] < low else "close to" for f in rows}
            if len(places) == 1:
                text.append(f"That is {places.pop()} a usual day.")
        # Accuracy and basis are supporting detail, unless they are what was asked.
        asked = re.search(r"\b(?:reliab\w*|accura\w*|sure|confiden\w*|trust|error|wrong|based|basis|data|records?|how good)\b", ask.text, re.I)
        side = (lambda s: s) if asked else more
        if err := v.one("forecast_error"):
            text.append(side(f"In past tests this forecast was off by {num(err.values['mae'])} units a day on average"
                        + (f", and the actual sales fell inside its range on {num(err.values['held'])}% of the dates." if first.values["low"] is not None else ".")))
        if basis := v.one("forecast_basis"):
            b = basis.values
            text.append(side(f"It uses sales records from {span(b['first'], b['last'])} ({num(b['dates'])} dates).")
                        + (" It is an average of past days, so it can't tell which days will be busy." if b["average"] else ""))
        if limit := v.one("forecast_limit"):
            text.append(f"I can't see further ahead than {day(limit.values['end'])}, because a forecast reaches at most 7 days past the last record.")
    if "revenue" in ask.metrics and rows:
        text.append("Revenue is not forecast, because future prices and the product mix are not known.")
    if usual:
        u = usual.values
        past = (f"\n\nPast records{of}: an average day had {num(u['units'])} units and INR {num(u['revenue'])} in revenue, and most days had "
                f"{num(u['low'])} to {num(u['high'])} units." + (" That is history, not a prediction." if none else ""))
        text.append(past if none else more(past))  # with a forecast, "close to a usual day" already compares it
    return re.sub(r" *\n *(?!- )", "\n", " ".join(text))


# Other

ORDERS = {"feasible_first": "start whatever can be cooked now instead of strictly oldest first", "collaborative": "choose the orders that fit the free stations and stock together",
          "collaborative_protect_stock": "choose orders that keep stock above its reorder level", "replanning": "re-plan the queue each time something changes"}


def what_if(ask, v):
    s = v.one("simulation")
    if not s:
        return v.reason
    text = v.one("simulation_story").values["text"]
    for f in v.all("simulation_option"):
        o = f.values
        text += f" With {o['added']}, about {num(o['completed'])} are finished" + (f" and the average wait is {num(o['wait'])} minutes." if o["wait"] is not None else ".")
    advice = v.one("simulation_advice").values
    if advice["status"] == "recommended" and advice["candidate"] in ORDERS:
        text += f"\n\nOne thing helped in the simulation: {ORDERS[advice['candidate']]}."
        text += f" The drawback: {advice['worse']}." if advice["worse"] else ""
    elif advice["status"] == "human_review" and advice["candidate"]:
        text += "\n\nAnother cooking order did better in the simulation, but a record is missing or a limit is reached, so a person needs to decide."
    else:
        text += more("\n\nCooking the orders in a different sequence does not clearly improve this.", brief_only=True)
    parts = [text + more("\n\nAssumptions:\n" + bullets(f.values["text"] for f in v.all("assumption")) + "\n\n" + advice["text"])]
    if limits := v.all("simulation_limit"):
        parts.append(more(" ".join(f.values["text"] for f in limits)))
    return "\n\n".join([*parts, "This is a simulated outcome, not a prediction. You can compare options on the Try a Scenario page."])


def knowledge(ask, v):
    rows = v.all("passage")
    if not rows:
        return "I found no matching passage in the restaurant documents you can see."
    return "Your restaurant documents say:\n\n" + "\n\n".join(f"> {f.values['text']}\n>\n> *{f.subject}, section {num(f.values['section'])}*" for f in rows)


def unsupported(ask, v):
    labels = [label for label, p in UNRECORDED if p.search(ask.text)]
    if len(labels) > 1 and not re.search(r"\b(?:profit\w*|margins?)\b", ask.text, re.I):  # "payroll costs" is about pay
        labels = [x for x in labels if x != UNRECORDED[0][0]]
    if len(labels) > 1:  # labels such as "reviews or ratings" already contain "or"; a joined list would blur them
        return f"I can't answer that. None of these are recorded here: {'; '.join(labels)}."
    if labels:
        if labels[0].startswith("allergens"):
            return (f"I can't answer that, because {labels[0]} are not recorded here, and L'Atelier has no place to enter them yet. "
                    "Please check every ingredient with the kitchen, and don't serve the dish if you aren't sure.")
        return ("I can't answer that, because weather is not recorded here." if labels == ["weather"]
                else f"I can't answer that, because {labels[0]} are not recorded here, and L'Atelier has no place to enter them yet.")
    return "I can't answer that from this restaurant's records. They cover stock, kitchen stations, orders, staff availability and past sales."


WRITERS = {f.__name__: f for f in (shortages, stock_level, reorder, suppliers, recipes, station_load, order_queue, blocked_orders, order_plan, staffing,
                                   readiness, prepare, waste, sales_today, improve, delay, overview, sales_history, sales_trend, top_items, sales_forecast, what_if, knowledge, unsupported, opening_hours)}
TITLES = {"shortages": "Stock shortages", "stock_level": "Stock", "reorder": "Reordering", "suppliers": "Suppliers", "recipes": "Recipes",
          "station_load": "Kitchen capacity", "order_queue": "Orders", "blocked_orders": "Blocked orders", "order_plan": "What to start", "staffing": "Staff",
          "readiness": "Readiness", "prepare": "What to prepare", "waste": "Waste", "sales_today": "Orders taken", "improve": "What to fix first", "delay": "Delays", "overview": "Overview", "sales_history": "Sales",
          "sales_trend": "Sales trend", "top_items": "Products", "sales_forecast": "Expected sales", "what_if": "Simulation", "knowledge": "Documents",
          "unsupported": "Not available", "opening_hours": "Opening hours", "help": "Help", "advice": "General advice"}
# Gaps that the writers above do not explain themselves.
UNSAID = ("sales by", "the reason", "advice", "a check for", "a sales forecast for each", "past", "future", "a record of", "figures for")


ADVICE = "Your records can't answer this one, so here is general advice from the AI model. It knows nothing about your restaurant."


def small_talk(text):
    """A reply in kind to small talk, and where to go from there. It claims nothing about the restaurant."""
    if FOOD_RISK.search(text):
        return ("I can't tell you whether food is safe, because I can't see how it was stored or handled. **If you are in doubt, don't serve it.** Ask the person responsible for food safety in your kitchen, "
                "or your local food authority. If you throw it away, record it as waste on the Inventory page so that your stock stays right.")
    if LAW_RISK.search(text):
        return ("That is a question about law or tax, and a wrong answer from me could cost you or someone else a lot. Please ask a lawyer, an accountant or your local labour office before you decide. "
                "I can show you what is recorded, for example who is available and which shifts are planned.")
    says = lambda pattern: re.search(pattern, text, re.I)  # noqa: E731
    if says(r"\bthank"):
        return "You're welcome. Ask me anything else about your restaurant."
    if says(r"\bhow are you|\bhow(?:'s| is) it going|nice to meet"):
        return "I'm doing well, thank you for asking. Shall we look at how service is going, what to buy, or who is available?"
    if says(r"\bbye\b|goodbye|see you|good ?night|that(?:'s| is) all"):
        return "Goodbye, and have a good service. I'm here whenever you need me."
    if says(r"\bwho are you|what are you|are you (?:a |an )?(?:human|person|robot|bot|ai|real)"):
        return ("I'm L'Atelier, your restaurant's assistant. I'm software, not a person. I read your records on orders, stock, the kitchen, your team and sales, and explain what they mean. "
                "I never change anything: you decide.")
    if says(r"confused|lost|understand|get it|follow"):
        return "Sorry, let me help. Tell me what you want to know in your own words, for example \"Are we ready for tonight?\" or \"What should I buy?\", and I'll keep it simple."
    if greeting := re.match(r"\W*(good (?:morning|afternoon|evening))\b", text, re.I):
        return f"{greeting[1].capitalize()}! What would you like to know? I can tell you what needs attention, what to buy, or who is available."
    if says(r"^\W*(?:ok(?:ay)?|great|perfect|cool|nice|good|got it|sounds good|well done)"):
        return "Good. Tell me if you want to look at anything else."
    return HELLO


SPOKEN = ("overview", "readiness", "improve", "delay", "blocked_orders", "order_plan", "shortages", "reorder")
WORDS = "zero one two three four five six seven eight nine".split()


def said(n):
    return WORDS[int(n)] if float(n).is_integer() and 0 <= n < len(WORDS) else num(n)


def speak(asks, facts):
    """The situation as a colleague would explain it: what is going on, what it means, what to do first. None when a plain answer says it better.

    Built from the same facts as the answer below it, never by a model, so it cannot say anything that the records do not.
    """
    if len(asks) != 1 or asks[0].topic not in SPOKEN or asks[0].records.ingredients and not asks[0].detail.get("simple") or asks[0].when and asks[0].when.direction != "now" and asks[0].topic != "readiness":
        return None
    topic, v = asks[0].topic, View(facts)
    held, stale = {}, v.one("oldest") if v.one("oldest") and v.one("oldest").values["minutes"] >= 1440 else None
    for f in v.all("blocked"):
        cause = {"insufficient_stock": "there isn't enough {}", "station_full": "the {} is full"}.get(f.values["reason"], "{} has no recipe or station set up").format(f.values["resource"])
        if f.subject not in held.setdefault(cause, []):
            held[cause].append(f.subject)
    stuck = [f"order{'s' if len(o) > 1 else ''} {join(o)} can't start because {cause}" for cause, o in held.items()]
    gaps = [f for f in v.all("minimum") if not f.values["met"]]
    team = [f"you are {said(f.values['minimum'] - f.values['available'])} {f.subject if f.values['minimum'] - f.values['available'] == 1 else f.subject + 's'} short" for f in gaps]
    low = v.low()
    names, short = join(f.subject for f in low), len(low) > 1
    stock = topic in ("shortages", "reorder")
    full, simple = low and stock, bool(asks[0].detail.get("simple"))
    if topic == "order_plan" and not simple:  # the order to start is the answer; what waits is in the list below
        if not v.one("startable"):
            return None
        fresh, old = to_start(v)
        lead = (f"{upper(orders_named(fresh[:1]))} is next" + (", once you have cover: " + join(team) + "." if team else ": stock and a free slot cover it.") if fresh else
                f"{upper(orders_named(old))} could start, but check first that {'it is' if len(old) == 1 else 'they are'} still needed." if old else "Nothing can start yet.")
        return lead + (f" {upper(join(stuck[:2]))}." if stuck else "")
    if topic == "blocked_orders" and not stuck:
        return None
    problems = [] if stock else stuck if topic == "blocked_orders" else [*stuck, *team]  # the order of concerns(), so this never contradicts the ranked list below it
    if not problems and not low:
        return None
    out = []
    if problems:
        opening = {"readiness": "Not quite yet. ", "blocked_orders": "Yes. " if re.match(r"\W*(?:are|is|do|does|have|has|any)\b", asks[0].text, re.I) else ""}.get(topic, "")
        out.append(f"{opening}{upper(join(problems[:4]))}.")
    if low and topic not in ("delay", "blocked_orders", "order_plan"):
        first = low[0]
        gone = [f.subject for f in low if not f.values["quantity"]]
        where = "You are also running low on" if problems else "You can open, but you are running low on" if topic == "readiness" else "You are running low on"
        out.append(f"{where} {names}{f', and {join(gone)} has run out completely' if len(gone) == 1 else f', and {join(gone)} have run out completely' if gone else ''}." +
                   (f" {first.subject} is the most pressing: {have(first)} left, when you want at least {num(first.values['level'])} {first.values['unit']}." if (full or simple) and short and first.values["quantity"] else ""))
    source = v.one("supplier", [low[0].subject]) if low else None
    out_of = next((f.subject for f in low if not f.values["quantity"]), None)
    missing = f"the missing {gaps[0].subject}" if gaps else ""
    if (lacks := next((f.values["resource"] for f in v.all("blocked") if f.values["reason"] == "insufficient_stock"), None)) and not stock:
        out.append(f"I would restock {lacks} first, or offer those guests a dish that doesn't need it." + (f" Then sort out {missing}." if gaps else ""))
    elif out_of and not stock:
        out.append(f"I would reorder {out_of} first, because there is none left." + (f" Then sort out {missing}." if gaps else ""))
    elif stuck and not stock:
        full = next((f.values["resource"] for f in v.all("blocked") if f.values["reason"] == "station_full"), None)
        out.append((f"I would start with the kitchen: until the {full} is free, take orders that use the other stations." if full else "I would add what is missing on the Menu page first.") + (f" Then sort out {missing}." if gaps else ""))
    elif gaps and not stock:
        out.append(f"I would sort out {missing} first: that is below the smallest team you said you can work with.")
    elif low and v.buy():
        out.append(f"I would order {v.buy()[0].subject} first" + (f"; {source.values['supplier']} needs {source.values['lead']} to deliver." if source and v.buy()[0].subject == low[0].subject else "."))
    if stale and topic in ("overview", "delay", "improve"):
        if topic != "delay" or simple:  # the list for a delay already says it
            out.append(f"Order {stale.subject} has been open for {stale.values['long']}: close it if nobody is waiting for it.")
    return " ".join(out)


def write(ask, facts, missing, reason=""):
    """Text for one part of the question. `missing` lists what it could not cover."""
    if ask.topic == "help":
        return IMPORTING if IMPORT_HOW.search(ask.text) else small_talk(ask.text)
    if ask.topic == "advice":
        return ADVICE
    if ask.topic == "recipes" and (none := [m.removeprefix("a recipe for ") for m in ask.gaps if m.startswith("a recipe for")]):
        return f"{upper(join(none))} is not on your menu." + (f" It has {join(f.subject for f in facts if f.kind == 'recipe')}." if any(f.kind == "recipe" for f in facts) else "")
    if ask.topic in ("sales_history", "sales_trend", "top_items", "sales_forecast") and ask.records.dishes:
        return f"The sales history does not cover {join(ask.records.dishes)}. It was recorded for other products."
    if unknown := [m for m in ask.gaps if m.startswith("a stock record")]:
        names = [f.subject for f in facts if f.kind == "stock"]
        return f"There is no {join(x.removeprefix('a ') for x in unknown)}." + (f" The recorded ingredients are {join(names)}." if names else "")
    text = (reason if reason and ask.topic != "what_if" else WRITERS[ask.topic](ask, View(facts, reason))).strip()
    if not text and ask.topic in ("suppliers", "stock_level", "reorder") and not ask.records.ingredients:
        return "I have no record of that ingredient. The Inventory page lists the ones that are recorded."
    if not text:
        return f"I found no {join(missing) or 'matching record'}.".replace("no a ", "no ")
    rest = [m for m in missing if m.startswith(UNSAID)]
    current = [m for m in rest if m.endswith("so these are the current records")]
    rest = [m for m in rest if m not in current]
    if current:  # "this week", "yesterday": only today's figures are kept for this
        text += "\n\nThese are today's figures; " + ("earlier" if current[0].startswith("past") else "future") + " figures for this are not recorded."
    return text + (f"\n\nNot available: {join(rest)}." if rest else "")


def comparison(facts, ask):
    """One line comparing two named periods. It is added to the evidence, so the stated difference can be checked."""
    found = [f for w in ask.compare for f in facts if f.kind == "period" and f.subject == w.label]
    if len(found) != 2:
        return None
    metric = (ask.metrics or ["revenue"])[0]
    low, high = sorted(found, key=lambda f: f.values[metric])
    gap = high.values[metric] - low.values[metric]
    if not gap or not low.values[metric]:
        return None
    if running := next((f for f in found if f.subject.startswith("this ")), None):  # a part of a month against a whole one: compare the days
        whole = next(f for f in found if f is not running)

        def a_day(f):
            days = (min(date.fromisoformat(f.values["end"]), date.fromisoformat(f.values["last"])) - date.fromisoformat(f.values["start"])).days + 1
            return f.values[metric] / max(days, 1)
        a, b, unit = a_day(running), a_day(whole), "INR " if metric == "revenue" else ""
        until = day(min(running.values["end"], running.values["last"]))
        return (f"{upper(running.subject)} is not finished (records up to {until}), so compare an average day: {unit}{num(round(a))}{'' if unit else ' ' + metric} now, "
                f"{unit}{num(round(b))} {whole.subject} ({num(round(abs(a - b) / b * 100, 1))}% {'higher' if a > b else 'lower'}).")
    amount = f"INR {num(gap)} more revenue" if metric == "revenue" else f"{num(gap)} more {metric}"
    return f"{upper(high.subject)} was stronger: {amount} than {low.subject} ({num(round(100 * gap / low.values[metric], 1))}% higher)."


_DATE = re.compile(r"\b(\d{4})-(\d\d)-(\d\d)\b")


def numbers(text):
    text = _DATE.sub(lambda m: f"{m[1]} {int(m[2])} {int(m[3])}", re.sub(r"(?<=\d),(?=\d{3})", "", text))
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}


def grounded(reply, evidence, question=""):
    """True when every figure in the reply is in an evidence line or the question.

    List positions, counts of listed lines and the fixed seven-day forecast limit are the only exceptions.
    """
    listed = len(re.findall(r"^(?:- |\d+\. )", reply, flags=re.M))
    allowed = numbers(" ".join(e.detail for e in evidence)) | numbers(question) | {float(n) for n in range(listed + 1)} | {7.0}
    return numbers(re.sub(r"^\d+\. ", "", reply, flags=re.M)) <= allowed


def suggestions(asks, facts):
    """Follow-up questions this assistant can answer, based on what the answer showed."""
    v, topics, out = View(facts), {a.topic for a in asks}, []
    low = [f.subject for f in v.low()]
    if topics & {"shortages", "stock_level", "readiness", "improve", "overview"} and low:
        out += ["What should I reorder first?", f"Who supplies {low[0]}?"]
    if topics & {"reorder", "suppliers", "recipes"}:
        out += ["Are any orders blocked?", "What if we have a rush?"]
    if topics & {"station_load", "order_queue", "blocked_orders", "delay", "readiness", "improve"}:
        out += ["Which orders should we start first?", "What if we have a rush?"]
    if "order_plan" in topics:
        out += ["What are we running out of?", "Do we have enough staff?"]
    if "staffing" in topics:
        out += ["Are we ready for tonight?", "Can the kitchen take more orders?"]
    if "sales_forecast" in topics:
        out += ["What are our best sellers?", "Which month was strongest?" if v.one("no_forecast") else "Are we ready for tomorrow?"]
    if "prepare" in topics:
        out += ["What should I reorder first?", "Do we have enough staff?"]
    if "sales_today" in topics:
        out += ["Are any orders blocked?", "What needs my attention right now?"]
    if "waste" in topics:
        out += ["What if we have fewer customers?", "Which ingredients are running low?"]
    if topics & {"sales_history", "sales_trend", "top_items"}:
        out += ["Which month was strongest?", "What are our best sellers?", "What sales can we expect this week?"]
    if "what_if" in topics:
        out += ["What should I reorder first?", "Are we ready for tonight?"]
    asked = {a.text.strip(" ?").lower() for a in asks}
    out = out or ["Are we ready for tonight?", "What are we running out of?", "What are our best sellers?"]
    return [s for s in dict.fromkeys(out) if s.strip("?").lower() not in asked][:3]
