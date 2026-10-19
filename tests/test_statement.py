"""Bank statement analysis from an upload: both text layouts parse, direction comes from the running balance or
the columns, multi-page statement tables keep their header, every credit gets a category, and ABB / BTO / cheques
/ EMIs / flags are computed by the app; anything that does not reconcile is reported."""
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
