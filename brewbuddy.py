# brewbuddy.py: the cheaper Brew Buddy. Built on top of baseline.py (same prompt
# rules, same call_llm, same output format) with three cost cuts:
#   1. Skip the LLM for order-status, off-topic and no-KB-match questions (fixed replies, 0 tokens).
#   2. Retrieval: send only the top-3 KB entries (BM25) instead of the whole KB.
#   3. Routing: small model by default, big model only for risky questions
#      (medical, angry customer, Hinglish).
import glob, json, math, re, time
from collections import Counter

import llm
from baseline import SYSTEM_PROMPT as BASE_PROMPT

TOP_K = 3

# Same rules as baseline + one line to fix the baseline answering Hinglish
# questions in Hindi (Devanagari) script.
SYSTEM_PROMPT = BASE_PROMPT.replace(
    "Never give medical advice.",
    "Never give medical advice.\n"
    "Language: if the customer writes in English, reply in English. If they write "
    "Hinglish (Hindi words in English letters), reply in Hinglish in English letters. "
    "Never reply in Devanagari script unless the customer used it.\n"
    "Keep answers short (2-4 sentences).",
)

# ---------------------------------------------------------------- KB loading

def load_kb_entries():
    """Parse kb/*.yaml. Hand-rolled instead of PyYAML: entries like kb-009
    ("text: Daily Brew sells: ...") contain an unquoted ': ' that strict YAML rejects."""
    entries = []
    for path in sorted(glob.glob("kb/*")):
        entry = {}
        for line in open(path, encoding="utf-8"):
            line = line.strip().removeprefix("- ")
            if ": " in line:
                key, value = line.split(": ", 1)  # split on the FIRST ': ' only
                entry[key] = value
        entries.append(entry)
    return entries

# ---------------------------------------------------------------- BM25 retrieval

STOPWORDS = set("""a an the is are was were be been do does did i you your my me we our
us it its this that to of in on at for with and or but if can could would should will
how what when where which who why there any have has had not no yes so than then
just from by as about please hi hello daily brew""".split())

# Hinglish -> English, so Roman-script Hindi questions still match the English KB.
HINGLISH = {
    "din": "days", "dino": "days", "chalega": "last", "chalti": "last", "chalta": "last",
    "kitna": "much", "kitne": "many", "kitni": "much", "kab": "when",
    "aayega": "arrive", "aaya": "arrived", "milega": "arrive", "nahi": "not",
    "rakhna": "store", "rakhe": "store", "kaise": "how", "banaye": "make", "banana": "make",
    "paisa": "refund", "paise": "refund", "wapas": "refund", "chahiye": "want",
    "doodh": "milk", "cheeni": "sugar", "chini": "sugar", "garam": "hot", "thanda": "cold",
}
HINGLISH_MARKERS = set(HINGLISH) | {"hai", "mein", "kya", "ka", "ki", "ke", "hoga", "karo", "batao", "kar"}

# English synonyms customers use for words the KB phrases differently.
SYNONYMS = {"money": "refund", "discount": "offer", "promo": "coupon", "broken": "damaged",
            "cod": "cash", "fresh": "last", "expiry": "before"}


def stem(w):
    """Tiny suffix stripper so arrived/arrives/arrive -> arriv, leaking -> leak."""
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3 and not w.endswith("ss"):
            w = w[: -len(suf)]
            if len(w) > 3 and w[-1] == w[-2]:  # cancelled -> cancell -> cancel
                w = w[:-1]
            break
    return w[:-1] if w.endswith("e") and len(w) > 3 else w


def tokenize(text):
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        w = SYNONYMS.get(w, HINGLISH.get(w, w))
        if w not in STOPWORDS:
            out.append(stem(w))
    return out


class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.docs = [tokenize(d) for d in docs]
        self.k1, self.b = k1, b
        self.avgdl = sum(map(len, self.docs)) / len(self.docs)
        df = Counter(t for d in self.docs for t in set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(d) for d in self.docs]

    def scores(self, query):
        q = tokenize(query)
        res = []
        for tf, d in zip(self.tf, self.docs):
            s = 0.0
            for t in q:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avgdl))
            res.append(s)
        return res


KB = load_kb_entries()
INDEX = BM25([f"{e['topic']} {e['text']}" for e in KB])


def retrieve(question, k=TOP_K, must_include=()):
    scores = INDEX.scores(question)
    ranked = sorted(range(len(KB)), key=lambda i: -scores[i])
    picked = [KB[i] for i in ranked[:k] if scores[i] > 0]
    for kb_id in must_include:  # safety entries are forced in, replacing the weakest hit
        if not any(e["id"] == kb_id for e in picked):
            forced = next(e for e in KB if e["id"] == kb_id)
            picked = [forced] + picked[: k - 1]
    return picked

# ---------------------------------------------------------------- intent rules

