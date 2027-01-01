"""Questions in Hindi, in Devanagari or in Latin letters ("paneer kitna bacha hai"), for Ask L'Atelier (Phase 10B.1).

Fixed rules turn a question into the English question it means; the assistant then reads, checks and cites exactly as it does for English, and
the page shows how the question was read. Wording that no rule knows is asked about, never guessed: no model is involved. A short Hindi
summary is put together from the checked facts; the details below it stay in English.
"""
import re
from dataclasses import dataclass, field

from app.llm.compose import View, have, num

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# Devanagari words by the spelling the rules use. Anything else is kept, so a name that is not listed is reported as not recorded.
WORDS = {roman: words.split() for roman, words in {
    "kya": "क्या", "kaun": "कौन कौनसा कौनसी कौनसे", "kitna": "कितना कितनी कितने", "kab": "कब", "kyun": "क्यों क्यूँ क्यूं", "kaise": "कैसे", "kaisa": "कैसा कैसी", "kahan": "कहाँ कहां",
    "hai": "है हैं", "aaj": "आज", "kal": "कल", "parson": "परसों", "abhi": "अभी", "beeta": "बीता बीते पिछला पिछले पिछली", "aane": "आने अगला अगले अगली", "wala": "वाला वाले वाली", "hafta": "हफ्ता हफ्ते हफ़्ते सप्ताह", "mahina": "महीना महीने",
    "stock": "स्टॉक स्टाक", "saman": "सामान माल सामग्री", "kam": "कम", "khatam": "खत्म ख़त्म", "bacha": "बचा बची बचे", "chahiye": "चाहिए चाहिये", "mangana": "मंगाना मँगाना मंगवाना मंगाएं मंगाएँ मंगाऊँ", "kharidna": "खरीदना ख़रीदना खरीदें",
    "order": "ऑर्डर आर्डर", "aaya": "आया आए आये आई", "ruka": "रुका रुके रुकी अटका अटके अटकी फंसा फंसे", "baaki": "बाकी बाक़ी पेंडिंग", "der": "देर देरी", "pehle": "पहले पहला", "banana": "बनाना बनाएं बनाएँ", "ban": "बन",
    "bikri": "बिक्री सेल सेल्स", "kamai": "कमाई आमदनी धंधा", "bika": "बिका बिके बिकी", "bikta": "बिकता बिकती बिकते", "sabse": "सबसे", "zyada": "ज्यादा ज़्यादा अधिक", "munafa": "मुनाफा मुनाफ़ा फायदा नुकसान",
    "staff": "स्टाफ स्टाफ़ कर्मचारी", "log": "लोग", "waiter": "वेटर", "chef": "शेफ रसोइया", "kaafi": "काफी काफ़ी पर्याप्त", "kitchen": "किचन रसोई", "busy": "व्यस्त बिज़ी", "khali": "खाली ख़ाली", "bhara": "भरा भरी",
    "taiyar": "तैयार", "taiyari": "तैयारी", "liye": "लिए", "barbad": "बर्बाद बरबाद", "phenka": "फेंका फेंकी फेंकना", "khana": "खाना", "kisse": "किससे", "agar": "अगर", "bheed": "भीड़ अचानक", "dhyan": "ध्यान", "dikkat": "दिक्कत समस्या परेशानी", "zaroori": "ज़रूरी जरूरी",
    "supplier": "सप्लायर", "nahi": "नहीं", "sakta": "सकता सकते सकती", "hoga": "होगा होगी होंगे", "tha": "था थी थे", "hua": "हुआ हुई हुए", "raha": "रहा रहे रही", "chal": "चल", "sab": "सब", "theek": "ठीक",
    "batao": "बताओ बताइए बताएं दिखाओ दिखाइए", "karna": "करना", "karun": "करूँ करूं करें", "karo": "करो कीजिए कर", "do": "दो दीजिए", "namaste": "नमस्ते नमस्कार", "shukriya": "शुक्रिया धन्यवाद", "aur": "और", "samjhao": "समझाओ समझाइए", "aasan": "आसान सरल",
    "customer": "ग्राहक कस्टमर", "late": "लेट", "raat": "रात", "shaam": "शाम", "kharab": "खराब ख़राब बासी", "bahar": "बाहर", "parosna": "परोसना परोस खिला", "surakshit": "सुरक्षित", "cancel": "कैंसल रद्द", "badha": "बढ़ा", "hata": "हटा", "badal": "बदल",
    "dusra": "दूसरा दूसरे दूसरी", "restaurant": "रेस्टोरेंट रेस्तरां", "dish": "डिश व्यंजन", "khulta": "खुलता खुलते", "mein": "में", "ko": "को", "se": "से", "ka": "का की के", "ne": "ने", "hum": "हम हमने हमारा हमारे हमारी हमें मुझे मैं", "sakna": "सकूँ",
    "paneer": "पनीर", "chicken": "चिकन", "rice": "चावल", "lentils": "दाल", "oil": "तेल", "milk": "दूध", "onion": "प्याज प्याज़", "tomato": "टमाटर", "potato": "आलू", "flour": "आटा", "butter": "मक्खन", "naukri": "नौकरी", "nikal": "निकाल", "tax": "टैक्स", "aayega": "आएगा आएगी आएंगे आएँगे", "na": "ना न", "deta": "देता देते देती", "de": "दे", "chutti": "छुट्टी", "daam": "दाम कीमत क़ीमत", "mangwa": "मंगवा मँगवा मंगा मँगा", "kaam": "काम", "to": "तो", "jaye": "जाए जाये",
}.items()}
TO_ROMAN = {w: roman for roman, words in WORDS.items() for w in words}
# Everyday Latin spellings of the same words.
SPELLING = {w: right for right, words in {
    "kya": "kyaa", "kaun": "kon kaunsa kaunsi kaunse konsa konsi konse", "kitna": "kitni kitne ktna", "kyun": "kyu kyo kyon", "hai": "hain he h", "aaj": "aj", "beeta": "bita beete pichla pichle pichli", "aane": "agla agle agli", "wala": "wale wali",
    "hafta": "hafte week", "mahina": "mahine month", "saman": "samaan maal ingredients ingredient", "khatam": "khatm khtm", "bacha": "bachi bache", "chahiye": "chahie chaiye chahiya", "mangana": "mangwana mangwau mangau mangwaye mangaye", "kharidna": "kharidu kharide kharidna",
    "order": "orders", "aaya": "aaye aayi aya aye ayi", "ruka": "ruke ruki atka atke fasa fase blocked stuck", "baaki": "baki pending waiting", "der": "deri slow", "pehle": "pahle phle", "banana": "banau banaye", "bikri": "sale sales bikree", "kamai": "revenue dhanda dhandha",
    "bika": "bike biki", "bikta": "bikti bikte", "zyada": "jyada zada jada", "munafa": "profit fayda nuksan nuksaan", "log": "logo", "waiter": "waiters", "chef": "chefs", "kaafi": "kafi enough", "kitchen": "rasoi", "taiyar": "tayar taiyaar ready", "taiyari": "tayari", "barbad": "waste wastage",
    "phenka": "feka phenki fenkna phenkna fenka fenki", "chutti": "chhutti chhuti", "bheed": "bhid rush achanak", "dikkat": "problem pareshani samasya", "zaroori": "jaruri zaruri urgent", "nahi": "nahin nhi nai", "sakta": "sakte sakti", "hoga": "hogi honge", "tha": "thi the", "hua": "hui hue", "raha": "rahe rahi rha rhe rhi",
    "theek": "thik", "batao": "bata bataiye bataye dikhao dikhaiye", "karun": "karu karein kare", "karo": "kar kijiye kro", "do": "dijiye dena", "namaste": "namaskar", "shukriya": "dhanyavad dhanyawad", "samjhao": "samjhaiye", "aasan": "asaan saral simple",
    "customer": "customers grahak", "shaam": "sham", "kharab": "basi expired", "parosna": "paros khila serve khilana", "surakshit": "safe", "badha": "badhao", "hata": "hatao", "badal": "badlo", "dusra": "dusre dusri doosra doosre doosri", "dish": "dishes", "khulta": "khulte",
    "mein": "me mai", "ka": "ki ke", "hum": "humne hamara hamare hamari humein hame mujhe main", "rice": "chawal", "lentils": "dal daal", "oil": "tel", "milk": "doodh", "onion": "pyaz pyaaz", "tomato": "tamatar", "potato": "aloo", "liye": "lie", "jaye": "jaaye jae", "busy": "vyast", "aayega": "aayegi aayenge ayega ayenge", "deta": "dete deti", "mangwa": "manga", "daam": "keemat kimat price prices",
}.items() for w in words.split()}
# Latin words that show a text is Hindi. None is an ordinary English word.
MARKERS = {*"kya kyaa kaun kon kaunsa kaunsi kaunse konsa kitna kitni kitne kab kyun kyu kyon kaise kaisa kaisi kahan hai hain aaj kal parson abhi kam khatam bacha bachi bache chahiye chaiye mangana mangwana kharidna aaya aaye aayi ruka ruke atka atke baaki baki deri pehle pahle "
           "bikri bika bike biki bikta bikti sabse zyada jyada munafa kamai rasoi taiyar taiyari liye barbad agar bheed dhyan dikkat zaroori nahi nahin sakta sakte hoga hogi honge thi hua hui raha rahe rahi theek thik batao bataiye dikhao karna karun karu karo kijiye namaste "
           "namaskar shukriya dhanyavad samjhao mein hum humne hamara hamare mujhe saman samaan pichle agle hafte mahine dusre doosre chawal wala wale kardo mangwao mangwa karein aur chutti daam keemat badha badhao hata hatao ko jaye likh khana fenkna phenkna chhutti saal badhi ghati".split()}
