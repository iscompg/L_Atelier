"""Questions in Hindi, in Devanagari or in Latin letters ("paneer kitna bacha hai"), for Ask L'Atelier (Phases 10B.1 and 10B.2).

Fixed rules turn a question into the English question it means; the assistant then reads, checks and cites exactly as it does for English, and
the page shows how the question was read. Wording that no rule knows is asked about, never guessed: no model is involved. A short Hindi
summary is put together from the checked facts; the details below it stay in English.
"""
import re
import unicodedata
from dataclasses import dataclass, field

from app.llm.compose import View, have, num

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# Devanagari words by the spelling the rules use. Anything else is kept, so a name that is not listed is reported as not recorded.
WORDS = {roman: words.split() for roman, words in {
    "kya": "क्या", "kaun": "कौन कौनसा कौनसी कौनसे", "kitna": "कितना कितनी कितने", "kab": "कब", "kyun": "क्यों क्यूँ क्यूं", "kaise": "कैसे", "kaisa": "कैसा कैसी", "kahan": "कहाँ कहां",
    "hai": "है हैं", "aaj": "आज", "kal": "कल", "parson": "परसों", "abhi": "अभी", "beeta": "बीता बीते पिछला पिछले पिछली", "aane": "आने अगला अगले अगली", "wala": "वाला वाले वाली", "hafta": "हफ्ता हफ्ते हफ़्ते सप्ताह", "mahina": "महीना महीने",
    "stock": "स्टॉक स्टाक", "saman": "सामान माल सामग्री", "kam": "कम", "khatam": "खत्म ख़त्म", "bacha": "बचा बची बचे बचता पड़ा पड़ी पड़े", "chahiye": "चाहिए चाहिये", "mangana": "मंगाना मँगाना मंगवाना मंगवाएँ मंगवाएं मंगाएं मंगाएँ मंगाऊँ मंगवाऊँ", "kharidna": "खरीदना ख़रीदना खरीदें",
    "order": "ऑर्डर आर्डर", "aaya": "आया आए आये आई", "ruka": "रुका रुके रुकी अटका अटके अटकी फंसा फंसे", "baaki": "बाकी बाक़ी पेंडिंग", "der": "देर देरी", "pehle": "पहले पहला", "banana": "बनाना बनाएं बनाएँ", "ban": "बन",
    "bikri": "बिक्री सेल सेल्स", "kamai": "कमाई आमदनी धंधा धंदा गल्ला", "bika": "बिका बिके बिकी", "bikta": "बिकता बिकती बिकते", "sabse": "सबसे", "zyada": "ज्यादा ज़्यादा अधिक", "munafa": "मुनाफा मुनाफ़ा फायदा नुकसान",
    "staff": "स्टाफ स्टाफ़ कर्मचारी", "log": "लोग", "waiter": "वेटर", "chef": "शेफ रसोइया", "kaafi": "काफी काफ़ी पर्याप्त", "kitchen": "किचन रसोई", "busy": "व्यस्त बिज़ी", "khali": "खाली ख़ाली", "bhara": "भरा भरी",
    "taiyar": "तैयार", "taiyari": "तैयारी", "liye": "लिए", "barbad": "बर्बाद बरबाद", "phenka": "फेंका फेंकी फेंकना", "khana": "खाना", "kisse": "किससे", "agar": "अगर", "bheed": "भीड़ अचानक", "dhyan": "ध्यान", "dikkat": "दिक्कत समस्या परेशानी", "zaroori": "ज़रूरी जरूरी",
    "supplier": "सप्लायर विक्रेता", "nahi": "नहीं", "sakta": "सकता सकते सकती", "hoga": "होगा होगी होंगे", "tha": "था थी थे", "hua": "हुआ हुई हुए", "raha": "रहा रहे रही", "chal": "चल", "sab": "सब", "theek": "ठीक",
    "batao": "बताओ बताइए बताएं दिखाओ दिखाइए", "karna": "करना", "karun": "करूँ करूं करें", "karo": "करो कीजिए कर", "do": "दो दीजिए", "namaste": "नमस्ते नमस्कार", "shukriya": "शुक्रिया धन्यवाद", "aur": "और", "samjhao": "समझाओ समझाइए", "aasan": "आसान सरल",
    "customer": "ग्राहक कस्टमर", "late": "लेट", "raat": "रात", "shaam": "शाम", "kharab": "खराब ख़राब बासी", "bahar": "बाहर", "parosna": "परोसना परोस खिला", "surakshit": "सुरक्षित", "cancel": "कैंसल रद्द", "badha": "बढ़ा", "hata": "हटा", "badal": "बदल",
    "lana": "लाना लाएँ लाएं लाऊँ", "bimar": "बीमार", "gaayab": "गायब ग़ायब अनुपस्थित", "supply": "सप्लाई", "delivery": "डिलीवरी डिलिवरी", "milta": "मिलता मिलती मिलते", "lagta": "लगता लगती लगते पड़ता पड़ती डलता डलती", "banta": "बनता बनती बनते", "band": "बंद बन्द", "baje": "बजे", "chinta": "चिंता चिन्ता फ़िक्र फिक्र", "badhna": "बढ़ बढ़ी बढ़े", "ghatna": "घट घटी घटे गिर गिरी", "pasand": "पसंद पसन्द लोकप्रिय मशहूर", "load": "लोड", "shift": "शिफ्ट शिफ़्ट", "maan": "मान", "yadi": "यदि", "intezaar": "इंतज़ार इंतजार", "ek": "एक", "teen": "तीन", "char": "चार", "paanch": "पाँच पांच", "din": "दिन", "subah": "सुबह", "station": "स्टेशन", "recipe": "रेसिपी", "menu": "मेन्यू मेनू", "wapas": "वापस", "kami": "कमी", "purana": "पुराना पुराने पुरानी", "naya": "नया नए नये", "ye": "ये यह इसे इसको इनको", "wo": "वो वह उसे उसको", "jaldi": "जल्दी", "wajah": "वजह कारण", "aata": "आता आती आते", "chala": "चला चली चले", "gaya": "गया गई गए", "likh": "लिख", "jod": "जोड़ जोड़", "laga": "लगा", "bhej": "भेज", "bana": "बना", "rakh": "रख", "bula": "बुला", "bol": "बोल कह", "ghata": "घटा", "kholta": "खोलता खोलते", "karta": "करता करते करती", "paisa": "पैसा पैसे रुपये रुपए", "kamaya": "कमाया कमाए कमाये", "phone": "फोन फ़ोन", "tum": "तुम आप", "dusra": "दूसरा दूसरे दूसरी", "restaurant": "रेस्टोरेंट रेस्तरां", "dish": "डिश व्यंजन", "khulta": "खुलता खुलते", "mein": "में", "ko": "को", "se": "से", "ka": "का की के", "ne": "ने", "hum": "हम हमने हमारा हमारे हमारी हमें मुझे मैं", "sakna": "सकूँ", "fridge": "फ्रिज", "station": "स्टेशन", "aana": "आना",
    "paneer": "पनीर", "chicken": "चिकन", "rice": "चावल", "lentils": "दाल", "oil": "तेल", "milk": "दूध", "onion": "प्याज प्याज़", "tomato": "टमाटर", "potato": "आलू", "flour": "आटा", "butter": "मक्खन", "naukri": "नौकरी", "nikal": "निकाल", "tax": "टैक्स", "aayega": "आएगा आएगी आएंगे आएँगे", "na": "ना न", "deta": "देता देते देती", "de": "दे", "chutti": "छुट्टी", "daam": "दाम कीमत क़ीमत", "mangwa": "मंगवा मँगवा मंगा मँगा", "kaam": "काम", "to": "तो", "jaye": "जाए जाये",
}.items()}
TO_ROMAN = {w: roman for roman, words in WORDS.items() for w in words}
# Everyday Latin spellings of the same words.
SPELLING = {w: right for right, words in {
    "kya": "kyaa", "kaun": "kon kaunsa kaunsi kaunse konsa konsi konse", "kitna": "kitni kitne ktna", "kyun": "kyu kyo kyon", "hai": "hain he h", "aaj": "aj", "beeta": "bita beete pichla pichle pichli last", "aane": "next agla agle agli", "wala": "wale wali",
    "hafta": "hafte week", "mahina": "mahine month", "saman": "samaan maal ingredients ingredient", "khatam": "khatm khtm", "bacha": "bachi bache bachta pada padi pade", "chahiye": "chahie chaiye chahiya", "mangana": "mangwana mangwau mangau mangwaye mangaye mangaun mangwaun mangayein mangwayein mangaana", "kharidna": "kharidu kharide kharidte kharida",
    "order": "orders", "aaya": "aaye aayi aya aye ayi", "ruka": "ruke ruki ruk rukey atka atke fasa fase blocked stuck", "baaki": "baki pending waiting", "der": "deri slow", "pehle": "pahle phle", "banana": "banau banaye", "bikri": "sale sales bikree", "kamai": "revenue dhanda dhandha galla aamdani amdani business collection", "kamaya": "kamaye kamayi", "paisa": "paise rupaye rupay",
    "bika": "bike biki", "bikta": "bikti bikte", "zyada": "jyada zada jada", "munafa": "profit fayda nuksan nuksaan", "log": "logo", "waiter": "waiters", "chef": "chefs", "kaafi": "kafi enough", "kitchen": "rasoi", "taiyar": "tayar taiyaar ready", "taiyari": "tayari", "barbad": "waste wastage",
    "phenka": "feka phenki fenkna phenkna fenka fenki", "chutti": "chhutti chhuti", "bheed": "bhid rush achanak", "dikkat": "problem pareshani samasya", "zaroori": "jaruri zaruri urgent", "nahi": "nahin nhi nai", "sakta": "sakte sakti", "hoga": "hogi honge", "tha": "thi the", "hua": "hui hue", "raha": "rahe rahi rha rhe rhi",
    "theek": "thik", "batao": "bata bataiye bataye dikhao dikhaiye", "karun": "karu karein kare", "karo": "kar kijiye kro", "do": "dijiye dena", "lana": "laana laau laaun lau", "lena": "lun loon lein", "bimar": "beemar sick", "gaayab": "gayab absent", "chinta": "fikar fikr tension", "milta": "milti milte mile milega", "lagta": "lagti lagte padta padti dalta dalti daalte daalta", "banta": "banti bante", "pasand": "popular mashhoor favourite favorite famous hit", "badhna": "badh badhi badhe", "ghatna": "ghat ghati ghate gir giri", "intezaar": "intezar intjar intzar wait", "kami": "shortage", "purana": "purani purane", "wajah": "karan reason", "aata": "aati aate", "chala": "chali chale", "gaya": "gayi gaye gai", "kholta": "kholte", "karta": "karte karti", "ye": "yeh inhe isko ise inko", "wo": "woh voh unhe usko use", "subah": "morning", "raat": "tonight", "tum": "aap", "yadi": "suppose", "jod": "add", "namaste": "namaskar", "shukriya": "dhanyavad dhanyawad", "samjhao": "samjhaiye", "aasan": "asaan saral simple",
    "customer": "customers grahak", "shaam": "sham", "kharab": "basi expired tuta toot tut", "parosna": "paros khila serve khilana", "surakshit": "safe", "badha": "badhao", "hata": "hatao delete remove", "ghata": "ghatao", "laga": "lagao", "bhej": "bhejo", "likh": "likho", "bula": "bulao", "bol": "bolo keh kaho", "rakh": "rakho", "bana": "banao", "badal": "badlo", "dusra": "dusre dusri doosra doosre doosri", "dish": "dishes", "khulta": "khulte",
    "mein": "me mai", "ka": "ki ke", "hum": "humne hamara hamare hamari humein hame mujhe main", "rice": "chawal", "lentils": "dal daal", "oil": "tel", "milk": "doodh", "onion": "pyaz pyaaz", "tomato": "tamatar", "potato": "aloo", "liye": "lie", "jaye": "jaaye jae", "busy": "vyast", "aayega": "aayegi aayenge ayega ayenge", "deta": "dete deti", "mangwa": "manga", "daam": "keemat kimat price prices",
}.items() for w in words.split()}
# Latin words that show a text is Hindi. None is an ordinary English word.
MARKERS = {*"kya kyaa kaun kon kaunsa kaunsi kaunse konsa kitna kitni kitne kab kyun kyu kyon kaise kaisa kaisi kahan hai hain aaj kal parson abhi kam khatam bacha bachi bache chahiye chaiye mangana mangwana kharidna aaya aaye aayi ruka ruke atka atke baaki baki deri pehle pahle "
           "bikri bika bike biki bikta bikti sabse zyada jyada munafa kamai rasoi taiyar taiyari liye barbad agar bheed dhyan dikkat zaroori nahi nahin sakta sakte hoga hogi honge thi hua hui raha rahe rahi theek thik batao bataiye dikhao karna karun karu karo kijiye namaste "
           "namaskar shukriya dhanyavad samjhao mein hum humne hamara hamare mujhe saman samaan pichle agle hafte mahine dusre doosre chawal wala wale kardo mangwao mangwa karein aur chutti daam keemat badha badhao hata hatao ko jaye likh khana fenkna phenkna chhutti saal badhi ghati koi kuch kis kisse kisne kisko apna apne apni hamein tha rha rhi rhe hota hoti hote wali aise yeh woh lekin bhai bhi nahii aate aati aata bana banta banti bante padi pade bhej "
           "ka ki ke kar yadi mile milega jaldi kaunsaa konsi konse shaam sham subah dikkat chinta fikar mangaye mangwaye karna karta karte karti sakti gaya gayi gaye purana purani naya dhanda dhandha kami agla agli pichli lagta lagti milta milti aayega aayegi aayenge yaar zara jara isko usko inko abtak bolo lagao hoti hua".split()}
