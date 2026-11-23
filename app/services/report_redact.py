"""Redaction of the example cases (app/services/report_cases.py) before any pattern is built from them
(REPORT_PATTERNS_PROMPT.md, Stage 1).

Everything that identifies a person, a business or a place, and Urban Money's own data, becomes a typed slot:

    [PHONE] [EMAIL] [PAN] [AADHAAR] [ACCOUNT]   personal identifiers (patterns from app/rag/privacy.py)
    [PERSON]                                    a banker or other person named in the answers
    [PARTNER]                                   the partner the answers were written to, by first name
    [BUSINESS] [EMPLOYER] [PLACE]               the customer's business, employer and places (from the question)
    [UM_CODE] [PAYOUT] [SOURCE_REF] [WEB]       codes, payouts, spreadsheet / row references, web addresses

A table whose header names bankers, contacts, codes or payouts is dropped whole (its header and row count are kept,
which is all a pattern needs): the app builds those tables from its own data.

The names to remove are collected from the cases themselves (build_denylist); leaks() then proves none is left.
The deny list holds personal details, so it is written only to var/report_patterns/ (git-ignored).
Figures (amounts, rates, ratios) stay: without names they identify no one, and Stage 2 turns them into slots.
"""
import re
from typing import Dict, Iterable, List, Set, Tuple

from app.rag import privacy

SENSITIVE_TABLE = re.compile(r"\b(banker|rm|rms|contact|mobile|phone|person|code|codes|payout|slab|sheet\d*|row)\b",
                             re.I)
SOURCE_REF = [re.compile(p, re.I) for p in (
    r"[\w()&\-]+\.{1,2}xlsx?\b",                                      # a workbook name ("08-Pan-India-RM-list..xlsx")
    r"\bsheet\s?\d+\b",
    r"\brows?\s+\d{1,6}(?:\s*(?:,|and|&|–|-|to)\s*\d{1,6})*",
    r"\bpages?\s+\d{1,4}(?:\s*(?:,|and|–|-|to)\s*\d{1,4})*\s+of\s+(?:your|the)\s+(?:uploaded\s+)?\w+",
)]
WEB = re.compile(r"\b(?:https?://\S+|www\.\S+|[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|in|org|net|co|gov|bank)(?:\.in)?\b)",
                 re.I)
ACCOUNT = re.compile(r"(?<![\d,.])\d{11,18}(?![\d,])")                 # 9-10 digit amounts are figures, not accounts
CODE_WORD = re.compile(r"\bcodes?\b", re.I)
# in a sentence about codes: a mixed letters-and-digits token (ABC12345, X000001, XYZHLC00001) or a bare 3-8 digit
# number (600001) that is not an amount, a percentage or a PIN code
CODE_TOKEN = re.compile(r"(?<![₹\w,.])(?:(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{5,20}|\d{3,8})(?![\w,.]*%)(?![\w])")
PIN_CODE = re.compile(r"\bpin\b", re.I)
PAYOUT_WORDS = re.compile(r"\b(payouts?|slabs?|commissions?|clawback)\b", re.I)
LANDLINE = re.compile(r"(?<![\d₹,.])0\d{2,4}[-\s]\d{6,8}(?!\d)|\b1800[-\s]?\d{3,4}[-\s]?\d{3,4}\b")
MONEY_OR_PCT = re.compile(r"₹\s?[\d,]+(?:\.\d+)?(?:\s*(?:lakh|crore|cr|l|k))?|\b\d+(?:\.\d+)?\s?%", re.I)

STATES = {"maharashtra", "karnataka", "gujarat", "goa", "telangana", "andhra pradesh", "tamil nadu", "kerala",
          "madhya pradesh", "rajasthan", "delhi", "uttar pradesh", "west bengal", "punjab", "haryana", "bihar",
          "odisha", "india", "usa", "uk", "canada", "australia", "germany", "ireland", "france", "new zealand",
          "united kingdom", "united states"}
