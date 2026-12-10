"""Why a lender's policy is missing (KNOWLEDGE_GAPS_PROMPT.md phase 8, Stage 7): ingestion, retrieval, or genuinely
missing knowledge. Run by an admin on one gap; the result is saved on the gap.

Steps, in order, each ok / problem / unknown with what was found:
  1. Structured rules     the rules engine's program for this lender and loan type (hand-written file or approved
                          policy facts); a file that could not be read; facts waiting for approval or expired
  2. Document in the KB   a Knowledge Base document tagged with this lender, or naming it
  3. Lender and loan type the document's tags: the lender (by its canonical name) and the loan type (or a related one)
  4. Version and dates    an ACTIVE version, not past its effective_until
  5. Indexing             the file is indexed, with chunks
  6. Search               the real search (no model call: use_llm=False) for "<lender> <loan type> <fields> policy":
                          are the document's passages retrieved, kept by the filters, and selected?

Result:
  missing     no document and no rules: the knowledge genuinely is not in the app (ask the RM)
  ingestion   it is in the app but did not get through: unreadable file, facts waiting for approval, wrong or missing
              tags, no active version, not indexed, or a document the search finds whose rules were never extracted
              (decision 3: "document in the KB, rules not extracted")
  retrieval   indexed and tagged, but the search does not bring it back (or the filters drop it)
  outdated    the only versions or facts have expired
  covered     the rules engine has a current program now: the gap can be resolved
  not_applicable  a customer-detail or answer-checking gap: nothing to look for in the knowledge base
Nothing here changes a policy, a document or an answer.
"""
import json
import logging
import re
from datetime import date
from typing import List, Optional

from app.services import knowledge_gaps as kg
from app.services.db import iso, now, read, transaction

log = logging.getLogger(__name__)

MISSING, INGESTION, RETRIEVAL, OUTDATED, COVERED, NOT_APPLICABLE = (
    "missing", "ingestion", "retrieval", "outdated", "covered", "not_applicable")
RESULTS = {MISSING: "Genuinely missing", INGESTION: "Ingestion problem", RETRIEVAL: "Retrieval problem",
           OUTDATED: "Outdated", COVERED: "Covered now", NOT_APPLICABLE: "Not a knowledge-base gap"}
NEXT = {MISSING: "Ask the lender's RM (verification request), then add the policy.",
        INGESTION: "Fix the step marked as a problem (approve the facts, correct the tags, re-index or extract the "
                   "rules as policy facts).",
        RETRIEVAL: "Check the document's wording and tags, or add a retrieval test for it (Turn into > Retrieval test).",
        OUTDATED: "Ask the RM for the current policy and upload it as a new version.",
        COVERED: "Mark the gap resolved.", NOT_APPLICABLE: "Nothing to fix in the knowledge base."}
COLUMNS = {"diagnosis": "TEXT", "diagnosis_result": "TEXT", "diagnosed_at": "TEXT"}


def init_db():
    with transaction() as c:
        have = {r["name"] for r in c.execute("PRAGMA table_info(kg_gaps)")}
        for col, typ in COLUMNS.items():
            if col not in have:
                c.execute(f"ALTER TABLE kg_gaps ADD COLUMN {col} {typ}")


def _key(name: str) -> str:
    return kg._key(name)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _same_product(tag: str, loan_type: str) -> Optional[bool]:
    """True: the tag is this loan type or a related one; None: untagged (any product); False: another product."""
    if not tag:
        return None
    if not loan_type:
        return True
    from app.rag import business_intake
    names = {_norm(loan_type), *(_norm(x) for x in business_intake.kb_related(loan_type))}
    return _norm(tag) in names


class _Steps:
    def __init__(self):
        self.items: List[dict] = []

    def add(self, step: str, status: Optional[bool], detail: str) -> Optional[bool]:
        self.items.append({"step": step, "status": "ok" if status else "problem" if status is False else "unknown",
                           "detail": detail})
        return status