# One of those is enough when the text has none of these: everyday English words that are not also Hindi.
ENGLISH = {*"the a an is are was were do does did how what which who why when where can could should would will my our your we i it its this that these those of for in on at from with and or any much many have has had show tell give there if about not no please".split()}
ALONE = {"namaste", "namaskar", "shukriya", "dhanyavad", "dhanyawad", "kyun", "kyon", "batao"}
PAST = {"tha", "hua", "aaya", "bika", "beeta", "ne", "kiya", "gaya", "phenka", "kamaya", "raha"}
AHEAD = {"hoga", "aane", "chahiye", "taiyari", "liye", "aayega", "bikega", "bikegi", "bikenge", "karenge", "karna", "mangana", "rakhna", "khulega", "lagega", "banana"}
DAYS = {"monday": "somvar somwar सोमवार", "tuesday": "mangalvar mangalwar मंगलवार", "wednesday": "budhvar budhwar बुधवार", "thursday": "guruvar guruwar veervar गुरुवार", "friday": "shukravar shukrawar jumma शुक्रवार",
        "saturday": "shanivar shaniwar sanichar शनिवार", "sunday": "ravivar raviwar itvaar itwar itwaar रविवार इतवार"}
DAY_OF = {w: d for d, words in DAYS.items() for w in [d, *words.split()]}
COUNT = {"ek": "one", "do": "two", "teen": "three", "char": "four", "paanch": "five", "panch": "five", **{str(n): str(n) for n in range(1, 10)}}