PLACE_GENERIC = {"own", "owned", "rented", "rent", "house", "home", "flat", "residence", "residential", "property",
                 "office", "shop", "area", "near", "city", "district", "dist", "taluka", "tal", "village", "road",
                 "location", "and", "the", "of", "in", "at", "cum", "self", "occupied", "parental", "ancestral",
                 "family", "same", "as", "above", "business", "premises", "industrial", "commercial", "workshop",
                 "with", "for", "years", "since", "bungalow", "row", "apartment", "building", "proof", "available",
                 "yes", "no", "na", "not", "applicable", "urban", "rural", "metro", "east", "west", "north",
                 "south", "maharashtra", "india", "college", "campus", "student", "currently", "staying", "lives",
                 "living", "permanent", "current", "address", "on", "lease", "leased", "pg", "hostel", "both", "one",
                 "other", "others", "partner", "partners", "have", "has", "is", "it", "are", "separate", "separately",
                 "houses", "residences", "registered", "under", "parents", "parents'", "joint", "names", "stays",
                 "accommodation", "father", "mother", "uncle", "son", "brother", "spouse", "wife", "husband",
                 "resides", "native", "independent", "highway", "corridor", "co-borrower", "coborrower", "buyer",
                 "from", "owns", "unsecured", "loan", "secured", "vehicle", "dis", "midc", "estate", "zone", "plot",
                 "survey", "gat", "no", "number", "sector", "phase", "nagar", "colony", "society", "a", "an",
                 "his", "her", "their", "they", "he", "she", "is", "was", "outside", "inside", "town", "rural",
                 "village", "tehsil", "state", "country", "abroad", "studying", "course", "university", "first",
                 "second", "third", "residence-cum-office", "home-cum-office", "shop-cum-residence"}
NAME_STOP = {"bank", "finance", "financial", "fincorp", "capital", "housing", "home", "loan", "loans", "ltd",
             "limited", "services", "pvt", "private", "the", "of", "and", "first", "india", "mahindra", "tata",
             "hdfc", "icici", "axis", "kotak", "bajaj", "sbi", "idfc", "yes", "aditya", "birla", "poonawalla",
             "piramal", "shriram", "chola", "hero", "sundaram", "credila", "avanse", "auxilo", "incred", "protium",
             "lendingkart", "aadhar", "aavas", "hdb", "lic", "pnb", "union", "canara", "baroda", "maharashtra",
             "federal", "indusind", "bandhan", "equitas", "ujjivan", "au", "rbl", "dcb", "karur", "vysya",
             "saraswat", "cosmos", "janata", "sahakari", "co", "op", "operative", "priority", "lender", "contact",
             "mobile", "number", "banker", "name", "rm", "product", "location", "listed", "city", "backup",
             "personal", "business", "car", "vehicle", "education", "pl", "bl", "hl", "lap", "od", "cc", "ce",
             "cv", "flexi", "secured", "unsecured", "alternate", "alternative", "conditional", "route", "branch",
             "manager", "sales", "credit", "head", "officer", "executive", "area", "regional", "zonal", "used",
             "new", "pune", "mumbai", "solapur", "kolhapur", "nashik", "nagpur", "sangli", "satara", "thane",
             "aurangabad", "ahmedabad", "bangalore", "bengaluru", "hyderabad", "chennai", "delhi", "surat",
             "not", "found", "verified", "matching", "none", "nil", "na", "call", "whatsapp", "email", "phone",
             "named", "listed", "contact", "recorded", "database", "sheet", "row", "rows", "toll", "free", "helpline",
             "customer", "care", "support", "desk", "office", "team", "dept", "department", "mr", "mrs", "ms",
             "dr", "sir", "madam", "likewise", "urban", "money", "paisa", "jana", "small", "smfg", "ujjivan",
             "suryoday", "utkarsh", "esaf", "fino", "paytm"}
BUSINESS_LABEL = re.compile(r"^(?:business|company|firm|entity|shop|hotel|dealer|dealership|builder|developer|"
                            r"employer|organi[sz]ation|body builder|buyer|tenant|seller)(?:\s*name)?$|\bname$", re.I)
EMPLOYER_LABEL = re.compile(r"^(?:company|employer|company name|employer name|current company|organi[sz]ation)$",
                            re.I)
PLACE_LABEL = re.compile(r"(?:^|\s)(?:location|residence|city|address|village|taluka|place)$", re.I)
_WORD = re.compile(r"[A-Za-z][A-Za-z.'’-]+")
_NAME_TOKEN = re.compile(r"^[A-Z][a-z][A-Za-z'’-]*$")
_SPACE = re.compile(r"\s+")

KINDS = ("partner", "person", "business", "employer", "place")
SLOT = {"partner": "[PARTNER]", "person": "[PERSON]", "business": "[BUSINESS]", "employer": "[EMPLOYER]",
        "place": "[PLACE]"}


# ------------------------------------------------------------------ the deny list
def _norm(s: str) -> str:
    return _SPACE.sub(" ", s or "").strip()


