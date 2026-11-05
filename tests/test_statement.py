"""Bank statement analysis from an upload: both text layouts parse, direction comes from the running balance or
the columns, multi-page statement tables keep their header, every credit gets a category, and ABB / BTO / cheques
/ EMIs / flags are computed by the app; anything that does not reconcile is reported."""
from datetime import date

import app.rag.calc_question as cq
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.rag import statement
from app.services import attachments, ingestion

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

# The same text layout as an ICICI statement read without its table grid: serial number and transaction id before
# the date, "01-Apr2026" dates, narration and amounts wrapped over lines, page footers, a minus on its own line.
ICICI_TEXT = """Account statement
Account name: YOT LOGISTICS PRIVATE LIMITED
1 S553286 01-Apr2026INF/NEFT/IN
426091556
58291/HDF
C0009116/S
alary
200046.00 153173.36
2 S1274704 02-Apr2026CMS/00191
7977067/B
AJAJ_AUTO
_CD__SME0
000189231
09
1102.00 152071.36
3 S2289980 02-Apr2026INF/NEFT/IN
426092566
5000.00 147071.36
4 S2526201 02-Apr2026RTGSHDFCR5202
604029119
6234-SHIV
SHAKTI
SERVICE-50
800000.00 947071.36
Generated on : 02 Oct'26 (12:45 PM) Page 1 of 63
5 S3427868 03-Apr2026
RTGS/ICICR
420260403
345000.00 602071.36
6 S3428209 03-Apr2026RTGS/ICICR
455000.00 147071.36
7 S5827135 06-Apr2026RTGSHDFCR5202
3690-BAJAJ
FINANCE
LIMITED250000.00 397071.36
8 S6544115 06-Apr2026INF/NEFT/IN
40000.00 357071.36
9 S6544156 06-Apr2026MMT/IMPS/6
11587.00 345484.36
10 S6544482 06-Apr2026INF/INFT/04
112000.00 233484.36
11 S6544595 06-Apr2026INF/NEFT/IN
35300.00 198184.36
12 S6544791 06-Apr2026INF/INFT/04
584000.00 -385815.64
13 S7424568 07-Apr2026
INF/NEFT/IN
4000.00 -
389815.64
"""

