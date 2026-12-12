"""The language to answer in: the one the partner writes in, or asks for.

  mr       Marathi in Devanagari ("एचडीएफसी होम लोनचा ROI किती आहे?")
  mr-latn  Marathi written in English letters, often mixed with English ("HDFC home loan cha ROI kiti aahe?")
  hi       Hindi in Devanagari (answered in Hindi rather than misread as Marathi)
  hi-latn  Hindi written in English letters, mixed with English ("customer ka loan ho sakta hai kya?")
  None     English (the default; nothing is added to the prompt)

The knowledge base is in English, so a question in another language, in any script, is translated before it is
routed and searched (app/rag/chat.py, retrieval.py): the reranker is an English model, and a mixed question scores
near zero against every passage. Only the answer is written in the partner's language. Names, numbers, codes and
citations are never translated, so the figure and citation checks work the same."""
import re
from functools import lru_cache
from typing import Optional

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_MR_WORDS = re.compile(r"(आहे|आहेत|काय|किती|साठी|मला|नाही|कसे|कसा|कोणत्या|कोणती|पाहिजे|हवे|मध्ये|आणि|सांगा|मिळेल|"
                       r"करायचे|ची |चा |चे |ला |पगार|महिना|कोटी|सध्या)")
# "का " with a space after it: Hindi's "of" ("30 लाख का loan"); Marathi's question "का" ends the sentence ("मिळेल का?")
_HI_WORDS = re.compile(r"(है|हैं|क्या|कितना|कितनी|के लिए|मुझे|नहीं|कैसे|कौन|चाहिए|में |और |बताओ|बताइए|मिलेगा|"
                       r"का (?![?।])|सैलरी|महीना|महीने|अभी|करो(?:ड़|ड़))")    # करोड़, either nukta form
# Marathi in English letters: words that do not occur in English questions.
_MR_LATIN = re.compile(r"\b(aahe|ahe|aahet|ahet|kiti|kay|kasa|kashi|kase|sathi|mala|pahije|havay|havet|milel|miltat|"
                       r"karaycha|karayche|sanga|sang|nahi|kontya|konta|konti|konte|kuthe|madhe|madhye|mhanje|"
                       r"tyacha|tyachi|lagtat|lagel|lagte|lagtil|asel|astil|ani|aani|tar|hoil|hotil|zale|zala|zali|"
                       r"yeil|yetil|kela|keli|kele|dya|ghya|majha|maza|majhi|mazi|amcha|tumcha|tumhi|aamhi|aadhi|"
                       r"aadhich|adhich|chalu|pagar|hapta|cha|chi|che|la|vr|var|pn|pan)\b", re.I)
# Hindi in English letters: words that do not occur in English questions ("nahi" is Marathi too)
_HI_LATIN = re.compile(r"\b(hai|hain|kya|kitna|kitni|kitne|kaise|kaun|konsa|konsi|kaunsa|kaunsi|kaunse|chahiye|"
                       r"mujhe|uska|uski|uske|mera|meri|sakta|sakata|sakti|sakte|raha|rahi|rahe|batao|bataiye|"
                       r"bataye|milega|milegi|milenge|karna|karo|kijiye|yeh|aur|wala|wali|abhi|kyun|nahin|hoga|hogi|"
                       r"lena|dena|liye|mein|hua|hue|tha|thi|gaya|agar|pehle|pahle|unka|unki|apna|apni|kar|"
                       r"karta|karti|karte|ka|ki|ke|ko|se)\b", re.I)
# words that are Hinglish only when another Hindi word is there too (short, or English elsewhere)
_HI_WEAK = {"ka", "ki", "ke", "ko", "se", "kar", "mein"}
# Marathi endings on an amount and Marathi-only amount words ("40 lakhache", "didh koticha", "sadhyacha rate")
_MR_LATIN_FORMS = re.compile(r"\b(?:lakh|lac|crore|koti|hazar|hajar)(?:ache|acha|achi|achya|anche|ancha|avar|ala)\b|"
                             r"\bkoti\w*|\bsadhya\w*|\bdidh\b|\bsade ?tin\b", re.I)
# Hindi "of" after an amount ("30 lakh ka home loan") and Hindi / Marathi month and thousand words: with a weak
# Hindi word, the message is Hinglish, not English
_HI_LATIN_AMOUNT = re.compile(r"\b(?:lakh|lac|crore|hazar|hajar)\s+(?:ka|ki|ke)\b|\bmahin[ae]\b", re.I)
_ASK_MARATHI = re.compile(r"\b(in|into)\s+marathi\b|marathi\s*(madhe|madhye|t|mein|me)\b|मराठीत|मराठीमध्ये|"
                          r"मराठी\s*(में|मध्ये)", re.I)
