"""Policy facts (ROI, processing fee, LTV, FOIR, minimum CIBIL, loan amounts, tenure, age, income) extracted from
the knowledge base's rate sheets, eligibility notes and policies, for admins to approve.

Most of these documents are WhatsApp screenshots read by OCR, which loses spaces and misreads letters. So:
  1. the fast model proposes facts from one document at a time (it only extracts; it never fills a gap);
  2. the app keeps a fact only when its value, and its quote, occur in the document's text (spaces and case
     ignored), the fact is a known kind, and the lender is known;
  3. kept facts are added as PENDING with the quote, the file and the part they came from. Nothing is used in an
     answer until an admin approves it (Admin > Data quality > Policy facts), checking it against the image.

A document is extracted once per version (its sha); run again with force=True after changing the prompt."""
import json
import logging
import re
import time
from contextlib import closing
from typing import Callable, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from app.services import policy_facts

log = logging.getLogger(__name__)
DOC_TYPES = ("Rate sheet", "Eligibility", "Policy")
# payouts come from the payout grids; what a lender accepts is entered by an admin from its policy, never read by a model
FACT_KINDS = [k for k in policy_facts.FACTS if k not in ("payout", "property_types", "property_excluded", "locations",
                                                         "locations_excluded")]
WINDOW = 9000                       # characters of document text per model call
BY = "system (sheet extraction)"
MAX_RETRIES = 6
MAX_TOKENS = 4000                   # room for the model's reasoning and a long list of facts


class ProposedFact(BaseModel):
    lender: Optional[str] = None
    product: Optional[str] = None
    fact: str
    value: str
    unit: Optional[str] = None
    condition: Optional[str] = None
    amount_band: Optional[str] = None
    quote: Optional[str] = None

    @field_validator("*", mode="before")
    @classmethod
    def _text(cls, v):
        return str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


class Proposed(BaseModel):
    facts: List[ProposedFact] = Field(default_factory=list)


_SHAPE = ('{"facts": [{"lender": "...", "product": "...", "fact": "min_cibil", "value": "650+", "unit": "", '
          '"condition": "...", "amount_band": "...", "quote": "..."}]}')
# A "condition" that is only the sheet's label for the value ("ROI", "PF", "Loan Amount", "Standard Norms"): not a
# condition, and kept it would stop the fact from ever becoming a lender rule
_LABEL = re.compile(r"(?i)^\s*(?:(?:hl|lap|bl|pl|home loan|business loan|personal loan)\s*[-:]?\s*)?(?:roi|rate(?: of interest)?|"
                    r"interest|pf|processing fees?|ltv|loan am\w*|amount|tenure|tenor|cibil(?: score)?|foir|age|"
                    r"min(?:imum)? credit param\w*|(?:standard )?norms|policy|eligibility|parameters?)?\s*$")
_UPTO = re.compile(r"(?i)up\s*to|upto|<=?|≤|below|less than|till|max")
_ABOVE = re.compile(r"(?i)>=?|≥|above|more than|over|min|\+")
_LOAN_BAND = re.compile(r"(?i)loan|amount|ticket")
_INCOME_BAND = re.compile(r"(?i)salar|income|turnover|abb|vintage|profit|rent")
_MONEY = re.compile(r"(?i)(?:₹|rs\.?\s*)?\d+(?:[.,]\d+)*\s*(?:k|l|lakhs?|lacs?|lacks?|cr|crores?|crs?)?\b")


def band(text: str) -> Optional[tuple]:
    """(amount_min, amount_max) for a loan-amount band as written ("up to 10 Lakh", ">10 Lakh", "35 Lakh to 75 Lakh");
    None when it cannot be read safely (then the fact is kept without a band, and its quote shows the band)."""
    from app.rag.eligibility import num
    amounts = [n for n in (num(m.group(0)) for m in _MONEY.finditer(text or "")) if n is not None and n >= 10000]
    if len(amounts) == 2 and amounts[0] < amounts[1]:
        return amounts[0], amounts[1]
    if len(amounts) != 1:
        return None
    if _UPTO.search(text):
        return None, amounts[0]
    if _ABOVE.search(text):
        return amounts[0], None
    return None