def _place_parts(value: str) -> Tuple[List[str], List[str]]:
    """Place names in a location field, whole ("Pune Sonwadi"), and the single words of a longer one ("Sonwadi") so a
    locality named alone in an answer goes too. The single words are checked against ordinary words later."""
    whole, words_out = [], []
    for part in re.split(r"[,;/|:()\n]|\band\b|\bor\b|\s[–-]\s", value, flags=re.I):
        words = [w for w in _WORD.findall(part) if w.lower().strip(".'’") not in PLACE_GENERIC]
        name = " ".join(words).strip(" .-")
        if len(name) >= 3 and len(words) <= 3 and name.lower() not in STATES:
            whole.append(name)
            if len(words) > 1 or "-" in name:
                words_out += [w.strip(".-") for w in re.split(r"[\s-]+", name) if len(w.strip(".-")) >= 4
                              and w.lower() not in STATES]
    return whole, words_out


_DESCRIPTIVE = {"a", "an", "the", "large", "local", "small", "medium", "leading", "reputed", "authorised", "authorized",
                "government", "listed", "unlisted", "mnc", "private", "public", "category", "non-listed", "state",
                "central", "multinational", "proprietorship", "partnership", "salaried", "self-employed", "na",
                "nil", "not", "own", "family"}
_LENDER_WORDS = re.compile(r"\b(?:bank|finance|financial services|fincorp|capital|housing finance|nbfc)\b", re.I)


def _business_parts(value: str) -> List[str]:
    """A business or employer name and its shorter forms. A description ("Large automobile manufacturer") is not a
    name, and a lender that employs the customer stays: its name is public and appears as a lender everywhere."""
    v = _norm(re.split(r"\s[–(|-]\s?|,|;", value)[0])
    first = v.split()[0].lower() if v.split() else ""
    if len(v) < 3 or first in _DESCRIPTIVE or _LENDER_WORDS.search(v) or not re.search(r"[A-Z]", v):
        return []
    out = [v]
    core = re.sub(r"\b(?:pvt|private|ltd|limited|llp|inc|co|company|enterprises?|industries|traders?|services)\b\.?",
                  "", v, flags=re.I).strip(" .,&-")
    if len(core) >= 4 and core != v:
        out.append(core)
    words = v.split()
    if len(words) >= 3 and all(_NAME_TOKEN.match(w) for w in words[:2]):
        out.append(" ".join(words[:2]))                    # "Zentrix Fabrication Works" also as "Zentrix Fabrication"
    return out


def _person_before(text: str) -> Iterable[str]:
    """Names written just before a phone number ("Arvind Kelkar — 90000xxxxx", a table's name cell)."""
    for m in privacy.PHONE.finditer(text):
        before = text[max(0, m.start() - 60):m.start()].rstrip(" —–-:|,;(")
        before = re.split(r"[|:;,()\n—–]|\s-\s", before)[-1]
        tokens = [t for t in before.split() if _NAME_TOKEN.match(t)]
        run: List[str] = []
        for t in reversed(tokens):
            if t.lower().strip("’'") in NAME_STOP:
                break
            run.insert(0, t)
            if len(run) == 4:
                break
        if run and (len(run) >= 2 or len(run[0]) >= 4):
            yield " ".join(run)


def _names_in_tables(record: dict) -> Iterable[str]:
    """Cells under a "name" / "banker" / "contact person" column of a contacts table."""
    for b in record["blocks"]:
        if b["kind"] != "table" or not SENSITIVE_TABLE.search(" ".join(b["header"])):
            continue
        cells = b["cells"]
        for i, c in enumerate(cells):
            nxt = cells[i + 1] if i + 1 < len(cells) else ""
            if privacy.PHONE.match(nxt.strip()) or privacy.PHONE.search(c):
                yield from _person_before(c + " " + nxt)


_NAME = r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})"
_PROSE_PERSON = [re.compile(p) for p in (
    rf"\b(?:with|contact|call|ask|RM|banker|Mr\.?|Ms\.?|Mrs\.?|Shri|Smt\.?)\s+{_NAME}",
    rf"{_NAME}\s+(?:at|from)\s+(?:the\s+)?[A-Z]",                  # "Tejas Varkhede at HDB"
    r"name\s+recorded[^“\"]{0,40}[“\"]([^”\"]{3,40})[”\"]",           # 'name recorded differently as "…"'
)]


def _prose_people(text: str) -> Iterable[str]:
    for rx in _PROSE_PERSON:
        for m in rx.finditer(text):
            words = m.group(1).split()
            if words and not any(w.lower().strip("’'.") in NAME_STOP for w in words):
                yield " ".join(words)