_ASK_HINDI = re.compile(r"\b(in|into)\s+hindi\b|hindi\s*(mein|me|madhe|madhye|t)\b|हिंदीत|हिंदीमध्ये|हिंदी\s*में|"
                        r"हिन्दी\s*में", re.I)
_ASK_ENGLISH = re.compile(r"\b(in|into)\s+english\b|english\s*(mein|me|madhe|madhye|t)\b|इंग्रजीत|इंग्लिश\s*में|"
                          r"अंग्रेज़ी\s*में|अंग्रेजी\s*में|इंग्रजीमध्ये", re.I)


def asked_for(question: str) -> Optional[str]:
    """The language the partner asks the answer to be in ("in Marathi", "हिंदी में", "answer in English"): "mr",
    "hi", "en", or None when they do not ask."""
    q = question or ""
    if _ASK_ENGLISH.search(q):
        return "en"
    if _ASK_MARATHI.search(q):
        return "mr"
    if _ASK_HINDI.search(q):
        return "hi"
    return None


# a reply that says nothing about language: figures, codes, a yes / no, an option, a name, a loan term
_NEUTRAL_WORDS = re.compile(r"^(?:lakhs?|lacs?|crores?|cr|k|rs|inr|thousand|hazaa?r|years?|yrs?|months?|saal|varsh\w*|"
                            r"emi|cibil|roi|ltv|foir|abb|itr|gst|pan|kyc|nri|bt|od|cc|lap|pl|hl|bl|na|n/?a|ok|okay|"
                            r"yes|no|y|n|haan|ha|ho|nahi|nako|ji|salaried|self[- ]?employed|business|professional|"
                            r"ready|possession|under|construction|resale|fresh|flat|plot|home|loan|personal|car|"
                            r"bank|transfer|cheque|cash|monthly|yearly|annual|male|female|owned|rented|leased|"
                            r"do|not|know|checked|pvt|ltd|llp|private|limited|proprietorship|partnership|"
                            r"thanks|thank|you|hi|hello|hey|please|great|fine|sure|done|good)$", re.I)


def is_neutral(text: str) -> bool:
    """A reply that keeps the conversation's language: "25 lakh", "780", "411001", "हो", "haan", "Salaried",
    "Ready Possession", a tapped option. Not neutral: a sentence ("What is HDFC ROI?")."""
    from app.rag.indic_words import answer_kind
    t = (text or "").strip()
    if not t:
        return True
    if answer_kind(t):
        return True
    if _DEVANAGARI.search(t):
        return False                                  # Devanagari words say Hindi or Marathi: detect() decides
    words = re.findall(r"[A-Za-z][A-Za-z/'-]*", t)
    if not words:
        return True                                   # figures, codes, punctuation
    if len(words) <= 3 and len(t) <= 40:
        # options, names, loan terms ("Salaried", "Kolte Patil"), or a short fragment with no English sentence in it
        # ("page 30", "processing fee?"): a Marathi chat stays Marathi; "What is ROI?" is English
        return not any(w.lower() in _ENGLISH_SENTENCE for w in words)
    return False


# words that make a short message an English sentence rather than a fragment
_ENGLISH_SENTENCE = {"what", "which", "who", "whom", "whose", "where", "when", "why", "how", "is", "are", "was", "were",
                     "am", "the", "a", "an", "please", "give", "show", "tell", "can", "could", "does", "did", "will",
                     "would", "should", "i", "me", "my", "we", "our", "they", "their", "it", "this", "that", "these",
                     "those", "need", "want", "explain", "list", "find", "send", "answer", "english", "of", "for",
                     "in", "to", "and", "or", "with", "from", "about"}