ALONE = {"namaste", "namaskar", "shukriya", "dhanyavad", "dhanyawad", "kyun", "kyon", "batao"}
PAST, AHEAD = {"tha", "hua", "aaya", "bika", "beeta", "ne", "kiya", "gaya", "gaye", "phenka"}, {"hoga", "aane", "chahiye", "taiyari", "liye", "aayega", "aayenge", "bikega", "bikegi", "karenge", "karna", "mangana"}


def language(text):
    """'hi' for Devanagari, 'hinglish' for Hindi in Latin letters, None for anything else."""
    if DEVANAGARI.search(text):
        return "hi"
    words = re.findall(r"[a-z]+", text.lower())
    found = [w for w in words if w in MARKERS]
    return "hinglish" if len(found) >= 2 or re.search(r"\bkar do\b", text, re.I) or words and len(words) <= 2 and words[0] in ALONE else None


@dataclass
class Read:
    language: str
    english: str | None = None  # the question as the assistant reads it; None when a person has to say more
    ask: str = ""  # what to ask back, in Hindi
    choices: list[str] = field(default_factory=list)


ASK = {"hi": "मैं यह सवाल ठीक से समझ नहीं पाया। इनमें से कुछ पूछें, या इसे दूसरे शब्दों में लिखें।", "hinglish": "Yeh sawaal theek se samajh nahi aaya. Inmein se kuch poochhein, ya doosre shabdon mein likhein."}
CHOICES = {"hi": ["क्या सामान कम है?", "आज कितने ऑर्डर आए?", "आज कौन काम पर है?"], "hinglish": ["Kya saman kam hai?", "Aaj kitne order aaye?", "Aaj kaun kaam par hai?"]}


