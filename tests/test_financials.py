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
    assert "| Interest coverage (EBITDA) | 7.25 | EBITDA ₹87.00 lakh ÷ interest ₹12.00 lakh |" in body
    assert "| Interest coverage (EBIT) | 6.00 |" in body and "| Net worth / total assets | 52.63% |" in body
    assert "| PBT margin | 7.50% |" in body and "| Revenue growth | 25.00% |" in body
    assert "| Return on equity | 25.35% | Profit after tax ÷ average net worth ₹1.77 Cr | on closing net worth 22.50% |" in body
    assert "| **Net worth (share capital + reserves)** | – | ₹2.00 Cr | ₹1.55 Cr | 52.63% of total assets |" in body
    assert "| Reserves and surplus / other equity | 1,90.00 | ₹1.90 Cr | ₹1.45 Cr |  |" in body
    assert "| Revenue from operations / sales | 800.00 | ₹8.00 Cr | ₹6.40 Cr | growth 25.00% on FY 2023-24 |" in body


def test_loan_eligibility_dscr_method_on_the_average_of_the_years():
    body = _analysis().section()[1]
    # FY25: PAT 45 + depreciation 15 + interest 12 = 72 lakh; FY24: 30 + 14 + 11 = 55 lakh; average 63.5 lakh;
    # / 1.25 = 50.8 lakh; less the latest interest 12 = 38.8 lakh a year
    assert "| Cash available for debt service, FY 2024-25 (PAT + depreciation + interest) | ₹72.00 lakh |" in body
    assert "| Cash available for debt service, FY 2023-24 (PAT + depreciation + interest) | ₹55.00 lakh |" in body
    assert "| Average of the 2 years | ₹63.50 lakh |" in body
    assert "| 1.25 | ₹50.80 lakh | ₹12.00 lakh | not known | ₹38.80 lakh | **₹3.23 lakh** |" in body
    # at DSCR 1.5: 63.5 / 1.5 = 42.33 lakh, less 12 = 30.33 lakh a year
    assert "| 1.5 | ₹42.33 lakh | ₹12.00 lakh | not known | ₹30.33 lakh | **₹2.53 lakh** |" in body
    loan, loan15 = emi_to_principal(38.8e5 / 12, 14, 5), emi_to_principal((63.5e5 / 1.5 - 12e5) / 12, 14, 5)
    assert f"| Unsecured business loan | 14% p.a. | 5 years | {fx._short(loan)} | {fx._short(loan15)} |" in body
    assert "| Loan against property | 11% p.a. | 15 years |" in body
    assert "Rates and tenures are illustrative placeholders, not lender quotations" in body
    assert "average cash accrual of 2 years (FY 2023-24, FY 2024-25)" in body
    assert "| Particular | As printed (in lakh, FY 2024-25) | FY 2024-25 | FY 2023-24 | Observation |" in body
    assert "| Profit after tax | 45.00 | ₹45.00 lakh | ₹30.00 lakh | 5.62% of revenue |" in body
    assert "existing principal repayments could reduce or remove the room" in body      # the verdict


def test_the_question_sets_rate_tenure_dscr_and_amount():
    body = _analysis("loan eligibility at 11% for 7 years, DSCR 1.5, loan of 1.2 crore").section()[1]
    dscr = body.split("#### DSCR TABLE")[1].split("####")[0]
    assert "| 1.5 | ₹42.33 lakh |" in dscr and "| 1.25 |" not in dscr                # only the DSCR asked
    assert "| As asked | 11% p.a. | 7 years |" in body and "Unsecured business loan" not in body
    assert "Rates and tenures as asked" in body and "placeholder" not in body.split("#### ASSUMPTIONS")[1].split("####")[0]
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
    assert "| **Net worth (capital account + reserves)** | – | ₹1.20 Cr |" in body
    assert "| Debt to equity | 0.67 | Borrowings ₹80.00 lakh ÷ net worth ₹1.20 Cr |" in body
    assert "FY 2024-25: Equity and liabilities add up to the printed total (₹2.40 Cr)" in body
    # cash accrual: FY25 50 + 4 + 6 = 60 lakh, FY24 40 + 4 + 5 = 49 lakh; average 54.5 lakh; / 1.25 - 6 = 37.6 lakh
    assert "| Average of the 2 years | ₹54.50 lakh |" in body
    assert "| 1.25 | ₹43.60 lakh | ₹6.00 lakh | not known | ₹37.60 lakh |" in body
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
    assert "| FY 2024-25 | FY 2023-24 | FY 2022-23 | Observation |" in body and "2 documents" in body
    # FY24 is the second file's own year: its revenue (641, restated) wins over the first file's comparative (640)
    assert ("| Revenue from operations / sales | 800.00 | ₹8.00 Cr | ₹6.41 Cr | ₹5.00 Cr | growth 24.80% on FY 2023-24 |"
            in body)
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


