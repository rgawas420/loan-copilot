"""Cross-document checks: the same figure in two kinds of document compared by the app, both sources kept, the
difference computed, never a verdict of fraud. Every expected figure is worked out by hand below."""
import itertools

from app.rag import cross_check as cc
from app.rag.doc_calc import Fact

_ids = itertools.count(1)


def F(key, value, period="", source="doc.pdf", status="computed", unit="₹", label=None):
    return Fact(f"F{next(_ids)}", key, label or key, value, unit, period, source, status, "x")


BOOKS = F("fin.revenue", 1_20_00_000, "FY 2024-25", "fin.pdf", "read and checked")
GST_FULL = F("gst.turnover:FY 2024-25", 1_23_00_000, "FY 2024-25", "GST returns (3b.pdf)", "computed from the returns")
GST_PART = F("gst.turnover:FY 2025-26", 40_00_000, "FY 2025-26", "GST returns (3b.pdf)",
             "inferred (part-year: 4 of 12 months; months with no return are not counted)",
             label="GST total outward supplies (3.1a + b + c + e), FY 2025-26, 4 of 12 months — PART-YEAR, not an annual figure")
ITR_TO = F("itr.turnover:AY 2025-26 (FY 2024-25)", 1_00_00_000, "AY 2025-26 (FY 2024-25)", "itr.pdf · Page 2")
CREDITS = F("statement.credits_by_month", {"2025-01": 12_00_000, "2025-02": 11_00_000, "2025-03": 13_00_000},
            source="bank.pdf: bank statement analysis")
NONBIZ = F("statement.non_business_by_month", {"2025-01": 2_00_000, "2025-02": 1_00_000, "2025-03": 1_00_000},
           source="bank.pdf: bank statement analysis", status="inferred (classification)")
GST_MONTHS = F("gst.turnover_by_month", {"2025-01": 9_00_000, "2025-02": 10_00_000, "2025-03": 11_00_000},
               source="GST returns (3b.pdf)")


def _block(c, name):
    return next(body for title, body in c.blocks if title.startswith(name))


def test_fewer_than_two_kinds_of_document_compare_nothing():
    assert cc.compare([BOOKS, F("fin.pbt", 1, "FY 2024-25")]) is None
    assert cc.kinds([BOOKS, GST_FULL, CREDITS]) == ["bank statement", "financial statements", "GST returns"]


def test_turnover_by_year_across_books_gst_and_itr():
    c = cc.compare([BOOKS, GST_FULL, GST_PART, ITR_TO])
    t = _block(c, "TURNOVER BY FINANCIAL YEAR")
    # GST 1,23,00,000 − books 1,20,00,000 = 3,00,000, +2.5%: within 5%
    assert "| FY 2024-25 | ₹1.20 Cr (Books (revenue from operations); fin.pdf) | ₹1.23 Cr (GST (total outward supplies); " \
           "GST returns (3b.pdf)) | ₹3.00 lakh | +2.5% | consistent |" in t
    # ITR 1,00,00,000 − 1,20,00,000 = −20,00,000, −16.7%
    assert "| -₹20.00 lakh | -16.7% | differs: explain |" in t
    assert any("ITR turnover ₹1.00 Cr against Books ₹1.20 Cr (-16.7%)" in x for x in c.concerns)
    assert any("FY 2025-26: the GST returns cover part of the year (4 of 12 months)" in g for g in c.gaps)


def test_bank_credits_against_gst_for_the_same_months():
    c = cc.compare([CREDITS, NONBIZ, GST_MONTHS])
    t = _block(c, "BANK BUSINESS CREDITS AGAINST GST TURNOVER, SAME MONTHS")
    # business credits: 10,00,000, 10,00,000, 12,00,000 = 32,00,000 against GST 30,00,000: 1.07×
    assert "| Jan 2025 | ₹10,00,000 | ₹9,00,000 | 1.11× |" in t
    assert "| Total (3 months) | ₹32,00,000 | ₹30,00,000 | 1.07× |" in t
    assert "include the GST charged" in t
    assert c.agreements == ["Bank business credits are 1.07× the declared turnover over the same 3 months"]


def test_without_common_months_the_comparison_is_labelled_indicative():
    c = cc.compare([CREDITS, NONBIZ, BOOKS])
    t = _block(c, "BANK BUSINESS CREDITS AGAINST DECLARED TURNOVER (DIFFERENT PERIODS: INDICATIVE)")
    # 32,00,000 ÷ 3 = 10,66,667 a month; books 1,20,00,000 ÷ 12 = 10,00,000
    assert "| Bank business credits | ₹10,66,667 | 3 month(s), Jan 2025 to Mar 2025" in t
    assert "| Turnover, books FY 2024-25 | ₹10,00,000 |" in t and "shows scale only" in t