def detect(question: str) -> Optional[str]:
    q = question or ""
    asked = asked_for(q)
    if asked == "en":
        return None
    if asked in ("mr", "hi"):
        return asked
    if len(_DEVANAGARI.findall(q)) >= 3:
        return "hi" if len(_HI_WORDS.findall(q)) > len(_MR_WORDS.findall(q)) else "mr"
    hi = {w.lower() for w in _HI_LATIN.findall(q)}
    forms = [w.lower() for w in _MR_LATIN_FORMS.findall(q)]
    mr = ({w.lower() for w in _MR_LATIN.findall(q)} | set(forms)) - {"la", "cha", "chi", "che", "var", "pan", "nahi"}
    if len(hi) >= 2 and hi - _HI_WEAK and len(hi) > len(mr):       # "ka", "ki", "ke" alone are not enough
        return "hi-latn"
    if len(({w.lower() for w in _MR_LATIN.findall(q)} | set(forms)) - {"la", "cha", "chi", "che", "var", "pan"}) >= 1 \
            and len(_MR_LATIN.findall(q)) + len(forms) >= 2:
        return "mr-latn"
    if hi & _HI_WEAK and not mr and _HI_LATIN_AMOUNT.search(q):     # "30 lakh ka home loan, salary 1 lakh mahina"
        return "hi-latn"
    return None


_KEEP = """Keep exactly as given, never translated or transliterated: lender, product, program and banker names; phone
numbers, codes and URLs; every figure, written with the digits 0-9 (never Devanagari digits), with its unit (₹, %,
lakh, crore); the [S#] / [W#] citations; every row of a table the app built (only its heading may be
translated); and these markers exactly as written in English: "**Customer Profile**", "### Bankers",
"**Also check:**". If the information is not found, reply with the exact English not-found sentence."""

RULES = {
    "mr": "Language: the user writes in Marathi. Write the whole answer in clear, simple Marathi (Devanagari script).\n" + _KEEP,
    "mr-latn": ("Language: the user writes Marathi in English letters, mixed with English. Answer in the same style: "
                "Marathi written in English letters, with the usual English loan terms (ROI, EMI, CIBIL, LTV, "
                "payout).\n" + _KEEP),
    "hi": "Language: the user writes in Hindi. Write the whole answer in clear, simple Hindi (Devanagari script).\n" + _KEEP,
    "hi-latn": ("Language: the user writes Hindi in English letters, mixed with English (Hinglish). Answer in the same "
                "style: Hindi written in English letters, with the usual English loan terms (ROI, EMI, CIBIL, FOIR, "
                "LTV, payout).\n" + _KEEP),
}


_QUOTE = ("When you state a lender's condition, cut-off or exclusion (minimum CIBIL, income, age, vintage, "
          "documents, negative profiles), put the lender's English wording beside your explanation in brackets, e.g. "
          "(\"minimum 2 years ITR\"), so its meaning cannot change in translation.")


def rules(lang: Optional[str], original: Optional[str] = None, quote: bool = False) -> str:
    """The answer's language rule. original: the partner's own words when the model is given an English
    translation of them: shown so the answer follows their language and style, not the translation's (short
    Hinglish questions were answered in English when only the translation was there). quote (MULTILINGUAL=on): a
    lender's condition keeps its English wording beside the explanation."""
    base = RULES.get(lang or "", "")
    if not base:
        return ""
    own = (f"\nThe partner's own words (answer in this language and style, not in English): {original.strip()}"
           if original and original.strip() else "")
    from app.rag import detail_states
    terms = ("\n" + _TERMS) if detail_states.is_on() else ""          # NATURAL_ANSWERS=on
    return base + terms + ("\n" + _QUOTE if quote else "") + own


# NATURAL_ANSWERS=on (NATURAL_ANSWERS_PROMPT.md 3i): the banking words partners actually use, not literal translations
_TERMS = ("Use the loan words partners use every day as they are (EMI, CIBIL, FOIR, LTV, ROI, BT, top-up, sanction, "
          "login, disbursement, processing fee, RM), never an awkward literal translation; explain a hard one in simple "
          "words the first time. Keep the heading \"### Customer Profile on record\" in English when you write it.")


def needs_translation(lang: Optional[str]) -> bool:
    """Routing and search need an English version of every non-English question, including Marathi or Hindi in
    English letters: their English words alone neither route it (a customer case) nor rank it (English reranker)."""
    return lang in ("mr", "hi", "mr-latn", "hi-latn")