def _norm(s: str) -> str:
    """Compare text the way OCR leaves it: no spaces, lower case, l/I and O/0 confusions folded."""
    s = re.sub(r"\brs\.?\s*(?=\d)", "", (s or "").lower().replace("₹", ""))   # "Rs. 5" -> "5" (not "years.")
    return re.sub(r"\s+", "", s).translate(str.maketrans({"l": "i", "o": "0"}))


def _occurs(part: str, text_norm: str) -> bool:
    p = _norm(part)
    return len(p) >= 1 and p in text_norm


def documents(paths: Optional[List[str]] = None) -> List[dict]:
    """ACTIVE rate sheets, eligibility notes and policies: path, sha, bank, product and their text in order."""
    db = policy_facts._db()
    with closing(db):
        q = ("SELECT d.path, d.bank, d.product, d.doc_type, f.sha FROM kb_docs d LEFT JOIN kb_files f ON f.path=d.path "
             f"WHERE d.doc_type IN ({','.join('?' * len(DOC_TYPES))})")
        rows = list({r["path"]: dict(r) for r in db.execute(q, DOC_TYPES)}.values())    # one per path (any store)
        if paths:
            rows = [r for r in rows if r["path"] in paths]
        out = []
        for r in rows:
            chunks = db.execute("SELECT text, meta FROM kb_fts WHERE path=? ORDER BY rowid", (r["path"],)).fetchall()
            if not chunks:
                continue
            parts = []
            for c in chunks:
                try:
                    meta = json.loads(c["meta"] or "{}")
                except ValueError:
                    meta = {}
                if meta.get("status", "ACTIVE") != "ACTIVE":
                    continue
                # the indexer's header lines ("Document: ... | Category: Home Loan") are not the lender's text and
                # mislead the model about the product; the sheet / page line ("Source: x | Sheet: ...") stays
                parts.append("\n".join(ln for ln in c["text"].splitlines() if not ln.startswith("Document:")))
            if parts:
                out.append({**r, "text": "\n\n".join(parts)})
        return out


def _done(db, path: str) -> Optional[str]:
    row = db.execute("SELECT value FROM kb_meta WHERE key=?", (f"facts_extracted:{path}",)).fetchone()
    return row["value"] if row else None