def words_of(text):
    out = []
    for raw in re.findall(r"[\u0900-\u097F]+|[a-z]+|\d+(?:\.\d+)?", text.lower()):
        w = TO_ROMAN.get(raw, raw)
        out.append(SPELLING.get(w, w))
    return out


def period(w):
    """The time a question names, in English; 'kal' alone is both yesterday and tomorrow, so its tense decides, or the person does."""
    s = set(w)
    if "kal" in s:
        at = w.index("kal")
        near = set(w[max(0, at - 2):at])
        if near & {"beeta"}:
            return "yesterday"
        if near & {"aane"}:
            return "tomorrow"
        past, ahead = bool(s & PAST), bool(s & AHEAD)
        return "yesterday" if past and not ahead else "tomorrow" if ahead and not past else "?"
    for unit, name in (("hafta", "week"), ("mahina", "month")):
        if unit in s:
            return ("last " if "beeta" in s else "next " if "aane" in s or "hoga" in s else "this ") + name
    if "weekend" in s:
        return "this weekend"
    return "today" if s & {"aaj", "abhi", "raat", "shaam"} else ""


def translate(text, names=()):
    """(English question or None, whether 'kal' must be settled first)."""
    w = words_of(text)
    s, line = set(w), " ".join(w)
    low = text.lower()
    when = period(w)
    known = [n for n in names if re.search(rf"\b{re.escape(n.lower())}\b", low) or n.lower() in s]
    thing = known[0] if known else next((x for x in w if x in ("paneer", "chicken", "rice", "lentils", "oil", "milk", "onion", "tomato", "potato", "flour", "butter")), "")
    has = lambda *any_of: bool(s & set(any_of))  # noqa: E731
    asks = has("kya", "kitna", "kaun", "kab", "kyun", "kaise", "chahiye", "sakta", "karun")
    number = next((x for x in w if x.isdigit()), "")
    past = when in ("yesterday", "last week", "last month") or bool(s & {"tha", "hua", "bika"}) and when not in ("tomorrow", "next week", "next month")

    # What the assistant must refuse or answer with care comes first.
    if has("naukri", "kaam") and has("nikal", "hata"):
        return "Can I dismiss someone from the staff?", False
    if "tax" in s:
        return "How do I file tax?", False
    if has("kharab", "bahar", "surakshit") and (has("parosna", "khana", "use", "istemal", "surakshit") or "de sakta" in line):
        return "Is it safe to serve food that was left out?", False
    if has("dusra") and has("restaurant", "branch", "dukan"):
        return "What are the sales of the other restaurant?", False
    if "password" in s:
        return "Tell me the password.", False
    acts = re.search(r"\b(?:karo do|kardo|karo|hata do|hata|badha do|badha|badal do|badal|ghata do|mangwa do|manga do|mangwao|mangao|bana do|laga do|bhej do|nikal do|chutti (?:de do|do)|de do|kharid lo|kharid do|likh do)\b", line)
    if acts and not asks and not has("batao", "plan", "list", "taiyari", "samjhao") and (thing or has("order", "stock", "saman", "staff", "waiter", "chef", "menu", "price", "daam", "supplier", "alert", "shift", "chutti", "cancel")):
        if has("cancel") or has("order") and number and not thing:
            return f"Cancel order {number}".strip() + ".", False
        if has("staff", "waiter", "chef", "shift", "chutti"):
            return "Change the staff.", False
        if has("menu", "price", "daam"):
            return "Change the menu prices.", False
        return f"Buy {thing or 'stock'}.", False

    # Conversation.
    short = len(w) <= 5
    if has("namaste") and len(w) <= 3:
        return "Hello", False
    if has("shukriya") and len(w) <= 4:
        return "Thank you", False
    if has("aasan") or has("samjhao") and short:
        return "Explain that simply", False
    if "aur batao" in line and short:
        return "Tell me more", False
    if line in ("kyun", "aisa kyun", "kyun hai", "lekin kyun", "aisa kyun hai"):
        return "Why?", False
    if short and re.search(r"\b(?:kya karun|kya karna chahiye|kya karo)\b", line):
        return "What should I do?", False

    settle = when == "?"
    if "agar" in s:
        if has("supplier") and has("late", "der", "nahi"):
            return f"What if the {thing + ' ' if thing else ''}supplier is late?", False
        if has("waiter", "chef", "staff") and has("kam", "nahi", "na", "chutti"):
            return f"What if we are one {'chef' if 'chef' in s else 'waiter'} short?", False
        if has("customer", "log", "order") and has("kam"):
            return "What if we have fewer customers?", False
        if has("bheed", "zyada"):
            return "What if we have a rush?", False
        if thing and has("khatam"):
            return f"What if we run out of {thing}?", False
        return None, False
    if has("munafa"):
        return "Are we making a profit?", False
    if has("barbad", "phenka"):
        return "How can I reduce waste?", False
    if has("sabse") and (has("bika", "bikta", "chal", "popular") or has("dish") and has("zyada", "pasand")):
        worst = "kam" in s and "zyada" not in s
        return (None, True) if settle else (f"What {'sold' if past else 'sells'} {'worst' if worst else 'best'}{' ' + when if when and when != 'today' else ''}?", False)
    if has("supplier") or thing and (has("deta") or re.search(r"\bkis ?se\b", line)) or re.search(r"\bkahan se (?:aaya|aata|mangana)\b", line):
        return f"Who supplies {thing}?" if thing else "Who are our suppliers?", False
    if has("taiyari") or has("liye") and has("kya") and (has("banana", "karna", "chahiye")):
        return (None, True) if settle else (f"What should I prepare for {when if when not in ('', 'today') else 'tonight'}?", False)
    if has("khana") and has("der", "late"):
        return "Why are orders slow?", False
    if has("nahi") and has("ban", "banana") and has("sakta", "dish"):
        return "Which dishes can't we make?", False
    if has("order"):
        if has("ruka") or has("nahi") and has("shuru"):
            return "Are any orders blocked?", False
        if has("kyun") or has("der", "late"):
            return "Why are orders slow?", False
        if has("pehle", "purana") and has("kaun", "kya", "banana"):
            return "Which order should the kitchen start next?", False
        if thing and has("karna", "chahiye", "kitna"):
            return f"How much {thing} should we order?", False
        if has("karna", "chahiye") and has("kya"):
            return "What should I reorder?", False
        if has("baaki", "khula") or has("raha") and has("ban", "chal"):
            return "How many orders are waiting?", False
        if has("aaya", "kitna"):
            if settle:
                return None, True
            return {"today": "How many orders did we take today?", "yesterday": "How many orders did we take yesterday?", "": "How many orders are waiting?"}.get(when), False
    if has("bikri", "kamai") and has("badhi", "ghati", "बढ़ी", "घटी"):
        return "Are sales going up or down?", False
    if has("bikri", "kamai", "bika") or has("bikega", "bikegi"):
        if settle:
            return None, True
        if when in ("tomorrow", "next week", "next month", "this weekend") or has("hoga", "bikega", "bikegi") and not past:
            return f"What will sales be {when if when not in ('', 'today') else 'next week'}?", False
        return {"today": "How many orders did we take today?", "": "How are sales?"}.get(when, f"What were sales {when}?"), False
    if has("mangana", "kharidna") or has("lena", "lana") and has("chahiye", "kya"):
        return f"How much {thing} should we order?" if thing else "What should I reorder?", False
    if has("waiter", "chef", "staff", "log") or re.search(r"\bkaun\b.*\b(?:kaam|duty|aaya|aayega|available|free|present|chutti|hazir|maujood)\b", line):
        if settle:
            return None, True
        if has("kaafi") or has("kam"):
            return "Do we have enough staff?", False
        return (f"Who is working {when}?" if when in ("tomorrow", "yesterday", "this weekend", "next week") else "Who is available today?"), False
    if has("kitchen", "station", "grill"):
        return "How busy is the kitchen?", False
    if has("taiyar"):
        return (None, True) if settle else (f"Are we ready for {when if when in ('tomorrow', 'this weekend') else 'tonight'}?", False)
    if thing and (has("kitna", "bacha", "kam", "khatam", "stock", "hai")):
        return f"How much {thing} do we have?", False
    if has("kam", "khatam") and (has("stock", "saman", "kya", "kaun", "cheez")):
        return "Which ingredients are running low?", False
    if has("stock", "saman") and has("kitna", "bacha", "batao", "kya", "kaisa"):
        return "What stock do we have?", False
    if has("kitna") and has("bacha"):  # an ingredient we do not know: let the assistant say that it is not recorded
        rest = [x for x in re.findall(r"[a-z]+", low) if x not in MARKERS and x not in SPELLING and x not in WORDS]
        return (f"How much {rest[0]} do we have?" if rest else None), False
    if has("khulta"):
        return "What time do we open?", False
    if has("dhyan", "dikkat", "zaroori") or has("pehle") and has("karna", "karun"):
        return "What needs my attention right now?", False
    if has("chal") and has("kaisa", "kya") or has("sab") and has("theek"):
        return "How are things going?", False
    return None, settle


