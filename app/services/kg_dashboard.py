"""The Knowledge gaps dashboard and gap conversion (KNOWLEDGE_GAPS_PROMPT.md phase 7, Stage 6).

summary()   the counts the dashboard opens with: gaps (open / verification requested / resolved), requests by stage,
            the most-met missing lender policies, loan types with the least coverage, retrieval failures, outdated
            policies and conflicting facts. Every filter (lender, loan type, location, gap type, status) narrows all of it.
gap_list()  the gaps themselves, filtered, with where they were met (cities as typed; never an address or a customer)

A gap is turned into the work that closes it, through what exists already (never a new store):
  kb_task         an Answer quality task "Knowledge-base fix" (answer_log.create_task)
  policy_task     an Answer quality task "Policy gap"
  facts_csv       the policy facts import CSV with one row per missing field for this lender and loan type, values
                  blank: filled in and imported, every row still waits for approval (policy_facts.import_csv)
  retrieval_test  a RAG golden test, saved INACTIVE (rag_debug.golden_save): it runs only once an admin adds the
                  document and answer it must find
  golden_case     a rules golden case for evals/golden_cases.yaml, as text with pending_review: true (the repository
                  file is changed by a developer, never by the app)
Each conversion is recorded on the gap (kg_conversions) and in the activity log. Admins only.
"""
import csv
import io
import json
import re
from typing import Dict, List, Optional

from app.services import knowledge_gaps as kg
from app.services.db import iso, now, read, transaction

