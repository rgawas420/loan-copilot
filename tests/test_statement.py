"""Bank statement analysis from an upload: both text layouts parse, direction comes from the running balance,
ABB / BTO / bounces / EMI are computed by the app, and anything that does not reconcile is reported."""
import app.rag.calc_question as cq
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.rag import statement

# A PDF-style statement: date, narration, (ref), amount, balance. Debit and credit share the amount column.
PDF = """HDFC BANK LTD   Statement of account
Account No : XXXXXXXX1234
Opening Balance 50,000.00
01/04/26 NEFT CR-ABC TRADERS-INV 101            1,00,000.00   1,50,000.00
05/04/26 NACH-HDFC BANK LTD EMI 4455              25,000.00   1,25,000.00
10/04/26 CHQ DEP 000123 XYZ STORES                 40,000.00   1,65,000.00
12/04/26 I/W CHQ RET 000123 FUNDS INSUFFICIENT     40,000.00   1,25,000.00
12/04/26 CHQ RETURN CHARGES                           590.00   1,24,410.00
20/04/26 BY CASH DEPOSIT                           20,000.00   1,44,410.00
28/04/26 RTGS TO SUPPLIER PQR                      60,000.00     84,410.00
02/05/26 NEFT CR-ABC TRADERS-INV 102              80,000.00   1,64,410.00
05/05/26 NACH-HDFC BANK LTD EMI 4455              25,000.00   1,39,410.00
15/05/26 LOAN DISB BAJAJ FINANCE                 2,00,000.00   3,39,410.00
20/05/26 UPI-RENT PAYMENT                         30,000.00   3,09,410.00
30/05/26 NEFT CR-LMN ENTERPRISES                  50,000.00   3,59,410.00
"""

ROWS = "\n".join([
    "Date: 01/06/2026 | Narration: NEFT CR ABC | Withdrawal Amt.: | Deposit Amt.: 10,000.00 | Closing Balance: 20,000.00",
    *[f"Date: {d:02d}/06/2026 | Narration: UPI-{d} | Withdrawal Amt.: 1,000.00 | Deposit Amt.: | Closing Balance: {20000 - 1000 * i:,.2f}"
      for i, d in enumerate(range(2, 12), 1)],
])


def test_pdf_lines_parse_and_direction_comes_from_the_balance():
    txns, unreconciled = statement.parse(PDF)
    assert len(txns) == 12 and unreconciled == 0
    assert [t.direction for t in txns[:4]] == ["C", "D", "C", "D"]
    assert txns[0].amount == 100000 and txns[0].balance == 150000


def test_the_analysis():
    a = statement.analyse(PDF)
    s = dict(a.summary)
    assert s["Months"] == "2" and s["Total credits"] == "₹4,90,000" and s["Bounces / returns"] == "1"
    assert s["EMI / NACH debits per month (average)"] == "₹25,000"
    assert s["Cash deposits"].startswith("₹20,000")
    assert len(a.bounces) == 1 and "FUNDS INSUFFICIENT" in a.bounces[0]          # the charge line is not a bounce
    bto = a.results[1]
    assert bto.value == round((490000 - 200000) / 2 * 12)                        # the loan disbursal is excluded
    abb = a.results[0]
    # April samples: 5th 1,25,000; 10th 1,65,000; 15th 1,24,410; 20th 1,44,410; 25th 1,44,410; 30th 84,410
    # = 7,87,640 / 6 = 1,31,273.3
    assert "| ABB 2026-04 | ₹1,31,273 |" in abb.table()
    assert any("only 2 month(s)" in w for w in a.warnings)
    title, body = a.section()
    assert title.startswith("STATEMENT ANALYSIS") and "| 2026-04 |" in body and "Bounces / returns found" in body


def test_labelled_rows_parse():
    txns, unreconciled = statement.parse(ROWS)
    assert len(txns) == 11 and unreconciled == 0
    assert txns[0].direction == "C" and all(t.direction == "D" for t in txns[1:])


def test_lines_that_do_not_reconcile_are_reported():
    broken = PDF.replace("1,25,000.00\n10/04", "1,26,000.00\n10/04")              # a misread balance
    a = statement.analyse(broken)
    assert a.unreconciled >= 1 and any("do not match the running balance" in w for w in a.warnings)


def test_debit_balance_and_cr_amounts_are_not_crores():
    assert statement._amount("500.00 Dr") == -500.0 and statement._amount("1,25,000.50 Cr") == 125000.5


def test_not_a_statement():
    assert statement.analyse("Agreement for sale between A and B dated 01/04/2026 for 50,00,000.00") is None
    assert statement.from_attachments("what is HDFC ROI", [("s.pdf", PDF)], focus=False) is None
    assert statement.from_attachments("analyse this bank statement", [("s.pdf", PDF)], focus=False)
    assert statement.from_attachments("analyse this", [("s.png", PDF, "", "image")], focus=True) is None


def test_chat_gets_the_analysis_for_an_uploaded_statement(monkeypatch):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(cq, "compute", lambda q, use_llm=True: None)
    prep = chat.Prepared("kb", "analyse this bank statement: ABB and bounces", {}, {}, None, [], [("stmt.pdf", PDF)],
                         "", use_llm=False)
    text = prep.messages[0].content + prep.messages[1].content
    assert prep.statement and "STATEMENT ANALYSIS" in text and "has already analysed it" in text
    app = [s for s in prep.finish("ABB is ₹1,31,272.")["sources"] if s.get("app")]
    assert app and app[0]["label"] == "Estimated" and app[0]["title"].startswith("Statement analysed")
    assert prep.trace("x", prep.finish("x"), None, {})["statement"]["transactions"] == 12
