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
    assert [y.label for y in f.years] == ["FY 2024-25", "FY 2023-24"]          # the comparative column: a year before
    assert f.checks[:2] == ["FY 2024-25: Equity and liabilities add up to the printed total (₹3.80 Cr)",
                            "FY 2024-25: Assets add up to the printed total (₹3.80 Cr)"]
    assert "FY 2023-24: Assets add up to the printed total (₹3.25 Cr)" in f.checks
    bad = {**READING, "items": {**READING["items"], "cash": ("33.00", "20.00")}}      # a figure the file does not print
    f = fx.read(TEXT, bad)
    assert "cash" not in f.cur and any("33.00 was not found in the document" in u for u in f.unverified)
    assert any("FY 2024-25: Assets read add up to ₹3.50 Cr, not the printed total" in c for c in f.checks)


def test_periods():
    assert fx._period("31-Mar-25") == (202503, "FY 2024-25")
    assert fx._period("31/03/2024") == (202403, "FY 2023-24")
    assert fx._period("Balance sheet as on March 31, 2023") == (202303, "FY 2022-23")
    assert fx._period("31st December 2025") == (202512, "Year to Dec 2025")
    assert fx._period("") is None and fx._period("as at the year end") is None


def test_ratios():
    body = _analysis().section()[1]
    assert "| Current ratio | 1.95 | Current assets ₹2.50 Cr ÷ current liabilities ₹1.28 Cr |" in body
    assert "| Quick ratio | 1.25 |" in body and "| Debt to equity | 0.45 |" in body and "| TOL / TNW | 0.90 |" in body
    assert "| Interest coverage | 7.25 | EBITDA ₹87.00 lakh ÷ interest ₹12.00 lakh |" in body
    assert "| PBT margin | 7.50% |" in body and "| Revenue growth | 25.00% |" in body
    assert "| Return on equity | 25.35% | Profit after tax ÷ average net worth ₹1.77 Cr | on closing net worth 22.50% |" in body
    assert "| Net worth (share capital + reserves) | ₹2.00 Cr | ₹2,00,00,000 |" in body
    assert "| Reserves and surplus / other equity | 1,90.00 | ₹1.90 Cr | ₹1.45 Cr |" in body


def test_loan_eligibility_dscr_method_on_the_average_of_the_years():
    body = _analysis().section()[1]
    # FY25: PAT 45 + depreciation 15 + interest 12 = 72 lakh; FY24: 30 + 14 + 11 = 55 lakh; average 63.5 lakh;
    # / 1.25 = 50.8 lakh; less the latest interest 12 = 38.8 lakh a year
    assert "| Cash available for debt service, FY 2024-25 (PAT + depreciation + interest) | ₹72.00 lakh |" in body
    assert "| Cash available for debt service, FY 2023-24 (PAT + depreciation + interest) | ₹55.00 lakh |" in body
    assert "| Average of the 2 years | ₹63.50 lakh |" in body
    assert "| Yearly room for new EMIs | ₹38.80 lakh |" in body and "| Maximum monthly EMI | ₹3.23 lakh |" in body
    loan = emi_to_principal(38.8e5 / 12, 14, 5)
    assert f"| Indicative loan at 14% p.a. over 5 years | **₹{loan / 1e7:,.2f} Cr** |" in body
    assert "Rate: 14% p.a. — a placeholder; use the lender's rate" in body
    assert "average cash accrual of 2 years (FY 2023-24, FY 2024-25)" in body
    assert "| Figure | FY 2023-24 | FY 2024-25 |" in body                            # the trend table
    assert "| Profit after tax | ₹30.00 lakh | ₹45.00 lakh |" in body and "| Current ratio | 1.92 | 1.95 |" in body    # FY24: 205.5 / 107


def test_the_question_sets_rate_tenure_dscr_and_amount():
    body = _analysis("loan eligibility at 11% for 7 years, DSCR 1.5, loan of 1.2 crore").section()[1]
    assert "Debt service allowed at DSCR 1.5" in body and "Indicative loan at 11% p.a. over 7 years" in body
    assert "Rate (as asked): 11% p.a." in body and "a placeholder" not in body.split("#### ASSUMPTIONS")[1].split("\n")[1]
    assert "| EMI on the ₹1.20 Cr asked (11% p.a., 7 years) |" in body and "| DSCR with the ₹1.20 Cr loan |" in body


