"""Misspelt finance words corrected for ROUTING only: "calculate avrage bank balnce" must take the same route as
"calculate average bank balance" (the whole-period figure over every transaction, not a sample of passages).

The route checks (doc_route.classify, doc_calc.wanted, statement.wanted, calc_question.detect ...) are word-boundary
regexes, so one wrong letter sends a question down another route. Each check reads fix(question); the question
itself (what the model reads, what is searched, the figures checked against the user's words) is never changed.

Deterministic and local (no model call). A word in MISSPELT (common misspellings and short forms: "compair",
"vehical", "txn") is replaced by its entry; any other word only when all of these hold:
  - it is letters only, at least 5 long, and not a known word or an inflection of one ("credited", "debts");
  - exactly one vocabulary word is closest, 1 edit away (2 for words of 8+ letters; a swap of two neighbours
    counts as one edit), and it starts with the same letter (typos rarely change the first letter);
Numbers, amounts, names of banks and people stay as written: they are not near a vocabulary word, or are too short.
"""
import re
from functools import lru_cache

# The words the route checks look for (and their common forms). Lower case.
VOCAB = set("""
calculate calculation calculations calculator compute recalculate estimate
average averages balance balances bank banks banking statement statements account accounts
credit credits debit debits deposit deposits withdrawal withdrawals receipt receipts payment payments
transaction transactions inflow inflows outflow outflows cheque cheques bounce bounces return returns
monthly month months daily quarterly annual yearly period total totals summary summarise summarize overview
turnover income incomes salary salaries customer customers applicant eligibility eligible maximum minimum
interest tenure property valuation value amount amounts obligation obligations existing profit profits loss
depreciation repayment principal outstanding sanction sanctioned limit limits margin stock debtors creditors
working capital current assets liabilities ratio ratios coverage service document documents compare comparison
difference reconcile reconciliation mismatch discrepancy financial financials sheet balance-sheet opening closing
business salaried employed employment professional transfer refinance prepayment moratorium drawing power
lease rental processing charges collateral mortgage residential commercial agreement invoice invoices
personal education vehicle machinery against loan loans emis count number highest lowest
missing required requirement requirements checklist condition conditions policy policies applicable
""".split())

# Real words (and stems) that sit one edit from a vocabulary word: never "corrected". A word that starts with any
# of these or with a vocabulary word is left alone ("credited", "statements", "debts", "balanced").
KNOWN = set("""
debt cash rate fees state states stated least latest lesser cases cause money many every since still store other
there their these those which where about after again below above while using under until being between check
cheap chart sales scale share shares score prices price cards sure total value month count
customs pending spending lending landing trend trends
""".split())

# Common misspellings two or more edits away, seen in partners' messages.
MISSPELT = {"compair": "compare", "comparision": "comparison", "vehical": "vehicle", "eligiblity": "eligibility",
            "elegibility": "eligibility", "elligibility": "eligibility", "statemnt": "statement",
            "stetment": "statement", "avg": "average", "bal": "balance", "calc": "calculate", "salry": "salary",
            "custmer": "customer", "costumer": "customer", "chq": "cheque", "txn": "transaction",
            "txns": "transactions", "trxn": "transaction", "proprty": "property", "propety": "property"}

_WORD = re.compile(r"[A-Za-z]+")
_PREFIXES = tuple(sorted({w for w in VOCAB | KNOWN if len(w) >= 4}, key=len, reverse=True))


def _distance(a: str, b: str, limit: int) -> int:
    """Edits from a to b (insert, delete, replace, or swap two neighbours), or limit + 1 when more than limit."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if prev2 is not None and i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


@lru_cache(maxsize=4096)
def _correct(word: str) -> str:
    w = word.lower()
    if w in MISSPELT:
        return MISSPELT[w]
    if len(w) < 5 or w in VOCAB or w in KNOWN or w.startswith(_PREFIXES):
        return word
    limit = 2 if len(w) >= 8 else 1
    best, ties = None, 0
    for v in VOCAB:
        if v[0] != w[0]:
            continue
        d = _distance(w, v, limit)
        if d > limit:
            continue
        if best is None or d < best[0]:
            best, ties = (d, v), 1
        elif d == best[0]:
            ties += 1
    return best[1] if best and ties == 1 else word


@lru_cache(maxsize=1024)
def fix(text: str) -> str:
    """The text with misspelt vocabulary words corrected, and Hindi / Marathi loan words ("pagar", "hapta", "हप्ता")
    as the app's English terms (app/rag/indic_words.py glossary) (for route checks only; see the module docstring)."""
    if not text:
        return text or ""
    from app.rag.indic_words import english_terms
    return _WORD.sub(lambda m: _correct(m.group(0)), english_terms(text))