def language(text):
    """'hi' for Devanagari, 'hinglish' for Hindi in Latin letters, None for anything else."""
    if DEVANAGARI.search(text):
        return "hi"
    words = re.findall(r"[a-z]+", text.lower())
    found = [w for w in words if w in MARKERS]
    plain = len(words) > 1 and not any(w in ENGLISH - {"do"} for w in words)
    return "hinglish" if len(set(found)) >= 2 or re.search(r"\bkar do\b", text, re.I) or found and plain or words and len(words) <= 2 and words[0] in ALONE else None


# ---- Spelling ----
# A word that no list has is compared by its sound, so "mangvaana", "mangwaana" and "मंगवाना" are one word. Exact spellings always come first.
LETTERS = dict(zip("अआइईउऊएऐओऔऑऍऋ", "a aa i ee u oo e ai o au o e ri".split())) | dict(zip("ािीुूेैोौॉॅृ", "aa i ee u oo e ai o au o e ri".split())) | dict(zip(
    "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ", "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h l".split()))
LOAN = {"kury": "kari", "chikan": "chiken", "rais": "rise", "butar": "batar", "burger": "bargar", "chise": "chij", "chis": "chij", "pija": "pijja", "kofi": "kofe"}


def latin(word):
    """A Devanagari word in Latin letters, near enough to compare by sound."""
    out = ""
    for i, c in enumerate(word):
        nxt = word[i + 1:i + 2]
        if c == "्":
            continue
        if c in "ंँ":
            out += "n"
            continue
        out += LETTERS.get(c, "")
        if "क" <= c <= "ह" and nxt not in ("्", "") and nxt not in "ािीुूेैोौॉॅृ":
            out += "a"
    return re.sub(r"(?<=[aeiou])((?:n?[bcdfghjklmpqrstvy]h?)|nh?)a(?=[bcdfgjklmnpqrstv]h?[aeiou])", r"\1", out)


