"""What voice says, in plain code (VOICE_ASSISTANT_PROMPT.md 3d and section 1). No model call, no cost.

speech(markdown)        the spoken version of a written answer: Indian money in lakh / crore, tables summarised
                        (never read cell by cell; banker phone numbers and UM codes are never read aloud), markdown,
                        citations, links and emoji dropped, about 20 seconds at a time ("say more"). Red flags,
                        "lender rule not loaded", "Unverified" and the disclaimer are never dropped: when the cut
                        falls before them, they are said anyway.
clean_transcript(text)  what the speech service heard, made safe to use: "$" removed (Whisper adds dollars to
                        Indian amounts), and a warning when it came back in a non-Roman script the app cannot read.
readback(text, q)       a spoken answer to a questionnaire question: the value to send and the sentence to confirm
                        it with ("I heard 45,000 rupees. Correct?"). Every number is confirmed before it is stored
                        (decision 6); the questionnaire's own checks and confirmations still run after it.

The written answer on screen never changes: this only decides what is spoken."""
import re
from typing import List, Optional, Tuple

from app.rag.eligibility import num, num_list

CHARS_PER_SECOND = 15
DEFAULT_SECONDS = 20                    # decision 7: about 20 s, then "say more"
DISCLAIMER = "Indicative only. Not a sanction. The lender makes the final decision."
MORE = "Say more for the rest. The full answer is on screen."
STATUSES = ("Policy Match", "Conditional Match", "Not Suitable", "Unverified")
_KEEP = re.compile(r"red flag|lender rule not loaded|\bunverified\b|not a sanction|indicative only", re.I)
_DISCLAIMER = re.compile(r"indicative only|not a sanction|lender makes the final decision", re.I)
# Sections that are for reading, not hearing: the bankers table (names and phone numbers), UM codes, sources
_SCREEN_ONLY = re.compile(r"banker|\bum codes?\b|source|reference", re.I)
_SCREEN_ONLY_SAY = {"banker": "Banker contacts are on screen.", "um code": "", "source": "", "reference": ""}
_RED = re.compile(r"red flags?|risks?|watch.?outs?|points to check|\bflags\b", re.I)
_PRIVATE = re.compile(r"name|mobile|phone|e-?mail|\bpan\b|aadhaar|account|address|ifsc|gstin|contact", re.I)

_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"]
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]")
_NON_ROMAN = re.compile(r"[ऀ-෿؀-ۿݐ-ݿ]")     # Indic scripts, Arabic / Urdu


# ------------------------------------------------------------------ numbers
def _trim(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".")


def say_amount(n: float) -> str:
    """Rupees as an Indian speaker says them: 85,000 / 12.5 lakh / 1.25 crore."""
    sign, n = ("minus " if n < 0 else ""), abs(n)
    if n >= 1e7:
        return f"{sign}{_trim(n / 1e7)} crore"
    if n >= 1e5:
        return f"{sign}{_trim(n / 1e5)} lakh"
    if n >= 1000:
        whole = int(round(n))
        return sign + (f"{whole // 1000},{whole % 1000:03d}" if whole % 1000 else f"{whole // 1000} thousand")
    return sign + _trim(n)


def indian_digits(n: float) -> str:
    """Exact, as an Indian reader writes it: 45,00,000 / 1,23,45,678 / 85,000 (what a spoken amount is sent as; the
    rounded "1.23 crore" is only ever said)."""
    whole, frac = int(abs(n)), abs(n) - int(abs(n))
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        s = f"{head},{tail}"
    if frac:
        s += f"{frac:.2f}"[1:].rstrip("0").rstrip(".")
    return ("-" if n < 0 else "") + s


def _money(m: re.Match) -> str:
    value, unit = m.group(2), (m.group(3) or "").strip().lower()
    if unit:
        word = {"cr": "crore", "crores": "crore", "lac": "lakh", "lacs": "lakh", "lakhs": "lakh", "l": "lakh",
                "k": "thousand"}.get(unit, unit)
        return f"{value.replace(',', '')} {word} rupees"
    n = num(value)
    return f"{say_amount(n)} rupees" if n is not None else m.group(0)