# The app's own "not found" replies (written by the app, not the model), in the partner's language.
NOT_FOUND = {
    "mr": ("ही माहिती सध्या आमच्याकडे उपलब्ध नाही.\n\n"
           "आमची सपोर्ट टीम तुम्हाला मदत करू शकते. Help & Support मधून त्यांच्याशी चॅट करा."),
    "mr-latn": ("Hi mahiti sadhya amchyakade available nahi.\n\n"
                "Amchi support team tumhala madat karu shakte. Help & Support madhun tyanchyashi chat kara."),
    "hi": ("यह जानकारी अभी हमारे पास उपलब्ध नहीं है।\n\n"
           "हमारी सपोर्ट टीम आपकी मदद कर सकती है। Help & Support से उनसे चैट करें।"),
    "hi-latn": ("Yeh jaankari abhi hamare paas available nahi hai.\n\n"
                "Hamari support team aapki madad kar sakti hai. Help & Support se unse chat karein."),
}
WEB_NOT_FOUND = {
    "mr": "वेब सर्च निकालांमध्ये ही माहिती सापडली नाही.",
    "mr-latn": "Web search results madhe hi mahiti sapadli nahi.",
    "hi": "वेब सर्च परिणामों में यह जानकारी नहीं मिली।",
    "hi-latn": "Web search results mein yeh jaankari nahi mili.",
}
# First line of each, lower case: recognised as a "not found" answer like the English one.
NOT_FOUND_MARKS = [t.split("\n")[0].lower() for t in NOT_FOUND.values()] + [
    "उपलब्ध नॉलेज बेसमध्ये ही माहिती सापडली नाही.", "hi mahiti available knowledge base madhe sapadli nahi.",   # answers saved
    "उपलब्ध नॉलेज बेस में यह जानकारी नहीं मिली।", "yeh jaankari available knowledge base mein nahi mili."]      # before 2026-11-05


def not_found(lang: Optional[str], english: str) -> str:
    return NOT_FOUND.get(lang or "", english)


def web_not_found(lang: Optional[str], english: str) -> str:
    return WEB_NOT_FOUND.get(lang or "", english)


def to_english(question: str) -> str:
    """The question in English, for routing and search (one fast-model call); the question itself if it cannot
    be translated. Names, numbers and codes are kept as written."""
    return _translate(question.strip())


@lru_cache(maxsize=1)
def _glossary_hint() -> str:
    """"hapta / हप्ता / किस्त = EMI; pagar / पगार = salary; ..." for the translator (app/assets/language/glossary.json):
    the app's case reader and routes know these English terms."""
    from app.rag import indic_words
    lines = []
    for t in indic_words.glossary():
        if not t.get("field") and t["english"] not in ("loan", "documents", "property", "mortgage / collateral",
                                                       "existing loan", "eligibility"):
            continue
        own = [w for w in t.get("words", []) if w.lower() != t["english"].lower()]
        shown = [w for w in own if not _DEVANAGARI.search(w)][:3] + [w for w in own if _DEVANAGARI.search(w)][:3]
        if shown:
            lines.append(f"{' / '.join(shown)} = {t['english']}")
    return "; ".join(lines)


def _mostly_devanagari(text: str) -> bool:
    letters = re.findall(r"[^\W\d_]", text)
    return bool(letters) and len(_DEVANAGARI.findall(text)) > 0.2 * len(letters)


@lru_cache(maxsize=256)
def _translate(question: str) -> str:
    """Digits and units are made plain first (indic_numbers), so the model never rewrites a figure: it once turned
    "१,००,०००" into "१,०,०००". The translation is used unless it is still mostly Devanagari (not translated) or a
    figure of the question is missing from it; a word or two left in Devanagari ("अकृषिक") no longer throws away
    the whole translation, which had left a Marathi case with 2 of its 10 details."""
    import logging
    from app.rag import indic_numbers
    from app.rag.llm import get_llm
    from app.rag.metering import purpose
    log = logging.getLogger(__name__)
    llm = get_llm("fast")
    if llm is None:
        return question
    plain = indic_numbers.normalise(question)
    try:
        with purpose("query_rewrite"):
            out = llm.invoke(
                "Translate this loan partner's question (Marathi or Hindi, in Devanagari or English letters, often "
                "mixed with English) into English. Keep the meaning exactly. Copy every number exactly as written "
                "(digits 0-9, same commas and decimals) with its unit in English (lakh, crore, thousand, rs). Write "
                "bank, product, person and place names in English letters (bank names in their usual English form); "
                "keep codes as written. Use these English loan terms for these words: " + _glossary_hint() + ". "
                "Do not answer it and do not add anything. Return only the English "
                f"question.\n\nQUESTION: {plain}").content.strip().strip('"')
    except Exception as e:
        log.warning("Could not translate the question: %s", e)
        return question
    if not out or len(out) > 4 * len(question) + 200 or _mostly_devanagari(out):
        return question
    missing = [f for f in indic_numbers.figures(plain) if f not in indic_numbers.figures(out)]
    if missing:
        log.warning("Translation dropped or changed figures %s; the question is read as written", missing)
        return question
    return out