def test_bank_credits_far_below_turnover_is_a_point_to_explain():
    low = F("statement.credits_by_month", {"2025-01": 5_00_000}, source="bank.pdf")
    c = cc.compare([low, BOOKS])
    assert c.concerns[0].startswith("Bank business credits are 0.50× the declared turnover")
    assert "cash or another account" in c.concerns[0]


def test_itr_business_income_against_book_profit():
    pbt = F("fin.pbt", 10_00_000, "FY 2024-25", "fin.pdf")
    ok = cc.compare([pbt, F("itr.business:AY 2025-26 (FY 2024-25)", 9_50_000, "AY 2025-26 (FY 2024-25)", "itr.pdf")])
    assert "| -5.0% | consistent |" in _block(ok, "PROFIT: ITR AGAINST THE BOOKS")          # within 10%
    far = cc.compare([pbt, F("itr.business:AY 2025-26 (FY 2024-25)", 7_00_000, "AY 2025-26 (FY 2024-25)", "itr.pdf")])
    assert "| -30.0% | differs: explain |" in _block(far, "PROFIT") and "computation of income" in far.concerns[0]


def test_each_slip_against_the_month_s_salary_credit():
    slips = F("slip.net_pay_by_month", {"2026-01": 78_000, "2026-02": 78_000, "2026-03": 95_000}, source="slips.pdf")
    bank = F("statement.salary_by_month", {"2026-01": 78_000, "2026-02": 78_000, "2026-03": 90_000},
             source="bank.pdf", status="inferred (narration)")
    c = cc.compare([slips, bank])
    t = _block(c, "SALARY: SLIP AGAINST BANK CREDIT")
    assert "| Jan 2026 | ₹78,000 | ₹78,000 | ₹0 | credited as on the slip |" in t
    assert "| Mar 2026 | ₹95,000 | ₹90,000 | -₹5,000 | differs: explain |" in t
    assert c.agreements == ["Net pay on 2 slip(s) is credited to the bank as stated"]
    assert c.concerns[0].startswith("Mar 2026: net pay on the slip ₹95,000, salary credited ₹90,000")


def test_sanctioned_emis_against_bank_emis():
    hdfc = F("sanction.emi:HDFC Bank", 26_511, source="sanction.pdf")
    sbi = F("sanction.emi:SBI", 15_000, source="sbi.pdf")
    bank_hdfc = F("statement.emi:HDFC", 26_511, label="EMI: HDFC (latest instalment; 3 debit(s) on 05 Jan, 05 Feb, 05 Mar)")
    bank_bajaj = F("statement.emi:BAJAJ FIN", 12_000, label="EMI: BAJAJ FIN (latest instalment; 3 debit(s))")
    c = cc.compare([hdfc, sbi, bank_hdfc, bank_bajaj])
    t = _block(c, "EXISTING OBLIGATIONS")
    assert "| HDFC Bank | ₹26,511 | ₹26,511 (HDFC) | debited in the bank |" in t
    assert "| SBI | ₹15,000 | – | not seen in the bank statement |" in t
    assert "| BAJAJ FIN | – | ₹12,000 | no sanction letter uploaded |" in t
    # in the bank 26,511 + 12,000 = 38,511; with SBI's 15,000 not seen: 53,511
    assert "EMIs debited in the bank: ₹38,511 a month; with the sanctioned EMIs not seen in the bank: ₹53,511" in t
    assert "SBI: the sanctioned EMI ₹15,000 is not debited" in c.concerns[0]


def test_nothing_in_common_says_what_to_upload():
    c = cc.compare([F("fin.revenue", 1, "FY 2022-23"), F("slip.net_pay_by_month", {"2026-01": 1.0})])
    assert c.blocks == [] and "upload" in c.gaps[0]


def test_no_wording_of_wrongdoing():
    c = cc.compare([BOOKS, GST_FULL, ITR_TO, F("statement.credits_by_month", {"2025-01": 1_00_000})])
    text = c.section()[1].lower()
    assert not any(w in text for w in ("fraud", "suppress", "inflat", "misstat", "fake"))


def test_cross_check_questions():
    for q in ("compare bank turnover with GST and ITR", "any discrepancies between the documents?",
              "do the salary slips match the bank credits", "credit appraisal of all documents"):
        assert cc.wanted(q), q
    assert not cc.wanted("what is the processing fee")