def _grouped(m: re.Match) -> str:
    """A comma-grouped figure of a lakh or more, with no currency sign: said in lakh / crore."""
    n = num(m.group(0))
    return say_amount(n) if n is not None and n >= 1e5 else m.group(0)


def _date(d: int, mth: int, y: int) -> str:
    return f"{d} {_MONTHS[mth - 1]} {y}" if 1 <= mth <= 12 and 1 <= d <= 31 else f"{d}-{mth}-{y}"


def _spoken_line(s: str) -> str:
    """One line of text, as words a voice can say."""
    s = re.sub(r"\[(?:S|s)?\d+(?:[,\s]+(?:S|s)?\d+)*\]|\[S#\]", "", s)                       # citations [S1], [1, 2]
    s = re.sub(r"【[^】]{0,40}】", "", s)                     # the model's own citation style: 【S1】, 【S1†L3】
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)                                               # images
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)                                           # links: their text
    s = re.sub(r"https?://\S+|www\.\S+", "", s)
    s = re.sub(r"~\s?(?=[₹\d])", "about ", s)                                               # "~1.5x" before ~ is markup
    s = re.sub(r"[*_`~]+", "", s)
    s = _EMOJI.sub("", s)
    s = re.sub(r"(?i)\b(PIN(?: code)?:?\s*)(\d{6})\b", lambda m: m.group(1) + " ".join(m.group(2)), s)
    s = re.sub(r"(?<!\d)[6-9]\d{9}(?!\d)", "the number on screen", s)                       # mobile numbers
    s = re.sub(r"(₹|\bRs\.?|\bINR)\s?(\d[\d,]*(?:\.\d+)?)(\s*(?:crores?|cr|lakhs?|lacs?|l|k)\b)?", _money, s, flags=re.I)
    s = re.sub(r"(?<![\d.])\d{1,3}(?:,\d{2,3})+(?:\.\d+)?(?!\d|,\d)", _grouped, s)    # a sentence comma may follow
    s = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", lambda m: _date(int(m.group(3)), int(m.group(2)), int(m.group(1))), s)
    s = re.sub(r"\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b",
               lambda m: _date(int(m.group(1)), int(m.group(2)), int(m.group(3))), s)
    s = re.sub(r"(\d)\s?%", r"\1 percent", s)
    s = re.sub(r"\bp\.?\s?a\.?(?=\s|$|[,;)])", "a year", s, flags=re.I)
    s = re.sub(r"(\d(?:\.\d+)?)x\b", r"\1 times", s)
    for a, b in (("≥", " at least "), ("≤", " up to "), (">=", " at least "), ("<=", " up to "), ("~", "about "),
                 ("&", " and "), ("→", ", then "), ("->", ", then "), ("|", ", "), ("•", "")):
        s = s.replace(a, b)
    s = re.sub(r"\s*/\s*(month|year|annum)\b", r" a \1", s)
    s = re.sub(r"\s+([.,;:!?)])", r"\1", re.sub(r"\s+", " ", s))                          # "20 years ." -> "20 years."
    return s.strip(" ,;:-")