CONVERSIONS = {"kb_task": "Knowledge-base task", "policy_task": "Policy task", "facts_csv": "Policy facts CSV to fill",
               "retrieval_test": "Retrieval test (inactive draft)", "golden_case": "Rules golden case draft"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS kg_conversions(id INTEGER PRIMARY KEY AUTOINCREMENT, gap_id INTEGER NOT NULL,
    kind TEXT NOT NULL, ref TEXT, by_id INTEGER, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS kg_conversions_gap ON kg_conversions(gap_id);
"""
# a loan type -> the rules golden base (evals/golden_cases.yaml "bases") a draft case starts from
GOLDEN_BASES = {"Home Loan": "hl_salaried", "LAP": "lap_salaried", "Personal Loan": "pl_salaried",
                "Business Loan": "bl_business", "Education Loan": "edu", "New Car": "car_salaried",
                "Car Loan": "car_salaried"}
# a gap type -> what the rules golden case expects (the old status names the suite checks; the code beside it)
GOLDEN_EXPECT = {kg.LENDER_POLICY_MISSING: ("Possible - Credit Check Required", "POLICY_NOT_AVAILABLE"),
                 kg.POLICY_OUTDATED: ("Possible - Credit Check Required", "POLICY_OUTDATED"),
                 kg.POLICY_CONFLICT: ("Possible - Credit Check Required", "POLICY_CONFLICT"),
                 kg.RETRIEVAL_FAILURE: ("Possible - Credit Check Required", "RETRIEVAL_FAILURE"),
                 kg.CUSTOMER_DATA_MISSING: ("Possible - Credit Check Required", "MORE_INFORMATION_REQUIRED")}


class ConvertError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


# ------------------------------------------------------------------ filters
def _where(f: Dict[str, str]) -> tuple:
    where, args = ["g.status <> 'dismissed'"] if not f.get("status") else ["g.status=?"], \
        [] if not f.get("status") else [f["status"]]
    for col in ("gap_type", "loan_type"):
        if f.get(col):
            where.append(f"g.{col}=?")
            args.append(f[col])
    if f.get("lender"):
        where.append("g.lender_key=?")
        args.append(kg._key(f["lender"]))
    if f.get("location"):
        where.append("EXISTS (SELECT 1 FROM kg_gap_hits h WHERE h.gap_id=g.id AND LOWER(h.location) LIKE ?)")
        args.append(f"%{f['location'].strip().lower()}%")
    return " AND ".join(where), args


def summary(f: Optional[Dict[str, str]] = None) -> dict:
    f = f or {}
    where, args = _where(f)
    with read() as c:
        by_status = {r["status"]: r["n"] for r in c.execute(
            f"SELECT g.status, COUNT(*) AS n FROM kg_gaps g WHERE {where} GROUP BY g.status", args)}
        by_type = {r["gap_type"]: r["n"] for r in c.execute(
            f"SELECT g.gap_type, COUNT(*) AS n FROM kg_gaps g WHERE {where} AND g.status IN ('open', 'in_progress') "
            f"GROUP BY g.gap_type", args)}
        top = [dict(r) for r in c.execute(
            f"SELECT g.id, g.lender, g.loan_type, g.hits, g.status, g.last_seen FROM kg_gaps g WHERE {where} AND "
            f"g.gap_type=? AND g.status IN ('open', 'in_progress') ORDER BY g.hits DESC, g.last_seen DESC LIMIT 10",
            (*args, kg.LENDER_POLICY_MISSING))]
        loan_types = [dict(r) for r in c.execute(
            f"SELECT g.loan_type, COUNT(DISTINCT g.lender_key) AS lenders, SUM(g.hits) AS hits FROM kg_gaps g WHERE "
            f"{where} AND g.loan_type <> '' AND g.gap_type IN (?, ?, ?, ?) AND g.status IN ('open', 'in_progress') "
            f"GROUP BY g.loan_type ORDER BY lenders DESC, hits DESC LIMIT 12",
            (*args, kg.LENDER_POLICY_MISSING, kg.POLICY_OUTDATED, kg.POLICY_CONFLICT, kg.RETRIEVAL_FAILURE))]
        requests = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) AS n FROM kg_requests GROUP BY status")}
        diagnosed = {r["diagnosis_result"]: r["n"] for r in c.execute(
            f"SELECT g.diagnosis_result, COUNT(*) AS n FROM kg_gaps g WHERE {where} AND g.status IN ('open', "
            f"'in_progress') AND g.diagnosis_result IS NOT NULL GROUP BY g.diagnosis_result", args)}
    from app.services import verification_requests as vr
    return {
        "gaps": {"total": sum(by_status.values()), "open": by_status.get(kg.OPEN, 0),
                 "in_progress": by_status.get(kg.IN_PROGRESS, 0), "resolved": by_status.get(kg.RESOLVED, 0),
                 "dismissed": by_status.get(kg.DISMISSED, 0)},
        "requests": {"pending": requests.get(vr.PENDING, 0),
                     "under_review": sum(requests.get(s, 0) for s in (vr.UNDER_REVIEW, vr.EVIDENCE_RECEIVED,
                                                                      vr.NEEDS_MORE_INFORMATION)),
                     "waiting_for_admin": requests.get(vr.ADMIN_VERIFICATION, 0),
                     "verified": requests.get(vr.VERIFIED, 0), "published": requests.get(vr.PUBLISHED, 0)},
        "by_type": {t: by_type.get(t, 0) for t in kg.GAP_TYPES},
        "type_labels": kg.TYPE_LABELS,
        "retrieval_failures": by_type.get(kg.RETRIEVAL_FAILURE, 0),
        "outdated": by_type.get(kg.POLICY_OUTDATED, 0),
        "conflicts": by_type.get(kg.POLICY_CONFLICT, 0),
        "top_missing": top,
        "loan_types": loan_types,
        "diagnosed": diagnosed,                       # open gaps by "why is it missing" result (Stage 7)
    }


def gap_list(f: Optional[Dict[str, str]] = None, limit: int = 200) -> List[dict]:
    f = f or {}
    where, args = _where(f)
    with read() as c:
        rows = c.execute(f"SELECT g.* FROM kg_gaps g WHERE {where} ORDER BY g.hits DESC, g.last_seen DESC LIMIT ?",
                         (*args, max(1, min(int(limit), 1000)))).fetchall()
        out = []
        for r in rows:
            d = kg._view(r)
            d.pop("diagnosis", None)                        # the list shows only its result
            d["locations"] = [x["location"] for x in c.execute(
                "SELECT location, COUNT(*) AS n FROM kg_gap_hits WHERE gap_id=? AND location <> '' GROUP BY location "
                "ORDER BY n DESC LIMIT 5", (r["id"],))]
            out.append(d)
    return out


def gap(gid: int) -> dict:
    with read() as c:
        r = c.execute("SELECT * FROM kg_gaps WHERE id=?", (gid,)).fetchone()
        if r is None:
            raise ConvertError("Gap not found.", 404)
        conv = [dict(x) for x in c.execute("SELECT kind, ref, by_id, ts FROM kg_conversions WHERE gap_id=? ORDER BY id",
                                           (gid,))]
    d = kg._view(r)
    from app.services import kg_diagnosis
    d["diagnosis"] = kg_diagnosis.saved(d)              # the last "why is it missing" run (Stage 7), or None
    d["hits_recent"] = kg.hits(gid, 30)
    d["conversions"] = [{**x, "label": CONVERSIONS.get(x["kind"], x["kind"])} for x in conv]
    return d


def set_status(gid: int, admin: dict, status: str, note: str = "") -> dict:
    """Dismiss (not a real gap: a reason is needed), resolve by hand, or reopen."""
    if status not in (kg.OPEN, kg.RESOLVED, kg.DISMISSED):
        raise ConvertError("Choose open, resolved or dismissed.")
    note = (note or "").strip()[:300]
    if status == kg.DISMISSED and not note:
        raise ConvertError("Write why this is not a gap.")
    t = iso(now())
    with transaction() as c:
        if c.execute("SELECT 1 FROM kg_gaps WHERE id=?", (gid,)).fetchone() is None:
            raise ConvertError("Gap not found.", 404)
        c.execute("UPDATE kg_gaps SET status=?, resolved_at=?, resolved_by=?, resolution_note=? WHERE id=?",
                  (status, t if status != kg.OPEN else None, admin.get("email") or str(admin["id"]),
                   note or None, gid))
    _log(admin, f"kg_gap_{status}", f"gap={gid}")
    return gap(gid)


# ------------------------------------------------------------------ conversion
def _log(admin: dict, action: str, detail: str):
    from app.services import accounts
    accounts.log(admin["id"], action, detail[:300])


def _facts_for(fields: List[str]) -> List[str]:
    """Policy fields (comparison columns such as "rate", or fact kinds such as "foir") as policy fact kinds."""
    from app.intelligence.bank_compare import COLUMNS
    from app.services.policy_facts import FACTS
    out = []
    for fld in fields:
        kinds = COLUMNS[fld][1] if fld in COLUMNS else ((fld,) if fld in FACTS else ())
        out += [k for k in kinds if k in FACTS]
    return list(dict.fromkeys(out))


def facts_csv(g: dict) -> str:
    from app.services.policy_facts import TEMPLATE_COLUMNS
    kinds = _facts_for(g["policy_fields"])
    if not kinds:
        raise ConvertError("This gap names no policy field that policy facts hold.")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(TEMPLATE_COLUMNS)
    for k in kinds:
        row = {"lender": g["lender"], "product": g["loan_type"], "fact": k, "source_type": "internal"}
        w.writerow([row.get(col, "") for col in TEMPLATE_COLUMNS])
    return buf.getvalue()


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:30]


def golden_case(g: dict, ref: str = "") -> str:
    """A rules golden case to review and paste into evals/golden_cases.yaml (pending_review until confirmed)."""
    status, code = GOLDEN_EXPECT.get(g["gap_type"], ("Possible - Credit Check Required", ""))
    base = GOLDEN_BASES.get(g["loan_type"])
    case_id = f"kg-{g['id']}-{_slug(g['lender'])}-{_slug(g['loan_type'])}".strip("-")
    notes = (f"From knowledge gap #{g['id']} ({kg.TYPE_LABELS.get(g['gap_type'], g['gap_type'])}"
             + (f", request {ref}" if ref else "") + f"): {', '.join(g['policy_fields']) or 'no fields named'}. "
             f"Expected status code {code}. Fill the changes that reproduce the case, then confirm.")
    expect = f"status: {status}, lender: null, lender_status: {{{json.dumps(g['lender'])}: {status}}}"
    if code:                                             # evals/run_evals.py checks the code itself
        expect += f", lender_status_code: {{{json.dumps(g['lender'])}: {code}}}"
    lines = [f"  - id: {case_id}",
             f"    base: {base}" if base else "    # base: (no base for this loan type: write the case in full)",
             "    changes: {}",
             f"    expect: {{{expect}}}",
             "    pending_review: true",
             f"    notes: {json.dumps(notes)}"]
    return "\n".join(lines) + "\n"


def convert(gid: int, admin: dict, kind: str) -> dict:
    """Turn one gap into the work that closes it; returns {kind, ref, text?} (text: a CSV or YAML to download)."""
    if kind not in CONVERSIONS:
        raise ConvertError("Unknown conversion.")
    g = gap(gid)
    fields = ", ".join(g["policy_fields"]) or "the policy"
    what = f"{g['lender'] or 'Knowledge base'}{' / ' + g['loan_type'] if g['loan_type'] else ''}"
    out: dict = {"kind": kind, "label": CONVERSIONS[kind]}
    if kind in ("kb_task", "policy_task"):
        from app.services import answer_log
        task = answer_log.create_task(admin, "kb" if kind == "kb_task" else "policy",
                                      f"{g['type_label']}: {what}"[:200],
                                      f"Knowledge gap #{gid}, met {g['hits']} times. Missing: {fields}. {g['reason']}",
                                      g["lender"], g["loan_type"])
        out["ref"] = f"task #{task['id']}"
    elif kind == "facts_csv":
        out["text"] = facts_csv(g)
        out["filename"] = f"policy-facts-{_slug(g['lender']) or 'lender'}-{_slug(g['loan_type']) or 'loan'}.csv"
        out["ref"] = out["filename"]
    elif kind == "retrieval_test":
        from app.services import rag_debug
        question = (f"What is {g['lender']}'s {fields} for {g['loan_type'] or 'this loan'}?" if g["lender"]
                    else f"What is the policy for {g['loan_type'] or 'this loan'}?")
        t = rag_debug.golden_save({"question": question, "loan_type": g["loan_type"] or None, "active": 0,
                                   "notes": f"from knowledge gap #{gid}: add the expected document and answer, then "
                                            "make it active"})
        out["ref"] = f"golden test #{t['id']} (inactive)"
    else:
        with read() as c:
            req = c.execute("SELECT number FROM kg_requests WHERE id=?", (g.get("request_id") or "",)).fetchone()
        out["text"] = golden_case(g, req["number"] if req else "")
        out["filename"] = f"golden-case-kg-{gid}.yaml"
        out["ref"] = out["filename"]
    with transaction() as c:
        c.execute("INSERT INTO kg_conversions(gap_id, kind, ref, by_id, ts) VALUES (?,?,?,?,?)",
                  (gid, kind, out["ref"][:200], admin["id"], iso(now())))
    _log(admin, "kg_gap_converted", f"gap={gid}, {kind}: {out['ref']}")
    return out