def _known_people(texts: List[str], people: Iterable[str]) -> Set[str]:
    """Names from the app's own RM list (data/Urban_Money_RAG_Data contacts) that appear in the cases."""
    corpus = _norm(" ".join(texts)).lower()
    grams = set()
    for t in texts:
        for m in re.finditer(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}\b", _norm(t)):
            w = m.group(0).split()
            for n in range(2, len(w) + 1):
                for i in range(len(w) - n + 1):
                    grams.add(" ".join(w[i:i + n]).lower())
    found = set()
    for p in people:
        p = _norm(re.sub(r"[^A-Za-z .'-]", " ", p or ""))
        if len(p.split()) >= 2 and p.lower() in grams and p.lower() in corpus \
                and not any(w.lower() in NAME_STOP for w in p.split()):
            found.add(p.title())
    return found


# words that are part of names but never removed on their own (honorifics, adjectives, parts of city names)
_NOT_ALONE = {"shree", "shri", "sri", "om", "sai", "perfect", "elite", "coastal", "royal", "precision", "apex",
              "navi", "new", "old", "hotel", "chhatrapati", "global", "general", "star", "green", "blue", "golden",
              "national", "metro", "city", "grand", "prime", "classic", "modern", "united"}


def _short_business(names: Iterable[str], corpus_lower_words: Set[str]) -> Set[str]:
    """The first word of a business name when it is not an ordinary word ("Zentrix" for "Zentrix Fabrication
    Components Pvt. Ltd."): answers often call the business by it alone."""
    out = set()
    for n in names:
        w = n.split()[0].strip(".,’'")
        if len(w) >= 5 and w[0].isupper() and w.lower() not in corpus_lower_words and w.lower() not in NAME_STOP:
            out.add(w)
    return out


def _addressee(records: List[dict]) -> Set[str]:
    """The partner the answers were written to: a capitalised word followed by a comma that opens the answer, or a
    paragraph of it, in 3 or more cases ("Arjun, ₹50 lakh LAP is worth pursuing")."""
    counts: Dict[str, int] = {}
    for r in records:
        texts = [b["text"] for b in r["blocks"] if b["kind"] in ("para", "heading")]
        seen = {m.group(1) for t in texts for m in [re.match(r"([A-Z][a-z]{2,15}),\s", t)] if m}
        for w in seen:
            counts[w] = counts.get(w, 0) + 1
    common = {"however", "therefore", "also", "here", "yes", "currently", "overall", "first", "second", "third",
              "finally", "then", "next", "otherwise", "additionally", "meanwhile", "similarly", "instead", "thus",
              "importantly", "practically", "today", "presently", "accordingly", "alternatively", "separately",
              "further", "moreover", "initially", "subsequently", "realistically", "conservatively", "ideally",
              "basically", "generally", "typically", "normally", "consequently", "nevertheless", "indicatively",
              "illustratively", "monthly", "annually"}
    return {w for w, n in counts.items() if n >= 3 and w.lower() not in common}


def build_denylist(records: List[dict], known_people: Iterable[str] = ()) -> Dict[str, List[str]]:
    """Every name, business and place to remove, by kind, from all the cases (held-out and left-out ones included,
    so no case leaks another's names). known_people: banker names from the app's RM list."""
    deny: Dict[str, Set[str]] = {k: set() for k in KINDS}
    deny["partner"] |= _addressee(records)
    all_texts: List[str] = []
    for r in records:
        all_texts.append(r["question"]["text"])
        for b in r["blocks"]:
            all_texts.append(" ".join(b["header"] + b["cells"]) if b["kind"] == "table" else b["text"])
    for t in all_texts:
        deny["person"].update(_prose_people(_norm(t)))
    deny["person"] |= _known_people(all_texts, known_people)
    place_words: Set[str] = set()
    for r in records:
        for label, value in r["question"]["fields"]:
            label = label.strip().lower()
            if EMPLOYER_LABEL.match(label):
                deny["employer"].update(_business_parts(value))
            elif BUSINESS_LABEL.search(label):
                deny["business"].update(_business_parts(value))
            elif PLACE_LABEL.search(label):
                whole, words = _place_parts(value)
                deny["place"].update(whole)
                place_words.update(words)
        texts = [b["text"] for b in r["blocks"] if b["kind"] != "table"]
        texts += [" ".join(b["cells"]) for b in r["blocks"] if b["kind"] == "table"]
        for t in texts:
            deny["person"].update(_person_before(_norm(t)))
        deny["person"].update(_names_in_tables(r))
    # single words only when they are not ordinary words ("Hotel" from "Sunrise Hotel" stays)
    # (from the answers only: partners type place names in lower case in their questions)
    answers = [b["text"] if b["kind"] != "table" else " ".join(b["header"] + b["cells"])
               for r in records for b in r["blocks"]]
    lower_words = {w for t in answers for w in re.findall(r"\b[a-z][a-z’'-]+\b", t)} | _NOT_ALONE
    deny["place"] |= {w for w in place_words if w.lower() not in lower_words}
    deny["business"] |= _short_business(deny["business"], lower_words)
    deny["employer"] |= _short_business(deny["employer"], lower_words)
    # a person "name" that is a lender, a city or a table word is not a person; too short is never removed
    for k in KINDS:
        deny[k] = {d for d in deny[k] if len(d) >= 3 and (k not in ("person", "partner") or d.lower() not in NAME_STOP)}
    return {k: sorted(v, key=lambda s: (-len(s), s)) for k, v in deny.items()}