def sound(word):
    word = re.sub(r"c(?!h)", "k", word.replace("chh", "ch"))
    for a, b in (("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"), ("w", "v"), ("z", "j"), ("ph", "f"), ("q", "k"), ("x", "ks"), ("sh", "s")):
        word = word.replace(a, b)
    word = re.sub(r"(?<=[aeiou])y(?=[aeiou])", "", word)
    word = re.sub(r"([a-z])\1", r"\1", word)
    return LOAN.get(word, word)


def bare(text):
    """Devanagari without the dots that people leave out: ज़ and ज are typed for the same word."""
    return unicodedata.normalize("NFD", text).replace("़", "").translate(str.maketrans("०१२३४५६७८९", "0123456789"))


PLAIN = {bare(w): roman for w, roman in TO_ROMAN.items()}
SOUNDS = {}
for _written, _word in [*((w, w) for w in WORDS), *SPELLING.items()]:
    SOUNDS.setdefault(sound(_written), set()).add(_word)
SOUNDS = {k: next(iter(v)) for k, v in SOUNDS.items() if len(v) == 1 and len(k) > 3}  # a sound that two words share decides nothing
ENDINGS = {}  # the same word for another gender or number: khulta, khulte, khulti
for _heard, _word in SOUNDS.items():
    ENDINGS.setdefault(re.sub(r"[aeiu]$", "", _heard), set()).add(_word)
ENDINGS = {k: next(iter(v)) for k, v in ENDINGS.items() if len(v) == 1 and len(k) > 3}


def known_word(w):
    """The rules' spelling of a word, or the word itself."""
    if w in WORDS or w in ENGLISH:
        return w
    heard = sound(w)
    return SPELLING.get(w) or SOUNDS.get(heard) or ENDINGS.get(re.sub(r"[aeiu]$", "", heard), w)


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
    for raw in re.findall(r"[\u0900-\u097F]+|[a-z]+|\d+(?:\.\d+)?", bare(text.lower())):
        w = PLAIN.get(raw) or (latin(raw) if DEVANAGARI.match(raw) else raw)
        out.append(known_word(w))
    return out


def mentioned(text, names):
    """Recorded names in the text, by their sound, so "पनीर टिक्का" is Paneer Tikka. The longest name wins over one inside it."""
    line = " ".join(sound(latin(x) if DEVANAGARI.match(x) else x) for x in re.findall(r"[\u0900-\u097F]+|[a-z]+", bare(text.lower())))
    found = []
    for name in sorted(names, key=len, reverse=True):
        heard = " ".join(sound(x) for x in re.findall(r"[a-z]+", name.lower()))
        if heard and re.search(rf"\b{re.escape(heard)}\b", line):
            found.append(name)
            line = re.sub(rf"\b{re.escape(heard)}\b", " ", line)
    return found


DAY_SOUNDS = {sound(latin(bare(w)) if DEVANAGARI.match(w) else w): day for w, day in DAY_OF.items()}


def weekday(word):
    return DAY_SOUNDS.get(sound(word), "")


