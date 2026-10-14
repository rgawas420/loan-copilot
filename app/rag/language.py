"""The language to answer in: the one the partner writes in, or asks for.

  mr       Marathi in Devanagari ("एचडीएफसी होम लोनचा ROI किती आहे?")
  mr-latn  Marathi written in English letters, often mixed with English ("HDFC home loan cha ROI kiti aahe?")
  hi       Hindi in Devanagari (answered in Hindi rather than misread as Marathi)
  None     English (the default; nothing is added to the prompt)

The knowledge base is in English, so a question in another language is translated for the search
(app/rag/retrieval.py) and only the answer is written in the partner's language. Names, numbers, codes and
citations are never translated, so the figure and citation checks work the same."""
import re
from typing import Optional

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_MR_WORDS = re.compile(r"(आहे|आहेत|काय|किती|साठी|मला|नाही|कसे|कसा|कोणत्या|कोणती|पाहिजे|हवे|मध्ये|आणि|सांगा|मिळेल|"
                       r"करायचे|ची |चा |चे |ला )")
_HI_WORDS = re.compile(r"(है|हैं|क्या|कितना|कितनी|के लिए|मुझे|नहीं|कैसे|कौन|चाहिए|में |और |बताओ|बताइए|मिलेगा)")
# Marathi in English letters: words that do not occur in English questions.
_MR_LATIN = re.compile(r"\b(aahe|ahe|aahet|kiti|kay|kasa|kashi|kase|sathi|mala|pahije|havay|milel|miltat|karaycha|"
                       r"karayche|sanga|sang|nahi|kontya|konta|konti|kuthe|madhe|madhye|mhanje|tyacha|tyachi|"
                       r"cha|chi|che|la|vr|var|pn|pan)\b", re.I)
_ASK_MARATHI = re.compile(r"\b(in|into)\s+marathi\b|marathi\s*(madhe|madhye|t)\b|मराठीत|मराठीमध्ये", re.I)
_ASK_ENGLISH = re.compile(r"\b(in|into)\s+english\b|इंग्रजीत", re.I)


def detect(question: str) -> Optional[str]:
    q = question or ""
    if _ASK_ENGLISH.search(q):
        return None
    if _ASK_MARATHI.search(q):
        return "mr"
    if len(_DEVANAGARI.findall(q)) >= 3:
        return "hi" if len(_HI_WORDS.findall(q)) > len(_MR_WORDS.findall(q)) else "mr"
    if len({w.lower() for w in _MR_LATIN.findall(q)} - {"la", "cha", "chi", "che", "var", "pan"}) >= 1 \
            and len(_MR_LATIN.findall(q)) >= 2:
        return "mr-latn"
    return None


_KEEP = """Keep exactly as given, never translated or transliterated: lender, product, program and banker names; phone
numbers, codes and URLs; every figure, written with the digits 0-9 (never Devanagari digits), with its unit (₹, %,
lakh, crore); the [S#] / [W#] citations; and every row of a table the app built (only its heading may be
translated). If the information is not found, reply with the exact English not-found sentence."""

RULES = {
    "mr": "Language: the user writes in Marathi. Write the whole answer in clear, simple Marathi (Devanagari script).\n" + _KEEP,
    "mr-latn": ("Language: the user writes Marathi in English letters, mixed with English. Answer in the same style: "
                "Marathi written in English letters, with the usual English loan terms (ROI, EMI, CIBIL, LTV, "
                "payout).\n" + _KEEP),
    "hi": "Language: the user writes in Hindi. Write the whole answer in clear, simple Hindi (Devanagari script).\n" + _KEEP,
}


def rules(lang: Optional[str]) -> str:
    return RULES.get(lang or "", "")


def needs_translation(lang: Optional[str]) -> bool:
    """The search needs an English version of the question (Devanagari questions; mixed ones keep enough English)."""
    return lang in ("mr", "hi")
