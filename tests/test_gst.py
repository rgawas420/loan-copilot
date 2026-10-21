"""GST documents in Document Chat: what the model reads is checked against the document, and turnover, tax, ITC,
reconciliations and the credit view are computed by the app. Every expected figure is worked out by hand below."""
from datetime import date
from types import SimpleNamespace

from app.rag import gst

GSTIN = "27ABCDE1234F1Z5"


def _e(form, period, where, **values):
    return {"form": form, "gstin": GSTIN, "legal_name": "SAI TRADERS", "period": period, "financial_year": "2024-25",
            "filing_date": "20/05/2024", "status": "Filed", "where": where, "values": values}


def _3b(period, where, taxable, zero, nil, igst, cgst, sgst, itc_avail, cash, non_gst="0.00"):
    return _e("GSTR-3B", period, where, taxable_value=taxable, zero_rated=zero, nil_exempt=nil, non_gst=non_gst,
              igst=igst, cgst=cgst, sgst=sgst, cess="0.00", itc_available=itc_avail,
              itc_net=itc_avail, tax_paid_cash=cash)


# FY 2024-25: April, May, June and August (July and September to March have no return in the documents)
APR = _3b("April 2024", "Page 1", "10,00,000.00", "0.00", "50,000.00", "60,000.00", "20,000.00", "20,000.00",
          "40,000.00 + 20,000.00 + 20,000.00", "20,000.00")
MAY = _3b("May 2024", "Page 2", "12,00,000.00", "1,00,000.00", "0.00", "72,000.00", "24,000.00", "24,000.00",
          "90,000.00", "30,000.00")
JUN = _3b("June 2024", "Page 3", "8,00,000.00", "0.00", "0.00", "48,000.00", "16,000.00", "16,000.00",
          "70,000.00", "10,000.00")
AUG = _3b("August 2024", "Page 4", "14,00,000.00", "0.00", "0.00", "84,000.00", "28,000.00", "28,000.00",
          "1,00,000.00", "40,000.00")
G1_APR = _e("GSTR-1", "April 2024", "Page 5", taxable_value="6,00,000.00 + 4,00,000.00", zero_rated="0.00")
G1_MAY = _e("GSTR-1", "May 2024", "Page 6", taxable_value="12,50,000.00", zero_rated="1,00,000.00",
            credit_notes="20,000.00")
G2B_APR = _e("GSTR-2B", "April 2024", "Page 7", itc_available="75,000.00")
ENTRIES = [APR, MAY, JUN, AUG, G1_APR, G1_MAY, G2B_APR]


def _text(entries):
    """A document that prints every figure of the entries, one page each."""
    pages = []
    for i, e in enumerate(entries, 1):
        figures = " ".join(p for v in e["values"].values() for p in v.split(" + "))
        pages.append(f"Page {i}\nForm {e['form']} GSTIN {GSTIN} Period {e['period']} Outward taxable supplies "
                     f"Integrated tax Central tax State/UT tax Input tax credit\n{figures}\n")
    return "".join(pages)


def _reading(entries, name="returns.pdf", text=None, ocr=None):
    return gst.read_text(text or _text(entries), name, ocr, read=lambda t: {"entries": [dict(e) for e in entries]})


def _analysis(entries=ENTRIES, fin=None, statements=None, readings=None):
    returns, notes = gst.combine(readings or [_reading(entries)])
    return gst.analyse(returns, notes, fin, statements)


def _block(a, name):
    return dict(a.blocks)[name]


def test_looks_like_a_gst_return():
    assert gst.looks_like(_text(ENTRIES))
    assert not gst.looks_like("Balance Sheet as at 31 March 2025 Share capital Reserves and surplus")


def test_turnover_by_month_and_year():
    a = _analysis()
    # outward = taxable + zero + nil + non-GST: Apr 10.5 L, May 13 L, Jun 8 L, Aug 14 L; total 45.5 L in 4 months
    y = a.years[0]
    assert y.fy == "FY 2024-25" and len(y.months) == 4 and not y.complete
    assert y.total == 4550000 and y.taxable == 4400000 and y.average == 1137500
    assert [gst._mlabel(m) for m in y.missing] == ["Jul 2024", "Sep 2024", "Oct 2024", "Nov 2024", "Dec 2024",
                                                   "Jan 2025", "Feb 2025", "Mar 2025"]
    year = _block(a, "YEAR TABLE")
    assert "| FY 2024-25 | 4 of 12 (part-year) |" in year and "₹45.50 lakh" in year and "₹11.38 lakh" in year
    assert "Aug 2024 ₹14.00 lakh" in year and "Jun 2024 ₹8.00 lakh" in year
    assert "₹1,36,50,000 (estimate: average of 4 months × 12)" in year                 # 11,37,500 × 12
    month = _block(a, "MONTH-WISE TABLE")
    assert "| Apr 2024 | GSTR-3B | ₹10,00,000 | ₹0 | ₹50,000 | ₹0 | – | ₹10,50,000 | ₹1,00,000 | ₹80,000 | ₹20,000 |" in month
    assert "GSTR-1 |" not in month                                                     # the 3B is the source