def period(w):
    """The time a question names, in English; 'kal' alone is both yesterday and tomorrow, so its tense decides, or the person does."""
    s = set(w)
    if "kal" in s or "parson" in s:
        word = "kal" if "kal" in s else "parson"
        at = w.index(word)
        back, on = ("yesterday", "tomorrow") if word == "kal" else ("the day before yesterday", "the day after tomorrow")
        near = set(w[max(0, at - 2):at])
        if near & {"beeta"}:
            return back
        if near & {"aane"}:
            return on
        past, ahead = bool(s & PAST) and not re.search(r"\braha hai\b", " ".join(w)), bool(s & AHEAD)
        return back if past and not ahead else on if ahead and not past else "?"
    for unit, name in (("hafta", "week"), ("mahina", "month")):
        if unit in s:
            return ("last " if "beeta" in s else "next " if "aane" in s or "hoga" in s else "this ") + name
    if "weekend" in s:
        return "this weekend"
    if day := next((d for x in w if (d := weekday(x))), ""):
        return day.capitalize()
    return "today" if s & {"aaj", "abhi", "raat", "shaam"} else ""


STEMS = "kar|karo|hata|badha|ghata|badal|mangwa|bana|laga|bhej|nikal|de|kharid|likh|daal|jod|update|set|band|chalu|bol|rakh|mita|bula|rok|bhar|cancel|phone|call"
COMMAND = re.compile(rf"\b(?:{STEMS}) do\b|\b(?:kardo|mangwao|mangao|kharido|badlo|nikalo|rakho)\b|\b(?:hata|badha|ghata|badal|jod|likh|bhej|bula|laga|cancel|update|karo)$")
# Words that make "… kar do" a request to be told something rather than to change a record.
TELL = {"batao", "plan", "list", "taiyari", "samjhao", "report", "summary", "hisab", "madad", "help", "tulna", "compare"}