# (date, narration, withdrawal, deposit): an ICICI current account, Apr to Sep 2026 and 1-2 Oct, opening ₹1,00,000.
ICICI_ROWS = [
    ("01-Apr-2026", "RTGS-HDFCR52026040291196234-SHIV SHAKTI SERVICE-50", None, 300000),
    ("02-Apr-2026", "CMS/001917977067/BAJAJ_AUTO_CD__SME000018923109", 13026, None),
    ("03-Apr-2026", "NEFT-INDBH09040842421-YOT LOGISTICS PRIVATE LIMITE", None, 500000),
    ("06-Apr-2026", "MMT/IMPS/609623695618/LabourpaymentBh/SubodhChak/K", 11587, None),
    ("10-Apr-2026", "INF/INFT/043972954421/AdvpaidLR106411/FR8", 112000, None),
    ("23-Apr-2026", "BIL/INFT/FDR2267305/", None, 775000),
    ("28-Apr-2026", "INF/NEFT/IN42611854725800/KKBK0001790/Vendorpaidth", 358500, None),
    ("02-May-2026", "CMS/001932564884/BAJAJ_AUTO_CD__SME000018923109", 13026, None),
    ("05-May-2026", "NEFT-SBIN125995019-BAJAJ FINANCE LTD-ATTNINBBAJ", None, 100000),
    ("05-May-2026", "MMT/IMPS/612505927370/ExcessPaymentre/TanyaInter/U", 50000, None),
    ("07-May-2026", "MMT/IMPS/612718946621/paidRanjangaont/PranaliRoa/N", 16500, None),
    ("08-May-2026", "MMT/IMPS/612812895543/Other/SARITAVIJA/Union Bank", None, 490000),
    ("28-May-2026", "INF/NEFT/IN42614857335864/INDB0000006/BajajODretur", 950000, None),
    ("02-Jun-2026", "CMS/001948352241/BAJAJ_AUTO_CD__SME000018923109", 13026, None),
    ("09-Jun-2026", "INF/INFT/0471845734 1/Vendorpayment/VivekSharma", 499950, None),
    ("11-Jun-2026", "INF/INFT/0474811864 1/PaidCreditcard/VivekSharma", 123000, None),
    ("12-Jun-2026", "CAM/50571HRY/CASH DEP-Other/12-06-26/7815", None, 25500),
    ("24-Jun-2026", "Ac xfr from Sol 7397 to 4908", 129885, None),
    ("24-Jun-2026", "Ac xfr from Sol 7397 to 4908", None, 129885),
    ("01-Jul-2026", "MMT/IMPS/618223104499/BajajEMIpaid/SubodhChak/KKBK", 11768, None),
    ("02-Jul-2026", "CMS/001965760492/BAJAJ_AUTO_CD__SME000018923109", 13026, None),
    ("05-Jul-2026", "MMT/IMPS/618612840264/advpaod/Newpinkcit/IBKL00006", 24000, None),
    ("05-Jul-2026", "MMT/IMPS/618612840264/advpaod/Newpinkcit/IBKL00006", None, 24000),
    ("17-Jul-2026", "MMT/IMPS/619817208036/transfer/Viveksharm/HDFC0000", 499000, None),
    ("26-Jul-2026", "RTGS-BDBLR12026072627221-M S YOT LOGISTICS PRIV", None, 2500000),
    ("02-Aug-2026", "CMS/001985227811/BAJAJ_AUTO_CD__SME000018923109", 13026, None),
    ("03-Aug-2026", "739705001414:Int.Coll:02-07-2026 to 02-08-2026", 1591, None),
    ("06-Aug-2026", "MMT/IMPS/621810790547/bajajemi/SubodhChak/KKBK0001", 17753, None),
    ("13-Aug-2026", "RTGS-HDFCR52026081395815178-SHIV SHAKTI SERVICE-50", None, 680125),
    ("26-Aug-2026", "INF/INFT/0564537431 1/vendorpayment/VivekSharma", 2600000, None),
    ("01-Sep-2026", "MMT/IMPS/624423494148/BajajEmi/SubodhChak/KKBK0001", 17978, None),
    ("02-Sep-2026", "CMS/002003819028/BAJAJ_AUTO_CD__SME000018923109", 13026, None),
    ("19-Sep-2026", "NEFT-INDBH19096134883-YOT LOGISTICS PRIVATE LIMITE", None, 990000),
    ("29-Sep-2026", "INF/INFT/0604972980 1/paid/VivekSharma", 499000, None),
    ("30-Sep-2026", "MMT/IMPS/627208448064/paid/SubodhChak/KKBK0001790", 50000, None),
    ("01-Oct-2026", "MMT/IMPS/627409043419/ODpaid/BAJAJOD/INDB0000006", 500000, None),
    ("01-Oct-2026", "MMT/IMPS/627409043419/ODpaid/BAJAJOD/INDB0000006", None, 500000),
    ("02-Oct-2026", "CMS/002020982453/BAJAJ_AUTO_CD__SME000018923109", 12606, None),
]
HEADER = ["S.no", "Transaction ID", "Transaction date", "Cheque No", "Description", "Withdrawal (Dr)", "Deposit (Cr)",
          "Available Balance"]


def _icici_text(rows_per_page: int = 6) -> str:
    """The rows as a ruled PDF table read page by page (header on the first page only), rendered the way an
    upload is (app/services/attachments.py), with the account details above it."""
    bal, grid = 100000.0, []
    for n, (day, desc, dr, cr) in enumerate(ICICI_ROWS, 1):
        bal += (cr or 0) - (dr or 0)
        d, m, y = day.split("-")
        wrapped = desc[:12] + "\n" + desc[12:]                          # the description cell wraps
        shown = f"-\n{abs(bal):.2f}" if bal < 0 else f"{bal:.2f}"       # ICICI wraps a minus onto its own line
        grid.append([str(n), f"S{1000 + n}", f"{d}-{m}-\n{y}", None, wrapped, f"{dr:.2f}" if dr else None,
                     f"{cr:.2f}" if cr else None, shown])
    pages = [grid[i:i + rows_per_page] for i in range(0, len(grid), rows_per_page)]
    pages[0] = [HEADER] + pages[0]
    parts = [ingestion.Part(text="Account statement\nAccount name: YOT LOGISTICS PRIVATE LIMITED   Account type: "
                                 "Current Account\nIFSC code: ICIC0004908")]
    for i, rows in enumerate(ingestion.continue_tables(pages), 1):
        parts.append(ingestion.table_part(f"Page {i}", rows))
    return attachments._render(parts)


ICICI = _icici_text()


def test_pdf_lines_parse_and_direction_comes_from_the_balance():
    txns, unreconciled = statement.parse(PDF)
    assert len(txns) == 12 and unreconciled == 0
    assert [t.direction for t in txns[:4]] == ["C", "D", "C", "D"]
    assert txns[0].amount == 100000 and txns[0].balance == 150000