FIRM = """M/S SHREE RAM TRADERS (Partnership firm)   Balance Sheet as at 31-Mar-25   (Rs in lakhs)
Liabilities  31-Mar-25  31-Mar-24      Assets  31-Mar-25  31-Mar-24
Partners' Capital Account  120.00  100.00     Fixed Assets  60.00
Unsecured Loans  30.00     Closing Stock  80.00   Sundry Debtors  70.00
Bank CC Account  50.00     Cash and Bank Balances  30.00
Sundry Creditors  40.00     TOTAL  240.00
Trading and Profit & Loss Account for the year ended 31-Mar-25
Sales  500.00  420.00   Purchases  400.00   Interest on loans  6.00  5.00   Depreciation  4.00  4.00
Partners' remuneration and interest on capital  12.00   Other expenses  28.00   Total  450.00
Net Profit transferred to partners' capital  50.00  40.00
"""
FIRM_READING = {"company": "SHREE RAM TRADERS", "entity_type": "partnership", "period_end": "31-Mar-25",
                "previous_period_end": "31-Mar-24", "unit": "Rs in lakhs", "items": {
    "capital_account": ("120.00", "100.00", None), "long_term_borrowings": ("30.00", None, None),
    "short_term_borrowings": ("50.00", None, None), "trade_payables": ("40.00", None, None),
    "total_liabilities": ("240.00", None, None), "fixed_assets": ("60.00", None, None),
    "inventories": ("80.00", None, None), "trade_receivables": ("70.00", None, None), "cash": ("30.00", None, None),
    "total_assets": ("240.00", None, None), "revenue": ("500.00", "420.00", None), "purchases": ("400.00", None, None),
    "finance_costs": ("6.00", "5.00", None), "depreciation": ("4.00", "4.00", None),
    "partners_remuneration": ("12.00", None, None), "other_expenses": ("28.00", None, None),
    "total_expenses": ("450.00", None, None), "profit_before_tax": ("50.00", "40.00", None),
    "profit_after_tax": ("50.00", "40.00", None)}}


def test_a_partnership_firm():
    f = fx.analyse(fx.read(FIRM, FIRM_READING), Q)
    body = f.section()[1]
    assert f.entity == "partnership firm" and "SHREE RAM TRADERS · partnership firm · FY 2023-24 to FY 2024-25" in body
    assert "| Net worth (capital account + reserves) | ₹1.20 Cr | ₹1,20,00,000 |" in body
    assert "| Debt to equity | 0.67 | Borrowings ₹80.00 lakh ÷ net worth ₹1.20 Cr |" in body
    assert "FY 2024-25: Equity and liabilities add up to the printed total (₹2.40 Cr)" in body
    # cash accrual: FY25 50 + 4 + 6 = 60 lakh, FY24 40 + 4 + 5 = 49 lakh; average 54.5 lakh; / 1.25 - 6 = 37.6 lakh
    assert "| Average of the 2 years | ₹54.50 lakh |" in body and "| Yearly room for new EMIs | ₹37.60 lakh |" in body
    assert "Partners' remuneration and interest on capital (₹12.00 lakh in FY 2024-25) are not added back" in body


TEXT_FY24 = """ABC TRADERS PRIVATE LIMITED  Balance Sheet as at 31-Mar-24 (Rs in lakhs)   31-Mar-24  31-Mar-23
Share capital 10.00 10.00  Reserves and surplus 145.00 115.00  Total 325.50 280.00
Statement of Profit and Loss  Revenue from operations 641.00 500.00  Finance costs 11.00 10.00
Depreciation 14.00 13.00  Current liabilities  Current assets  Profit before tax 38.00 26.00
Profit for the year 30.00 20.00
"""
READING_FY24 = {"company": "ABC TRADERS PRIVATE LIMITED", "period_end": "31-Mar-24", "previous_period_end": "31-Mar-23",
                "unit": "Rs in lakhs", "items": {
    "share_capital": ("10.00", "10.00"), "reserves": ("145.00", "115.00"), "total_assets": ("325.50", "280.00"),
    "revenue": ("641.00", "500.00"), "finance_costs": ("11.00", "10.00"), "depreciation": ("14.00", "13.00"),
    "profit_before_tax": ("38.00", "26.00"), "profit_after_tax": ("30.00", "20.00")}}


def test_three_years_from_two_documents(monkeypatch):
    monkeypatch.setattr(fx, "_model_read", lambda text: READING if "31-Mar-25" in text else READING_FY24)
    f = fx.from_attachments(Q, [("fy25.pdf", TEXT), ("fy24.pdf", TEXT_FY24)], focus=True)
    assert [y.label for y in f.years] == ["FY 2024-25", "FY 2023-24", "FY 2022-23"] and f.sources == ["fy25.pdf", "fy24.pdf"]
    body = f.section()[1]
    assert "| Figure | FY 2022-23 | FY 2023-24 | FY 2024-25 |" in body and "2 documents" in body
    # FY24 is the second file's own year: its revenue (641, restated) wins over the first file's comparative (640)
    assert "| Revenue from operations | ₹5.00 Cr | ₹6.41 Cr | ₹8.00 Cr |" in body
    # cash accrual 72 (FY25), 30 + 14 + 11 = 55 (FY24), 20 + 13 + 10 = 43 (FY23): average 56.67 lakh
    assert "| Average of the 3 years | ₹56.67 lakh |" in body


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