def translate(text, names=(), stations=()):
    """(English question or None, whether 'kal' must be settled first)."""
    w = words_of(text)
    s, line = set(w), " ".join(w)
    when = period(w)
    known = mentioned(text, [*names, *stations])
    station = next((n for n in known if n in stations), "")
    thing = next((n for n in known if n not in stations), "") or next((x for x in w if x in ("paneer", "chicken", "rice", "lentils", "oil", "milk", "onion", "tomato", "potato", "flour", "butter")), "")
    has = lambda *any_of: bool(s & set(any_of))  # noqa: E731
    asks = has("kya", "kitna", "kaun", "kab", "kyun", "kaise", "kaisa", "kahan", "chahiye", "sakta", "karun", "koi", "kis", "kisse", "kisne")
    number = next((x for x in w if x.isdigit()), "")
    past = when in ("yesterday", "last week", "last month") or bool(s & {"tha", "hua", "bika", "kamaya"}) and when not in ("tomorrow", "next week", "next month")
    settle = when == "?"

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
    ordered = COMMAND.search(line) and not asks or has("tum") and has("sakta") and re.search(rf"\b(?:{STEMS})\b", line)
    if ordered and not s & TELL and "agar" not in s and (thing or number or has("order", "stock", "saman", "staff", "waiter", "chef", "menu", "daam", "supplier", "alert", "shift", "chutti", "cancel", "kitchen", "station", "dish", "recipe", "phone", "message")):
        if has("cancel") or has("order") and number and not thing:
            return f"Cancel order {number}".strip() + ".", False
        if has("staff", "waiter", "chef", "shift", "chutti"):
            return "Change the staff.", False
        if has("menu", "daam", "dish"):
            return "Change the menu prices.", False
        return f"Buy {thing or 'stock'}.", False

    # Subjects the records do not hold, and how to use the app: the English answer says so plainly.
    if has("tankhwah", "salary", "vetan", "pagaar", "pagar"):
        return "What are the staff paid?", False
    if re.search(r"\bbijli|\bkiraya\b|\bbill\b", line) and not has("order"):
        return "How much is the electricity bill?", False
    if has("data", "file", "excel", "csv") and (asks or re.search(r"\b(?:daal|dal|upload|import|jod)", line)):
        return "How do I import past sales?", False
    if has("daam", "mehenga", "mehnga", "sasta") and asks:
        return "What are the prices?", False

    # Conversation, and follow-ups that lean on the answer before.
    short = len(w) <= 5
    if has("namaste") and len(w) <= 3:
        return "Hello", False
    if has("shukriya") and len(w) <= 4:
        return "Thank you", False
    if has("aasan") or has("samjhao") and short:
        return "Explain that simply", False
    if re.search(r"\baur (?:batao|kuch)\b", line) and short:
        return "Tell me more", False
    if re.fullmatch(r"(?:(?:aisa|lekin|par|magar|wo|ye|aur) )*kyun(?: (?:hai|hua|aisa|bhala))*|(?:iski |is ka |ye )?(?:kya )?wajah(?: kya)?(?: hai)?", line):
        return "Why?", False
    if short and re.search(r"\b(?:kya karun|kya karna chahiye|kya karo|kya karna hai)\b", line) and not thing and not has("waiter", "chef", "staff"):
        return "What should I do?", False
    if w and w[0] == "aur" and short and not has("kitna", "kaun", "kyun"):
        if thing or station:
            return f"What about {thing or station}?", False
        rest = [x for x in w[1:] if x not in ("ka", "ko", "mein", "ne", "hai", "hoga", "tha")]
        if rest and all(x in ("kal", "parson", "aaj", "beeta", "aane", "hafta", "mahina", "weekend") or weekday(x) for x in rest) and when:
            return (None, True) if settle else (f"What about {when}?", False)
        if has("waiter", "chef"):
            return f"What about the {'chefs' if 'chef' in s else 'waiters'}?", False

    if has("agar", "yadi", "maan"):
        count = next((COUNT[x] for x, after in zip(w, w[1:]) if x in COUNT and after in ("waiter", "chef", "log", "staff")), "one")
        if has("supplier", "delivery", "supply") and has("late", "der", "nahi", "na", "ruka", "band"):
            return f"What if the {thing + ' ' if thing else ''}supplier is late?", False
        if has("waiter", "chef", "staff") and has("kam", "nahi", "na", "chutti", "bimar", "gaayab", "chala", "chhod"):
            return f"What if we are {count} {'chef' if 'chef' in s else 'waiter'}{'' if count in ('one', '1') else 's'} short?", False
        if station and has("kharab", "band", "khatam", "nahi", "na"):
            return f"What if the {station} breaks down?", False
        if thing and has("khatam", "na", "nahi", "kam", "milta"):
            return f"What if we run out of {thing}?", False
        if has("customer", "log", "order", "bheed") and has("kam", "nahi", "na"):
            return "What if we have fewer customers?", False
        if has("bheed", "zyada", "bahut", "dugna", "double", "party"):
            return "What if we have a rush?", False
        return None, False
    if has("munafa"):
        return "Are we making a profit?", False
    if has("barbad", "phenka") or re.search(r"\bphenk|\bfenk", line):
        return "How can I reduce waste?", False
    if has("khulta", "khula", "kholta", "khulega") and not has("order", "station") or has("band") and (has("baje", "kab") or has("karta", "hota")) or has("timing", "timings"):
        return f"What time do we {'close' if 'band' in s else 'open'}?", False
    if has("sabse", "zyada", "nahi", "kam", "pasand", "kaun") and (has("bika", "bikta", "pasand", "bik") or has("sabse") and (has("chal", "chalta", "dish", "mangwa", "mangana", "milta") or "order karta" in line)):
        worst = has("kam", "nahi") and "zyada" not in s
        return (None, True) if settle else (f"What {'sold' if past else 'sells'} {'worst' if worst else 'best'}{' ' + when if when and when != 'today' else ''}?", False)
    if has("supplier", "supply", "vendor") and not (has("order", "mangana", "lena") and has("kya", "kitna")) or has("delivery") and has("kab", "kaun") or (has("deta", "milta", "aata", "leta", "lete") and re.search(r"\b(?:kis ?se|kaun|kahan)\b", line) or has("kharidna", "mangana") and re.search(r"\b(?:kis ?se|kahan se)\b", line)) and not has("waiter", "chef", "kaam", "staff", "shift"):
        return ("When will the delivery arrive?" if has("delivery") and "kab" in s else f"Who supplies {thing}?" if thing else "Who supplies them?" if has("ye", "wo") else "Who are our suppliers?"), False
    if has("taiyari") or re.search(r"\b(?:taiyar|ready) (?:rakh\w*|karna|karun|karo|kar)\b", line) or has("liye") and has("kya") and has("banana", "karna", "chahiye", "rakhna"):
        return (None, True) if settle else (f"What should I prepare for {when if when not in ('', 'today') else 'tonight'}?", False)
    late = has("der", "late", "intezaar", "dheere", "dheema", "slow") or re.search(r"\btime lag|\bwaqt lag", line)
    if late and (has("khana", "order", "customer", "kitchen", "log", "dish") or "kyun" in s) and not (has("waiter", "chef", "staff") and not has("khana", "order")):
        return ("How many orders are waiting?" if "intezaar" in s and has("kitna") and not has("kyun", "itna") else "Why are orders slow?"), False
    if has("nahi") and has("ban", "banana", "banta", "bana") and (has("dish", "menu") or has("sakta") and not has("order") and not thing):
        return "Which dishes can't we make?", False
    if thing and (has("recipe") or has("lagta", "banta") and has("kya", "kaise") or "kaise banana" in line or "kya daal" in line):
        return f"What goes into {thing}?", False
    if thing and has("bana", "ban", "banana") and has("sakta") and (known or "kitna" in s):
        return f"How many {thing} can we make?", False
    if has("order"):
        if has("ruka") or has("nahi") and has("shuru", "ban", "nikal", "bana"):
            return "Are any orders blocked?", False
        if has("kyun"):
            return "Why are orders slow?", False
        if has("pehle", "purana", "aane", "zaroori") and has("kaun", "kya", "banana", "kis") and not has("hafta", "mahina"):
            return "Which order should the kitchen start next?", False
        if thing and has("karna", "chahiye", "kitna", "karun", "karo"):
            return f"How much {thing} should we order?", False
        if has("karna", "chahiye", "karun", "dena", "lena", "do") and has("kya", "kaun") and not has("aaya"):
            return "What should I reorder?", False
        if has("baaki", "khula") or has("raha") and has("ban", "chal"):
            return "How many orders are waiting?", False
        if has("aaya", "kitna", "mila", "hua"):
            if settle:
                return None, True
            return {"today": "How many orders did we take today?", "yesterday": "How many orders did we take yesterday?", "": "How many orders are waiting?"}.get(when, f"What were sales {when}?" if past else None), False
    money = has("bikri", "kamai", "bika", "bikega", "bikegi", "bikenge", "kamaya") or has("paisa") and has("aaya", "hua", "kitna", "kamaya") and not thing
    if (money or has("customer", "order")) and (has("badhna", "ghatna", "upar", "neeche") or has("pehle") and has("kam", "zyada") or has("trend")):
        return "Are sales going up or down?", False
    if money or has("saman") and has("hoga") and re.search(r"\bbik", line):
        if settle:
            return None, True
        if when in ("tomorrow", "the day after tomorrow", "next week", "next month", "this weekend") or has("hoga", "bikega", "bikegi", "bikenge") and not past:
            return f"What will sales be {when if when not in ('', 'today') else 'next week'}?", False
        return {"today": "How many orders did we take today?", "": "How are sales?"}.get(when, f"What were sales {'on ' if when in {d.capitalize() for d in DAYS} else ''}{when}?"), False
    if has("bheed") and (has("hoga", "aayega", "rahega", "rahegi") or has("kitna")) and when in ("tomorrow", "this weekend", "next week", "today"):
        return f"How busy will {when} be?", False
    if has("mangana", "kharidna", "mangwa") or has("lena", "lana", "dena") and has("chahiye", "kya", "kitna"):
        night = " for tonight" if has("raat", "shaam") and when == "today" else " for today" if when == "today" and has("liye") else ""
        return (f"How much {thing} should we order" if thing else "How much should we order" if "kitna" in s else "What should I reorder") + night + "?", False
    if has("waiter", "chef", "staff", "log", "manager", "shift") or re.search(r"\b(?:kaun|koi)\b.*\b(?:kaam|duty|aaya|aayega|available|free|present|chutti|hazir|maujood|bimar|gaayab)\b", line):
        if settle:
            return None, True
        if has("kaafi", "kam", "kami", "poore", "pura", "zaroorat"):
            return "Do we have enough staff?", False
        return (f"Who is working {'on ' if when in {d.capitalize() for d in DAYS} else ''}{when}?" if when not in ("", "today", "this month", "last month", "next month") else "Who is available today?"), False
    if station:
        return f"How busy is the {station}?", False
    if has("kitchen", "station", "grill", "tandoor", "chulha"):
        return "How busy is the kitchen?", False
    if has("taiyar", "set") and not thing:
        return (None, True) if settle else (f"Are we ready for {when if when in ('tomorrow', 'this weekend') or when in {d.capitalize() for d in DAYS} else 'tonight'}?", False)
    if thing and has("kitna", "bacha", "kam", "khatam", "stock", "hai", "kaafi", "kami", "gaya"):
        return f"How much {thing} do we have?", False
    if has("kam", "khatam", "kami") and has("stock", "saman", "kya", "kaun", "cheez", "kis", "kin", "koi"):
        return "Which ingredients are running low?", False
    if has("stock", "saman", "fridge", "godown", "store") and has("kitna", "bacha", "batao", "kya", "kaisa"):
        return "What stock do we have?", False
    if has("kitna") and has("bacha"):  # an ingredient we do not know: let the assistant say that it is not recorded
        rest = [x for x in re.findall(r"[a-z]+", text.lower()) if x not in MARKERS and x not in SPELLING and x not in WORDS]
        return (f"How much {rest[0]} do we have?" if rest else None), False
    if has("dhyan", "dikkat", "zaroori", "chinta", "gadbad") or has("pehle") and has("karna", "karun"):
        return "What needs my attention right now?", False
    if (has("sudhar", "sudharna", "behtar", "improve", "badhana") or re.search(r"\bbikri badh", line)) and (asks or has("batao")):
        return "How can I improve?", False
    if has("chal") and has("kaisa", "kya") and not has("match", "film") or has("sab") and has("theek") or has("haal") and has("kya", "batao"):
        return "How are things going?", False
    return None, settle