def test_wrapped_icici_text_lines_parse():
    txns, unreconciled = statement.parse(ICICI_TEXT)
    assert len(txns) == 13 and unreconciled == 0
    assert txns[0].when.isoformat() == "2026-04-01" and txns[0].amount == 200046 and txns[0].direction is None
    assert [t.direction for t in txns[1:5]] == ["D", "D", "C", "D"]
    assert "SHIV SHAKTI" in txns[3].narration and "Generated on" not in txns[3].narration
    assert txns[11].balance == -385815.64 and txns[12].balance == -389815.64     # the minus on its own line
    assert txns[6].amount == 250000 and txns[6].direction == "C"                  # "LIMITED250000.00"


def test_a_table_continued_over_pages_keeps_its_header():
    text = ICICI
    assert text.count("Transaction date:") == len(ICICI_ROWS)                     # every page, every row
    assert "S.no: 7 | Transaction ID: S1007" in text                              # page 2's first row is a row


def test_the_old_analysis_still_holds():
    a = statement.analyse(PDF)
    s = dict(a.summary)
    assert s["Full months"] == "2" and s["Cheques in / out / returned"] == "1 / 0 / 1"
    assert len(a.bounces) == 1 and "FUNDS INSUFFICIENT" in a.bounces[0]          # the charge line is not a bounce
    assert s["Indicative fixed EMI"] == "₹25,000"
    cats = {t.narration: t.category for t in a.txns}
    assert cats["LOAN DISB BAJAJ FINANCE"] == "loan_credit" and cats["BY CASH DEPOSIT"] == "cash_deposit"
    assert cats["NACH-HDFC BANK LTD EMI 4455"] == "emi" and cats["CHQ RETURN CHARGES"] == "bank_charges"


def test_icici_monthly_credits_and_debits():
    a = statement.analyse(ICICI)
    assert a.holder == "YOT LOGISTICS PRIVATE LIMITED" and a.account_type == "Current Account"
    assert len(a.txns) == len(ICICI_ROWS) and a.unreconciled == 0
    body = a.section()[1]
    assert "| Apr-26 | 3 | ₹15,75,000 | 4 | ₹4,95,113 | ₹11,79,887 |" in body
    assert "| Jul-26 | 2 | ₹25,24,000 | 4 | ₹5,47,794 | ₹21,06,091 |" in body
    assert "| **Total, full months (Apr-26 to Sep-26)** | **11** | **₹65,14,510** | **24** | **₹60,50,668** |" in body
    assert "| Oct-26 (part month: 01 Oct to 02 Oct) | 1 | ₹5,00,000 | 2 | ₹5,12,606 | ₹5,51,236 |" in body


def test_icici_bto_excludes_own_transfers_loans_fd_and_reversals():
    a = statement.analyse(ICICI)
    cats = {(t.when.isoformat(), t.direction): t.category for t in a.txns}
    assert cats[("2026-04-03", "C")] == "own_transfer" and cats[("2026-07-26", "C")] == "own_transfer"
    assert cats[("2026-04-23", "C")] == "investment_redemption" and cats[("2026-05-05", "C")] == "loan_credit"
    assert cats[("2026-06-12", "C")] == "cash_deposit"
    assert cats[("2026-06-24", "C")] == cats[("2026-06-24", "D")] == "reversal"    # Ac xfr out and back in
    assert cats[("2026-10-01", "C")] == "reversal"                                 # OD payment reversed
    body = a.section()[1]
    # gross 65,14,510 / 6; business = Shiv Shakti 9,80,125 + Sarita 4,90,000 + cash 25,500 = 14,95,625
    assert "| Gross BTO (all credits) | ₹65,14,510 | ₹10,85,752 |" in body
    assert "| Adjusted BTO (business credits) | ₹14,95,625 | ₹2,49,271 |" in body
    assert "| Adjusted BTO, annualised |  | ₹29,91,250 |" in body
    assert "61% of the credits (₹39,90,000) are transfers from the holder's own accounts" in body
    assert dict(a.summary)["Own-account transfers"] == "61% of credits"


