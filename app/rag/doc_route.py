"""Which evidence a Document Chat question gets (the hybrid strategy).

  whole_period   a total, an average or a month-by-month figure over a statement's whole period (turnover / BTO,
                 ABB, credits, debits, monthly summaries, bounce counts), or a reconciliation across documents:
                 answered from the app's structured data over EVERY transaction / every document, computed by code
                 (app/rag/statement.py, cross_check.py). Passages are sent only to cite; a figure summed from
                 passages would be a sum over a sample.
  whole_document a summary, an overview or a comparison of documents: the documents whole when they fit, else an
                 even spread over each (app/rag/doc_chat_search.py).
  specific       everything else (a rate, a clause, a date, one figure): the most relevant passages, within a smaller
                 budget (the admin's "passages per specific question"); when the evidence looks weak, or the model
                 does not find the answer in them, the search is widened once to the full budget.

A whole-period question about a document the app cannot read as structured data (a scanned statement whose
transactions could not be parsed) is not answered from a sample: the documents go whole when they fit, and
otherwise the answer says the total cannot be computed from part of it."""
import re
from dataclasses import dataclass
from typing import List

from app.rag import attachment_search, spelling

SPECIFIC, WHOLE_DOCUMENT, WHOLE_PERIOD = "specific", "whole_document", "whole_period"
WEAK_SCORE = 0.2                   # the best passage's reranker score (0..1) below which the evidence is weak

# A measure over the statement's period: always computed from every transaction.
_PERIOD = re.compile(
    r"\b(turnover|bto|abb|average (?:daily |monthly )?(?:bank )?balance|month(?:ly|[- ]wise|[- ]on[- ]month)|"
    r"per month|each month|every month|month by month|inflows?|outflows?|credits|debits|deposits|withdrawals|"
    r"receipts|bounces|cheque returns|returns? count|"
    r"how many (?:transactions|entries|credits|debits|cheques|bounces|returns|emis?)|"
    r"(?:credit|debit|banking|transaction|statement|account)s? (?:summary|totals?|overview))\b", re.I)
# An aggregate word: with a banking word it asks for a whole-period figure ("total credit", "average balance").
_AGG = re.compile(r"\b(total|overall|entire|whole|full period|all (?:the )?months|sum|aggregate|average|avg|mean|"
                  r"combined|consolidated|altogether)\b", re.I)
_BANKING = re.compile(r"\b(credit|debit|balance|deposit|withdrawal|receipt|payment|inflow|outflow|transaction|"
                      r"banking|statement|account|cash|cheque|emi|nach|upi|neft|rtgs|imps)s?\b", re.I)
_RECONCILE = re.compile(r"\b(reconcil\w*|cross[- ]?check\w*|tally|tallies|mismatch\w*|discrepanc\w*|"
                        r"match(?:es)? (?:with|against)|across (?:all|the|both|these) (?:documents|files|statements|accounts))\b",
                        re.I)
_COMPARE_DOCS = re.compile(r"\b(compare|comparison|versus|vs\.?|difference between)\b", re.I)


@dataclass
class Route:
    kind: str
    reason: str
    statements: List[dict]           # the chat's files read as bank statements (structured transactions)

    def meta(self) -> dict:
        return {"route": self.kind, "route_reason": self.reason, "statements": len(self.statements)}


def classify(question: str, files: List[dict]) -> Route:
    """The route for a (standalone) question about these files."""
    from app.rag import doc_coverage
    q = spelling.fix(question or "")
    stmts = [f for f in files if doc_coverage.transactions(f)]
    if _RECONCILE.search(q) and len(files) > 1:
        return Route(WHOLE_PERIOD, "reconciliation across documents", stmts)
    # A summary of a bank statement is its period's figures too (an even spread of passages would be a sample).
    if _PERIOD.search(q) or ((_AGG.search(q) or attachment_search.is_summary(q)) and _BANKING.search(q)):
        if stmts:
            return Route(WHOLE_PERIOD, "a figure over the statement period", stmts)
        if any(looks_like_statement(f) for f in files):
            return Route(WHOLE_PERIOD, "a figure over the statement period; transactions not readable", [])
    if attachment_search.is_summary(q) or (len(files) > 1 and _COMPARE_DOCS.search(q)):
        return Route(WHOLE_DOCUMENT, "a summary or comparison", stmts)
    return Route(SPECIFIC, "a specific question", stmts)


_STATEMENT_WORDS = re.compile(r"statement of account|account statement|opening balance|closing balance|"
                              r"withdrawals?\b.*\bdeposits?\b|debit\b.*\bcredit\b.*\bbalance|\bifsc\b", re.I)


def looks_like_statement(f: dict) -> bool:
    """The file reads like a bank statement (its first pages name a statement, balances or debit / credit /
    balance columns), whether or not its transactions could be parsed."""
    from app.rag import doc_calc
    from app.services import doc_chat_store as store

    def make():
        p = store.file_dir(f) / "text.txt"
        if not p.exists():
            return False
        with open(p, encoding="utf-8") as fh:
            return len(_STATEMENT_WORDS.findall(fh.read(6000))) >= 2
    return doc_calc._cached(("looks_statement", f["id"], f.get("extractor_version")), make)


def weak(passages, sent_whole: bool) -> bool:
    """The passages chosen look unlikely to hold the answer: the best reranker score is below WEAK_SCORE. Never
    when everything was sent (nothing more to search) or when no passage has a score (no reranker)."""
    scores = [p.score for p in passages if getattr(p, "score", None) is not None]
    return not sent_whole and bool(scores) and max(scores) < WEAK_SCORE


RULES = """WHOLE-PERIOD QUESTION. This question asks for totals, averages, monthly figures or a reconciliation over
the documents' whole period. Those figures come ONLY from the app's sections (STATEMENT ANALYSIS, COMBINED BANKING,
CROSS-DOCUMENT CHECKS), which the app computed from every transaction and every document. The DOCUMENT PASSAGES are
a sample for citing: never add up, count or average figures from them, and never present a figure from a passage as
a total for the period. Say what the figures cover (the period, the number of transactions, which statements). If
the app's sections do not give the figure asked for, say it could not be computed from the full data and what is
needed; do not estimate it."""

NO_DATA_RULE = """WHOLE-PERIOD QUESTION WITHOUT STRUCTURED DATA. The app could not read these documents' transactions
as a table (e.g. a scanned or unusual statement), so no total over the whole period was computed. Only a total or
average PRINTED in the documents themselves (a statement summary, a closing balance) may be given, cited. Never add
up or average figures from the passages: they may not cover the whole period. Say that a computed total needs a
readable statement (a downloaded PDF or Excel from the bank)."""