def test_tax_and_itc_by_year():
    tax = _block(_analysis(), "TAX TABLE")
    # IGST 60+72+48+84 = 264 k; CGST = SGST = 88 k; tax 4.4 L on taxable 44 L = 10%; net ITC 3.4 L; cash 1 L
    assert "| FY 2024-25 | 4 of 4 | ₹2.64 lakh | ₹88,000 | ₹88,000 | ₹0 | ₹4.40 lakh | 10.00% | ₹3.40 lakh | ₹1.00 lakh | 77% |" in tax


def test_gstr1_against_gstr3b():
    rec = _block(_analysis(), "GSTR-1 VS GSTR-3B")
    # April: 6 + 4 = 10 L both; May: 12.5 + 1 − 0.2 = 13.3 L against 12 + 1 = 13 L: +30,000 (+2.31%)
    assert "| Apr 2024 | ₹10,00,000 | ₹10,00,000 | ₹0 | +0.00% | matches |" in rec
    assert "| May 2024 | ₹13,30,000 | ₹13,00,000 | ₹30,000 | +2.31% | differs: explain | GSTR-1 credit notes ₹20,000 |" in rec


def test_itc_claimed_against_gstr2b():
    a = _analysis()
    itc = _block(a, "ITC: GSTR-3B VS GSTR-2B")
    assert "| Apr 2024 | ₹80,000 | GSTR-2B: ₹75,000 | ₹5,000 | +6.67% | claimed more than available: review |" in itc
    assert any("ITC claimed in the GSTR-3B is above the GSTR-2B figure in 1 period(s): Apr 2024" in c for c in a.concerns)


def test_missing_is_not_zero_and_zero_is_reported():
    no_nil = _3b("September 2024", "Page 1", "5,00,000.00", "0.00", "0.00", "30,000.00", "10,000.00", "10,000.00",
                 "1,000.00", "1,000.00")
    del no_nil["values"]["nil_exempt"]
    r = _reading([no_nil]).returns[0]
    assert r.state("nil_exempt") == "not shown" and r.state("zero_rated") == "zero" and r.get("zero_rated") == 0
    assert r.state("credit_notes") == "not applicable"                                 # a 3B has no such table
    a = _analysis([no_nil])
    assert "| Sep 2024 | GSTR-3B | ₹5,00,000 | ₹0 | not shown |" in _block(a, "MONTH-WISE TABLE")
    assert "Sep 2024: Nil / exempt (3.1c)" in _block(a, "VALUE NOTES")


def test_unreadable_taxable_value_leaves_the_month_out():
    bad = _3b("June 2024", "Page 3", "UNREADABLE", "0.00", "0.00", "48,000.00", "16,000.00", "16,000.00",
              "70,000.00", "10,000.00")
    a = _analysis([APR, MAY, bad, AUG])
    y = a.years[0]
    assert y.total == 3750000 and len(y.months) == 3                                   # 10.5 + 13 + 14 L
    assert any("Jun 2024 left out of the totals: the taxable value is unreadable" in c for c in a.concerns)


def test_a_figure_not_in_the_document_is_dropped():
    wrong = _3b("April 2024", "Page 1", "10,00,000.00", "0.00", "50,000.00", "60,000.00", "20,000.00", "20,000.00",
                "40,000.00 + 20,000.00 + 20,000.00", "20,000.00")
    text = _text([wrong]).replace("50,000.00", "5,000.00")
    r = _reading([wrong], text=text)
    assert "nil_exempt" not in r.returns[0].values and any("50,000.00 was not found" in n for n in r.notes)
    assert r.returns[0].get("itc_net") == 80000                                        # 40 + 20 + 20 k, each checked


def test_ocr_pages_are_marked():
    r = _reading([APR], ocr={"Page 1"})
    assert r.returns[0].values["taxable_value"].ocr
    assert "Read from scanned pages (OCR)" in _block(_analysis(readings=[r]), "VALUE NOTES")