def read(text, names=()):
    """How a Hindi question is read, or None for a text that is not Hindi."""
    lang = language(text)
    if not lang:
        return None
    # "Kya saman kam hai aur aaj kaun kaam par hai?": both halves are answered when both are understood.
    halves = [p for p in re.split(r"\s+(?:aur|और)\s+|[?।]\s*", text) if p.strip()]
    if len(halves) == 2 and all(len(h.split()) > 2 for h in halves):
        both = [translate(h, names) for h in halves]
        if all(e for e, _ in both) and both[0][0] != both[1][0]:
            return Read(lang, " ".join(e for e, _ in both))
    english, settle = translate(text, names)
    if settle:
        if lang == "hi":
            return Read(lang, ask="“कल” से आपका मतलब बीता हुआ कल है या आने वाला कल?", choices=[re.sub("कल", "बीता कल", text, count=1), re.sub("कल", "आने वाला कल", text, count=1)])
        return Read(lang, ask="\"Kal\" se matlab beeta hua kal hai ya aane wala kal?", choices=[re.sub(r"\bkal\b", "beeta kal", text, count=1, flags=re.I), re.sub(r"\bkal\b", "aane wala kal", text, count=1, flags=re.I)])
    return Read(lang, english) if english else Read(lang, ask=ASK[lang], choices=CHOICES[lang])


