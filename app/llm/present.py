"""How an answer is laid out for reading: a short summary, a few cards, ranked issues, compact tables or a comparison (Phase 10B.3).

Everything here comes from the typed facts the written answer was made from, never from a model, and every figure is checked against the
evidence like the text. The written answer stays as it is; a page shows it under "details". Questions in Hindi or Hinglish get the whole
layout in that language. Anything not recorded is left out or named as unknown, never filled in.
"""
import re
from typing import Literal

from pydantic import BaseModel, Field

from app.llm.compose import View, amount, day, grounded, have, join, num, orders_named, pending, said, span, upper
from app.llm.hindi import ROLES, joined

BROAD = ("overview", "improve", "readiness")
STOCK = ("reorder", "shortages", "stock_level")
Tone = Literal["neutral", "good", "warn", "bad"]


class Tile(BaseModel):
    label: str
    value: str
    hint: str = ""
    tone: Tone = "neutral"


class Issue(BaseModel):
    """One thing to deal with, and what would help. Issues are listed most urgent first."""
    title: str
    text: str
    action: str = ""
    urgent: bool
    label: str  # the urgency in words


class Grid(BaseModel):
    title: str
    columns: list[str]
    rows: list[list[str]]
    note: str = ""


class Measure(BaseModel):
    label: str
    before: float | None
    after: float | None
    minutes: bool = False


class Layout(BaseModel):
    lead: str
    tiles: list[Tile] = Field(default_factory=list)
    issues_title: str = ""
    issues: list[Issue] = Field(default_factory=list)
    tables: list[Grid] = Field(default_factory=list)
    comparison_title: str = ""
    names: list[str] = Field(default_factory=list)  # the baseline and the changed situation
    comparison: list[Measure] = Field(default_factory=list)
    points_title: str = ""
    points: list[str] = Field(default_factory=list)
    actions_title: str = ""
    actions: list[str] = Field(default_factory=list)


# Time and deliveries

def days_until(when, today):
    """Days from today to the day asked about; None when the question names no single day."""
    return (when.start - today).days if when and when.start and when.start == when.end and when.direction != "past" else None


def evening(text):
    return bool(re.search(r"\b(?:tonight|evening|dinner)\b", text, re.I))


def arrival(days, say):
    """When something ordered today can be here, from the recorded lead time."""
    if days == 0:
        return say("today", "आज", "aaj")
    if days == 1:
        return say("tomorrow", "कल (आने वाला)", "kal (aane wala)")
    return say(f"in {num(days)} days", f"{num(days)} दिन में", f"{num(days)} din mein")


def speaker(lang):
    return lambda en, hi, roman: {"hi": hi, "hinglish": roman}.get(lang, en)


def role_name(role, lang):
    return ROLES.get(role, role) if lang == "hi" else role


def listing(items, lang):
    return join(items) if lang == "en" else joined(items, lang == "hi")


# Ranked issues