def test_the_same_return_twice_is_counted_once():
    a = _analysis(readings=[_reading([APR, JUN]), _reading([JUN], name="june.pdf")])
    assert a.years[0].total == 1850000                                                 # 10.5 + 8 L, June once
    assert any("GSTR-3B Jun 2024 appears in returns.pdf and june.pdf; the figures agree" in n for n in a.notes)


def test_conflicting_copies_are_shown_and_left_out():
    other = _3b("August 2024", "Page 1", "14,50,000.00", "0.00", "0.00", "84,000.00", "28,000.00", "28,000.00",
                "1,00,000.00", "40,000.00")
    a = _analysis(readings=[_reading([APR, AUG]), _reading([other], name="aug.pdf")])
    assert a.years[0].total == 1050000                                                 # April only: August conflicts
    notes = _block(a, "VALUE NOTES")
    assert "GSTR-3B Aug 2024: Outward taxable supplies other than zero-rated, nil-rated and exempted: taxable value differs" in notes
    assert "14,00,000.00 (returns.pdf · Page 2) vs 14,50,000.00 (aug.pdf · Page 1)" in notes


def test_a_quarterly_return_counts_three_months():
    q = _3b("Apr-Jun 2024", "Page 1", "30,00,000.00", "0.00", "0.00", "1,80,000.00", "60,000.00", "60,000.00",
            "1,00,000.00", "1,00,000.00")
    a = _analysis([q])
    assert len(a.years[0].months) == 3 and a.years[0].average == 1000000
    assert "| Apr 2024 to Jun 2024 (quarter) | GSTR-3B |" in _block(a, "MONTH-WISE TABLE")


def _full_year(fy_start, amount):
    months = ["April", "May", "June", "July", "August", "September", "October", "November", "December",
              "January", "February", "March"]
    out = []
    for i, m in enumerate(months):
        y = fy_start if i < 9 else fy_start + 1
        e = _3b(f"{m} {y}", f"Page {i + 1}", amount, "0.00", "0.00", "0.00", "0.00", "0.00", "0.00", "0.00")
        e["financial_year"] = f"{fy_start}-{(fy_start + 1) % 100}"
        out.append(e)
    return out


def test_full_years_growth_and_the_books():
    y24, y25 = _full_year(2023, "1,00,000.00"), _full_year(2024, "1,20,000.00")
    fin = SimpleNamespace(years=[SimpleNamespace(label="FY 2024-25", values={"revenue": 1450000.0})])
    a = _analysis(y24 + y25, fin=fin)
    assert [y.complete for y in a.years] == [True, True] and a.years[1].total == 1440000
    assert "FY 2024-25 on FY 2023-24, full years: ₹12.00 lakh to ₹14.40 lakh, +20.00%" in _block(a, "GROWTH")
    books = _block(a, "GST VS PROFIT AND LOSS")
    # 14.40 L against 14.50 L: −10,000 (−0.69%), within 5%
    assert "| FY 2024-25 | ₹14.50 lakh | ₹14.40 lakh | -₹10,000 | -0.69% | broadly consistent |" in books
    assert any("returns for all 12 months" in p for p in a.positives) and any("grew 20.00%" in p for p in a.positives)


def test_a_part_year_is_not_compared_with_the_annual_books():
    fin = SimpleNamespace(years=[SimpleNamespace(label="FY 2024-25", values={"revenue": 1450000.0})])
    books = _block(_analysis(fin=fin), "GST VS PROFIT AND LOSS")
    assert "not comparable: GST covers part of the year" in books and "(4 of 12 months)" in books


def test_like_for_like_growth_over_common_months():
    prev = [dict(_3b("April 2023", "Page 1", "8,00,000.00", "0.00", "0.00", "0.00", "0.00", "0.00", "0.00", "0.00"),
                 financial_year="2023-24")]
    growth = _block(_analysis([APR] + prev), "GROWTH")
    # April 2024 10.5 L against April 2023 8 L: +31.25%
    assert "FY 2024-25 on FY 2023-24, the same 1 month(s) (Apr): ₹8.00 lakh to ₹10.50 lakh, +31.25%" in growth


def test_bank_credits_are_compared_not_equated():
    txns = [SimpleNamespace(when=date(2024, 4, 1), direction="C", amount=900000.0, category="business_receipt"),
            SimpleNamespace(when=date(2024, 4, 15), direction="C", amount=200000.0, category="loan_credit"),
            SimpleNamespace(when=date(2024, 4, 30), direction="D", amount=1000.0, category="other")]
    a = _analysis(statements=[("hdfc.pdf", SimpleNamespace(txns=txns))])
    bank = _block(a, "GST VS BANK (hdfc.pdf)")
    # April invoice value 10.5 L + tax 1 L = 11.5 L; all credits 11 L, business 9 L: 78%
    assert "| Apr 2024 | ₹10,50,000 | ₹11,50,000 | ₹11,00,000 | ₹9,00,000 | 78% |" in bank
    assert "Bank credits are not GST turnover" in bank