# ------------------------------------------------------------------ the steps
def _rules(g: dict, steps: _Steps) -> Optional[str]:
    """Step 1. Returns a result when the rules alone decide it (covered, or an ingestion problem)."""
    from contextlib import closing
    from app.intelligence import lender_status as ls
    from app.rag.policies import programs_for
    from app.services import policy_facts
    lt = g["loan_type"]
    if ls.read_failed(g["lender"], lt):
        steps.add("1. Structured rules", False, "The lender's policy file is in the app but could not be read.")
        return INGESTION
    progs = [p for p in programs_for(lt) if _key(p.lender) == g["lender_key"]] if lt else []
    real = [p for p in progs if not getattr(p, "sample", False)]
    with closing(policy_facts._db()) as db:
        rows = [dict(r) for r in db.execute("SELECT lender, product, status, effective_until FROM policy_facts")
                if _key(r["lender"]) == g["lender_key"] and (not lt or not r["product"] or
                                                              _same_product(r["product"], lt) is not False)]
    today = date.today().isoformat()
    pending = [r for r in rows if r["status"] == policy_facts.PENDING]
    approved = [r for r in rows if r["status"] == policy_facts.APPROVED]
    current = [r for r in approved if not r["effective_until"] or r["effective_until"] >= today]
    if real:
        cover = [ls.coverage_of({"policy_last_verified": p.policy_last_verified, "source": p.source}) for p in real]
        if ls.VERIFIED not in cover:
            steps.add("1. Structured rules", False, f"{len(real)} program(s), last verified too long ago.")
            return OUTDATED
        steps.add("1. Structured rules", True, f"{len(real)} current program(s) for {lt} in the rules engine.")
        return COVERED if g["gap_type"] == kg.LENDER_POLICY_MISSING else None
    if pending:
        steps.add("1. Structured rules", False, f"{len(pending)} policy fact(s) for this lender wait for approval "
                                                "(Knowledge base > Policy facts).")
        return INGESTION
    if approved and not current:
        steps.add("1. Structured rules", False, f"{len(approved)} approved fact(s), all past their end date.")
        return OUTDATED
    steps.add("1. Structured rules", None if current else False,
              f"{len(current)} approved fact(s), not enough for a program (the facts report explains which)."
              if current else "No program and no approved policy facts for this lender and loan type.")
    return None


def _documents(g: dict, steps: _Steps) -> tuple:
    """Steps 2-5. Returns (result or None, the lender's indexed file paths)."""
    from contextlib import closing
    from app.services import knowledge_base as kb
    lt = g["loan_type"]
    words = [w for w in _norm(g["lender"]).split() if len(w) > 2 and w not in {"bank", "finance", "ltd", "limited"}]
    with closing(kb._db()) as db:
        docs = [dict(r) for r in db.execute("SELECT path, doc_id, title, bank, product FROM kb_docs")]
        tagged = [d for d in docs if d["bank"] and _key(d["bank"]) == g["lender_key"]]
        named = [d for d in docs if d not in tagged and words and all(w in _norm(d["path"] + " " + (d["title"] or ""))
                                                                      for w in words)]
        if not tagged and not named:
            steps.add("2. Document in the knowledge base", False, "No document is tagged with this lender or names it.")
            return MISSING, []
        steps.add("2. Document in the knowledge base", True,
                  f"{len(tagged)} tagged with the lender" + (f", {len(named)} naming it" if named else "") + ": " +
                  ", ".join(d["path"] for d in (tagged + named)[:3]))
        if not tagged:
            steps.add("3. Lender and loan type", False, "The documents naming the lender are tagged with "
                      + (", ".join(sorted({d["bank"] or "no lender" for d in named})) or "no lender")
                      + ": correct the lender tag.")
            return INGESTION, []
        fits = [d for d in tagged if _same_product(d["product"], lt) is not False]
        if not fits:
            steps.add("3. Lender and loan type", False, f"Tagged for {', '.join(sorted({d['product'] for d in tagged}))}, "
                      f"not {lt}: correct the loan-type tag, or the lender's {lt} policy is genuinely missing.")
            return INGESTION, []
        steps.add("3. Lender and loan type", True, f"{len(fits)} document(s) for {lt or 'this loan'}"
                  + (f" ({sum(not d['product'] for d in fits)} untagged for loan type)" if any(not d["product"] for d in fits) else ""))
        ids = [d["doc_id"] for d in fits if d["doc_id"]]
        versions = [dict(r) for r in db.execute(
            f"SELECT doc_id, version, status, effective_from, effective_until FROM kb_versions WHERE doc_id IN "
            f"({','.join('?' * len(ids))})", ids)] if ids else []
        files = {f["path"]: f for f in kb.files(100000)}
    today = date.today().isoformat()
    active = [v for v in versions if v["status"] == "ACTIVE"]
    if versions and not active:
        steps.add("4. Version and dates", False, "No ACTIVE version (archived or waiting).")
        return INGESTION, []
    if active and all(v["effective_until"] and v["effective_until"] < today for v in active):
        steps.add("4. Version and dates", False, "Every active version is past its effective-until date: "
                  + ", ".join(v["effective_until"] for v in active[:3]))
        return OUTDATED, []
    steps.add("4. Version and dates", True if active else None,
              f"{len(active)} active version(s)" if active else "No version history (an older upload).")
    paths = [d["path"] for d in fits]
    indexed = [p for p in paths if p in files and files[p]["status"] in ("indexed", "keyword") and files[p]["chunks"]]
    if not indexed:
        steps.add("5. Indexing", False, "; ".join(f"{p}: {files[p]['status'] if p in files else 'not indexed'}"
                                                  + (f" ({files[p]['error']})" if p in files and files[p].get('error') else "")
                                                  for p in paths[:3]) + ". Re-index it.")
        return INGESTION, []
    steps.add("5. Indexing", True, ", ".join(f"{p}: {files[p]['chunks']} chunks" for p in indexed[:3]))
    return None, indexed