# ------------------------------------------------------------------ tables
def _cells(line: str) -> List[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _table_summary(rows: List[str], heading: str) -> str:
    """One or two sentences for a markdown table: lender outcomes by status, else a pointer to the screen."""
    rows = [r for r in rows if not re.fullmatch(r"\|?[\s:|-]+\|?", r.strip())]
    if not rows:
        return ""
    head, body = [h.lower() for h in _cells(rows[0])], [_cells(r) for r in rows[1:]]
    if any("banker" in h or "phone" in h or "contact" in h for h in head) or _SCREEN_ONLY.search(heading or ""):
        return "Banker contacts are on screen." if any("banker" in h for h in head) or "banker" in heading.lower() else ""
    lender_col = next((i for i, h in enumerate(head) if "lender" in h), None)
    groups = {}
    for cells in body:
        status = next((st for c in cells for st in STATUSES if st.lower() in c.lower()), None)
        if status and lender_col is not None and lender_col < len(cells):
            groups.setdefault(status, []).append(re.sub(r"[*_`]", "", cells[lender_col]).strip())
    if not groups:
        # a short key-value table (Document Chat's "| Metric | Value |", a calculator's result): its headline figures
        # are said; never a customer profile, and never a name, number or address row
        if len(head) == 2 and re.search(r"value|amount|figure|result", head[1]) and 0 < len(body) <= 6 \
                and not re.search(r"profile|customer", heading or "", re.I):
            said = [f"{_spoken_line(c[0]).rstrip('.:')}: {_spoken_line(c[1])}." for c in body
                    if len(c) >= 2 and c[1].strip() not in ("", "-", "—") and not _PRIVATE.search(c[0])]
            if said:
                return " ".join(said)
        return "The details are on screen." if body else ""
    parts = []
    for st in STATUSES:
        names = groups.get(st)
        if not names:
            continue
        who = ", ".join(names[:-1]) + " and " + names[-1] if 1 < len(names) <= 3 else names[0] if len(names) == 1 \
            else f"{len(names)} lenders"
        parts.append(f"{st}: {who}.")
    return " ".join(parts) + " Details are on screen."


# ------------------------------------------------------------------ the spoken answer
def _sentences(markdown: str) -> List[Tuple[str, bool]]:
    """(sentence, must keep) in order, from a written answer."""
    out: List[Tuple[str, bool]] = []
    lines, i, heading, skip, label = (markdown or "").splitlines(), 0, "", False, ""
    while i < len(lines):
        line = lines[i].rstrip()
        if line.strip().startswith("```"):                        # code: never spoken
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                i += 1
            i += 1
            continue
        if line.lstrip().startswith("|"):
            block = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                block.append(lines[i])
                i += 1
            if not skip:
                # a bold label line right above it names the table too ("**Customer Profile**": never read out)
                said = _table_summary(block, f"{heading} {label}".strip())
                if said:
                    out.append((said, bool(_KEEP.search(said))))
            label = ""
            continue
        i += 1
        if line.strip():
            label = line.strip() if re.fullmatch(r"\*\*[^*]{2,60}\*\*:?", line.strip()) else ""
        h = re.match(r"\s*#{1,6}\s+(.*)", line)
        if h:
            heading = _spoken_line(h.group(1))
            screen = _SCREEN_ONLY.search(heading)
            skip = bool(screen)
            if screen:
                say = next((v for k, v in _SCREEN_ONLY_SAY.items() if k in heading.lower()), "")
                if say:
                    out.append((say, False))
            elif heading:
                out.append((heading.rstrip(".:") + ".", bool(_KEEP.search(heading))))
            continue
        if skip or re.fullmatch(r"\s*([-*_]\s*){3,}", line) or not line.strip():
            continue
        bullet = re.match(r"\s*(?:[-*+]|\d+[.)])\s+(.*)", line)
        text = _spoken_line((bullet.group(1) if bullet else line).lstrip("> "))
        if not text:
            continue
        in_red = bool(_RED.search(heading))          # every line under a red-flags heading is kept (the heading too)
        for sent in re.split(r"(?<=[.!?।])\s+(?=[A-Z0-9₹\u0900-\u097F])", text):
            sent = sent.strip()
            if sent:
                end = "" if sent[-1] in ".!?।" else ("।" if re.search(r"[\u0900-\u097F]", sent) else ".")
                out.append((sent + end, in_red or bool(_KEEP.search(sent))))
    return out


def speech(markdown: str, start: int = 0, seconds: int = DEFAULT_SECONDS, lang: Optional[str] = None,
           v2: bool = False) -> dict:
    """The part of the answer to say now: {"text", "more", "next", "total"}. start = the "next" of the previous part
    (0 for the first). The first part also says every must-keep sentence the cut left out, and the disclaimer once
    when the answer carries it; later parts do not repeat them. v2 (VOICE_V2 stage 4): FOIR, LTV and ABB said in full
    the first time they come up, "82/100" as "82 out of 100", "8.5-9.2" as "8.5 to 9.2"."""
    out = _speech(markdown, start, seconds, lang)
    if v2:
        said_before = " ".join(s for s, _ in _sentences(markdown)[:max(0, int(start))])
        out["text"] = v2_words(out["text"], lang, said_before)
    return out


def _speech(markdown: str, start: int, seconds: int, lang: Optional[str]) -> dict:
    items = _sentences(markdown)
    # anywhere in the answer, also below a section that is not read out (the bankers table)
    has_disclaimer = bool(_DISCLAIMER.search(markdown or ""))
    items = [(s, k) for s, k in items if not _DISCLAIMER.search(s)]            # said once, at the end
    budget = max(1, int(seconds)) * CHARS_PER_SECOND
    start = max(0, min(int(start), len(items)))
    taken, used, j = [], 0, start
    while j < len(items) and (not taken or used + len(items[j][0]) <= budget):
        if start == 0 or not items[j][1]:                         # a later part skips what the first part said
            taken.append(items[j][0])
            used += len(items[j][0]) + 1
        j += 1
    if start == 0:
        taken += [s for s, keep in items[j:] if keep]
    more = any(not keep for _, keep in items[j:])                 # must-keep ones were said in the first part
    if start == 0 and has_disclaimer:
        taken.append(DISCLAIMER)
    if more:
        taken.append(MORE)
    return {"text": spoken_in(" ".join(dict.fromkeys(taken)), lang), "more": more, "next": j, "total": len(items)}


# the words the speakable text adds ("rupees", "percent" ...) as a Hindi / Marathi voice says them (MULTILINGUAL)
_SPOKEN_WORDS = {
    "hi": [("rupees", "रुपये"), ("percent", "प्रतिशत"), ("lakh", "लाख"), ("crore", "करोड़"), ("thousand", "हज़ार"),
           ("a year", "सालाना"), ("a month", "महीना"), ("times", "गुना"), ("at least", "कम से कम"), ("up to", "तक"),
           ("about", "लगभग"), ("the number on screen", "स्क्रीन पर दिया नंबर"),
           ("years", "साल"), ("months", "महीने")],
    "mr": [("rupees", "रुपये"), ("percent", "टक्के"), ("lakh", "लाख"), ("crore", "कोटी"), ("thousand", "हजार"),
           ("a year", "वार्षिक"), ("a month", "महिना"), ("times", "पट"), ("at least", "किमान"), ("up to", "पर्यंत"),
           ("about", "सुमारे"), ("the number on screen", "स्क्रीनवरील नंबर"),
           ("years", "वर्षे"), ("months", "महिने")],
    "hi-latn": [("rupees", "rupaye"), ("the number on screen", "screen par diya number"), ("years", "saal")],
    "mr-latn": [("rupees", "rupaye"), ("the number on screen", "screen varil number"), ("years", "varshe")],
}


def spoken_in(text: str, lang: Optional[str]) -> str:
    """The speakable text in the chat's language: the app's own sentences from the catalogue (app/rag/localise.py),
    then the words this module adds. English (None) unchanged."""
    if not lang:
        return text
    from app.rag.localise import localise
    out = localise(text, lang)
    for en, word in _SPOKEN_WORDS.get(lang, []):
        out = re.sub(rf"(?<![A-Za-z]){re.escape(en)}(?![A-Za-z])", word, out)
    return out


# ------------------------------------------------------------------ VOICE_V2 stage 4: terms and number wording
# The first FOIR, LTV and ABB of an answer said in full, in the chat's language (DRAFT wording, reviewed with the
# catalogue). Skipped when the answer has already spelled it out.
_TERMS = {
    "FOIR": {None: "fixed obligations to income ratio", "hi": "आय पर तय किस्तों का अनुपात",
             "hi-latn": "income par fixed kiston ka anupaat", "mr": "उत्पन्नावरील निश्चित हप्त्यांचे प्रमाण",
             "mr-latn": "utpannavaril nishchit hapte yanche praman"},
    "LTV": {None: "loan to value", "hi": "प्रॉपर्टी की कीमत पर लोन का अनुपात",
            "hi-latn": "property ki keemat par loan ka anupaat", "mr": "मालमत्तेच्या किमतीवर कर्जाचे प्रमाण",
            "mr-latn": "malmattechya kimtivar karjache praman"},
    "ABB": {None: "average bank balance", "hi": "औसत बैंक बैलेंस", "hi-latn": "average bank balance",
            "mr": "सरासरी बँक बॅलन्स", "mr-latn": "sarasari bank balance"},
}
_SPELLED = {"FOIR": re.compile(r"fixed obligations?\s+to\s+income", re.I), "LTV": re.compile(r"loan[\s-]+to[\s-]+value", re.I),
            "ABB": re.compile(r"average (daily )?bank balance", re.I)}
# "a out of b" and "a to b" as each language orders them
_OUT_OF = {None: r"\1 out of \2", "hi": r"\2 में से \1", "hi-latn": r"\2 mein se \1", "mr": r"\2 पैकी \1",
           "mr-latn": r"\2 paiki \1"}
_TO = {None: "to", "hi": "से", "hi-latn": "se", "mr": "ते", "mr-latn": "te"}


def v2_words(text: str, lang: Optional[str] = None, said_before: str = "") -> str:
    """Spoken text made easier to follow: a score "82/100" as "82 out of 100", a range "8.5-9.2 percent" as "8.5 to
    9.2 percent", and FOIR / LTV / ABB in full the first time (not when said_before, the parts already said, has it)."""
    lang = lang if lang in _OUT_OF else None
    text = re.sub(r"(?<![\d/])(\d+(?:\.\d+)?)\s?/\s?(100|10|5)\b(?!/)", _OUT_OF[lang], text)
    text = re.sub(r"(?<![\d.,-])(\d+(?:\.\d+)?)\s?[-–]\s?(\d+(?:\.\d+)?)(?![\d,-])", rf"\1 {_TO[lang]} \2", text)
    for term, words in _TERMS.items():
        rx = re.compile(rf"\b{term}\b")
        if rx.search(said_before) or _SPELLED[term].search(text) or words[lang] in text:
            continue
        text = rx.sub(f"{words[lang]}, {term}", text, count=1)
    return text


# ------------------------------------------------------------------ VOICE_V2 stage 4: spoken summaries
# A long structured answer (a bank comparison, a customer profile / eligibility report, a CE credit report) is first
# said as a short summary, built only from the answer's own text: its first line, the lenders in their order with
# the fit the table shows, how many details are still needed, and every must-keep sentence (red flags, unverified,
# the disclaimer). Never a profile table, never a banker, number or address. "Yes" or "more" then says the answer
# section by section as before.
SUMMARY_ASK = "The full answer is on screen. Shall I go through it? Say yes, or more."
_REPORT = re.compile(r"case summary|eligibility calculation|financial eligibility|suitable lenders|documents required|"
                     r"missing information|details needed|credit assessment|credit recommendation|eligibility report|"
                     r"what decides this case|expected turnaround", re.I)
_MISSING = re.compile(r"missing information|details needed", re.I)
_LENDERS = re.compile(r"suitable lenders|lenders?\b", re.I)
_LABEL_LINE = re.compile(r"^(customer profile|lender comparison|why and what to clear|my placement suggestion|"
                         r"also check)\s*:?$", re.I)


def _plain(cell: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*_`]+|\[(?:S|s)?\d+\]", "", cell or "")).strip()


def _outline(markdown: str) -> List[dict]:
    """The answer as blocks: {"heading", "kind": "text" | "bullet" | "table", "value"} (table: list of cell rows)."""
    from app.rag.localise import to_english
    out, heading, lines, i = [], "", (markdown or "").splitlines(), 0
    while i < len(lines):
        line = lines[i].rstrip()
        if line.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                if not re.fullmatch(r"\|?[\s:|-]+\|?", lines[i].strip()):
                    rows.append(_cells(lines[i]))
                i += 1
            if rows:
                out.append({"heading": heading, "kind": "table", "value": rows})
            continue
        i += 1
        h = re.match(r"\s*#{1,6}\s+(.*)", line)
        if h:
            heading = to_english(_plain(h.group(1)))
            continue
        if not line.strip() or re.fullmatch(r"\s*([-*_]\s*){3,}", line):
            continue
        b = re.match(r"\s*(?:[-*+]|\d+[.)])\s+(.*)", line)
        out.append({"heading": heading, "kind": "bullet" if b else "text", "value": (b.group(1) if b else line).lstrip("> ")})
    return out


_AND = {None: "and", "hi": "और", "hi-latn": "aur", "mr": "आणि", "mr-latn": "ani"}


def _names(names: List[str], lang: Optional[str] = None) -> str:
    return f", ".join(names[:-1]) + f" {_AND.get(lang, 'and')} " + names[-1] if len(names) > 1 else names[0]


def _comparison(blocks: List[dict]) -> Optional[List[Tuple[str, str]]]:
    """(lender, fit) rows of the Bank Fit comparison table, in its order."""
    for b in blocks:
        if b["kind"] != "table":
            continue
        head = [h.lower() for h in b["value"][0]]
        lc = next((k for k, h in enumerate(head) if "lender" in h), None)
        fc = next((k for k, h in enumerate(head) if h == "fit" or "fit" in h.split()), None)
        if lc is not None and fc is not None:
            rows = [(_plain(r[lc]), _plain(r[fc])) for r in b["value"][1:] if len(r) > max(lc, fc) and _plain(r[lc])]
            if rows:
                return rows
    return None


def _lender_names(blocks: List[dict]) -> List[str]:
    """The lenders of the answer's lenders section (its table's lender column, else its bold-led bullets)."""
    for b in blocks:
        if b["kind"] == "table" and _LENDERS.search(b["heading"] or "") and not _SCREEN_ONLY.search(b["heading"] or ""):
            head = [h.lower() for h in b["value"][0]]
            lc = next((k for k, h in enumerate(head) if "lender" in h), None)
            if lc is not None:
                names = [_plain(r[lc]) for r in b["value"][1:] if len(r) > lc and _plain(r[lc])]
                if names:
                    return names
    return []


def summary(markdown: str, lang: Optional[str] = None, v2: bool = True) -> Optional[dict]:
    """The spoken summary of a long structured answer ({"text", "more": True, "next": 0, "summary": True}), or None
    when the answer is short (said whole anyway) or not one of these answers (said as before)."""
    blocks = _outline(markdown)
    heads = {b["heading"].lower() for b in blocks if b["heading"]}
    comp = _comparison(blocks)
    report = sum(1 for h in heads if _REPORT.search(h)) >= 3
    if not (comp or report) or not _speech(markdown, 0, DEFAULT_SECONDS, None)["more"]:
        return None
    said: List[str] = []
    if report:                                         # the answer's own first line: the result, the verdict
        for b in blocks:                               # a text line, or item 1 of the case summary's numbered list
            lead_item = b["kind"] == "bullet" and re.search(r"case summary|eligibility report", b["heading"] or "", re.I)
            if (b["kind"] != "text" and not lead_item) or _SCREEN_ONLY.search(b["heading"] or ""):
                continue
            text = _spoken_line(b["value"])
            if text and not _LABEL_LINE.match(text.strip(" *")):
                first = re.split(r"(?<=[.!?])\s+", text)[0].strip()
                said.append(first if first[-1:] in ".!?" else first + ".")
                break
    if comp:
        top, rest = comp[0], comp[1:3]
        said.append(f"I compared {len(comp)} lenders." if len(comp) > 1 else "I compared one lender.")
        said.append(f"{top[0]} is the strongest fit: {_spoken_line(top[1])}.")
        if rest:
            said.append(f"Next best: {_names([f'{l}: {_spoken_line(f)}' for l, f in rest], lang)}.")
        said.append("The comparison is on screen.")
    else:
        names = _lender_names(blocks)
        if names:
            shown = names[:3] + ([f"{len(names) - 3} more"] if len(names) > 3 else [])
            said.append(f"Suitable lenders: {_names(shown, lang)}.")
    missing = [b for b in blocks if b["kind"] == "bullet" and _MISSING.search(b["heading"] or "")]
    if missing:
        first = _spoken_line(missing[0]["value"]).split(":")[0].strip(" .")
        if first and not _PRIVATE.search(first):
            said.append(f"{len(missing)} details are still needed. The first: {first}." if len(missing) > 1
                        else f"One detail is still needed: {first}.")
    items = _sentences(markdown)
    said += [s for s, keep in items if keep and not _DISCLAIMER.search(s)]
    said.append(SUMMARY_ASK)
    if _DISCLAIMER.search(markdown or ""):
        said.append(DISCLAIMER)
    text = " ".join(spoken_in(s, lang) for s in dict.fromkeys(said))   # sentence by sentence: templates stay whole
    if v2:
        text = v2_words(text, lang)
    return {"text": text, "more": True, "next": 0, "total": len(items), "summary": True}


# ------------------------------------------------------------------ what the partner said
def clean_transcript(text: str, devanagari: bool = False) -> Tuple[str, Optional[str]]:
    """(text to use, warning or None). "script": the speech came back in a script the app cannot read (Urdu ...;
    Devanagari too unless devanagari=True, a Hindi / Marathi chat with MULTILINGUAL on): ask the partner to say it
    again or type it, rather than send it on."""
    t = (text or "").strip()
    if devanagari:
        from app.rag.indic_numbers import ascii_digits
        t = ascii_digits(t)                       # "४११००१" -> "411001": read back and sent as the app reads it
    t = re.sub(r"\$\s?(?=\d)", "", t)
    t = re.sub(r"(?<=\d)\s?(?:USD|dollars?)\b", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip()
    other = _NON_ROMAN.search(re.sub(r"[\u0900-\u097F]", "", t) if devanagari else t)
    return t, ("script" if other else None)


_DK = re.compile(r"\b(don'?t know|do not know|not sure|no idea|pata nahi|pata nahin|maloom nahi|malum nahi)\b", re.I)
_NOT_CHECKED = re.compile(r"\bnot (been )?checked\b|\bcheck nahi\b", re.I)
_UNITS = {"age": "years", "years": "years", "months": "months", "months_long": "months", "percent": "percent"}
UNCLEAR = "I did not catch that. Say it again, or type it."
# A spoken self-correction: "pachchees lakh nahi, 45 lakh", "not 25, 45 lakh", "25 lakh, sorry, 45 lakh". Since the
# number parser reads Hindi / Marathi number words (MULTILINGUAL), both figures are numbers and the first one won.
_CORRECTION = re.compile(r"(?:^|(?<=[\s,.;:!?]))(?:nahi|nahin|nahi\s+nahi|nako|no|not|sorry|i\s+mean|actually|matlab|"
                         r"नहीं|नही|नाही|नको)(?=$|[\s,.;:!?])", re.I)


def _corrected(t: str) -> str:
    """The figure the partner settled on: the text after the last correction word, when both sides hold a figure;
    otherwise the text as said ("no EMI", "nahi" alone stay as they were)."""
    parts = _CORRECTION.split(t)
    if len(parts) < 2:
        return t
    with_figure = [p for p in parts if num(p) is not None]
    if len(with_figure) == 1 and not parts[0].strip():     # "not 25 lakh, 45 lakh": the figure after the comma
        with_figure = [p for p in re.split(r"[,;]", with_figure[0]) if num(p) is not None]
    if len(with_figure) < 2:
        return t
    return with_figure[-1].strip(" ,.;:!?")


def readback(text: str, question: dict, loan_type: Optional[str] = None, lang: Optional[str] = None) -> dict:
    """As _readback, with what is said in the chat's language (MULTILINGUAL Stage 6). lang: the chat's language when
    MULTILINGUAL is on (then a transcript in Devanagari is read too); None = English, as before."""
    out = _readback(text, question, loan_type, lang)
    if lang and out.get("say"):
        out["say"] = spoken_in(out["say"], lang)
    return out


def _readback(text: str, question: dict, loan_type: Optional[str] = None, lang: Optional[str] = None) -> dict:
    """A spoken answer to one questionnaire question (the payload of /api/questionnaire/next: key, kind, options).
    {"value": what to send to /api/questionnaire/answer, "say": what to say before sending, "confirm": whether to
    wait for a yes first, "problem": None or "unclear" / "script"}. The server's own checks run after the yes."""
    t, warning = clean_transcript(text, devanagari=lang is not None)
    if warning:
        return {"value": None, "say": "I could not read that clearly. Say it again, or type it.", "confirm": False,
                "problem": "script"}
    kind, key = question.get("kind") or "text", question.get("key") or ""
    if not t:
        return {"value": None, "say": UNCLEAR, "confirm": False, "problem": "unclear"}
    if kind == "sentence":                 # a whole message (a case description, a follow-up): confirmed when it holds
        has_number = bool(re.search(r"\d", t))           # a figure, which may change the case
        said = speech(t, seconds=120)["text"] if has_number else ""
        return {"value": t, "say": f"I heard: {said} Correct?" if has_number else "", "confirm": has_number,
                "problem": None}
    if kind in ("choice", "multi", "text"):
        return {"value": t, "say": "", "confirm": False, "problem": None}    # words, shown on screen; checked by the server
    from app.rag.indic_words import answer_kind
    said_kind = answer_kind(t)                       # "माहित नाही", "चेक नाही केला" (MULTILINGUAL)
    if kind.endswith("_dk") and (_DK.search(t) or said_kind == "dont_know"):
        return {"value": "Do Not Know", "say": "I heard: do not know. Correct?", "confirm": True, "problem": None}
    if kind == "cibil" and (_NOT_CHECKED.search(t) or said_kind == "not_checked"):
        return {"value": "Not Checked", "say": "I heard: CIBIL not checked. Correct?", "confirm": True, "problem": None}
    if kind in ("pin", "mobile"):
        digits = re.sub(r"\D", "", t)
        need = 6 if kind == "pin" else 10
        if len(digits) != need:
            return {"value": None, "say": UNCLEAR, "confirm": False, "problem": "unclear"}
        label = "PIN code" if kind == "pin" else "mobile number"
        return {"value": digits, "say": f"I heard {label} {' '.join(digits)}. Correct?", "confirm": True, "problem": None}
    if kind == "money_list":
        values = num_list(t) or []
        if not values:
            return {"value": None, "say": UNCLEAR, "confirm": False, "problem": "unclear"}
        said = ", ".join(say_amount(v) for v in values)
        return {"value": " / ".join(indian_digits(v) for v in values), "say": f"I heard {said} rupees. Correct?",
                "confirm": True, "problem": None}
    if kind == "date":
        return {"value": t, "say": f"I heard {t}. Correct?", "confirm": True, "problem": None}
    n = num(_corrected(t))
    if n is None:
        return {"value": None, "say": UNCLEAR, "confirm": False, "problem": "unclear"}
    value = str(int(n)) if float(n).is_integer() else _trim(n)
    if kind.startswith("money"):
        value = indian_digits(n)
        say = f"I heard {say_amount(n)} rupees."
        if key == "loan_amount" and loan_type:
            from app.rag.questionnaire import AMOUNT_RANGE
            lo, hi = AMOUNT_RANGE.get(loan_type, (None, None))
            if lo and (n > hi * 10 or n < lo / 10):            # e.g. "25 lakh" heard as 25,000,000
                say += f" That is far outside the usual range for a {loan_type}."
        return {"value": value, "say": say + " Correct?", "confirm": True, "problem": None}
    unit = _UNITS.get(kind, "")
    label = "CIBIL" if kind == "cibil" else ""
    said = " ".join(x for x in (label, _trim(n), unit) if x)
    return {"value": value, "say": f"I heard {said}. Correct?", "confirm": True, "problem": None}