def test_icici_abb_and_overdraft():
    a = statement.analyse(ICICI)
    body = a.section()[1]
    # April: 5th 8,86,974; 10th, 15th, 20th 7,63,387; 25th 15,38,387; 30th 11,79,887 = 58,95,409 / 6
    assert "| Apr-26 | ₹8,86,974 | ₹7,63,387 | ₹7,63,387 | ₹7,63,387 | ₹15,38,387 | ₹11,79,887 | **₹9,82,568** |" in body
    assert "| Jul-26 | ₹1,05,091 | ₹1,05,091 | ₹1,05,091 | -₹3,93,909 | -₹3,93,909 | ₹21,06,091 | **₹2,72,258** |" in body
    assert "**₹9,29,459**" in body and dict(a.summary)["ABB"] == "₹9,29,459"     # 3,34,60,512 / 36 sample balances
    assert "Days overdrawn (end-of-day balance below zero): 9" in body
    assert "Lowest balance: -₹3,93,909 on 17 Jul 2026" in body


def test_icici_cheques_emis_and_flags():
    a = statement.analyse(ICICI)
    body = a.section()[1]
    assert "| Inward cheques (deposited) | 0 | ₹0 |" in body and "No cheque transactions appear" in body
    assert "| BAJAJ_AUTO_CD__SME000018923109 | 2 |" in body and "02-Oct ₹12,606 | ₹12,606 |" in body
    assert "SubodhChak" in body.split("THIRD-PARTY EMI TABLE")[1].split("####")[0]
    assert "01-Sep ₹17,978 | ₹17,978 |" in body
    assert "Indicative fixed EMI: ₹30,584 a month" in body                      # 12,606 + 17,978
    assert "BajajODretur" in body and "OD / CC interest charged by the bank | 03-Aug ₹1,591" in body
    assert ("3 transfers of ₹4,99,000 to ₹4,99,950 to VivekSharma (₹14,97,950 in all; 09 Jun, 17 Jul, 29 Sep)"
            in body)
    assert "1 credit-card bill payment(s) from this account, ₹1,23,000" in body
    assert "Credit from SARITAVIJA: 1 entry, ₹4,90,000 (not classified)" in body
    assert "Collect the statements of the holder's other account(s)" in body
    assert a.labelled_by == "rules"


def test_model_labels_change_only_what_no_rule_decided(monkeypatch):
    def labels(holder, groups):
        assert holder == "YOT LOGISTICS PRIVATE LIMITED"
        sent = {k for k, ts in groups.items() if not all(t.certain for t in ts)}
        assert ("YOTLOGISTI", "C") not in sent                                     # own transfers are certain
        return {("SHIVSHAKTI", "C"): ("business_receipt", ""), ("SARITAVIJA", "C"): ("related_party", ""),
                ("CASH", "C"): ("loan_credit", ""),                                # a certain rule is not changed
                ("SUBODHCHAK", "D"): ("vendor_expense", "")}                       # nor what a narration says
    monkeypatch.setattr(statement, "_model_labels", labels)
    a = statement.analyse(ICICI, use_llm=True)
    assert a.labelled_by == "rules+model"
    cats = {(t.when.isoformat(), t.direction): t.category for t in a.txns}
    assert cats[("2026-04-01", "C")] == "business_receipt" and cats[("2026-05-08", "C")] == "related_party"
    assert cats[("2026-06-12", "C")] == "cash_deposit"
    assert cats[("2026-04-06", "D")] == "vendor_expense" and cats[("2026-07-01", "D")] == "emi"   # both SubodhChak
    body = a.section()[1]
    assert "| Adjusted BTO (business credits) | ₹10,05,625 | ₹1,67,604 |" in body
    assert "Indicative fixed EMI: ₹30,584 a month" in body


def test_labelled_rows_parse():
    txns, unreconciled = statement.parse(ROWS)
    assert len(txns) == 11 and unreconciled == 0
    assert txns[0].direction == "C" and all(t.direction == "D" for t in txns[1:])


def test_lines_that_do_not_reconcile_are_reported():
    broken = PDF.replace("1,25,000.00\n10/04", "1,26,000.00\n10/04")              # a misread balance
    a = statement.analyse(broken)
    assert a.unreconciled >= 1 and any("do not match the running balance" in w for w in a.warnings)


def test_amounts():
    assert statement._amount("500.00 Dr") == -500.0 and statement._amount("1,25,000.50 Cr") == 125000.5
    assert statement._amount("- 1055674.64") == -1055674.64
    assert statement._date("01-Apr2026").isoformat() == "2026-04-01"
    assert statement._date("01-Apr- 2026").isoformat() == "2026-04-01"


