"""Document checklist templates: which documents to collect for a case, by loan type, customer profile, purpose
and constitution. Admins edit the lines (Admin > Billing & usage > Document checklist); the seed below is a
standard Indian retail / SME list, presented as "standard checklist, confirm with the lender", never as a lender's
own policy. A lender's own list comes from approved "documents" policy facts (app/services/policy_facts.py).

Each line applies when every filter it sets matches the case; an empty filter means "any"."""
import json
from typing import Dict, List, Optional

from app.services.db import read, transaction

FILTERS = ("loan_types", "profiles", "purposes", "constitutions")
SALARIED = ["Salaried"]
SELF = ["Self-Employed Professional", "Self-Employed Business"]
SECURED = ["Home Loan", "LAP", "LRD", "Construction Finance"]
BUSINESS = ["Business Loan", "Working Capital", "Machinery Loan", "Professional Loan", "Commercial Vehicle",
            "Construction Equipment"]
VEHICLE = ["New Car", "Used Car", "Commercial Vehicle", "Construction Equipment"]
HL_PURCHASE = ["New Purchase", "Resale"]
HL_BUILD = ["Self Construction", "Plot + Construction"]
BT = ["Balance Transfer", "BT + Top-up"]

# (group, item, loan_types, profiles, purposes, constitutions)
SEED = [
    ("KYC", "PAN card of the applicant and every co-applicant", [], [], [], []),
    ("KYC", "Aadhaar (masked) or another address proof", [], [], [], []),
    ("KYC", "Recent passport-size photographs", [], [], [], []),
    ("Income", "Salary slips for the last 3 months", [], SALARIED, [], []),
    ("Income", "Form 16 for the last 2 years", [], SALARIED, [], []),
    ("Income", "Salary account bank statement for the last 6 months", [], SALARIED, [], []),
    ("Income", "Employment proof (appointment letter or employee ID)", [], SALARIED, [], []),
    ("Income", "ITR with computation of income for the last 2-3 years", [], SELF, [], []),
    ("Income", "CA-certified balance sheet and P&L for the last 2-3 years", [], SELF, [], []),
    ("Income", "Bank statements of all main current and savings accounts for the last 12 months", [], SELF, [], []),
    ("Business", "Business proof (GST registration, Udyam, shop act or trade licence)", [], ["Self-Employed Business"], [], []),
    ("Business", "Professional qualification and registration certificate", [], ["Self-Employed Professional"], [], []),
    ("Business", "Office address proof", [], SELF, [], []),
    ("Business", "GST returns for the last 12 months", BUSINESS, SELF, [], []),
    ("Business", "Partnership deed", [], [], [], ["Partnership"]),
    ("Business", "LLP agreement and certificate of incorporation", [], [], [], ["LLP"]),
    ("Business", "MOA, AOA, certificate of incorporation, board resolution and shareholding pattern", [], [], [],
     ["Pvt Ltd", "Ltd"]),
    ("Obligations", "Sanction letters and repayment statements of existing loans", [], [], [], []),
    ("Working capital", "Latest stock and debtors statement", ["Working Capital"], [], [], []),
    ("Working capital", "Projected financials / CMA data for the next year", ["Working Capital"], [], [], []),
    ("Asset", "Quotation or proforma invoice of the machinery", ["Machinery Loan"], [], [], []),
    ("Asset", "Proforma invoice or quotation from the dealer", VEHICLE, [], [], []),
    ("Asset", "RC, insurance and valuation report of the vehicle", ["Used Car"], [], [], []),
    ("Asset", "RC list of the existing fleet", ["Commercial Vehicle"], [], [], []),
    ("Property", "Agreement for sale or allotment letter", ["Home Loan"], [], HL_PURCHASE, []),
    ("Property", "Own contribution receipts", ["Home Loan"], [], HL_PURCHASE, []),
    ("Property", "Construction estimate from an architect or engineer", ["Home Loan"], [], HL_BUILD, []),
    ("Property", "Chain of title documents", SECURED, [], [], []),
    ("Property", "Approved building plan and commencement certificate (occupancy certificate if ready)", SECURED, [], [], []),
    ("Property", "Latest property tax receipt and society share certificate / NOC", ["LAP", "LRD"], [], [], []),
    ("Balance transfer", "Existing loan account statement for the last 12 months", [], [], BT, []),
    ("Balance transfer", "List of documents (LOD) and foreclosure letter from the existing lender", [], [], BT, []),
    ("Lease", "Registered lease / leave and licence agreement and tenant details", ["LRD"], [], [], []),
    ("Lease", "Bank statement showing rent credits for the last 12 months", ["LRD"], [], [], []),
    ("Education", "Admission letter, fee structure and the student's mark sheets", ["Education Loan"], [], [], []),
    ("Project", "Project report, RERA registration and approvals", ["Construction Finance"], [], [], []),
]