def read(text, names=(), stations=()):
    """How a Hindi question is read, or None for a text that is not Hindi."""
    lang = language(text)
    if not lang:
        return None
    # "Kya saman kam hai aur aaj kaun kaam par hai?": both halves are answered when both are understood.
    halves = [p for p in re.split(r"\s+(?:aur|और)\s+|[?।]\s*", text) if p.strip()]
    if len(halves) == 2 and all(len(h.split()) > 2 for h in halves):
        both = [translate(h, names, stations) for h in halves]
        if all(e for e, _ in both) and both[0][0] != both[1][0]:
            return Read(lang, " ".join(e for e, _ in both))
    english, settle = translate(text, names, stations)
    if settle:
        if lang == "hi":
            return Read(lang, ask="“कल” से आपका मतलब बीता हुआ कल है या आने वाला कल?", choices=[re.sub("कल", "बीता कल", text, count=1), re.sub("कल", "आने वाला कल", text, count=1)])
        return Read(lang, ask="\"Kal\" se matlab beeta hua kal hai ya aane wala kal?", choices=[re.sub(r"\bkal\b", "beeta kal", text, count=1, flags=re.I), re.sub(r"\bkal\b", "aane wala kal", text, count=1, flags=re.I)])
    return Read(lang, english) if english else Read(lang, ask=ASK[lang], choices=CHOICES[lang])


def joined(items, hi):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + (" और " if hi else " aur ") + items[-1] if items else ""