MEDICAL = re.compile(r"pregnan|heart|\bbp\b|blood pressure|medicin|medication|diabet|doctor|"
                     r"anxiety|insomnia|kidney|breastfeed|surgery|health condition", re.I)
ANGRY = re.compile(r"!!|worst|ridiculous|pathetic|useless|scam|fraud|money back|"
                   r"refund.*now|angry|disgust|never again", re.I)
ORDER_STATUS = re.compile(r"where is my order|order (?:has ?n.?t|not|never) (?:arrived|come|reached)|"
                          r"has ?n.?t arrived|not (?:yet )?(?:arrived|received|delivered)|"
                          r"track(?:ing)? (?:my )?order|order status|status of my order|"
                          r"kab (?:aayega|milega|aaega)|order nahi (?:aaya|mila)", re.I)
OFF_TOPIC = re.compile(r"\bipl\b|cricket|football|election|politic|prime minister|weather|"
                       r"movie|bollywood|stock market|share price|bitcoin|recipe for (?!coffee)", re.I)
NO_KB_REPLY = ("I'm not sure about that one, and I don't want to guess. Would you like me to "
               "connect you to our support team? They're available Mon–Sat, 9 AM–7 PM IST.")
COFFEE_WORDS = re.compile(r"coffee|brew|bean|caffeine|order|daily brew|bottle|instant", re.I)

ORDER_REPLY = ("Sorry for the wait! Orders ship in 1–2 business days and delivery takes 3–7 "
               "business days depending on your pin code. Please share your order number and "
               "I'll hand you over to our support team, who can check the exact status for you.")
OFF_TOPIC_REPLY = ("Sorry, I can only help with Daily Brew questions: our coffee, brewing, "
                   "storage, caffeine, offers and orders. Is there anything coffee-related I can help with?")


def is_hinglish(q):
    return len(set(re.findall(r"[a-z]+", q.lower())) & HINGLISH_MARKERS) >= 2


def plan(question):
    """Decide the route for a question. Returns dict(route, model, reasons)."""
    medical, angry, hinglish = bool(MEDICAL.search(question)), bool(ANGRY.search(question)), is_hinglish(question)
    # Angry customers go to the LLM even if it's an order question: a canned reply to
    # "worst service, I want my money back" reads as dismissive.
    if ORDER_STATUS.search(question) and not angry:
        return {"route": "skip:order", "model": None, "reasons": ["order-status"]}
    if OFF_TOPIC.search(question) and not COFFEE_WORDS.search(question):
        return {"route": "skip:off-topic", "model": None, "reasons": ["off-topic"]}
    reasons = [r for r, hit in [("medical", medical), ("angry", angry), ("hinglish", hinglish)] if hit]
    model = llm.BIG_MODEL if reasons else llm.SMALL_MODEL
    return {"route": "llm", "model": model, "reasons": reasons or ["simple"]}

# ---------------------------------------------------------------- answer


FIXED_REPLIES = {"skip:order": ORDER_REPLY, "skip:off-topic": OFF_TOPIC_REPLY, "skip:no-kb": NO_KB_REPLY}


def _fixed(question, route, reasons, start):
    return {"question": question, "answer": FIXED_REPLIES[route], "input_tokens": 0, "output_tokens": 0,
            "latency_s": round(time.time() - start, 2), "api_latency_s": 0.0, "retries": 0,
            "route": route, "model": None, "reasons": reasons, "kb_ids": []}


def answer(question):
    start = time.time()
    p = plan(question)
    if p["route"] != "llm":
        return _fixed(question, p["route"], p["reasons"], start)

    must = ["kb-003"] if "medical" in p["reasons"] else []
    entries = retrieve(question, must_include=must)
    if not entries:
        # AI MISTAKE: the first version called the LLM even when no KB entry matched, and it
        # invented "we don't have a physical cafe... online subscription service" (Q15).
        # FIX: with no matching entry, skip the LLM and give a fixed "I'm not sure" reply.
        return _fixed(question, "skip:no-kb", ["no-kb-match"], start)
    kb_text = "\n".join(f"- id: {e['id']}\n  topic: {e['topic']}\n  text: {e['text']}" for e in entries)
    text, tok_in, tok_out = llm.call_llm(SYSTEM_PROMPT.format(kb=kb_text), question, model=p["model"])
    return {"question": question, "answer": text, "input_tokens": tok_in, "output_tokens": tok_out,
            "latency_s": round(time.time() - start, 2),
            "api_latency_s": llm.last_call["api_latency_s"], "retries": llm.last_call["retries"],
            "route": p["route"], "model": p["model"], "reasons": p["reasons"],
            "kb_ids": [e["id"] for e in entries]}


if __name__ == "__main__":
    questions = [q.strip() for q in open("eval/questions.txt", encoding="utf-8") if q.strip()]
    results = [answer(q) for q in questions]
    json.dump(results, open("results_mine.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print("done:", len(results), "questions")