def test_counterparties():
    assert statement._party("MMT/IMPS/6096236956 18/Labourp aymentBh/SubodhChak/K")[1] == "SubodhChak"
    assert statement._party("RTGS-HDFCR52026040291196234-SHIV SHAKTI SERVICE-50")[0] == "SHIVSHAKTI"
    assert statement._party("NEFT-INDBH23096514662-BAJAJ FINANCE LIMITED-NRE FU")[1] == "BAJAJFINANCELIMITED"
    assert statement._party("MMT/IMPS/612896543/Other/SARITAVIJA/Union Bank O")[1] == "SARITAVIJA"
    assert statement._holder_key("M/S YOT LOGISTICS PRIVATE LIMITED") == "YOTLOGIST"


def test_not_a_statement():
    assert statement.analyse("Agreement for sale between A and B dated 01/04/2026 for 50,00,000.00") is None
    assert statement.from_attachments("what is HDFC ROI", [("s.pdf", PDF)], focus=False) is None
    assert statement.from_attachments("analyse this bank statement", [("s.pdf", PDF)], focus=False)
    assert statement.from_attachments("analyse this", [("s.png", PDF, "", "image")], focus=True) is None


def test_the_full_text_of_a_long_statement_is_read():
    short = ICICI[:3000]                                                           # what the chat text keeps
    cut = statement.from_attachments("analyse this bank statement", [("s.pdf", short)], focus=False)
    assert cut is None or len(cut.txns) < len(ICICI_ROWS)
    a = statement.from_attachments("analyse this bank statement", [("s.pdf", short, "", "file", ICICI)], focus=False)
    assert a and len(a.txns) == len(ICICI_ROWS)


