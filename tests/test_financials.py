"""Company financial statements from an upload: the model's reading is checked against the document (figures it
does not print are dropped; the balance sheet must add up), and the ratios and the indicative loan eligibility
are computed by the app; questions about any upload never get the knowledge-base "not found" sentence."""
import app.rag.calc_question as cq
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.rag import financials as fx
from app.rag.eligibility import emi_to_principal

# An OCR'd audited statement, amounts in lakhs: columns out of order, "1,90.00" and "3.80.00" as printed.
TEXT = """INDEPENDENT AUDITORS' REPORT  ABC TRADERS PRIVATE LIMITED
Balance Sheet as at 31-Mar-25   (Rs in lakhs)
EQUITY AND LIABILITIES   31-Mar-25  31-Mar-24
Shareholders' funds (a) Share capital  10.00  10.00
(b) Reserves and surplus  1,90.00  145.00
Non-current liabilities (a) Long-term borrowings  50.00  62.00
(b) Deferred tax liabilities (Net)  2.00  1.50
Current liabilities (a) Short-term borrowings  40.00  35.00
(b) Trade payables  60.00  48.00   (c) Other current liabilities  20.00  18.00
(d) Short-term provisions  8.00  6.00
TOTAL  3.80.00  325.50
ASSETS  Non-current assets (a) Property, Plant and Equipment  120.00  110.00
(b) Non-current investments  10.00  10.00
Current assets (a) Inventories  90.00  80.00  (b) Trade receivables  70.00  60.00
(c) Cash and cash equivalents  30.00  20.00  (d) Short-term loans and advances  25.00  25.50
(e) Other current assets  35.00  20.00
TOTAL  380.00  325.50
Statement of Profit and Loss for the year ended 31-Mar-25
I. Revenue from operations  800.00  640.00
II. Other income  10.00  8.00
III. Total Income  810.00  648.00
Purchases  600.00  480.00   Change in inventories  (10.00)  (5.00)
Employee benefits expense  60.00  50.00   Finance costs  12.00  11.00
Depreciation and amortization expense  15.00  14.00   Other expenses  73.00  60.00
Total expenses  750.00  610.00
Profit before tax  60.00  38.00   Tax expense  15.00  8.00
Profit for the period  45.00  30.00
"""

READING = {"company": "ABC TRADERS PRIVATE LIMITED", "period_end": "31-Mar-25", "unit": "Rs in lakhs", "items": {
    "share_capital": ("10.00", "10.00"), "reserves": ("1,90.00", "145.00"), "long_term_borrowings": ("50.00", "62.00"),
    "deferred_tax_liability": ("2.00", "1.50"), "short_term_borrowings": ("40.00", "35.00"),
    "trade_payables": ("60.00", "48.00"), "other_current_liabilities": ("20.00", "18.00"),
    "short_term_provisions": ("8.00", "6.00"), "total_liabilities": ("3.80.00", "325.50"),
    "fixed_assets": ("120.00", "110.00"), "non_current_investments": ("10.00", "10.00"),
    "inventories": ("90.00", "80.00"), "trade_receivables": ("70.00", "60.00"), "cash": ("30.00", "20.00"),
    "short_term_loans_advances": ("25.00", "25.50"), "other_current_assets": ("35.00", "20.00"),
    "total_assets": ("380.00", "325.50"), "revenue": ("800.00", "640.00"), "other_income": ("10.00", "8.00"),
    "total_income": ("810.00", "648.00"), "purchases": ("600.00", "480.00"), "change_in_inventory": ("(10.00)", "(5.00)"),
    "employee_expenses": ("60.00", "50.00"), "finance_costs": ("12.00", "11.00"), "depreciation": ("15.00", "14.00"),
    "other_expenses": ("73.00", "60.00"), "total_expenses": ("750.00", "610.00"),
    "profit_before_tax": ("60.00", "38.00"), "tax": ("15.00", "8.00"), "profit_after_tax": ("45.00", "30.00")}}

Q = "Read the attached financials and calculate EMI eligibility, loan eligibility and all financial ratios"


def _analysis(question=Q, reading=READING, text=TEXT):
    return fx.analyse(fx.read(text, reading), question)


def test_amounts_as_printed():
    assert fx._num("6,32,31,086.49") == 63231086.49 and fx._num("1.34,14.964.13") == 13414964.13
    assert fx._num("(1,93,28,217.24)") == -19328217.24 and fx._num("3.80.00") == 380.0
    assert fx._num("6,05,35,899") == 60535899 and fx._num(None) is None


def test_looks_like_financials_and_unit():
    assert fx.looks_like(TEXT) and not fx.looks_like("Agreement for sale of flat no. 4, total 50,00,000.00")
    assert fx._unit(TEXT, "Rs in lakhs") == (1e5, "in lakh")
    assert fx._unit("Balance sheet (in hundred)", "in crores") == (1e2, "in hundred")   # only what is printed


