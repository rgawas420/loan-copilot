"""Guards on a New Chat answer written with a report blueprint (REPORT_PATTERNS_PROMPT.md, Stage 5). Code only, no
model. Each finding is a validator Issue: the answer gets the existing one rewrite with the findings pointed out, and
a line that still fails is removed (validator.repair).

  leak    a run of RUN_WORDS or more words shared with an example answer, or a name from the examples' deny list
  lender  a lender the answer names that is not among today's matched lenders, bankers table or the partner's own words
  figure  an amount or percentage in "### Eligibility calculation" that is neither a figure the app calculated nor a
          figure the partner typed (a passage's figure belongs to Suitable lenders, never to the calculation)

The example answers never ship: the copying check reads FINGERPRINTS, keyed 6-byte hashes of every RUN_WORDS-word
run of the 107 answers (scripts/report_patterns_fingerprints.py builds it from the private case store). A hash cannot
be read back into text. The deny list holds real people's names, so it is read only where the private store is
(DENYLIST, git-ignored); without it the name check is skipped, and phone numbers, codes and payouts are still caught
by the figure and code check every answer gets (grounding.verify_figures)."""
import hashlib
import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Iterable, List, Optional, Set

from app.core.config import BASE_DIR
from app.intelligence.validator import Issue

log = logging.getLogger(__name__)

RUN_WORDS = 12
FINGERPRINTS = BASE_DIR / "app" / "report_patterns" / "fingerprints.bin"
DENYLIST = BASE_DIR / "var" / "report_patterns" / "denylist.json"
_KEY = b"9paisa report patterns fingerprints v1"
_MAGIC = b"RPFP1\n"
HASH_BYTES = 6
LEAK, LENDER, FIGURE = "leak", "lender", "figure"
REMOVED_NOTE = "> **Note:** A line the app could not confirm was removed from this answer."

_WORD = re.compile(r"[a-z0-9]+")
_HEADING = re.compile(r"^\s*#{2,3}\s+(.*)$")


# ------------------------------------------------------------------ fingerprints
def words(text: str) -> List[str]:
    return _WORD.findall((text or "").lower())


def _h(run: Iterable[str]) -> bytes:
    return hashlib.blake2b(" ".join(run).encode(), key=_KEY, digest_size=HASH_BYTES).digest()


def runs(text: str, n: int = RUN_WORDS) -> Set[bytes]:
    """The hashes of every n-word run of the text."""
    w = words(text)
    return {_h(w[i:i + n]) for i in range(len(w) - n + 1)}


def build_fingerprints(texts: Iterable[str], path: Path = FINGERPRINTS) -> int:
    """Write the hashes of every run in texts (each text is one block of an example answer). Returns how many."""
    out: Set[bytes] = set()
    for t in texts:
        out |= runs(t)
    path.write_bytes(_MAGIC + b"".join(sorted(out)))
    return len(out)


@lru_cache(maxsize=1)
def fingerprints() -> frozenset:
    if not FINGERPRINTS.exists():
        log.warning("Report pattern fingerprints missing (%s): the copying check is off", FINGERPRINTS)
        return frozenset()
    b = FINGERPRINTS.read_bytes()
    if not b.startswith(_MAGIC) or (len(b) - len(_MAGIC)) % HASH_BYTES:
        log.error("Report pattern fingerprints unreadable: the copying check is off")
        return frozenset()
    b = b[len(_MAGIC):]
    return frozenset(b[i:i + HASH_BYTES] for i in range(0, len(b), HASH_BYTES))


@lru_cache(maxsize=1)
def deny_names() -> tuple:
    """The deny list's names (people, businesses, employers, partners, places), lower case; () without the store."""
    if not DENYLIST.exists():
        return ()
    try:
        d = json.loads(DENYLIST.read_text(encoding="utf-8"))
    except Exception:
        log.exception("Deny list unreadable: the name check is off")
        return ()
    vals = d.values() if isinstance(d, dict) else [d]
    names = {" ".join(words(str(x))) for v in vals for x in (v if isinstance(v, list) else [v])}
    return tuple(sorted(n for n in names if len(n) >= 4))