class ChecklistError(ValueError):
    pass


def init_db():
    with transaction() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS doc_checklist(id INTEGER PRIMARY KEY AUTOINCREMENT,
            grp TEXT NOT NULL, item TEXT NOT NULL, loan_types TEXT NOT NULL DEFAULT '[]',
            profiles TEXT NOT NULL DEFAULT '[]', purposes TEXT NOT NULL DEFAULT '[]',
            constitutions TEXT NOT NULL DEFAULT '[]', sort INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1)""")
        c.execute("CREATE TABLE IF NOT EXISTS doc_checklist_meta(key TEXT PRIMARY KEY, value TEXT)")
        if not c.execute("SELECT 1 FROM doc_checklist_meta WHERE key='seeded'").fetchone():
            for n, (g, item, *f) in enumerate(SEED):
                c.execute("INSERT INTO doc_checklist(grp, item, loan_types, profiles, purposes, constitutions, sort) "
                          "VALUES (?,?,?,?,?,?,?)", (g, item, *(json.dumps(x) for x in f), n * 10))
            c.execute("INSERT INTO doc_checklist_meta(key, value) VALUES ('seeded', '1')")


def _row(r) -> dict:
    d = {k: r[k] for k in r.keys()}
    for k in FILTERS:
        d[k] = json.loads(d[k] or "[]")
    d["active"] = bool(d["active"])
    return d


def lines(include_inactive: bool = True) -> List[dict]:
    with read() as c:
        q = "SELECT * FROM doc_checklist" + ("" if include_inactive else " WHERE active=1") + " ORDER BY sort, id"
        return [_row(r) for r in c.execute(q)]


def _clean(data: dict) -> dict:
    grp, item = str(data.get("grp", "")).strip(), str(data.get("item", "")).strip()
    if not grp or not item:
        raise ChecklistError("Group and document are required.")
    if len(item) > 300 or len(grp) > 60:
        raise ChecklistError("Keep the group under 60 and the document under 300 characters.")
    out = {"grp": grp, "item": item, "sort": int(data.get("sort") or 0), "active": 1 if data.get("active", True) else 0}
    for k in FILTERS:
        v = data.get(k) or []
        if isinstance(v, str):
            v = [s.strip() for s in v.split(",")]
        out[k] = json.dumps([str(s).strip() for s in v if str(s).strip()])
    return out


def save(data: dict, line_id: Optional[int] = None) -> dict:
    d = _clean(data)
    cols = list(d)
    with transaction() as c:
        if line_id is None:
            line_id = c.execute(f"INSERT INTO doc_checklist({','.join(cols)}) VALUES ({','.join('?' * len(cols))}) "
                                "RETURNING id", [d[k] for k in cols]).fetchone()[0]
        elif c.execute(f"UPDATE doc_checklist SET {','.join(k + '=?' for k in cols)} WHERE id=?",
                       [*(d[k] for k in cols), line_id]).rowcount == 0:
            raise ChecklistError("That checklist line no longer exists.")
        return _row(c.execute("SELECT * FROM doc_checklist WHERE id=?", (line_id,)).fetchone())


def remove(line_id: int) -> bool:
    with transaction() as c:
        return c.execute("DELETE FROM doc_checklist WHERE id=?", (line_id,)).rowcount > 0


def _applies(line: dict, case: dict) -> bool:
    values = {"loan_types": case.get("loan_type"), "profiles": case.get("profile"),
              "purposes": case.get("hl_purpose") or case.get("purpose"), "constitutions": case.get("constitution")}
    return all(not line[k] or values[k] in line[k] for k in FILTERS)


def for_case(case: dict) -> Dict[str, List[str]]:
    """The standard checklist for this case, grouped in template order: {group: [documents]}."""
    out: Dict[str, List[str]] = {}
    for line in lines(include_inactive=False):
        if _applies(line, case):
            out.setdefault(line["grp"], []).append(line["item"])
    return out