def test_a_long_statement_upload_keeps_its_full_text(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(attachments, "get_settings", lambda: SimpleNamespace(attachment_dir=tmp_path, attachment_max_mb=20,
                                                                              attachment_retention_days=30))
    monkeypatch.setattr(attachments, "MAX_CHARS", 3000)
    monkeypatch.setattr(attachments, "extract", lambda p: [ingestion.Part(text=ICICI)])
    info = attachments.save(1, "stmt.pdf", b"%PDF-1.4")
    got = attachments.load(1, [info["id"]])[0]
    assert info["truncated"] and len(got.text) == 3000 and got.full == ICICI


def test_chat_gets_the_analysis_for_an_uploaded_statement(monkeypatch):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(cq, "compute", lambda q, use_llm=True: None)
    prep = chat.Prepared("kb", "analyse this bank statement: ABB and BTO", {}, {}, None, [], [("stmt.pdf", ICICI)],
                         "", use_llm=False)
    text = prep.messages[0].content + prep.messages[1].content
    assert prep.statement and "STATEMENT ANALYSIS" in text and "has already analysed it" in text
    assert "#### MONTHLY TABLE" in text and "#### NEXT STEP" in text
    answer = "ABB is ₹9,29,459 and adjusted BTO ₹2,49,271 a month; 9 days overdrawn."
    post = prep.finish(answer)
    assert post["unsupported_figures"] == []                                       # every figure is in the analysis
    app = [s for s in post["sources"] if s.get("app")]
    assert app and app[0]["label"] == "Estimated" and app[0]["title"].startswith("Statement analysed")
    assert prep.trace("x", prep.finish("x"), None, {})["statement"]["transactions"] == len(ICICI_ROWS)


def test_the_statements_printed_totals_are_checked():
    """A printed closing balance or total that the transactions read do not add up to means pages or lines were
    missed: said in the analysis, not hidden."""
    txns, _ = statement.parse(PDF)
    last = sorted(txns, key=lambda t: t.when)[-1].balance
    credits = sum(t.amount for t in txns if t.direction == "C")
    ok = PDF + f"\nClosing Balance : {last:,.2f}\nTotal Credits : {credits:,.2f}\n"
    assert statement.printed_totals(ok) == {"opening": 50000, "closing": last, "credits": credits}
    rows = ("Date: 02/06/2026 | Narration: UPI | Closing Balance: 19,000.00\n"
            "Date: 01/06/2026 | Closing Balance: 20,000.00")
    assert statement.printed_totals(rows) == {}                       # each row's own balance is not a total
    assert not [w for w in statement.analyse(ok).warnings if "prints" in w]
    bad = PDF + f"\nClosing Balance : {last + 5000:,.2f}\nTotal Credits : Rs. {credits + 70000:,.2f}\n"
    warns = [w for w in statement.analyse(bad).warnings if "prints" in w]
    assert len(warns) == 2 and "pages or lines may be missing" in warns[0] and "total credits" in warns[1]
    assert statement.printed_totals("Date | Narration | Closing Balance\n") == {}       # a header is not a total


def test_the_analysis_sent_is_the_part_the_question_needs():
    a = statement.analyse(ICICI)
    names = lambda q: [ln[5:] for ln in a.section(q)[1].splitlines() if ln.startswith("#### ")]
    everything = names("")
    assert names("Analyse this statement") == everything                  # no topic named: all of it
    abb = names("What is the ABB?")
    assert "ABB TABLE" in abb and "HEADLINE FIGURES" in abb and "CHEQUE TABLE" not in abb and "EMI TABLE" not in abb
    assert len(a.section("What is the ABB?")[1]) < len(a.section("")[1]) * 0.7
    both = names("cheque bounces and EMI")
    assert "CHEQUE TABLE" in both and "EMI TABLE" in both and "ABB TABLE" not in both


def _year_statement():
    """A current account closing low most days, with a pass-through credit, a minimum balance charge and a weak last
    full month: 15 Jan to 10 Apr 2026."""
    rows = [("15/01/26", "NEFT CR-ABC TRADERS-INV 1", 20000.00, 23000.00),
            ("15/01/26", "RTGS TO SUPPLIER PQR", 20000.00, 3000.00),
            ("02/02/26", "NEFT CR-ABC TRADERS-INV 2", 50000.00, 53000.00),
            ("03/02/26", "RTGS TO SUPPLIER LMN", 49000.00, 4000.00),
            ("10/02/26", "BY CASH DEPOSIT", 1000.00, 5000.00),
            ("20/02/26", "UPI-RENT PAYMENT", 1500.00, 3500.00),
            ("02/03/26", "NEFT CR-ABC TRADERS-INV 3", 10000.00, 13500.00),
            ("03/03/26", "RTGS TO SUPPLIER LMN", 9500.00, 4000.00),
            ("05/03/26", "MIN BAL CHARGES MAR", 590.00, 3410.00),
            ("20/03/26", "UPI-RENT PAYMENT", 1500.00, 1910.00),
            ("02/04/26", "NEFT CR-ABC TRADERS-INV 4", 5000.00, 6910.00),
            ("10/04/26", "UPI-RENT PAYMENT", 1500.00, 5410.00)]
    head = ("GOOD FAITH BANK LTD   Statement of account\nAccount Name : RAJ TRADERS\nAccount Type : Current Account\n"
            "Account No : XXXXXXXX0139\nOpening Balance 3,000.00\n")
    return head + "\n".join(f"{d} {n}    {a:,.2f}   {b:,.2f}" for d, n, a, b in rows) + "\n"


def _doc_block(a, name):
    return dict(a.doc_blocks)[name]


def test_document_chat_abb_averages_every_calendar_day():
    a = statement.analyse(_year_statement())
    eod = statement._eod(a.txns)
    days = (a.txns[-1].when - a.txns[0].when).days + 1
    assert len(eod) == days == 86
    overall = sum(eod.values()) / days
    assert f"**{statement.paise(overall)}**" in _doc_block(a, "DAILY ABB TABLE")
    assert statement.paise(overall) in _doc_block(a, "HEADLINE")
    assert "Latest 90 days" not in _doc_block(a, "DAILY ABB TABLE")      # the statement is shorter than that
    feb = sum(v for d, v in eod.items() if d.month == 2) / 28
    line = next(ln for ln in _doc_block(a, "MONTH-WISE TABLE").splitlines() if ln.startswith("| Feb 2026 |"))
    assert statement.paise(feb) in line and "₹51,000.00" in line and "₹50,500.00" in line


def test_document_chat_marks_part_months_and_the_account():
    a = statement.analyse(_year_statement())
    table = _doc_block(a, "MONTH-WISE TABLE")
    assert "| Jan 2026 (from 15 Jan) |" in table and "| Apr 2026 (to 10 Apr) |" in table
    assert _doc_block(a, "ACCOUNT DETAILS") == "RAJ TRADERS, GOOD FAITH BANK LTD — current account ending 0139"
    assert _doc_block(a, "PERIOD") == "15 January 2026 to 10 April 2026, covering 86 days"


def test_document_chat_credit_signals_are_computed():
    a = statement.analyse(_year_statement())
    signals = _doc_block(a, "CREDIT SIGNALS")
    low = sum(1 for v in statement._eod(a.txns).values() if v < statement.LOW_BALANCE)
    assert f"on {low} of 86 days" in signals
    assert "**Recent weakening:** Mar 2026 credits fell to ₹10,000.00 from ₹51,000.00 in Feb 2026, a 80.39% decline" in signals
    assert "**Some funds move out immediately:** 1 credit(s) totalling ₹20,000.00" in signals   # only the same-amount one
    assert "**Minimum balance charges:** ₹590.00 across 1 entry (Mar 2026)" in signals
    assert "not verified business sales" in signals
    assert "retained liquidity is weak" in _doc_block(a, "HEADLINE")


def test_an_overdraft_account_is_not_called_low_on_liquidity():
    a = statement.analyse(ICICI)
    assert any(v < 0 for v in statement._eod(a.txns).values())
    assert "below ₹5,000" not in _doc_block(a, "BANKING SUMMARY")
    assert "Low liquidity cushion" not in _doc_block(a, "CREDIT SIGNALS")
    assert "overdrawn on" in _doc_block(a, "HEADLINE")


def test_reconciliation_is_claimed_only_when_it_holds():
    good = statement.analyse(_year_statement())
    assert _doc_block(good, "RECONCILIATION") == "All 12 transactions reconcile with the running balances."
    broken = _year_statement().replace("5,410.00", "9,410.00")
    assert _doc_block(statement.analyse(broken), "RECONCILIATION").startswith("Not fully reconciled")


def test_a_returned_cheque_is_not_a_pass_through():
    txns = [statement.Txn(date(2026, 4, 1), "CHQ DEP 123", 40000.0, 90000.0, "C"),
            statement.Txn(date(2026, 4, 1), "I/W CHQ RET 123 FUNDS INSUFFICIENT", 40000.0, 50000.0, "D")]
    assert statement._pass_through(txns) == []


def test_document_chat_section_sends_detail_only_when_named():
    a = statement.analyse(ICICI)
    names = lambda q: [ln[5:] for ln in a.doc_section(q, "x.pdf, 7 pages")[1].splitlines() if ln.startswith("#### ")]
    base = names("Analyse this statement")
    for block in ("SOURCE", "HEADLINE", "DAILY ABB TABLE", "MONTH-WISE TABLE", "BANKING SUMMARY", "CREDIT SIGNALS", "NEXT STEP"):
        assert block in base
    assert "BTO TABLE" not in base and "CHEQUE TABLE" not in base and "EMI TABLE" not in base
    assert "BTO TABLE" not in names("Provide ABB and banking insight on credit perspective")
    assert "BTO TABLE" in names("What is the BTO?") and "CHEQUE TABLE" in names("any cheque bounces?")
    assert "EMI TABLE" in names("list the EMIs") and "ABB TABLE" in names("ABB on sample dates")


def test_the_loan_assistant_keeps_its_own_analysis():
    a = statement.analyse(ICICI)
    assert "DAILY ABB TABLE" not in a.section("")[1] and "CREDIT SIGNALS" not in a.section("")[1]
    assert "Credit perspective" not in statement.RULES
    assert "Sample-date ABB" in _doc_block(a, "BANKING SUMMARY") and statement.rupees(a.results[0].value)[1:] in a.section("")[1]


def test_paise():
    assert statement.paise(1349022.784) == "₹13,49,022.78"
    assert statement.paise(-0.5) == "-₹0.50"
    assert statement.paise(733.3) == "₹733.30"


def test_a_co_operative_banks_name_is_read_whole():
    assert statement._account_ref("THE SAMPLE CO-OPERATIVE BANK LTD\nA/c No. 000000000139\n") == \
        ("THE SAMPLE CO-OPERATIVE BANK LTD", "", "0139")
    assert statement._account_ref("Account statement\nno details here\n") == ("", "", "")


PARSIK_HEAD = """Page 1
ACCOUNT STATEMENT
Opening Balance : 1,000.00 Transaction Details :
1275531 CKYC No. : RAJ TRADERS: 6 SHANTI RESIDENCY, PUNE | Account Branch: Ad
Account Branch: Branch Name | :: : | TALEGAON
Account Branch: IFSC | :: : | PJSB0000075
Account Branch: A | ccount Reference | :: : | 077011300000139
Account Branch: Account Type | :: : | Current Account
Withdraw: (DR Amount) | Deposit: (CR Amount)
"""


def _parsik(count=12):
    bal, rows = 1000.0, []
    for i in range(1, count + 1):
        amt = 500.0 + i
        w, d = (amt, 0.0) if i % 2 == 0 else (0.0, amt)
        bal += d - w
        rows.append(f"Transaction Date: {i:02d}/04/2026 | Description: UPI/DR/1234{i}/AJAY KUMAR/UNBA000BHPE/0288 | "
                    f"Withdraw: {w:,.2f} | Deposit: {d:,.2f} | Total Amount: {bal:,.2f}")
    credits = sum(500.0 + i for i in range(1, count + 1, 2))
    debits = sum(500.0 + i for i in range(2, count + 1, 2))
    return PARSIK_HEAD + "\n".join(rows) + (f"\nTotal Transactions: {count} | Number of Credits: 6 | Number of Debits: 6 | "
                                            f"Debit Amount in INR: {debits:,.2f} | Credit Amount in INR: {credits:,.2f}\n")


def test_a_balance_column_called_total_amount_is_read():
    """CA 139.pdf (2026-11-05): the bank prints its running balance as "Total Amount", so no transaction was read and
    the ABB came back Unverified."""
    txns, unreconciled = statement.parse(_parsik())
    assert len(txns) == 12 and unreconciled == 0
    assert txns[0].direction == "C" and txns[1].direction == "D" and txns[0].balance == 1501.0


def test_the_header_of_a_bank_that_prints_no_name():
    a = statement.analyse(_parsik())
    assert _doc_block(a, "ACCOUNT DETAILS") == "RAJ TRADERS, G P Parsik Sahakari Bank, Talegaon — current account ending 0139"


def test_the_printed_summary_row_is_checked():
    text = _parsik()
    assert statement.printed_totals(text)["count"] == 12
    assert _doc_block(statement.analyse(text), "RECONCILIATION") == \
        "All 12 transactions reconcile with the running balances and the totals printed on the statement."
    short = text.replace("Total Transactions: 12", "Total Transactions: 13")
    assert any("prints 13 transactions" in w for w in statement.analyse(short).warnings)


def test_paise_without_a_leading_zero():
    """CA 139.pdf prints GST on a folio charge as ".99": read as ₹99 it broke the running balance and the debit total."""
    assert statement._amount(".99") == 0.99 and statement._amount("1,069.00") == 1069.0 and statement._amount("") is None
    row = ("Transaction Date: 28/02/2026 | Description: CGST Folio Charges | Withdraw: .99 | Deposit: 0.00 | "
           "Total Amount: 278.23")
    assert statement._from_row(row)[3] == 0.99


def test_a_self_cash_deposit_is_cash():
    t = statement.Txn(date(2025, 11, 18), "CSHDEP 077 SELF", 2200.0, 5000.0, "C")
    assert statement._rule(t, "")[0] == "cash_deposit"


def test_names_in_narrations():
    who = lambda n: statement._who(statement.Txn(date(2026, 1, 1), n, 1.0, 1.0, "C"))
    assert who("UPI/CR/530421015674/Razorpay/RATN00001 56/3301/NRP30304233 TEJAS TUSHAR SHETH/8329494349@pt") == "Razorpay"
    assert who("UPI/DR/391540645894/TEJAS TUSHAR SHETH/UTIB0002137/9496/Sent using Paytm UPI/8329494349@pt") == "TEJAS TUSHAR SHETH"
    assert who("IMPSCR/532328023891/EQUITY CAPITAL ADVISORS INDIA/9176/XX0139/") == "EQUITY CAPITAL ADVISORS INDIA"
    assert who("CSHWDL 077 EKNATH BADSHAH") == "CSHWDL 077 EKNATH BADSHAH"


def test_round_sums_matching_by_chance_are_not_pass_through():
    pair = lambda amt: [statement.Txn(date(2026, 4, 1), "IMPSCR/1/ABC", amt, 1.0, "C"),
                        statement.Txn(date(2026, 4, 1), "UPI/DR/2/XYZ", amt, 1.0, "D")]
    assert statement._pass_through(pair(10000.0)) == [] and len(statement._pass_through(pair(28500.0))) == 1


def test_document_chat_states_one_cash_share():
    text = _parsik().replace("UPI/DR/12341/AJAY KUMAR/UNBA000BHPE/0288", "CSHDEP 077 CASH DEPOSIT").replace("UPI/DR/12343/AJAY KUMAR/UNBA000BHPE/0288", "CSHDEP 077 SELF")
    a = statement.analyse(text)
    body = a.doc_section("Analyse this statement")[1]
    assert "Cash deposits are" not in dict(a.doc_blocks)["FLAGS"]
    share = next(ln for ln in _doc_block(a, "BANKING SUMMARY").splitlines() if ln.startswith("| Cash share"))
    assert share.split("|")[2].strip() in body.split("#### CREDIT SIGNALS")[1]