def test_credit_view_never_derives_eligibility():
    a = _analysis()
    view = _block(a, "CREDIT VIEW")
    assert "no loan eligibility or rating is derived from it" in view
    assert "| Concern | FY 2024-25: no return in the documents for Jul 2024 |" in view
    needed = _block(a, "INFORMATION REQUIRED")
    assert "GST returns for the missing months" in needed and "the lender's policy" in needed


def test_facts_mark_a_part_year_as_inferred():
    fs = {k: (label, v, status) for k, label, v, unit, period, src, status in gst.facts(_analysis())}
    label, v, status = fs["gst.turnover:FY 2024-25"]
    assert v == 4550000 and "PART-YEAR" in label and status.startswith("inferred")    # never a firm policy pass
    assert fs["gst.annualised:FY 2024-25"][1] == 13650000 and "estimate" in fs["gst.annualised:FY 2024-25"][2]
    assert fs["gst.turnover_by_month"][1] == {"2024-04": 1050000, "2024-05": 1300000, "2024-06": 800000, "2024-08": 1400000}


def test_two_gstins_are_a_concern():
    other = dict(JUN, gstin="29ABCDE1234F1Z3")
    a = _analysis([APR, other])
    assert any("belong to 2 GSTINs" in c for c in a.concerns)


def _portal_return(month, pages):
    """A GSTR-3B as the portal PDF renders it: each page's text and its tables come as separate parts."""
    first, second = pages
    return (f"Page {first}\nForm GSTR-3B [See rule 61(5)] Year 2025-2026 Period {month}\n" + "header " * 300 + "\n\n"
            f"Page {first}\n3.1 Outward taxable supplies | 7,81,810.69 | 70,169.56\n" + "row " * 900 + "\n\n"
            f"Page {second}\n(C) Net ITC Available (A) - (B) | 55,731.56 | 1,70,975.10\n" + "cell " * 900 + "\n\n")


def test_a_return_is_never_split_across_parts():
    text = "".join(_portal_return(m, (2 * i + 1, 2 * i + 2)) for i, m in enumerate(
        ["April", "May", "June", "July", "August", "September", "October", "November"]))
    blocks = gst._blocks(text)
    assert [b[0] for b in blocks][:3] == ["Page 1", "Page 2", "Page 3"]              # a page's parts kept together
    segs = gst._segments(blocks)
    assert len(segs) > 1
    for seg in segs:
        body = "".join(b[1] for b in seg)
        assert body.count("Form GSTR-3B") == body.count("Net ITC Available")         # header and ITC page together
        assert len(body) <= gst.SEGMENT_CHARS


def test_months_not_yet_due_are_not_missing():
    jul = _3b("July 2026", "Page 1", "25,65,776.35", "0.00", "0.00", "19,047.62", "1,11,764.73", "1,11,764.73",
              "1,94,490.54", "0.00")
    jul["financial_year"] = "2026-27"
    returns, notes = gst.combine([_reading([jul])])
    a = gst.analyse(returns, notes, today=date(2026, 10, 20))
    y = a.years[0]
    # Apr-Jun 2026 were due; Aug 2026 was due on 20 Sep; Sep 2026 falls due today (20 Oct), Oct-Mar later
    assert [gst._mlabel(m) for m in y.missing] == ["Apr 2026", "May 2026", "Jun 2026", "Aug 2026"]
    assert len(y.not_due) == 7
    assert "Apr 2026, May 2026, Jun 2026, Aug 2026; 7 later month(s) not yet due" in _block(a, "YEAR TABLE")


def test_a_year_sum_says_how_many_periods_it_covers():
    no_cash = dict(MAY, values={k: v for k, v in MAY["values"].items() if k != "tax_paid_cash"})
    tax = _block(_analysis([APR, no_cash]), "TAX TABLE")
    assert "₹20,000 (1 of 2 periods)" in tax                                          # April's cash only