def _mark(db, path: str, sha: str):
    db.execute("INSERT INTO kb_meta(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (f"facts_extracted:{path}", sha or ""))


def _prompt(doc: dict, window: str) -> str:
    kinds = "\n".join(f"- {k}: {policy_facts.FACTS[k]}" for k in FACT_KINDS)
    return f"""Extract lending policy facts from a lender's rate sheet / eligibility note (text read by OCR from an
image or a spreadsheet; spaces may be missing and letters misread, e.g. "ROl" for "ROI").

Only extract: never calculate, infer, convert or fill in anything. One fact per value and condition.
Fact kinds (use exactly these keys):
{kinds}

For each fact:
- lender: the lender the text is about (the sheet or heading name), or null if the text does not say.
  The document is filed under lender "{doc.get('bank') or 'unknown'}" and product "{doc.get('product') or 'unknown'}".
- product: the loan product (Home Loan, LAP, Business Loan, Personal Loan ...), or null.
- value: copied exactly as written in the text, with its sign or range ("650+", "21-60 years", "11% - 14%",
  "1.50% + GST", "70%", "20 lacs to 2 Cr").
- condition: when the value applies only to a program, property type, customer type, city or income band
  ("Residential", "Income Program", "Salaried", "Metro", "Salary > 75K"), else null. Not the value's own label
  ("ROI", "PF", "Loan Amount", "LTV"): that is not a condition.
- amount_band: when the value applies only to a range of loan amounts, that range copied as written ("up to
  10 Lakh", ">10 Lakh", "35 Lakh to 75 Lakh"), else null.
- quote: the shortest exact piece of the text that shows the value (copied as written).
Leave out anything not clearly stated, and placeholders such as "COMING", "TBD", "NA", "-".

TEXT:
{window}

Return JSON only: {_SHAPE}"""


def _call(llm, prompt: str, wait: Callable[[float], None], label: str = "fact_extraction") -> Proposed:
    """label: the usage ledger's purpose for the call (the institution monitor counts its own spend by it)."""
    from app.rag.llm import is_out_of_credit, is_rate_limit, rate_limit_wait_s, structured
    from app.rag.metering import purpose
    for attempt in range(MAX_RETRIES):
        try:
            with purpose(label):
                return structured(llm, Proposed, prompt)
        except Exception as e:
            if is_out_of_credit(e) or not is_rate_limit(e) or attempt == MAX_RETRIES - 1:
                raise
            wait(min(rate_limit_wait_s(e) or 20.0, 90.0) + 3)
    raise RuntimeError("unreachable")


def check(f: ProposedFact, doc: dict, text_norm: str) -> tuple:
    """(clean row values, None) for a fact the app accepts, else (None, why)."""
    from app.services.banker_directory import canonical_lender, canonical_product, fact_product, key
    kind = (f.fact or "").strip().lower().replace(" ", "_")
    if kind not in FACT_KINDS:
        return None, f"unknown fact '{f.fact}'"
    value = (f.value or "").strip()
    if not value or re.fullmatch(r"(?i)coming|tbd|na|n/a|-+|nil", value):
        return None, "no value"
    if not _occurs(value, text_norm):
        return None, f"value '{value}' not in the text"
    if f.quote and not _occurs(f.quote, text_norm):
        return None, "quote not in the text"
    lender_raw = f.lender if f.lender and f.lender.lower() not in ("unknown", "null", "none") else doc.get("bank")
    if not lender_raw:
        return None, "lender unknown"
    lender = canonical_lender(lender_raw)[0]
    product = fact_product(f.product or doc.get("product") or "")
    condition = (f.condition or "").strip()
    if _LABEL.fullmatch(condition) or (product and canonical_product(condition) == product):
        condition = ""                                          # the value's label or the product: not a condition
    amount_band = f.amount_band
    if not amount_band and _LOAN_BAND.search(condition) and not _INCOME_BAND.search(condition) and band(condition):
        amount_band, condition = condition, ""                  # "loans up to 10 Lakh" given as the condition
    lo = hi = None
    if kind not in ("min_amount", "max_amount") and amount_band and _occurs(amount_band, text_norm):
        lo, hi = band(amount_band) or (None, None)              # (a band the text does not show is not used; a
                                                                # loan-amount fact's own range is its value)
    return {"lender": lender, "lender_key": key(lender), "product": product, "fact": kind, "value": value[:300],
            "unit": (f.unit or "")[:40], "customer_category": condition[:120], "amount_min": lo, "amount_max": hi,
            "evidence": (f.quote or value)[:500]}, None


def _model():
    """The fast model with low reasoning effort: gpt-oss on Groq otherwise spends its whole output budget reasoning
    over a long sheet and returns no JSON. (OpenAI's fast model already runs at OPENAI_REASONING_EFFORT.)"""
    from app.core.config import get_settings
    from app.rag.llm import get_llm, model_for, provider
    s = get_settings()
    if provider() == "groq" and s.groq_api_key and model_for("fast").startswith("openai/gpt-oss"):
        from langchain_groq import ChatGroq
        from app.rag.metering import callback, guard           # metered and within the AI budget like every call
        return ChatGroq(model=model_for("fast"), temperature=0, max_tokens=MAX_TOKENS, reasoning_effort="low",
                        api_key=s.groq_api_key, max_retries=0, timeout=max(s.llm_timeout_s, 120),
                        callbacks=[guard, callback])
    return get_llm("fast", max_tokens=MAX_TOKENS)


def extract(paths: Optional[List[str]] = None, force: bool = False, llm=None,
            wait: Callable[[float], None] = time.sleep, progress: Callable[[str], None] = lambda s: None) -> dict:
    """Extract pending facts from the documents (all rate sheets / eligibility notes / policies, or `paths`).
    Returns counts and, per document, what was added and why proposals were rejected."""
    llm = llm or _model()
    if llm is None:
        raise RuntimeError("No AI provider is configured, so facts cannot be extracted.")
    report = {"documents": 0, "skipped": 0, "proposed": 0, "added": 0, "rejected": 0, "errors": 0, "files": []}
    for doc in documents(paths):
        with closing(policy_facts._db()) as db:
            if not force and doc.get("sha") and _done(db, doc["path"]) == doc["sha"]:
                report["skipped"] += 1
                continue
        progress(doc["path"])
        text = doc["text"]
        text_norm = _norm(text)
        entry = {"path": doc["path"], "added": 0, "rejected": {}, "error": ""}
        rows = []
        try:
            for start in range(0, len(text), WINDOW):
                window = text[max(0, start - 300):start + WINDOW]       # a little overlap: no fact cut in two
                for f in _call(llm, _prompt(doc, window), wait).facts:
                    report["proposed"] += 1
                    row, why = check(f, doc, text_norm)
                    if row:
                        rows.append(row)
                    else:
                        reason = re.sub(r" '.*", "", why)
                        entry["rejected"][reason] = entry["rejected"].get(reason, 0) + 1
                        report["rejected"] += 1
        except Exception as e:
            log.warning("Fact extraction failed for %s: %s", doc["path"], e)
            entry["error"] = f"{type(e).__name__}: {e}"[:300]
            report["errors"] += 1
            report["files"].append(entry)
            if "insufficient_quota" in str(e) or "per day" in str(e):
                break                                    # waiting will not help: stop, the rest stays to do
            continue
        with closing(policy_facts._db()) as db:
            # the UNIQUE key cannot catch repeats here (effective_from is NULL), so skip rows already present
            ident = lambda r: (r["lender_key"], r["product"], r["fact"], r["customer_category"], r["value"],
                               r["amount_min"], r["amount_max"])
            have = {ident(dict(r)) for r in db.execute(
                "SELECT lender_key, product, fact, customer_category, value, amount_min, amount_max FROM policy_facts "
                "WHERE source=?", (doc["path"],))}
            rows = [r for r in rows if ident(r) not in have and not have.add(ident(r))]
            before = db.total_changes
            db.executemany(
                "INSERT OR IGNORE INTO policy_facts(lender, lender_key, product, fact, value, unit, customer_category, "
                "effective_from, effective_until, source, page, status, created, by, evidence, amount_min, amount_max) "
                "VALUES (?,?,?,?,?,?,?,NULL,NULL,?,?,?,?,?,?,?,?)",
                [(r["lender"], r["lender_key"], r["product"], r["fact"], r["value"], r["unit"], r["customer_category"],
                  doc["path"], "OCR text" if doc["path"].lower().endswith((".png", ".jpg", ".jpeg")) else "",
                  policy_facts.PENDING, policy_facts._now(), BY, r["evidence"], r["amount_min"], r["amount_max"])
                 for r in rows])
            entry["added"] = db.total_changes - before
            _mark(db, doc["path"], doc.get("sha") or "")
            db.commit()
        report["added"] += entry["added"]
        report["documents"] += 1
        report["files"].append(entry)
    return report


# ------------------------------------------------------------------ background run (Admin > Data quality)
import threading

_job_lock = threading.Lock()
_job: Dict[str, object] = {"running": False, "current": "", "done": 0, "started": None, "finished": None,
                           "by": "", "report": None, "error": ""}


def job_status() -> dict:
    with _job_lock:
        return dict(_job)


def start_job(by: str = "", force: bool = False) -> bool:
    """Run extract() in a background thread; False when a run is already going."""
    with _job_lock:
        if _job["running"]:
            return False
        _job.update(running=True, current="", done=0, started=policy_facts._now(), finished=None, by=by,
                    report=None, error="")

    def progress(path: str):
        with _job_lock:
            _job["current"] = path
            _job["done"] = int(_job["done"]) + 1

    def run():
        try:
            report = extract(force=force, progress=progress)
            with _job_lock:
                _job["report"] = {k: v for k, v in report.items() if k != "files"} | {
                    "files": [f for f in report["files"] if f["added"] or f["error"]][:200]}
        except Exception as e:
            log.exception("Fact extraction run failed")
            with _job_lock:
                _job["error"] = f"{type(e).__name__}: {e}"[:300]
        finally:
            with _job_lock:
                _job.update(running=False, current="", finished=policy_facts._now())

    threading.Thread(target=run, name="fact-extraction", daemon=True).start()
    return True