def issues(v, say, lang):
    now, soon = say("Fix first", "पहले यह", "Pehle yeh"), say("Keep an eye on", "ध्यान रखें", "Dhyan rakhein")
    out = []

    def add(title, text, action, urgent):
        out.append(Issue(title=title, text=text, action=action, urgent=urgent, label=now if urgent else soon))

    def stock_issue(f):
        source = v.one("supplier", [f.subject])
        when = arrival(source.values["days"], say) if source else ""
        level = f"{num(f.values['level'])} {f.values['unit']}"
        text = say(f"{have(f)} left; you want at least {level}.", f"{have(f)} बचा है; कम से कम {level} चाहिए।", f"{have(f)} bacha hai; kam se kam {level} chahiye.")
        if v.lacking(f.subject):
            need = v.one("stock_need", [f.subject]).values
            text += say(f" Open orders need {num(need['needed'])} {need['unit']}.", f" खुले ऑर्डर को {num(need['needed'])} {need['unit']} चाहिए।", f" Khule order ko {num(need['needed'])} {need['unit']} chahiye.")
        action = say(f"Order {amount(f)}" + (f"; it arrives {when} at the earliest." if when else "."), f"{amount(f)} मंगाएँ" + (f"; जल्दी से जल्दी {when} आएगा।" if when else "।"),
                     f"{amount(f)} mangaiye" + (f"; jaldi se jaldi {when} aayega." if when else ".")) if f.values["order"] else ""
        add(f.subject, text, action, not f.values["quantity"] or v.lacking(f.subject))

    low = v.low()
    for f in low:
        if not f.values["quantity"] or v.lacking(f.subject):
            stock_issue(f)
    held = {}
    for f in v.all("blocked"):
        held.setdefault((f.values["reason"], f.values["resource"]), []).append(f.subject)
    for (reason, what), orders in held.items():
        orders = list(dict.fromkeys(orders))
        title = say(f"{upper(orders_named(orders))} can't start", f"ऑर्डर {listing(orders, lang)} रुका है", f"Order {listing(orders, lang)} ruka hai")
        if reason == "insufficient_stock":
            add(title, say(f"There isn't enough {what}.", f"{what} काफ़ी नहीं है।", f"{what} kaafi nahi hai."),
                say("Restock it, or offer the guest a dish without it.", "इसे मंगाएँ, या मेहमान को इसके बिना कोई डिश दें।", "Ise mangaiye, ya mehmaan ko iske bina koi dish dein."), True)
        elif reason == "station_full":
            add(title, say(f"The {what} is full.", f"{what} भरा हुआ है।", f"{what} bhara hua hai."),
                say("Until it is free, start orders that use other stations.", "खाली होने तक दूसरे स्टेशन वाले ऑर्डर शुरू करें।", "Khali hone tak doosre station wale order shuru karein."), True)
        else:
            add(title, say(f"{what} has no recipe or station set up.", f"{what} की रेसिपी या स्टेशन दर्ज नहीं है।", f"{what} ki recipe ya station darj nahi hai."),
                say("Add it on the Menu page.", "इसे Menu पेज पर जोड़ें।", "Ise Menu page par jodein."), True)
    for f in v.all("minimum"):
        if not f.values["met"]:
            role, got, need = role_name(f.subject, lang), f.values["available"], f.values["minimum"]
            add(say(f"{upper(said(need - got))} {role}{'' if need - got == 1 else 's'} short", f"{role} कम हैं", f"{upper(role)} kam hain"),
                say(f"{num(got)} available; you need at least {num(need)}.", f"{num(got)} उपलब्ध हैं; कम से कम {num(need)} चाहिए।", f"{num(got)} available hain; kam se kam {num(need)} chahiye."),
                say("Find cover before service.", "सर्विस से पहले किसी को बुलाएँ।", "Service se pehle kisi ko bulaiye."), True)
    for f in low:
        if f.values["quantity"] and not v.lacking(f.subject):
            stock_issue(f)
    if (old := v.one("oldest")) and old.values["minutes"] >= 1440:
        days = num(old.values["minutes"] // 1440)
        long = say(old.values["long"], f"{days} दिन", f"{days} din") if old.values["minutes"] >= 2880 else say("more than a day", "एक दिन से ज़्यादा", "ek din se zyada")
        add(say(f"Order {old.subject} may be forgotten", f"ऑर्डर {old.subject} शायद छूट गया है", f"Order {old.subject} shayad chhoot gaya hai"),
            say(f"It has been open for {long}.", f"यह {long} से खुला है।", f"Yeh {long} se khula hai."),
            say("Close it if nobody is waiting for it.", "अगर कोई इंतज़ार नहीं कर रहा तो इसे बंद करें।", "Agar koi intezaar nahi kar raha to ise band karein."), False)
    for f in v.all("role"):
        if not f.values["available"] and not v.all("minimum", [f.subject]):
            role = role_name(f.subject, lang)
            add(say(f"No {role} available", f"कोई {role} उपलब्ध नहीं", f"Koi {role} available nahi"), say("Nobody with this role is marked available.", "इस काम का कोई व्यक्ति उपलब्ध नहीं दिखाया गया है।", "Is kaam ka koi vyakti available nahi dikhaya gaya hai."),
                say("If someone is here, mark them available under Team.", "अगर कोई है, तो Team पेज पर उपलब्ध करें।", "Agar koi hai, to Team page par available karein."), False)
    named = {f.values["resource"] for f in v.all("blocked")}
    for f in v.all("station"):
        if not f.values["free"] and f.subject not in named:
            add(say(f"{f.subject} is full", f"{f.subject} भरा हुआ है", f"{f.subject} bhara hua hai"), say("It can take no more orders right now.", "अभी और ऑर्डर नहीं ले सकता।", "Abhi aur order nahi le sakta."), "", False)
    return out


def people(v):
    """(available, all) over every role."""
    return [num(sum(f.values[k] for f in v.all("role"))) for k in ("available", "total")]


def tiles(v, say, lang):
    out = []
    if f := v.one("today"):
        out.append(Tile(label=say("Orders today", "आज के ऑर्डर", "Aaj ke order"), value=num(f.values["orders"]), hint=say(f"worth INR {num(f.values['value'])}", f"कुल INR {num(f.values['value'])}", f"kul INR {num(f.values['value'])}")))
    elif v.one("no_today"):
        out.append(Tile(label=say("Orders today", "आज के ऑर्डर", "Aaj ke order"), value=say("None yet", "अभी कोई नहीं", "Abhi koi nahi")))
    if f := v.one("orders"):
        stuck = {b.subject for b in v.all("blocked")}
        out.append(Tile(label=say("Orders waiting", "इंतज़ार में ऑर्डर", "Intezaar mein order"), value=num(f.values["pending"]), tone="warn" if stuck else "neutral",
                        hint=say(f"{num(f.values['preparing'])} being prepared", f"{num(f.values['preparing'])} बन रहे हैं", f"{num(f.values['preparing'])} ban rahe hain")))
    if f := v.one("slots"):
        out.append(Tile(label=say("Kitchen room", "किचन में जगह", "Kitchen mein jagah"), value=say(f"{num(f.values['free'])} of {num(f.values['total'])}", f"{num(f.values['free'])} / {num(f.values['total'])}", f"{num(f.values['free'])} / {num(f.values['total'])}"),
                        hint=say("places free", "जगह खाली", "jagah khali"), tone="neutral" if f.values["free"] else "bad"))
    if f := v.one("stock_summary"):
        out.append(Tile(label=say("Running low", "कम सामान", "Kam saman"), value=say(f"{num(f.values['short'])} of {num(f.values['total'])}", f"{num(f.values['short'])} / {num(f.values['total'])}", f"{num(f.values['short'])} / {num(f.values['total'])}"),
                        hint=say("ingredients", "चीज़ें", "cheezein"), tone="warn" if f.values["short"] else "good"))
    if roles := v.all("role"):
        short = [f for f in v.all("minimum") if not f.values["met"]]
        value = say("Short", "कम", "Kam") if short else say("Covered", "पूरी", "Poori") if v.all("minimum") else say(*[f"{{}} {x} {{}}".format(*people(v)) for x in ("of", "/", "/")])
        out.append(Tile(label=say("Team now", "अभी टीम", "Abhi team"), value=value, tone="bad" if short else "good" if v.all("minimum") else "neutral",
                        hint=", ".join(say(f"{num(f.values['available'])} of {num(f.values['total'])} {role_name(f.subject, lang)}{'s' if f.values['total'] != 1 else ''}", *[f"{role_name(f.subject, lang)} {num(f.values['available'])}/{num(f.values['total'])}"] * 2) for f in roles)))
    if (f := v.one("period")) and f.values["revenue"]:
        out.append(Tile(label=say("Recorded sales", "दर्ज बिक्री", "Darj bikri"), value=f"INR {num(f.values['revenue'])}", hint=span(f.values["start"], f.values["end"]) if lang == "en" else f"{f.values['start']} – {f.values['end']}"))
    return out


def broad(ask, v, say, lang, today):
    found = issues(v, say, lang)
    urgent = [x for x in found if x.urgent]
    rest = len(found) - len(urgent)
    night = evening(ask.text)
    if urgent:
        n = len(urgent)
        lead = say(f"{'Not quite ready yet. ' if ask.topic == 'readiness' else ''}{upper(said(n))} thing{'' if n == 1 else 's'} need{'s' if n == 1 else ''} fixing first" + (f", and {said(rest)} more {'is' if rest == 1 else 'are'} worth watching." if rest else "."),
                   f"{'अभी पूरी तैयारी नहीं है। ' if ask.topic == 'readiness' else ''}पहले {num(n)} चीज़ें ठीक करनी हैं" + (f", और {num(rest)} पर नज़र रखें।" if rest else "।"),
                   f"{'Abhi poori taiyari nahi hai. ' if ask.topic == 'readiness' else ''}Pehle {num(n)} cheezein theek karni hain" + (f", aur {num(rest)} par nazar rakhein." if rest else "."))
    elif found:
        lead = say(f"Nothing is stopping {'service' if ask.topic == 'readiness' else 'work'}. {upper(said(rest))} thing{'' if rest == 1 else 's'} {'is' if rest == 1 else 'are'} worth watching.",
                   f"काम में कोई रुकावट नहीं है। {num(rest)} चीज़ों पर नज़र रखें।", f"Kaam mein koi rukawat nahi hai. {num(rest)} cheezon par nazar rakhein.")
    else:
        lead = say("Nothing in your records needs attention right now.", "आपके रिकॉर्ड में अभी किसी चीज़ पर ध्यान देने की ज़रूरत नहीं है।", "Aapke record mein abhi kisi cheez par dhyan dene ki zaroorat nahi hai.")
    points = []
    if ask.topic == "readiness" and (days_until(ask.when, today) == 0 or not ask.when):
        late = [f for f in v.buy() if (s := v.one("supplier", [f.subject])) and s.values["days"] > 0]
        if late:
            names = listing((f.subject for f in late), lang)
            points.append(say(f"A delivery of {names} ordered now will not be here {'tonight' if night else 'today'}.", f"अभी मंगाया गया {names} आज नहीं पहुँचेगा।", f"Abhi mangaya gaya {names} aaj nahi pahunchega."))
    return Layout(lead=lead, tiles=tiles(v, say, lang), issues_title=say("What to deal with, most urgent first", "क्या करना है, सबसे ज़रूरी पहले", "Kya karna hai, sabse zaroori pehle") if found else "", issues=found,
                  points_title=say("Good to know", "ध्यान दें", "Dhyan dein") if points else "", points=points)


# Stock and purchases

def needs_table(v, names, say, lang, night):
    """What open orders take from stock: the only need for today that is recorded."""
    rows = []
    for f in v.all("stock_need", names):
        stock = v.one("stock", [f.subject])
        rows.append([f.subject, have(stock), f"{num(f.values['needed'])} {f.values['unit']}", say("Not enough", "काफ़ी नहीं", "Kaafi nahi") if f.values["short"] else say("Enough", "काफ़ी है", "Kaafi hai")])
    return Grid(title=say(f"Needed {'tonight' if night else 'today'}, for open orders", "आज के खुले ऑर्डर के लिए", "Aaj ke khule order ke liye"),
                columns=[say("Ingredient", "सामान", "Saman"), say("In stock", "स्टॉक में", "Stock mein"), say("Orders need", "ऑर्डर को चाहिए", "Order ko chahiye"), say("Covered?", "पूरा पड़ेगा?", "Poora padega?")], rows=rows) if rows else None


def order_table(v, rows, say, lang, title):
    suppliers = {f.subject: v.one("supplier", [f.subject]) for f in rows}
    columns = [say("Ingredient", "सामान", "Saman"), say("Left", "बचा है", "Bacha hai"), say("Keep at least", "कम से कम", "Kam se kam"), say("Order", "मंगाएँ", "Mangaiye")]
    known = any(suppliers.values())
    if known:
        columns += [say("Supplier", "सप्लायर", "Supplier"), say("Earliest arrival", "कब तक आएगा", "Kab tak aayega")]
    unknown = say("Not recorded", "दर्ज नहीं", "Darj nahi")
    lines = []
    for f in rows:
        s = suppliers[f.subject]
        lines.append([f.subject, have(f), f"{num(f.values['level'])} {f.values['unit']}", amount(f) if f.values["order"] else "–",
                      *([s.values["supplier"] if s else unknown, upper(arrival(s.values["days"], say)) if s else unknown] if known else [])])
    return Grid(title=title, columns=columns, rows=lines,
                note=say("Arrival if you order today, by each supplier's recorded delivery time.", "अगर आज मंगाएँ, तो सप्लायर के दर्ज समय के अनुसार।", "Agar aaj mangayein, to supplier ke darj samay ke anusaar.") if known else "") if rows else None


def today_lead(v, buy, say, lang, night):
    """What stock does for today, and that a purchase with a lead time cannot help today."""
    en, hi, roman = ("tonight", "आज रात", "aaj raat") if night else ("today", "आज", "aaj")
    needs = v.all("stock_need")
    short = [f for f in needs if f.values["short"]]
    sources = {f.subject: v.one("supplier", [f.subject]) for f in [*short, *buy]}
    late = [f for f in buy if sources[f.subject] and sources[f.subject].values["days"] > 0]
    if short:
        names = listing((f.subject for f in short), lang)
        in_time = [f.subject for f in short if sources[f.subject] and sources[f.subject].values["days"] == 0]
        lead = say(f"You don't have enough {names} for {en}'s open orders.", f"{hi} के खुले ऑर्डर के लिए {names} काफ़ी नहीं है।", f"{upper(roman)} ke khule order ke liye {names} kaafi nahi hai.")
        if len(in_time) < len(short):
            lead += say(" A normal delivery comes too late, so get it another way today or offer dishes without it.", " आम डिलीवरी देर से आएगी, इसलिए आज कहीं और से लाएँ या इसके बिना वाली डिश दें।",
                        " Normal delivery der se aayegi, isliye aaj kahin aur se laiye ya iske bina wali dish dein.")
        else:
            lead += say(" Your supplier can still deliver it today if you order now.", " अभी मंगाएँ तो सप्लायर आज ही पहुँचा सकता है।", " Abhi mangayein to supplier aaj hi pahuncha sakta hai.")
        return lead
    lead = (say(f"Stock covers {en}'s open orders, so there is nothing you must buy for them.", f"{hi} के खुले ऑर्डर के लिए सामान काफ़ी है, उनके लिए कुछ ख़रीदना ज़रूरी नहीं।", f"{upper(roman)} ke khule order ke liye saman kaafi hai, unke liye kuch khareedna zaroori nahi.")
            if needs else say("No open order needs stock right now.", "अभी किसी खुले ऑर्डर को सामान नहीं चाहिए।", "Abhi kisi khule order ko saman nahi chahiye."))
    if late:
        names, days = listing((f.subject for f in late), lang), {sources[f.subject].values["days"] for f in late}
        when = arrival(min(days), say)
        they = len(late) > 1
        lead += say(f" Still order {names} now: {'they arrive' if they else 'it arrives'} {when} at the earliest, for the days after.", f" फिर भी {names} अभी मंगाएँ: जल्दी से जल्दी {when} आएगा, यानी आगे के दिनों के लिए।",
                    f" Phir bhi {names} abhi mangaiye: jaldi se jaldi {when} aayega, yaani aage ke dinon ke liye.")
    elif buy:
        names = listing((f.subject for f in buy), lang)
        lead += say(f" {names} should still be reordered.", f" फिर भी {names} मंगाना चाहिए।", f" Phir bhi {names} mangana chahiye.")
    return lead


def only_open(say):
    return say("This counts open orders only. How many more guests will come is not recorded.", "इसमें सिर्फ़ खुले ऑर्डर गिने गए हैं। और कितने मेहमान आएँगे, यह दर्ज नहीं है।", "Ismein sirf khule order gine gaye hain. Aur kitne mehmaan aayenge, yeh darj nahi hai.")


def stock(ask, v, say, lang, today):
    names, buy = ask.records.ingredients, v.buy(ask.records.ingredients)
    if not v.all("stock", names):
        return None
    later = say("Order now for the coming days", "आने वाले दिनों के लिए अभी मंगाएँ", "Aane wale dinon ke liye abhi mangaiye")
    if days_until(ask.when, today) == 0:
        night = evening(ask.text)
        view = View([f for f in v.facts if not names or f.subject in names])
        tables = [needs_table(v, names, say, lang, night), order_table(v, buy, say, lang, later)]
        return Layout(lead=today_lead(view, buy, say, lang, night), tables=[t for t in tables if t], points=[only_open(say)])
    rows = buy if ask.topic == "reorder" else v.low(names) if ask.topic == "shortages" else v.all("stock", names)
    if ask.topic == "shortages" and not rows or ask.topic == "reorder" and not rows:
        return Layout(lead=say("Nothing needs reordering: stock is at or above the level you want to keep.", "कुछ मंगाने की ज़रूरत नहीं: सामान तय मात्रा पर या उससे ऊपर है।", "Kuch mangane ki zaroorat nahi: saman tay matra par ya usse upar hai."))
    worst = rows[0]
    low = v.low(names)
    if ask.topic == "stock_level":
        lead = (say(f"{listing((f.subject for f in low), lang)} {'is' if len(low) == 1 else 'are'} below the level you want to keep.", f"{listing((f.subject for f in low), lang)} तय मात्रा से कम है।", f"{listing((f.subject for f in low), lang)} tay matra se kam hai.")
                if low else say("Everything is at or above the level you want to keep.", "सब कुछ तय मात्रा पर या उससे ऊपर है।", "Sab kuch tay matra par ya usse upar hai."))
    else:
        others = [f.subject for f in rows[1:]]
        out = not worst.values["quantity"]
        reason = (say("it has run out", "यह ख़त्म हो गया है", "yeh khatam ho gaya hai") if out else say("open orders need more than you have", "खुले ऑर्डर को इससे ज़्यादा चाहिए", "khule order ko isse zyada chahiye") if v.lacking(worst.subject)
                  else say("it is the furthest below the level you want", "यह तय मात्रा से सबसे नीचे है", "yeh tay matra se sabse neeche hai") if worst.values["low"] else say("open orders will use it up", "खुले ऑर्डर में यह लग जाएगा", "khule order mein yeh lag jayega"))
        lead = say(f"Order {worst.subject} first: {reason}.", f"पहले {worst.subject} मंगाएँ: {reason}।", f"Pehle {worst.subject} mangaiye: {reason}.")
        if others:
            lead += say(f" Then {listing(others, lang)}.", f" फिर {listing(others, lang)}।", f" Phir {listing(others, lang)}.")
    title = {"reorder": say("What to order", "क्या मंगाना है", "Kya mangana hai"), "shortages": say("Running low", "कम सामान", "Kam saman")}.get(ask.topic, say("Your stock", "आपका सामान", "Aapka saman"))
    note = [say("The amounts cover open orders and refill to the level you want. New orders would need more.", "यह मात्रा खुले ऑर्डर और तय मात्रा पूरी करती है। नए ऑर्डर के लिए और चाहिए होगा।", "Yeh matra khule order aur tay matra poori karti hai. Naye order ke liye aur chahiye hoga.")] if ask.topic == "reorder" else []
    return Layout(lead=lead, tables=[order_table(v, rows, say, lang, title)], points=note)


def prepare(ask, v, say, lang, today):
    if not v.all("stock"):
        return None
    ahead, buy, tables, points, night = days_until(ask.when, today), v.buy(), [], [], evening(ask.text)
    if ahead == 0:
        lead = today_lead(v, buy, say, lang, night)
        tables.append(needs_table(v, [], say, lang, night))
    elif not buy:
        lead = say("Stock is in good shape: nothing needs ordering.", "सामान ठीक है: कुछ मंगाने की ज़रूरत नहीं।", "Saman theek hai: kuch mangane ki zaroorat nahi.")
    else:
        lead = say(f"Order {listing((f.subject for f in buy), lang)} today.", f"{listing((f.subject for f in buy), lang)} आज ही मंगाएँ।", f"{listing((f.subject for f in buy), lang)} aaj hi mangaiye.")
        timed = [(f, s.values["days"]) for f in buy if (s := v.one("supplier", [f.subject]))]
        if ahead and timed:
            late, edge = [f.subject for f, d in timed if d > ahead], [f.subject for f, d in timed if d == ahead]
            if late:
                lead += say(f" {listing(late, lang)} will still arrive too late for that day.", f" {listing(late, lang)} फिर भी उस दिन तक नहीं पहुँचेगा।", f" {listing(late, lang)} phir bhi us din tak nahi pahunchega.")
            elif edge:
                lead += say(f" {'It arrives' if len(edge) == 1 else 'They arrive'} {arrival(ahead, say)} at the earliest, on the day you need {'it' if len(edge) == 1 else 'them'}, so ask the supplier for a time.", " यह उसी दिन पहुँचेगा जिस दिन चाहिए, इसलिए सप्लायर से समय पूछ लें।", " Yeh usi din pahunchega jis din chahiye, isliye supplier se samay poochh lein.")
            else:
                lead += say(" It can be here in time.", " यह समय पर आ सकता है।", " Yeh samay par aa sakta hai.")
    tables.append(order_table(v, buy, say, lang, say("Order now for the coming days", "आने वाले दिनों के लिए अभी मंगाएँ", "Aane wale dinon ke liye abhi mangaiye") if ahead == 0 else say("What to order", "क्या मंगाना है", "Kya mangana hai")))
    if dishes := sorted(v.all("portions"), key=lambda f: f.values["portions"]):
        tables.append(Grid(title=say("What your stock can make", "इस सामान से क्या बन सकता है", "Is saman se kya ban sakta hai"), columns=[say("Dish", "डिश", "Dish"), say("Portions", "प्लेट", "Plate"), say("Runs out first", "पहले ख़त्म होगा", "Pehle khatam hoga")],
                           rows=[[f.subject, num(f.values["portions"]), f.values["limit"]] for f in dishes],
                           note=say("Each dish is counted alone. Dishes that share an ingredient make fewer together.", "हर डिश अलग गिनी गई है। एक ही सामान वाली डिश साथ में कम बनेंगी।", "Har dish alag gini gayi hai. Ek hi saman wali dish saath mein kam banengi.")))
    for f in v.all("forecast"):
        points.append(say(f"Expected on {day(f.subject)}: about {num(f.values['units'])} portions in total. This is an estimate from past sales.", f"{f.subject} का अनुमान: कुल लगभग {num(f.values['units'])} प्लेट। यह पुरानी बिक्री से लगाया अंदाज़ा है।", f"{f.subject} ka anumaan: kul lagbhag {num(f.values['units'])} plate. Yeh purani bikri se lagaya andaza hai."))
    for f in v.all("minimum"):
        if not f.values["met"]:
            role = role_name(f.subject, lang)
            points.append(say(f"Team: only {num(f.values['available'])} of the {num(f.values['minimum'])} {role}s you need are available now.", f"टीम: {role} अभी {num(f.values['available'])} हैं, कम से कम {num(f.values['minimum'])} चाहिए।", f"Team: {role} abhi {num(f.values['available'])} hain, kam se kam {num(f.values['minimum'])} chahiye."))
    if v.one("orders") and v.one("orders").values["pending"]:
        o = v.one("orders").values
        points.append(say(upper(pending(v)), f"{num(o['pending'])} ऑर्डर इंतज़ार में हैं और {num(o['preparing'])} बन रहे हैं।", f"{num(o['pending'])} order intezaar mein hain aur {num(o['preparing'])} ban rahe hain."))
    points.append(only_open(say))
    return Layout(lead=lead, tables=[t for t in tables if t], points_title=say("Also keep in mind", "यह भी ध्यान रखें", "Yeh bhi dhyan rakhein"), points=points)


# Simulation

ADVICE = {"feasible_first": ("Start whatever can be cooked now, instead of strictly oldest first.", "पुराने क्रम के बजाय, जो अभी बन सकता है वह पहले शुरू करें।", "Purane kram ke bajaye, jo abhi ban sakta hai woh pehle shuru karein."),
          "collaborative": ("Choose the orders that fit the free stations and stock together.", "वे ऑर्डर चुनें जो खाली स्टेशन और सामान दोनों में फ़िट हों।", "Woh order chunein jo khali station aur saman dono mein fit hon."),
          "collaborative_protect_stock": ("Choose orders that keep stock above its reorder level.", "ऐसे ऑर्डर चुनें जिनसे सामान तय मात्रा से नीचे न जाए।", "Aise order chunein jinse saman tay matra se neeche na jaye."),
          "replanning": ("Look at the order of work again each time something changes.", "कुछ भी बदले तो काम का क्रम फिर से देखें।", "Kuch bhi badle to kaam ka kram phir se dekhein.")}


def simulation(ask, v, say, lang, today):
    s, usual = v.one("simulation"), v.one("simulation_usual")
    if not s or not s.values["orders"]:
        return None
    p, story = s.values, v.one("simulation_story").values["text"]
    hours = num(p["minutes"] / 60)
    wait = lambda n: say(f"{num(n)} minute{'' if n == 1 else 's'}", f"{num(n)} मिनट", f"{num(n)} minute")  # noqa: E731
    share = (f"{num(p['completed'])} of {num(p['orders'])}", f"{num(p['orders'])} में से लगभग {num(p['completed'])}", f"{num(p['orders'])} mein se lagbhag {num(p['completed'])}")
    verdict = re.match(r".*?[.](?=\s|$)", story)[0]  # the first sentence of the written outcome
    lead = say(f"{verdict} About {share[0]} orders would be finished in {hours} hours.", f"{hours} घंटे में {share[1]} ऑर्डर पूरे होंगे।", f"{hours} ghante mein {share[2]} order poore honge.")
    if p["wait"] is not None:
        lead += say(f" Guests' orders would wait about {wait(p['wait'])} to be started.", f" हर ऑर्डर शुरू होने से पहले औसतन {wait(p['wait'])} रुकेगा।", f" Har order shuru hone se pehle ausatan {wait(p['wait'])} rukega.")
    rows, names = [], []
    if usual and usual.values.get("orders") is not None:
        u = usual.values
        names = [say(u["title"], "बिना इस बदलाव के", "Bina is badlav ke"), say("With this change", "इस बदलाव के साथ", "Is badlav ke saath")]
        rows = [Measure(label=say("Orders to cook", "बनाने वाले ऑर्डर", "Banane wale order"), before=u["orders"], after=p["orders"]), Measure(label=say("Orders finished", "पूरे हुए ऑर्डर", "Poore hue order"), before=u["completed"], after=p["completed"]),
                Measure(label=say("Average wait before cooking", "बनने से पहले औसत इंतज़ार", "Banne se pehle ausat intezaar"), before=u["wait"], after=p["wait"], minutes=True),
                Measure(label=say("Stuck at the end, for lack of stock or staff", "अंत में रुके ऑर्डर (सामान या स्टाफ़ की कमी)", "Ant mein ruke order (saman ya staff ki kami)"), before=u["blocked"], after=p["blocked"])]
    boxes = [] if rows else [Tile(label=say("Orders finished", "पूरे हुए ऑर्डर", "Poore hue order"), value=say(share[0], f"{num(p['completed'])} / {num(p['orders'])}", f"{num(p['completed'])} / {num(p['orders'])}"))]
    impacts, actions = [], []
    if rows and p["wait"] is not None and u["wait"] is not None and p["wait"] != u["wait"]:
        impacts.append(say(f"Waiting time goes from about {num(u['wait'])} to {wait(p['wait'])}.", f"इंतज़ार लगभग {num(u['wait'])} से {wait(p['wait'])} हो जाता है।", f"Intezaar lagbhag {num(u['wait'])} se {wait(p['wait'])} ho jata hai."))
    if p["blocked"]:
        impacts.append(say(f"About {num(p['blocked'])} order{'' if p['blocked'] == 1 else 's'} could not be cooked because stock or staff is missing.", f"लगभग {num(p['blocked'])} ऑर्डर सामान या स्टाफ़ की कमी से नहीं बन पाएँगे।", f"Lagbhag {num(p['blocked'])} order saman ya staff ki kami se nahi ban payenge."))
    low = v.one("simulation_low")
    if low and low.values["names"]:
        names_low = low.values["names"] if lang == "en" else low.values["names"].replace(" and ", " और " if lang == "hi" else " aur ")
        impacts.append(say(f"{names_low} would end below the level you want to keep.", f"{names_low} तय मात्रा से नीचे चला जाएगा।", f"{names_low} tay matra se neeche chala jayega."))
        actions.append(say(f"Ask whether your supplier can still bring {names_low} today. If not, get it another way.", f"सप्लायर से पूछें कि {names_low} आज आ सकता है या नहीं। नहीं तो कहीं और से लाएँ।", f"Supplier se poochhein ki {names_low} aaj aa sakta hai ya nahi. Nahi to kahin aur se laiye.")
                       if days_until(ask.when, today) == 0 else say(f"Have more {names_low} in stock before then.", f"उससे पहले {names_low} का स्टॉक बढ़ाएँ।", f"Usse pehle {names_low} ka stock badhaiye."))
    for f in v.all("simulation_option"):
        o = f.values
        if lang == "en":
            actions.append(f"With {o['added']}, about {num(o['completed'])} orders would be finished.")
    advice = v.one("simulation_advice").values
    if advice["status"] == "recommended" and advice["candidate"] in ADVICE:
        actions.append(say(*ADVICE[advice["candidate"]]) + (f" The drawback: {advice['worse']}." if advice["worse"] and lang == "en" else ""))
    elif advice["status"] == "human_review" and advice["candidate"]:
        actions.append(say("Cooking in a different order did better here, but some records for it are missing or a limit is reached. Look at it on Try a Scenario before you decide.", "ऑर्डर दूसरे क्रम से बनाना यहाँ बेहतर रहा, पर इसके कुछ रिकॉर्ड नहीं हैं या कोई सीमा आ गई है। फ़ैसले से पहले Try a Scenario पेज पर देखें।",
                           "Order doosre kram se banana yahan behtar raha, par iske kuch record nahi hain ya koi seema aa gayi hai. Faisle se pehle Try a Scenario page par dekhein."))
    if rows and (usually := re.search(r"assumed to be ([\d.]+) orders an hour", story)):
        impacts.append(say(f"The ordinary period is an assumption: {usually[1]} orders an hour.", f"तुलना वाला सामान्य समय माना हुआ है: घंटे में {usually[1]} ऑर्डर।", f"Tulna wala aam samay maana hua hai: ghante mein {usually[1]} order."))
    if assumed := re.search(r"This assumes your minimum team is present: (.+?)\.(?:\s|$)", story):
        impacts.append(say(f"This assumes your minimum team is present: {assumed[1]}.", "इसमें माना गया है कि आपकी न्यूनतम टीम मौजूद है, जो अभी नहीं है।", "Ismein maana gaya hai ki aapki minimum team maujood hai, jo abhi nahi hai."))
    return Layout(lead=lead, tiles=boxes, comparison_title=say("Compared with no change", "बिना बदलाव से तुलना", "Bina badlav se tulna") if rows else "", names=names, comparison=rows,
                  points_title=say("What it means for you", "आपके लिए मतलब", "Aapke liye matlab") if impacts else "", points=impacts, actions_title=say("What would help", "क्या मदद करेगा", "Kya madad karega") if actions else "", actions=actions)


WRITERS = {**dict.fromkeys(BROAD, broad), **dict.fromkeys(STOCK, stock), "prepare": prepare, "what_if": simulation}


def flat(layout):
    """Every word and figure of a layout as text, for the evidence check."""
    return "\n".join([layout.lead, *(f"{t.value} {t.hint}" for t in layout.tiles), *(f"- {i.title} {i.text} {i.action}" for i in layout.issues), *(" | ".join(r) for g in layout.tables for r in g.rows),
                      *(f"{'' if m.before is None else num(m.before)} {'' if m.after is None else num(m.after)}" for m in layout.comparison), *layout.points, *layout.actions])


def layout(answer, today):
    """The layout of one answer, or None when plain text says it better or a figure could not be traced."""
    asks = answer.intent.asks if answer.intent else []
    if len(asks) != 1 or answer.completion not in ("complete", "partial") or asks[0].topic not in WRITERS:
        return None
    ask = asks[0]
    if any(ask.detail.get(k) for k in ("simple", "why", "advice", "enough", "more")) or ask.topic == "stock_level" and ask.records.ingredients or any(answer.reply.startswith(x) for x in ("There is no ", "I have no record")):
        return None
    if re.search(r"\benough\b", ask.text, re.I) or ask.when and ask.when.direction == "past":
        return None
    out = WRITERS[ask.topic](ask, View(answer.facts), speaker(answer.language), answer.language, today)
    if out and answer.detail == "brief":
        out.tiles, out.issues, out.points = [], out.issues[:3], out.points[:1]
    hours = " ".join(num(f.values["minutes"] / 60) for f in answer.facts if f.kind == "simulation") + " " + " ".join(num(f.values["minutes"] // 1440) for f in answer.facts if f.kind == "oldest")
    hours += " " + " ".join(people(View(answer.facts)))
    known = " ".join(r.action for r in answer.recommendations)
    return out if out and grounded(flat(out), answer.evidence, f"{ask.text} {known} {hours}") else None


# What is uncertain or missing, in everyday words

def notes(answer):
    """Limits of an answer as a person would say them. The exact list stays under the advanced section."""
    say = speaker(answer.language)
    out = []
    for part in answer.parts:
        for m in part.missing:
            out.append(plain(m, say, answer.language))
    kinds = {f.kind for f in answer.facts}
    topics = {p.topic for p in answer.parts}
    if "forecast" in kinds and topics & {"sales_forecast", "prepare"}:
        out.append(say("Expected sales are an estimate with a range, not a promise.", "अपेक्षित बिक्री एक अंदाज़ा है, वादा नहीं।", "Expected bikri ek andaza hai, waada nahi."))
    if "simulation" in kinds:
        out.append(say("This was tried out on a copy of your records. Real service will differ.", "यह आपके रिकॉर्ड की कॉपी पर आज़माया गया है। असल में नतीजा अलग हो सकता है।", "Yeh aapke record ki copy par aazmaya gaya hai. Asal mein nateeja alag ho sakta hai."))
    if "no_shift" in kinds and topics & {"readiness", "overview", "improve"}:
        out.append(say("No shifts are recorded for this time, so the team shown is who is marked available now.", "इस समय की कोई शिफ़्ट दर्ज नहीं है, इसलिए वही टीम दिखती है जो अभी उपलब्ध है।", "Is samay ki koi shift darj nahi hai, isliye wahi team dikhti hai jo abhi available hai."))
    if "no_minimum" in kinds and topics & {"readiness", "overview", "improve"}:
        out.append(say("You have not set how many people each role needs, so I can't judge whether the team is big enough.", "हर काम के लिए कितने लोग चाहिए, यह तय नहीं है, इसलिए टीम काफ़ी है या नहीं, कहा नहीं जा सकता।", "Har kaam ke liye kitne log chahiye, yeh tay nahi hai, isliye team kaafi hai ya nahi, kaha nahi ja sakta."))
    if "readiness" in topics:
        out.append(say("How many guests to expect is not recorded.", "कितने मेहमान आएँगे, यह दर्ज नहीं है।", "Kitne mehmaan aayenge, yeh darj nahi hai."))
    out += [x for x in (limit(t, say) for t in answer.limitations) if x]
    return list(dict.fromkeys(out))


def limit(text, say):
    if text.startswith("The local model was unavailable"):
        return say("I could only understand clear, simple wording this time.", "इस बार मैं सिर्फ़ साफ़, आसान शब्द समझ सका।", "Is baar main sirf saaf, aasan shabd samajh saka.")
    return text


def plain(m, say, lang):
    """One missing record in everyday words."""
    if m == "a forecast for the dates asked about":
        return say("I can't estimate how busy it will be: there are not enough recent sales records.", "कितनी भीड़ होगी, इसका अंदाज़ा नहीं लग सकता: हाल की बिक्री के रिकॉर्ड काफ़ी नहीं हैं।", "Kitni bheed hogi, iska andaza nahi lag sakta: haal ki bikri ke record kaafi nahi hain.")
    if m == "a forecast for the later dates":
        return say("The estimate does not reach the later dates.", "अंदाज़ा बाद की तारीख़ों तक नहीं जाता।", "Andaza baad ki tareekhon tak nahi jata.")
    if m == "a recorded shift for that date":
        return say("No shifts are recorded for that day, so the team shown is who is marked available now.", "उस दिन की कोई शिफ़्ट दर्ज नहीं है, इसलिए वही टीम दिखती है जो अभी उपलब्ध है।", "Us din ki koi shift darj nahi hai, isliye wahi team dikhti hai jo abhi available hai.")
    if m == "certainty that this is what you meant":
        return say("I may have misunderstood you. If this is not what you meant, please ask in other words.", "हो सकता है मैंने ग़लत समझा हो। अगर ऐसा है, तो दूसरे शब्दों में पूछें।", "Ho sakta hai maine galat samjha ho. Agar aisa hai, to doosre shabdon mein poochhein.")
    if m == "a recorded cause":
        return say("Your records do not show a cause.", "आपके रिकॉर्ड में कोई वजह नहीं दिखती।", "Aapke record mein koi wajah nahi dikhti.")
    if m == "revenue expectations":
        return say("Expected income can't be estimated, only the number of portions.", "आमदनी का अंदाज़ा नहीं लग सकता, सिर्फ़ प्लेट की संख्या का।", "Aamdani ka andaza nahi lag sakta, sirf plate ki sankhya ka.")
    if m.endswith("so these are the current records"):
        return say("Only the situation right now is recorded, so this is how things stand today.", "सिर्फ़ अभी की स्थिति दर्ज है, इसलिए यह आज का हाल है।", "Sirf abhi ki sthiti darj hai, isliye yeh aaj ka haal hai.")
    if failed := re.match(r"the (\w+) report, which failed", m):
        name = {"inventory": "stock", "demand": "sales", "staff": "team"}.get(failed[1], failed[1])
        return say(f"The {name} records could not be read just now. Please try again.", "कुछ रिकॉर्ड अभी नहीं पढ़े जा सके। फिर से कोशिश करें।", "Kuch record abhi nahi padhe ja sake. Phir se koshish karein.")
    if m == "sales records from before L'Atelier":
        return say("Past sales have not been imported, so only orders taken in L'Atelier are counted.", "पुरानी बिक्री जोड़ी नहीं गई है, इसलिए सिर्फ़ L'Atelier में लिए गए ऑर्डर गिने गए हैं।", "Purani bikri jodi nahi gayi hai, isliye sirf L'Atelier mein liye gaye order gine gaye hain.")
    if m in ("sales records", "demand records") or m.startswith("sales records for the whole"):
        return say("Sales are not recorded for the whole time, so sales may be incomplete here." if "whole" in m else "No past sales are recorded, so I can't say how sales are doing.",
                   "पुरानी बिक्री पूरी दर्ज नहीं है।" if "whole" in m else "पुरानी बिक्री दर्ज नहीं है, इसलिए बिक्री का हाल नहीं बता सकता।", "Purani bikri poori darj nahi hai." if "whole" in m else "Purani bikri darj nahi hai, isliye bikri ka haal nahi bata sakta.")
    if lang == "en":
        return f"Not in your records: {m.removeprefix('a record of ')}."
    return say("", "कुछ जानकारी आपके रिकॉर्ड में नहीं है।", "Kuch jaankari aapke record mein nahi hai.")
