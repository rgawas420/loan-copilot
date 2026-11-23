"""Report patterns, Stage 1 (REPORT_PATTERNS_PROMPT.md): the example cases' split, their redaction, and that the
private store is out of reach of the knowledge base, the vectors and Document Chat.

The synthetic tests always run. The tests on the real cases run only where the owner's PDF has been extracted
(python scripts/report_patterns_extract.py): data/ and var/ are not in git."""
import json
from pathlib import Path

import pytest

from app.core.config import BASE_DIR, get_settings
from app.services import knowledge_base, structured_package
from app.services import report_cases as rc
from app.services import report_redact as rr


# ------------------------------------------------------------------ synthetic cases
def _record(no, question, blocks):
    return {"no": no, "family": "business_loan", "loan_type": "Business Loan", "split": "build",
            "question": {"text": question, "fields": rc.fields(question)}, "blocks": blocks}


def _para(t):
    return {"kind": "para", "text": t}


@pytest.fixture
def cases():
    q1 = ("Loan Type: Business Loan\nLoan Amount: 30,00,000\nLocation: Kalpa Nagar, Wadgaonsheri\n"
          "Business Name: Zentrix Fabrication Works Pvt. Ltd.\nCIBIL: 780")
    q2 = "Loan Type: Personal Loan\nLocation: Pune\nCompany Name: HDFC Bank Ltd.\nNet Salary: 85,000"
    q3 = "Loan Type: Home Loan\nLocation: Ranmala\nCompany Name: Orbitline Analytics Pvt. Ltd.\nCIBIL: 760"
    r1 = _record(1, q1, [
        _para("Arjun, ₹30 lakh is worth pursuing for Zentrix Fabrication Works Pvt. Ltd. in Wadgaonsheri."),
        {"kind": "heading", "text": "1. Financial eligibility"},
        {"kind": "table", "header": ["Monthly assessed income", "FOIR at ₹68,259 EMI"],
         "cells": ["₹1,00,000", "68.3%", "₹1,25,000", "54.6%"]},
        _para("At an assumed minimum DSCR of 1.25 and 60% FOIR, Zentrix needs ₹1.14 lakh a month."),
        {"kind": "table", "header": ["Bank / NBFC", "Contact person", "Mobile number"],
         "cells": ["HDFC Bank", "Arvind Kelkar", "9000000001"]},
        _para("Start with Tejas Varkhede at Tata Capital; Pooja Nirgude — 9000000002 handles LAP."),
        _para("Source: Sheet1, rows 1101, 1102 and 1103 of 07-Sample-RM-list-2026..xlsx; "
              "see hdfc.com and https://www.icicibank.com/lap."),
        _para("For example, a 1.70% gross payout on ₹30 lakh would equal ₹51,000. The rate is 9.5% p.a."),
        _para("Your Code Book records Kotak SME: ZZQ00000001 / X000001, and UM HL code 600001."),
        _para("The branch office telephone is 0201-5550123; email rm.desk@example.co.in."),
        _para("A hotel in Wadgaonsheri needs an NA order. Contact Sunita Bhalerao when ready."),
    ])
    r2 = _record(2, q2, [_para("Arjun, the HDFC Bank Ltd. employee qualifies at 50% FOIR."),
                         _para("Ask HDFC Bank for a written quote.")])
    r3 = _record(3, q3, [_para("Arjun, Orbitline staff are salaried; Orbitline is unlisted."),
                         _para("Likewise, the property in Ranmala needs a title search.")])
    return [r1, r2, r3]


@pytest.fixture
def redacted(cases):
    deny = rr.build_denylist(cases, known_people=["Sunita Bhalerao", "Someone Elsewhere"])
    red = rr.Redactor(deny)
    return deny, [red.record(r) for r in cases]


def _all_text(records):
    return "\n".join(t for r in records for t in rc.text_of(r))


def test_no_identifier_survives(redacted):
    deny, recs = redacted
    for r in recs:
        for t in rc.text_of(r):
            assert rr.leaks(t, deny) == [], t
    text = _all_text(recs)
    for gone in ("9000000001", "9000000002", "Arvind", "Kelkar", "Tejas Varkhede", "Pooja Nirgude", "Zentrix",
                 "Wadgaonsheri", "Kalpa", "Orbitline", "Arjun", "Sheet1", "1101", ".xlsx", "hdfc.com", "icicibank",
                 "1.70%", "₹51,000", "ZZQ00000001", "X000001", "600001", "0201-5550123", "rm.desk", "Ranmala",
                 "Sunita Bhalerao"):
        assert gone not in text, gone


def test_slots_say_what_was_removed(redacted):
    _, recs = redacted
    text = _all_text(recs)
    for slot in ("[PARTNER]", "[BUSINESS]", "[PLACE]", "[PERSON]", "[PHONE]", "[SOURCE_REF]", "[WEB]", "[PAYOUT]",
                 "[UM_CODE]", "[EMAIL]", "[EMPLOYER]"):
        assert slot in text, slot


def test_figures_lenders_and_ordinary_words_stay(redacted):
    _, recs = redacted
    text = _all_text(recs)
    for kept in ("₹68,259", "68.3%", "₹1,25,000", "DSCR of 1.25", "60% FOIR", "₹1.14 lakh", "9.5% p.a.",
                 "Tata Capital", "HDFC Bank", "Kotak SME", "A hotel", "NA order", "50% FOIR", "Likewise,",
                 "title search", "Financial eligibility"):
        assert kept in text, kept