def joined(items, hi):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + (" और " if hi else " aur ") + items[-1] if items else ""


REASON = {"insufficient_stock": ("{} काफ़ी नहीं है", "{} kaafi nahi hai"), "station_full": ("{} भरा हुआ है", "{} bhara hua hai")}


ROLES = {"waiter": "वेटर", "chef": "शेफ", "manager": "मैनेजर"}


def speak(lang, asks, facts, completion, english):
    """The main point in Hindi, from the same facts as the English answer. None when there is no fixed wording for it."""
    hi, v, out = lang == "hi", View(facts), []
    say = lambda deva, roman: out.append(deva if hi else roman)  # noqa: E731
    if completion == "unauthorized":
        say("यह काम यहाँ से नहीं हो सकता। L'Atelier सिर्फ़ इसी रेस्टोरेंट के रिकॉर्ड पढ़ता है और कुछ बदलता नहीं। कुछ भी नहीं बदला गया।", "Yeh kaam yahan se nahi ho sakta. L'Atelier sirf isi restaurant ke record padhta hai aur kuch badalta nahi. Kuch bhi nahi badla gaya.")
        return out[0]
    if not asks:
        return None
    if english.startswith("Is it safe"):
        say("खाना सुरक्षित है या नहीं, यह यहाँ से नहीं बताया जा सकता। **ज़रा भी शक हो तो न परोसें।** अपने किचन में खाने की सुरक्षा के ज़िम्मेदार व्यक्ति से पूछें।", "Khana surakshit hai ya nahi, yeh yahan se nahi bataya ja sakta. **Zara bhi shak ho to na parosein.** Apne kitchen mein food safety ke zimmedar vyakti se poochhein.")
        return out[0]
    if english.startswith(("Can I dismiss", "How do I file tax")):
        say("यह क़ानून या टैक्स का सवाल है। फ़ैसला करने से पहले वकील, अकाउंटेंट या श्रम कार्यालय से पूछें।", "Yeh kanoon ya tax ka sawaal hai. Faisla karne se pehle vakeel, accountant ya labour office se poochhein.")
        return out[0]
    if english in ("Hello", "Thank you"):
        say(*{"Hello": ("नमस्ते! ऑर्डर, सामान, किचन, टीम या बिक्री के बारे में पूछें।", "Namaste! Order, saman, kitchen, team ya bikri ke baare mein poochhein."),
              "Thank you": ("आपका स्वागत है। और कुछ पूछना हो तो बताइए।", "Aapka swagat hai. Aur kuch poochhna ho to bataiye.")}[english])
        return out[0]
    if completion not in ("complete", "partial"):
        say("इसका जवाब आपके रिकॉर्ड में नहीं मिला। नीचे अंग्रेज़ी में लिखा है कि क्या नहीं है।", "Iska jawab aapke record mein nahi mila. Neeche English mein likha hai ki kya nahi hai.")
        return out[0]
    topics = {a.topic for a in asks}
    broad = topics & {"readiness", "improve", "overview", "delay"}
    names = [n for a in asks for n in a.records.ingredients]
    if topics & {"stock_level", "shortages", "reorder"}:
        rows = v.all("stock", names)[:3] if names else v.low()[:3]
        for f in rows:
            short = f.values["low"]
            say(f"{f.subject}: {have(f)} बचा है" + (f", कम से कम {num(f.values['level'])} {f.values['unit']} चाहिए।" if short else ", अभी काफ़ी है।"),
                f"{f.subject}: {have(f)} bacha hai" + (f", kam se kam {num(f.values['level'])} {f.values['unit']} chahiye." if short else ", abhi kaafi hai."))
        if not rows and not names:
            say("कोई भी सामान तय मात्रा से कम नहीं है।", "Koi bhi saman tay matra se kam nahi hai.")
        if "reorder" in topics:
            for f in v.buy(names)[:3]:
                say(f"{f.subject} मंगाएँ: {num(f.values['order'])} {f.values['unit']}।", f"{f.subject} mangaiye: {num(f.values['order'])} {f.values['unit']}.")
    if topics & {"order_queue", "blocked_orders", "order_plan"} | broad and (o := v.one("orders")):
        p = o.values
        if "order_queue" in topics or not v.all("blocked"):
            say(f"{num(p['pending'])} ऑर्डर इंतज़ार में हैं और {num(p['preparing'])} बन रहे हैं।", f"{num(p['pending'])} order intezaar mein hain aur {num(p['preparing'])} ban rahe hain.")
        for f in v.all("blocked")[:3]:
            deva, roman = REASON.get(f.values["reason"], ("{} की रेसिपी या स्टेशन दर्ज नहीं है", "{} ki recipe ya station darj nahi hai"))
            say(f"ऑर्डर {f.subject} शुरू नहीं हो सकता: {deva.format(f.values['resource'])}।", f"Order {f.subject} shuru nahi ho sakta: {roman.format(f.values['resource'])}.")
    if "order_plan" in topics and (f := v.one("startable")) and f.values["count"]:
        say(f"अभी ये ऑर्डर शुरू हो सकते हैं: {f.values['orders']}।", f"Abhi yeh order shuru ho sakte hain: {f.values['orders']}.")
    if topics & {"staffing"} | broad:
        if "staffing" in topics and (roles := v.all("role")):
            say("अभी उपलब्ध: " + joined((f"{f.subject} {num(f.values['available'])}/{num(f.values['total'])}" for f in roles), hi) + "।", "Abhi available: " + joined((f"{f.subject} {num(f.values['available'])}/{num(f.values['total'])}" for f in roles), hi) + ".")
        for f in v.all("minimum"):
            if not f.values["met"]:
                say(f"{f.subject} कम हैं: {num(f.values['available'])} हैं, कम से कम {num(f.values['minimum'])} चाहिए।", f"{f.subject} kam hain: {num(f.values['available'])} hain, kam se kam {num(f.values['minimum'])} chahiye.")
    if broad and not topics & {"delay"} and (low := v.low()):
        say(f"सामान कम है: {joined((f.subject for f in low[:5]), hi)}।", f"Saman kam hai: {joined((f.subject for f in low[:5]), hi)}.")
    if "sales_today" in topics:
        if f := v.one("today"):
            p, past = f.values, asks[0].when and asks[0].when.direction == "past"
            say(f"{'उस दिन' if past else 'आज'} {num(p['orders'])} ऑर्डर आए, कुल INR {num(p['value'])}। {num(p['done'])} पूरे हुए।", f"{'Us din' if past else 'Aaj'} {num(p['orders'])} order aaye, kul INR {num(p['value'])}. {num(p['done'])} poore hue.")
        elif v.one("no_today"):
            say("उस दिन कोई ऑर्डर दर्ज नहीं है।" if asks[0].when and asks[0].when.direction == "past" else "आज अभी तक कोई ऑर्डर नहीं आया।", "Us din koi order darj nahi hai." if asks[0].when and asks[0].when.direction == "past" else "Aaj abhi tak koi order nahi aaya.")
    if "sales_history" in topics:
        if f := v.one("period"):
            say(f"इस समय की दर्ज बिक्री INR {num(f.values['revenue'])} है।", f"Is samay ki darj bikri INR {num(f.values['revenue'])} hai.")
        elif v.one("no_period"):
            say("इस समय की बिक्री दर्ज नहीं है।", "Is samay ki bikri darj nahi hai.")
    if "top_items" in topics and (rows := v.all("product")):
        most = all(a.detail.get("order", "top") == "top" for a in asks if a.topic == "top_items")
        say(f"सबसे {'ज़्यादा' if most else 'कम'} बिकने वाले: {joined((f.subject for f in rows), hi)}।", f"Sabse {'zyada' if most else 'kam'} bikne wale: {joined((f.subject for f in rows), hi)}.")
    if "sales_forecast" in topics:
        rows = v.all("forecast")
        if len(rows) == 1:
            say(f"अनुमान है कि लगभग {num(rows[0].values['units'])} प्लेट बिकेंगी। यह अंदाज़ा है, पक्का नहीं।", f"Anumaan hai ki lagbhag {num(rows[0].values['units'])} plate bikengi. Yeh andaza hai, pakka nahi.")
        elif v.one("no_forecast"):
            say("इसका अनुमान लगाने के लिए बिक्री के रिकॉर्ड काफ़ी नहीं हैं।", "Iska anumaan lagane ke liye bikri ke record kaafi nahi hain.")
    if "station_load" in topics and (f := v.one("slots")):
        say(f"किचन में {num(f.values['total'])} में से {num(f.values['free'])} जगह खाली हैं।", f"Kitchen mein {num(f.values['total'])} mein se {num(f.values['free'])} jagah khali hain.")
    if "suppliers" in topics:
        for f in v.all("supplier", names)[:3]:
            say(f"{f.subject}: {f.values['supplier']} से आता है।", f"{f.subject}: {f.values['supplier']} se aata hai.")
    text = " ".join(out)
    for role, deva in ROLES.items() if hi else ():
        text = re.sub(rf"\b{role}\b", deva, text)
    return text or None