# An income-tax return bundle (statements in hundreds; the tax computation in rupees), as an OCR'd scan prints it.
ITR = """FORM NO.3CD  Accounting Ratios  Total turnover of the assessee  8,00,00,000  6,40,00,000
Gross profit/turnover  40,00,000  5.0  Net profit/turnover
Statement of Income  Net Profit Before Tax as per P&L a/c  4,00,000  Depreciation as per IT Act  1,40,000
Total income  5,00,000  Tax with surcharge and cess  1,30,000
Balance Sheet as at 31 March 2025  (Rs. in hundreds)   2024-25
Share capital  1,000  Reserves & Surplus  9,000  Bank OD A/c  20,000  Trade payables  10,000   Total  40,000
Property, Plant and Equipment  14,900  Stock in Trade  10,000  Sundry Debtors  10,000
Cash and cash equivalents  5,000  TDS  60  TCS  40   Total  40,000
Profit and Loss   Sales  8,00,000   Purchases  7,70,000   Bank Interest Loan  1,000   INTEREST PAID  2,000
Depreciation A/c  1,500   Net Profit for the period  5,000
"""
ITR_READING = {"company": "XYZ AGRO PRIVATE LIMITED", "period_end": "31 March 2025", "unit": "Rs. in hundreds", "items": {
    "share_capital": ("1,000",), "reserves": ("9,000",), "short_term_borrowings": ("20,000",),
    "trade_payables": ("10,000",), "total_liabilities": ("40,000",), "fixed_assets": ("14,900",),
    "inventories": ("10,000",), "trade_receivables": ("10,000",), "cash": ("5,000",),
    "other_current_assets": ("60 + 40",), "total_assets": ("40,000",), "revenue": ("8,00,000",),
    "purchases": ("7,70,000",), "finance_costs": ("1,000 + 2,000",), "depreciation": ("1,500",),
    "profit_after_tax": ("5,000",), "tax_profit": ("4,00,000",), "tax_depreciation": ("1,40,000",),
    "taxable_income": ("5,00,000",), "tax_on_income": ("1,30,000",), "audit_turnover": ("8,00,00,000",),
    "audit_gross_profit": ("40,00,000",), "audit_gross_margin": ("5.0",)}}


def test_relevant_pages_of_a_long_itr_bundle():
    forms = "".join(f"Page {i}\nFORM 3CD clause {i}: " + "particulars not applicable " * 140 + "\n" for i in range(1, 12))
    statements = ("Page 12\nBalance Sheet as at 31 March 2025 share capital reserves and surplus current liabilities "
                  "current assets\nPage 13\nProfit and loss: sales, depreciation, profit before tax\n")
    got = fx.relevant(forms + statements, limit=len(statements) + 9000)
    assert "Balance Sheet as at 31 March 2025" in got and "Profit and loss: sales" in got   # the end, not the start
    assert len(got) <= len(statements) + 9000 and got.index("Page 12") > got.index("Page 1\n")   # pages in order
    assert fx.relevant("short text") == "short text"


def test_printed_lines_are_added_by_the_app_and_each_must_be_in_the_document():
    f = fx.read(ITR, ITR_READING)
    assert f.cur["finance_costs"] == 3000 * 100 and f.cur["other_current_assets"] == 100 * 100
    bad = {**ITR_READING, "items": {**ITR_READING["items"], "finance_costs": ("1,000 + 2,500",)}}
    f = fx.read(ITR, bad)
    assert "finance_costs" not in f.cur and any("2,500 was not found" in u for u in f.unverified)