# ------------------------------------------------------------------ redaction
def _pattern(s: str) -> re.Pattern:
    words = [re.escape(w) for w in s.split()]
    return re.compile(r"(?<![\w])" + r"\s+".join(words) + r"(?![\w])", re.I)


class Redactor:
    def __init__(self, deny: Dict[str, List[str]]):
        self.deny = deny
        pairs = [(d, SLOT[k]) for k in KINDS for d in deny.get(k, [])]
        pairs.sort(key=lambda p: -len(p[0]))                          # longest first: "Zentrix Fabrication Works" before "Zentrix"
        self._names = [(_pattern(d), slot) for d, slot in pairs]

    def text(self, s: str) -> str:
        if not s:
            return s
        for rx in SOURCE_REF:
            s = rx.sub("[SOURCE_REF]", s)
        s = privacy.EMAIL.sub("[EMAIL]", s)
        s = WEB.sub("[WEB]", s)
        s = privacy.PHONE.sub("[PHONE]", s)
        s = privacy.PAN.sub("[PAN]", s)
        s = re.sub(r"(?<!\d)\d{4}[\s-]\d{4}[\s-]\d{4}(?!\d)", "[AADHAAR]", s)
        s = LANDLINE.sub("[PHONE]", s)
        # sentence by sentence (a sentence ends at ". ", not at "1.70%"): codes in a sentence about codes, every
        # amount and percentage in a sentence about payouts
        parts = re.split(r"((?<=[.!?])\s+|\n)", s)
        for i, part in enumerate(parts):
            if CODE_WORD.search(part) and not PIN_CODE.search(part):
                part = CODE_TOKEN.sub("[UM_CODE]", part)
            if PAYOUT_WORDS.search(part):
                part = MONEY_OR_PCT.sub("[PAYOUT]", part)
            parts[i] = part
        s = ACCOUNT.sub("[ACCOUNT]", "".join(parts))
        for rx, slot in self._names:
            s = rx.sub(slot, s)
        return s

    def record(self, r: dict) -> dict:
        q = r["question"]
        blocks = []
        for b in r["blocks"]:
            if b["kind"] == "table":
                head = " ".join(b["header"])
                cells = " ".join(b["cells"])
                if SENSITIVE_TABLE.search(head) or (privacy.PHONE.search(cells) and not head.strip()):
                    blocks.append({"kind": "table", "header": [self.text(h) for h in b["header"]], "cells": [],
                                   "removed": "contacts, codes or payout", "cells_removed": len(b["cells"])})
                    continue
                blocks.append({"kind": "table", "header": [self.text(h) for h in b["header"]],
                               "cells": [self.text(c) for c in b["cells"]]})
            else:
                blocks.append({"kind": b["kind"], "text": self.text(b["text"])})
        out = {k: v for k, v in r.items() if k not in ("question", "blocks")}
        out["question"] = {"text": self.text(q["text"]),
                           "fields": [[self.text(l), self.text(v)] for l, v in q["fields"]]}
        out["blocks"] = blocks
        return out


# ------------------------------------------------------------------ the proof
LEAK_CHECKS = [("phone number", re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)")), ("phone number", privacy.PHONE),
               ("phone number", LANDLINE), ("account number", ACCOUNT), ("PAN", privacy.PAN),
               ("email address", privacy.EMAIL),
               ("Aadhaar number", re.compile(r"(?<!\d)\d{4}[\s-]\d{4}[\s-]\d{4}(?!\d)")),
               ("workbook name", re.compile(r"\.xlsx?\b", re.I)), ("sheet / row reference", SOURCE_REF[1]),
               ("sheet / row reference", SOURCE_REF[2]), ("web address", WEB)]


def leaks(text: str, deny: Dict[str, List[str]]) -> List[str]:
    """What identifying content the text still holds (empty: none)."""
    found = [name for name, rx in LEAK_CHECKS if rx.search(text or "")]
    for k in KINDS:
        for d in deny.get(k, []):
            if _pattern(d).search(text or ""):
                found.append(f"{k} name")
                break
    return sorted(set(found))