def _search(g: dict, paths: List[str], steps: _Steps) -> Optional[str]:
    """Step 6: the real search, no model call."""
    from app.rag import retrieval
    fields = " ".join(g["policy_fields"][:4])
    q = f"{g['lender']} {g['loan_type']} {fields} policy eligibility".strip()
    try:
        r = retrieval.retrieve(q, loan_type=g["loan_type"] or None, use_llm=False)
    except Exception as e:                                  # the search failing is not the document missing
        log.exception("Search failed while diagnosing gap %s", g["id"])
        steps.add("6. Search", None, f"The search could not run ({type(e).__name__}); try again.")
        return None
    mine = [c for c in r.candidates if (c.doc.metadata.get("source") or c.doc.metadata.get("path") or "") in paths
            or any(p in (c.doc.metadata.get("source") or "") for p in paths)]
    if not mine:
        steps.add("6. Search", False, f"Searching \"{q}\" did not return the document (of {len(r.candidates)} "
                  "passages). Its wording or tags do not match how the lender is asked about.")
        return RETRIEVAL
    kept = [c for c in mine if not c.dropped]
    if not kept:
        steps.add("6. Search", False, "The document's passages were found and then filtered out: "
                  + ", ".join(sorted({c.dropped for c in mine})))
        return RETRIEVAL
    chosen = [c for c in kept if c.selected]
    if not chosen:
        best = max((c.rerank or 0 for c in kept), default=0)
        steps.add("6. Search", False, f"Found, but ranked too low to be used (best score {best:.2f}).")
        return RETRIEVAL
    steps.add("6. Search", True, f"{len(chosen)} passage(s) of the document reach the answer's context.")
    return None


# ------------------------------------------------------------------ run and save
def diagnose(gid: int, run_search: bool = True) -> dict:
    with read() as c:
        r = c.execute("SELECT * FROM kg_gaps WHERE id=?", (gid,)).fetchone()
    if r is None:
        raise LookupError("Gap not found.")
    g = kg._view(r)
    steps = _Steps()
    if g["gap_type"] in (kg.CUSTOMER_DATA_MISSING, kg.SOURCE_VERIFICATION_REQUIRED) or not g["lender"]:
        steps.add("Diagnosis", None, "This gap is about the customer's details or an answer's figures, not a lender's "
                  "policy." if g["lender"] or g["gap_type"] != kg.RETRIEVAL_FAILURE else
                  "A search failure with no lender: see RAG quality > Traces for that answer.")
        result = NOT_APPLICABLE
    else:
        result = _rules(g, steps)
        if result is None:
            doc_result, paths = _documents(g, steps)
            result = doc_result
            if result is None:
                result = _search(g, paths, steps) if run_search else None
            if result is None:
                # in the app and indexed (and found by the search when it ran), yet no rules: never extracted
                # (decision 3: "document in the KB, rules not extracted")
                steps.add("Rules from the document", False, "The policy document is in the app, but its rules are not "
                          "in the rules engine: extract them as policy facts (Turn into > Policy facts CSV).")
                result = INGESTION
    out = {"result": result, "label": RESULTS[result], "next": NEXT[result], "steps": steps.items,
           "diagnosed_at": iso(now())}
    with transaction() as c:
        c.execute("UPDATE kg_gaps SET diagnosis=?, diagnosis_result=?, diagnosed_at=? WHERE id=?",
                  (json.dumps(out), result, out["diagnosed_at"], gid))
    return out


def saved(row: dict) -> Optional[dict]:
    try:
        return json.loads(row.get("diagnosis") or "null")
    except ValueError:
        return None
