"""Company names as lenders' lists write them, made comparable (PARTNER_TOOLS_PROMPT.md Stage 3).

"Infosys Ltd", "INFOSYS LIMITED", "The Infosys Limited." and "infosys ltd" all have the key "infosys":
lower case, "&" read as "and", punctuation and dots dropped ("p.ltd", "pvt.ltd."), a leading "The" dropped, and
legal-form words at the end dropped (Private Limited, Pvt Ltd, Limited, LLP, OPC, Inc, Corp, Company, Co, PLC, LLC).
Words inside the name are kept: "Tata Consultancy Services" is not "Tata Services", and "India" stays
("Accenture Solutions India" and "Accenture" are different names; the tool offers one for the other as
"Did you mean ...?", never as a match).

Used by the Company Category tool, the lender company lists and the rules engine's approved-company check, so they
all agree on what counts as the same company."""
import difflib
import re
from typing import Iterable, List, Tuple

# Legal-form words, dropped from the end of a name (repeatedly: "pvt ltd", "private limited company")
_TAIL = {"private", "pvt", "pvtltd", "plimited", "limited", "ltd", "llp", "opc", "inc", "incorporated", "corporation",
         "corp", "company", "co", "plc", "llc", "pte", "pl"}
_SPELLINGS = {"&": " and ", "pvt.": "pvt ", "ltd.": "ltd ", "p.ltd": "pvt ltd ", "co.": "co "}


def tokens(name: str) -> List[str]:
    s = " ".join(str(name or "").lower().split())
    for a, b in _SPELLINGS.items():
        s = s.replace(a, b)
    s = re.sub(r"[.'`’]", "", s)                     # "a.b.c." -> "abc", "o'brien" -> "obrien"
    words = re.sub(r"[^0-9a-zऀ-ॿ]+", " ", s).split()
    if words and words[0] == "the" and len(words) > 1:
        words = words[1:]
    while len(words) > 1 and words[-1] in _TAIL:
        words.pop()
    return words


def key(name: str) -> str:
    """The comparable form of a company name ('' for an empty one)."""
    return " ".join(tokens(name))


def same_company(a: str, b: str) -> bool:
    ka = key(a)
    return bool(ka) and ka == key(b)


def first_word(k: str) -> str:
    return k.split(" ", 1)[0] if k else ""


def similarity(a: str, b: str) -> float:
    """0..1 between two keys: character similarity, lifted when every word of the shorter is in the longer."""
    if not a or not b:
        return 0.0
    r = difflib.SequenceMatcher(None, a, b).ratio()
    wa, wb = set(a.split()), set(b.split())
    small, big = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    if small and small <= big:
        r = max(r, 0.8 + 0.2 * len(small) / len(big))
    return r


CLOSE = 0.78                                         # at or above: offered as "Did you mean ...?"


def close_matches(k: str, candidates: Iterable[Tuple[str, str]], limit: int = 5) -> List[Tuple[str, float]]:
    """Names (as written) whose key is close to k, best first. candidates: (name, key) pairs. The same key is never
    returned (that is a match, not a suggestion)."""
    scored = {}
    for name, ck in candidates:
        if ck == k:
            continue
        s = similarity(k, ck)
        if s >= CLOSE and s > scored.get(name, 0):
            scored[name] = s
    return sorted(scored.items(), key=lambda x: (-x[1], x[0]))[:limit]