def test_late_filing_and_late_fees_are_concerns():
    late = dict(APR, filing_date="25/05/2024")                                       # due 20 May 2024
    fee = dict(MAY, values=dict(MAY["values"], interest_late_fee="125.00 + 125.00"))
    a = _analysis([late, fee, JUN])
    assert "25/05/2024 (5 days late)" in _block(a, "RETURNS READ")
    assert any("1 of 3 GSTR-3B returns filed after the due date: Apr 2024 on 25/05/2024 (5 days late)" in c for c in a.concerns)
    assert any("late fee paid in GSTR-3B May 2024 (₹250" in c for c in a.concerns)
    on_time = _analysis([dict(e, filing_date="18/06/2024") for e in (MAY, JUN)] + [dict(APR, filing_date="20/05/2024")])
    assert any("all 3 GSTR-3B returns with a filing date were filed by the due date" in p for p in on_time.positives)


def test_a_credit_analyst_answer_from_twelve_months():
    lakh = [4, 8, 22, 12, 19, 19, 5, 25, 20, 9, 48, 26]                              # Aug 2025 .. Jul 2026
    names = ["August 2025", "September 2025", "October 2025", "November 2025", "December 2025", "January 2026",
             "February 2026", "March 2026", "April 2026", "May 2026", "June 2026", "July 2026"]
    fig = lambda v: gst.rupees(v)[1:] + ".00"
    entries = [_3b(m, f"Page {i + 1}", fig(v * 100000), "0.00", "0.00", "0.00", fig(v * 9000), fig(v * 9000),
                   "0.00", "0.00") for i, (m, v) in enumerate(zip(names, lakh))]
    returns, notes = gst.combine([_reading(entries)])
    a = gst.analyse(returns, notes, today=date(2026, 10, 21))
    # 217 lakh in 12 months, 18.08 lakh a month; zero-rated, nil and non-GST are 0 throughout
    assert _block(a, "HEADLINE").startswith("GST turnover (total outward supplies, excluding GST) of ₹2,17,00,000 "
                                            "(₹2.17 Cr) for Aug 2025 to Jul 2026, 12 months; average ₹18.08 lakh a month")
    month = _block(a, "MONTH-WISE TURNOVER")
    assert "| Jun 2026 | ₹48,00,000 | ₹8,64,000 | 18.00% |" in month and "| **Total: 12 months** | **₹2,17,00,000** |" in month
    assert "so turnover here equals the taxable value" in month
    periods = _block(a, "TURNOVER BY PERIOD")
    # FY 2025-26 Aug-Mar 114 L; FY 2026-27 Apr-Jul 103 L, annualised 103 / 4 × 12 = 309 L; latest 6 months 133 L
    assert "| Aug 2025 to Mar 2026 | ₹1,14,00,000 | 8 months of FY 2025-26: part-year, not the full year |" in periods
    assert "| FY 2026-27 annualised | ₹3,09,00,000 | Estimate" in periods
    assert "| Latest 12 months (Aug 2025 to Jul 2026) | ₹2,17,00,000 |" in periods
    assert "| Latest 6 months (Feb 2026 to Jul 2026) | ₹1,33,00,000 |" in periods
    view = _block(a, "CREDIT VIEW")
    # 133 L against 84 L the six months before: +58.33%; June 48 L against a median of 19 L, 46.6% of 103 L
    assert "| Positive | Recent sales improved: Feb 2026 to Jul 2026 turnover is 58.33% higher than Aug 2025 to Jan 2026 |" in view
    assert "Jun 2026 is the highest month, 2.5 times the median month, and 46.6% of FY 2026-27 sales" in view
    assert "Jul 2026 fell 45.83% from it" in view
    assert "Aug 2026, Sep 2026 are already due and not in the documents" in view
    assert view.index("| Positive |") < view.index("| Concern |") < view.index("| Note |")
    assert "no return in the documents for Apr 2025" not in view                     # before the first return: a part-year
    verdict = _block(a, "VERDICT")
    assert verdict.startswith("On the GST returns, the case can be taken forward for a full appraisal, with sales "
                              "volatility, dependence on one month and reconciliation with GSTR-1")
    assert "use the actual turnover of ₹2,17,00,000 (₹2.17 Cr) for the latest 12 months" in verdict
    assert "no loan amount or eligibility follows from it" in verdict
    needed = _block(a, "INFORMATION REQUIRED")
    assert "GST returns for the missing months: Aug 2026, Sep 2026" in needed and "CIBIL / CMR" in needed


def test_the_proprietor_is_read_from_the_pan_in_the_gstin():
    e = dict(APR, gstin="27CDQPP8935A1Z4", legal_name="RAMESH KUMAR", trade_name="SAI PLASTICS")
    business = _block(_analysis([e]), "BUSINESS")
    assert "- Trade name: SAI PLASTICS" in business and "an individual (a proprietorship)" in business