def test_tax_figures_stay_in_rupees_and_the_lower_profit_is_used():
    f = fx.analyse(fx.read(ITR, ITR_READING), Q)
    body = f.section()[1]
    assert f.cur["tax_profit"] == 400000 and f.cur["profit_after_tax"] == 500000      # rupees vs hundreds × 100
    assert "The tax computation and tax audit report print rupees" in body
    assert "| Net profit in the profit and loss | ₹5.00 lakh | ₹4.00 lakh | ₹1.00 lakh |" in body
    assert "Profit mismatch: ₹5.00 lakh in the profit and loss against ₹4.00 lakh in the tax computation" in body
    # capacity: 4.00 − tax 1.30 + depreciation 1.50 + interest 3.00 = 7.20 lakh
    assert "| Profit before tax used, FY 2024-25 (the lower of the two) | ₹4.00 lakh |" in body
    assert ("| Cash available for debt service, FY 2024-25 (profit before tax used − tax + depreciation + interest) "
            "| ₹7.20 lakh |") in body
    assert "| Interest coverage (EBIT) | 2.33 |" in body                                # (4 + 3) / 3
    assert "| Gross profit margin | 5.00% |" in body
    assert "The CA's reconciliation of the profit" in body and "Concern: the profit in the statements" in body
    assert "Assets add up to the printed total (₹40.00 lakh)" in body


def test_a_misread_gross_profit_is_not_used():
    bad = {**ITR_READING, "items": {**ITR_READING["items"], "audit_gross_margin": ("10.06",)}}
    body = fx.analyse(fx.read(ITR + " 10.06", bad), Q).section()[1]
    assert "the report prints 10.06%: the columns may have been misread" in body and "Gross profit margin" not in body


def test_a_figure_read_for_two_items_is_dropped_when_the_totals_say_so():
    twice = {**ITR_READING, "items": {**ITR_READING["items"], "short_term_loans_advances": ("5,000",)}}
    f = fx.read(ITR, twice)
    assert "short_term_loans_advances" not in f.cur and f.cur["cash"] == 5000 * 100
    assert any("is the figure read for cash" in u for u in f.unverified)
    assert any("Assets add up to the printed total" in c for c in f.checks)


def test_missing_interest_does_not_pass_as_no_interest():
    no_interest = {**ITR_READING, "items": {k: v for k, v in ITR_READING["items"].items() if k != "finance_costs"}}
    body = fx.analyse(fx.read(ITR, no_interest), Q).section()[1]
    assert "Interest on the existing borrowings was not read" in body and "room above is overstated" in body
    assert "Concern: the interest on existing borrowings could not be read" in body


def test_existing_principal_repayments_from_the_question():
    body = _analysis(Q + " with existing principal repayments of 1 lakh per month").section()[1]
    # 63.5 / 1.25 − 12 − 12 = 26.8 lakh a year
    assert "| 1.25 | ₹50.80 lakh | ₹12.00 lakh | ₹12.00 lakh | ₹26.80 lakh | **₹2.23 lakh** |" in body
    assert "ceiling before them" not in body


def test_ratios_use_the_lower_profit_until_it_is_reconciled():
    both = {**ITR_READING, "items": {**ITR_READING["items"], "profit_before_tax": ("5,000",)}}   # "net profit" as PBT too
    body = fx.analyse(fx.read(ITR, both), Q).section()[1]
    assert "| Interest coverage (EBIT) | 2.33 | (Profit used ₹4.00 lakh + interest)" in body   # (4 + 3) / 3, not (5 + 3) / 3
    assert "Ratios that use profit take the lower ₹4.00 lakh" in body
    assert "| Profit before tax | 5,000 | ₹5.00 lakh |" in body and "0.62% of revenue" in body    # the P&L line as printed
    assert "Total tax expense" not in body                                             # one profit line: no tax printed