REASON = {"insufficient_stock": ("{} काफ़ी नहीं है", "{} kaafi nahi hai"), "station_full": ("{} भरा हुआ है", "{} bhara hua hai")}


# Follow-up questions in the language of the conversation: each reads back as the English one.
FOLLOW_UPS = {
    "What should I reorder first?": ("क्या मंगाना चाहिए?", "Kya mangana chahiye?"), "Are any orders blocked?": ("कौन से ऑर्डर रुके हैं?", "Kaunse order ruke hain?"),
    "What if we have a rush?": ("अगर अचानक भीड़ हो जाए तो?", "Agar achanak bheed ho jaye to?"), "Which orders should we start first?": ("पहले कौन सा ऑर्डर बनाना है?", "Pehle kaunsa order banana hai?"),
    "What are we running out of?": ("कौन सा सामान कम है?", "Kaunsa saman kam hai?"), "Do we have enough staff?": ("क्या स्टाफ़ काफ़ी है?", "Kya staff kaafi hai?"),
    "Are we ready for tonight?": ("क्या आज रात के लिए सब तैयार है?", "Kya aaj raat ke liye sab taiyar hai?"), "Can the kitchen take more orders?": ("किचन कितना व्यस्त है?", "Kitchen kitna busy hai?"),
    "What are our best sellers?": ("सबसे ज़्यादा क्या बिकता है?", "Sabse zyada kya bikta hai?"), "Are we ready for tomorrow?": ("क्या आने वाले कल के लिए सब तैयार है?", "Kya aane wale kal ke liye sab taiyar hai?"),
    "What needs my attention right now?": ("अभी किस चीज़ पर ध्यान देना है?", "Abhi kis cheez par dhyan dena hai?"), "Which ingredients are running low?": ("कौन सा सामान कम है?", "Kaunsa saman kam hai?"),
    "What if we have fewer customers?": ("अगर ग्राहक कम हों तो?", "Agar customer kam ho to?"), "What sales can we expect this week?": ("अगले हफ़्ते कितनी बिक्री होगी?", "Agle hafte kitni bikri hogi?"),
    "Which month was strongest?": ("पिछले महीने कितनी बिक्री हुई?", "Pichle mahine kitni bikri hui?"),
}


def follow_up(text, lang):
    """A suggested question in the language of the conversation; an unlisted one stays as it is."""
    if m := re.fullmatch(r"Who supplies (.+)\?", text):
        return f"{m[1]} कौन देता है?" if lang == "hi" else f"{m[1]} kaun deta hai?"
    return FOLLOW_UPS[text][0 if lang == "hi" else 1] if text in FOLLOW_UPS else text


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
    if any(a.topic == "unsupported" and re.search(r"allerg|gluten|vegan", a.text, re.I) for a in asks):
        say("एलर्जी की जानकारी यहाँ दर्ज नहीं है। **हर चीज़ किचन से पूछें, और पक्का न हो तो डिश न परोसें।**", "Allergy ki jaankari yahan darj nahi hai. **Har cheez kitchen se poochhein, aur pakka na ho to dish na parosein.**")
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
            if buy := [f.subject for f in v.buy(names)[:5]]:  # the amounts are worked out, not recorded, so they stand in the table
                say(f"{joined(buy, hi)} मंगाएँ।", f"{joined(buy, hi)} mangaiye.")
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
    if "waste" in topics:
        for f in v.all("waste")[:3]:
            say(f"पिछले {num(f.values['days'])} दिनों में {num(f.values['quantity'])} {f.values['unit']} {f.subject} फेंका गया।", f"Pichle {num(f.values['days'])} dinon mein {num(f.values['quantity'])} {f.values['unit']} {f.subject} phenka gaya.")
        if f := v.one("no_waste"):
            say(f"पिछले {num(f.values['days'])} दिनों में कोई बर्बादी दर्ज नहीं हुई। जो फेंका जाए उसे Inventory पेज पर लिखें, तब वजह दिखेगी।", f"Pichle {num(f.values['days'])} dinon mein koi barbadi darj nahi hui. Jo phenka jaye use Inventory page par likhein, tab wajah dikhegi.")
    dishes = [n for a in asks for n in a.records.dishes]
    if "recipes" in topics and dishes:
        for f in v.all("recipe", dishes)[:3]:
            say(f"{f.subject} की एक प्लेट में लगता है: {f.values['uses'].replace(' and ', ' और ')}।", f"{f.subject} ki ek plate mein lagta hai: {f.values['uses'].replace(' and ', ' aur ')}.")
    if "recipes" in topics:
        for f in v.all("portions", dishes)[:4]:
            say(f"{f.subject}: अभी {num(f.values['portions'])} प्लेट बन सकती हैं; सबसे पहले {f.values['limit']} ख़त्म होगा।", f"{f.subject}: abhi {num(f.values['portions'])} plate ban sakti hain; sabse pehle {f.values['limit']} khatam hoga.")
    if "suppliers" in topics:
        for f in v.all("supplier", names)[:3]:
            say(f"{f.subject}: {f.values['supplier']} से आता है।", f"{f.subject}: {f.values['supplier']} se aata hai.")
    text = " ".join(out)
    for role, deva in ROLES.items() if hi else ():
        text = re.sub(rf"\b{role}\b", deva, text)
    return text or None