def test_a_contacts_table_is_dropped_whole_but_its_header_kept(redacted):
    _, recs = redacted
    tables = [b for b in recs[0]["blocks"] if b["kind"] == "table"]
    contacts = [t for t in tables if t.get("removed")]
    assert len(contacts) == 1 and contacts[0]["cells"] == [] and contacts[0]["cells_removed"] == 3
    assert contacts[0]["header"] == ["Bank / NBFC", "Contact person", "Mobile number"]
    assert [t for t in tables if not t.get("removed")][0]["cells"] == ["₹1,00,000", "68.3%", "₹1,25,000", "54.6%"]


def test_deny_list_kinds(redacted):
    deny, _ = redacted
    assert deny["partner"] == ["Arjun"]                                # opens 3 answers; "Likewise" does not count
    assert "Orbitline" in deny["employer"] and "Zentrix" in deny["business"]
    assert not any("HDFC" in e for e in deny["employer"])            # a lender as employer stays a lender
    assert "Wadgaonsheri" in deny["place"] and "Kalpa" in deny["place"]
    assert "Sunita Bhalerao" in deny["person"] and "Someone Elsewhere" not in deny["person"]


def test_leaks_reports_what_it_finds():
    deny = {"partner": [], "person": ["Arvind Kelkar"], "business": [], "employer": [], "place": []}
    assert rr.leaks("call 9000000001", deny) == ["phone number"]
    assert rr.leaks("Arvind   Kelkar at HDFC", deny) == ["person name"]
    assert rr.leaks("see rows 12 and 14", deny) == ["sheet / row reference"]
    assert rr.leaks("₹30 lakh at 60% FOIR", deny) == []


# ------------------------------------------------------------------ the split (audit decisions 7 and 8)
def test_every_case_has_one_place():
    placed = [n for fam in rc.FAMILIES.values() for nos in fam.values() for n in nos] + list(rc.EXCLUDED)
    assert sorted(placed) == list(range(1, rc.TOTAL + 1))
    assert len(rc.EXCLUDED) == 14


def test_holdout_is_20_in_proportion_and_never_a_left_out_case():
    assert len(set(rc.HOLDOUT)) == 20 and not set(rc.HOLDOUT) & set(rc.EXCLUDED)
    per = {}
    for n in rc.HOLDOUT:
        per[rc.family_of(n)[0]] = per.get(rc.family_of(n)[0], 0) + 1
    assert per == {"business_loan": 5, "education_domestic": 2, "education_abroad": 2, "lap": 3, "personal_loan": 2,
                   "home_loan": 2, "vehicle": 3, "working_capital": 1}
    assert rc.split_of(71) == rc.LEFT_OUT and rc.split_of(6) == rc.HELD_OUT and rc.split_of(1) == rc.BUILD
    assert rc.family_of(70) == ("lap", "LRD") and rc.family_of(71) is None
    recs = [{"no": n, "split": rc.split_of(n)} for n in range(1, 108)]
    assert len(rc.build_cases(recs)) == 73


def test_question_fields():
    assert rc.fields("-Loan Type: Business Loan\n* Course: MSc DS\nCalculate eligibility and suggest bank") == [
        ["Loan Type", "Business Loan"], ["Course", "MSc DS"]]


# ------------------------------------------------------------------ out of reach
def _inside(path: Path, root) -> bool:
    if not root:
        return False
    try:
        path.resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def test_the_private_store_and_pdf_are_outside_every_reader():
    s = get_settings()
    readers = [s.kb_dir, knowledge_base.kb_root(), structured_package.package_dir(), s.upload_dir, s.doc_chat_dir]
    for private in (rc.STORE, rc.SOURCE_PDF):
        for root in readers:
            assert not _inside(private, root), (private, root)


def test_the_private_store_and_pdf_are_git_ignored():
    ignored = (BASE_DIR / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "var/" in ignored and "data/" in ignored
    assert _inside(rc.STORE, BASE_DIR / "var") and _inside(rc.SOURCE_PDF, BASE_DIR / "data")


# ------------------------------------------------------------------ the owner's real cases (local only)
@pytest.fixture(scope="module")
def real():
    if not (rc.REDACTED.is_file() and rc.DENY.is_file()):
        pytest.skip("example cases not extracted here (python scripts/report_patterns_extract.py)")
    recs = [json.loads(line) for line in rc.REDACTED.read_text(encoding="utf-8").splitlines() if line.strip()]
    return recs, json.loads(rc.DENY.read_text(encoding="utf-8"))


def test_real_cases_are_all_there_with_their_split(real):
    recs, _ = real
    assert sorted(r["no"] for r in recs) == list(range(1, rc.TOTAL + 1))
    for r in recs:
        assert r["split"] == rc.split_of(r["no"])
        assert (r["family"], r["loan_type"]) == (rc.family_of(r["no"]) or (None, None))
        assert r["blocks"], r["no"]


def test_real_cases_hold_no_identifier(real):
    recs, deny = real
    found = {}
    for r in recs:
        bad = sorted({x for t in rc.text_of(r) for x in rr.leaks(t, deny)})
        if bad:
            found[r["no"]] = bad
    assert found == {}
    assert all(not b["cells"] for r in recs for b in r["blocks"] if b.get("removed"))