def test_reading_is_checked_against_the_document():
    f = fx.read(TEXT, READING)
    assert f.cur["reserves"] == 190e5 and f.cur["change_in_inventory"] == -10e5 and f.prev["reserves"] == 145e5
    assert f.checks[:2] == ["Equity and liabilities add up to the printed total (₹3.80 Cr)",
                            "Assets add up to the printed total (₹3.80 Cr)"]
    bad = {**READING, "items": {**READING["items"], "cash": ("33.00", "20.00")}}      # a figure the file does not print
    f = fx.read(TEXT, bad)
    assert "cash" not in f.cur and any("33.00 was not found in the document" in u for u in f.unverified)
    assert any("Assets read add up to ₹3.50 Cr, not the printed total" in c for c in f.checks)


def test_ratios():
    body = _analysis().section()[1]
    assert "| Current ratio | 1.95 | Current assets ₹2.50 Cr ÷ current liabilities ₹1.28 Cr |" in body
    assert "| Quick ratio | 1.25 |" in body and "| Debt to equity | 0.45 |" in body and "| TOL / TNW | 0.90 |" in body
    assert "| Interest coverage | 7.25 | EBITDA ₹87.00 lakh ÷ interest ₹12.00 lakh |" in body
    assert "| PBT margin | 7.50% |" in body and "| Revenue growth | 25.00% |" in body
    assert "| Return on equity | 25.35% | Profit after tax ÷ average net worth ₹1.77 Cr | on closing net worth 22.50% |" in body
    assert "| Net worth (share capital + reserves) | ₹2.00 Cr | ₹2,00,00,000 |" in body
    assert "| Reserves and surplus / other equity | 1,90.00 | ₹1.90 Cr | ₹1.45 Cr |" in body


def test_loan_eligibility_dscr_method():
    body = _analysis().section()[1]
    # (PAT 45 + depreciation 15 + interest 12) lakh = 72 lakh; / 1.25 = 57.6 lakh; less interest 12 = 45.6 lakh a year
    assert "| Cash available for debt service (PAT + depreciation + interest) | ₹72.00 lakh |" in body
    assert "| Yearly room for new EMIs | ₹45.60 lakh |" in body and "| Maximum monthly EMI | ₹3.80 lakh |" in body
    loan = emi_to_principal(3.8e5, 14, 5)
    assert f"| Indicative loan at 14% p.a. over 5 years | **₹{loan / 1e7:,.2f} Cr** |" in body
    assert "Rate: 14% p.a. — a placeholder; use the lender's rate" in body


def test_the_question_sets_rate_tenure_dscr_and_amount():
    body = _analysis("loan eligibility at 11% for 7 years, DSCR 1.5, loan of 1.2 crore").section()[1]
    assert "Debt service allowed at DSCR 1.5" in body and "Indicative loan at 11% p.a. over 7 years" in body
    assert "Rate (as asked): 11% p.a." in body and "a placeholder" not in body.split("#### ASSUMPTIONS")[1].split("\n")[1]
    assert "| EMI on the ₹1.20 Cr asked (11% p.a., 7 years) |" in body and "| DSCR with the ₹1.20 Cr loan |" in body


def test_not_read_without_a_model_or_a_matching_question(monkeypatch):
    monkeypatch.setattr(fx, "_model_read", lambda text: READING)
    assert fx.from_attachments(Q, [("fs.pdf", TEXT)], focus=True, use_llm=False) is None
    assert fx.from_attachments("what is the HDFC ROI", [("fs.pdf", TEXT)], focus=False) is None
    assert fx.from_attachments(Q, [("note.pdf", "a short note about the customer")], focus=True) is None
    assert fx.from_attachments(Q, [("fs.pdf", TEXT)], focus=True).company == "ABC TRADERS PRIVATE LIMITED"


def _prepared(monkeypatch, question, attachments):
    monkeypatch.setattr(fx, "_model_read", lambda text: READING)
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(cq, "compute", lambda q, use_llm=True: None)
    return chat.Prepared("kb", question, {}, {}, None, [], attachments, "", use_llm=True)


def test_chat_presents_the_app_analysis(monkeypatch):
    prep = _prepared(monkeypatch, Q, [("fs.pdf", TEXT)])
    text = prep.messages[0].content + prep.messages[1].content
    assert prep.financials and "FINANCIAL ANALYSIS" in text and "#### RATIO TABLE" in text
    assert "Loan eligibility & financial ratio analysis" in text and "precedence over rule 5" in text
    post = prep.finish("Current ratio 1.95; EBITDA ₹87.00 lakh; net worth ₹2.00 Cr.")
    assert post["unsupported_figures"] == [] and not post["not_found"]
    assert any(s.get("title") == "Financials analysed by the app" for s in post["sources"])
    assert prep.trace("x", prep.finish("x"), None, {})["financials"]["company"] == "ABC TRADERS PRIVATE LIMITED"


def test_a_question_about_any_upload_never_gets_the_kb_not_found_sentence(monkeypatch):
    prep = _prepared(monkeypatch, "summarize the attached file", [("letter.pdf", "Dear Sir, please find the quote.")])
    assert prep.financials is None and prep.focus
    assert "knowledge-base \"not found\" sentence" in prep.messages[0].content
    assert "Loan eligibility & financial ratio analysis" not in prep.messages[0].content