# ------------------------------------------------------------------ the checks
def _lines(answer: str):
    """(line, the section heading it is under)."""
    section = ""
    for line in (answer or "").splitlines():
        m = _HEADING.match(line)
        if m:
            section = m.group(1).strip().lower()
            continue
        if line.strip():
            yield line, section


def leaks(answer: str, prompt_text: str) -> List[Issue]:
    """Lines sharing a run of RUN_WORDS words with an example answer (and not with the app's own prompt, whose fixed
    wording an example may share), and lines naming a deny-list name the prompt does not hold."""
    index = fingerprints()
    own = runs(prompt_text) if index else set()
    prompt_words = " " + " ".join(words(prompt_text)) + " "
    names = [n for n in deny_names() if f" {n} " not in prompt_words]
    out = []
    for line, _ in _lines(answer):
        hit = [r for r in runs(line) if r in index and r not in own] if index else []
        if hit:
            out.append(Issue("", LEAK, line, "repeats an example report word for word: " + _short(line)))
            continue
        lw = " " + " ".join(words(line)) + " "
        named = next((n for n in names if f" {n} " in lw), None)
        if named:
            out.append(Issue("", LEAK, line, "names someone from the example reports: " + _short(line)))
    return out


def lenders(answer: str, allowed_text: str) -> List[Issue]:
    """Lines naming a lender the app did not put in front of the model as a match: the bankers table, the lender
    eligibility table, the fitting lenders, "also check", or the partner's own words. The Sources section names
    passage titles and is not checked."""
    from app.rag import entities
    allowed = set(entities.find_banks(allowed_text))
    out = []
    for line, section in _lines(answer):
        if section.startswith("sources"):
            continue
        bad = [b for b in entities.find_banks(line) if b not in allowed]
        if bad:
            out.append(Issue(bad[0], LENDER, line, f"names {', '.join(bad)}, which the app did not match for this "
                                                   "case: " + _short(line)))
    return out


def calculation_figures(answer: str, allowed_text: str) -> List[Issue]:
    """Amounts and percentages in the Eligibility calculation section that are neither the app's nor the partner's."""
    from app.rag import grounding
    out = []
    for line, section in _lines(answer):
        if not section.startswith("eligibility calculation"):
            continue
        bad = grounding.verify_figures(line, "", allowed_text)
        bad = [b for b in bad if re.search(r"₹|%|\brs\b|lakh|lac|crore|\bcr\b|\d{3,}", b, re.I)]
        if bad:
            out.append(Issue("", FIGURE, line, f"the calculation shows {', '.join(bad)}, which the app did not "
                                               "calculate: " + _short(line)))
    return out


def check(answer: str, prompt_text: str, app_text: str) -> List[Issue]:
    """Every guard. prompt_text: everything the model was given (rules, passages, sections, question); app_text: the
    app's own sections, the question and the conversation (what a lender or a calculated figure may come from)."""
    if not answer:
        return []
    out = []
    for name, fn, args in (("leak", leaks, (answer, prompt_text)), ("lender", lenders, (answer, app_text)),
                           ("figure", calculation_figures, (answer, app_text))):
        try:
            out += fn(*args)
        except Exception:
            log.exception("Report guard %s failed; not applied", name)
    seen, uniq = set(), []
    for i in out:                                  # one finding per line: the first guard to flag it
        if i.line not in seen:
            seen.add(i.line)
            uniq.append(i)
    return uniq


def counts(issues: List[Issue]) -> dict:
    return {k: sum(i.kind == k for i in issues) for k in (LEAK, LENDER, FIGURE)}


def repair(answer: str, issues: List[Issue]) -> str:
    """The answer without the lines that still fail after the one rewrite, and one note saying so."""
    if not issues:
        return answer
    from app.intelligence import validator
    bad = {i.line for i in issues}
    kept = [line for line in answer.splitlines() if line not in bad]
    text = "\n".join(kept).rstrip()
    if validator.REMOVED_NOTE in text or REMOVED_NOTE in text:
        return text
    return text + "\n\n" + REMOVED_NOTE


def _short(line: str, n: int = 160) -> str:
    s = re.sub(r"\s+", " ", line).strip()
    return f"\"{s[:n]}{'…' if len(s) > n else ''}\""
