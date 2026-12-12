"""Very large documents in Document Chat: every transaction of a statement read whatever its size, with its page;
lookups over all transactions; the text budget in the model's terms; a manifest of the pages read; and coverage
said truthfully. Expected figures come from the generator below (every amount is known before the text is
written), never from what the parser read."""
import time
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.rag import context_budget as cb, doc_coverage, statement
from app.services.doc_chat_process import manifest_of

ROWS_PER_PAGE = 12
SPECIAL = "ZENITH MOTORS PVT LTD"


def make_statement(rows: int, special_at=None):
    """(text, expected): a labelled-row statement (the layout of the real 63-page ICICI file) of `rows`
    transactions, a "Page n" line every ROWS_PER_PAGE rows; every third a credit."""
    special_at = rows - 1 if special_at is None else special_at
    bal, day = 500000.00, date(2024, 4, 1)
    lines, cr, dr, pages = [], 0.0, 0.0, {}
    for i in range(rows):
        if i % ROWS_PER_PAGE == 0:
            lines.append(f"Page {i // ROWS_PER_PAGE + 1}")
        if i and i % 3 == 0:
            day += timedelta(days=1)
        credit = i % 3 == 0
        amt = round(10000 + (i % 97) * 13.25, 2) if credit else round(1000 + (i % 89) * 7.5, 2)
        bal = round(bal + amt if credit else bal - amt, 2)
        cr, dr = (cr + amt, dr) if credit else (cr, dr + amt)
        who = SPECIAL if i == special_at else f"NEFT/VENDOR{i % 50:02d}/INV{i:06d}"
        col = f"Deposit (Cr): {amt:.2f}" if credit else f"Withdrawal (Dr): {amt:.2f}"
        lines.append(f"S.no: {i + 1} | Transaction ID: S{i:07d} | Transaction date: {day:%d-%b-%Y} | "
                     f"Description: {who} | {col} | Available Balance: {bal:.2f}")
        pages[i] = i // ROWS_PER_PAGE + 1
    return "\n".join(lines) + "\n", {"rows": rows, "credits": round(cr, 2), "debits": round(dr, 2), "closing": bal,
                                     "first": date(2024, 4, 1), "last": day, "pages": pages,
                                     "special_page": pages[special_at]}


@pytest.mark.parametrize("rows,chars", [(470, 80_000), (1_180, 200_000), (2_350, 400_000), (6_500, 1_100_000)])
def test_every_transaction_of_a_statement_of_any_size_is_read(rows, chars):
    text, exp = make_statement(rows)
    assert len(text) >= chars * 0.9                       # the size band this case stands for
    t0 = time.perf_counter()
    txns, unreconciled = statement.parse(text)
    took = time.perf_counter() - t0
    assert len(txns) == exp["rows"] and unreconciled == 0
    assert round(sum(t.amount for t in txns if t.direction == "C"), 2) == exp["credits"]
    assert round(sum(t.amount for t in txns if t.direction == "D"), 2) == exp["debits"]
    assert txns[0].when == exp["first"] and txns[-1].when == exp["last"] and txns[-1].balance == exp["closing"]
    for i in (0, rows // 2, rows - 1):                    # beginning, middle and end, with their pages
        assert txns[i].page == exp["pages"][i]
    assert took < 30


def test_the_whole_period_figures_come_from_every_transaction():
    text, exp = make_statement(2_350)
    a = statement.analyse(text, use_llm=False)
    assert len(a.txns) == exp["rows"]
    monthly = {}
    for t in a.txns:
        monthly.setdefault((t.when.year, t.when.month), 0.0)
        monthly[(t.when.year, t.when.month)] += t.amount if t.direction == "C" else 0.0
    assert len(monthly) >= 25                             # 2,350 rows at three a day: over two years of months
    assert any(r.name.startswith("ABB") and r.value for r in a.results)


def test_a_page_read_twice_is_reported_never_counted_silently():
    text, exp = make_statement(120)
    pages = text.split("Page ")
    doubled = "Page ".join(pages[:4] + [pages[3]] + pages[4:])      # page 3 printed twice
    txns, unreconciled = statement.parse(doubled)
    # the balance jumps back once, at the repeat; the next page carries on from the repeat's last balance
    assert len(txns) == exp["rows"] + ROWS_PER_PAGE and unreconciled == 1
    from app.rag import doc_calc
    notes = doc_calc._statement_facts({"id": "x", "name": "big.pdf"}, statement.analyse(doubled), lambda *a: None)
    assert any("12 entries repeat an earlier one exactly" in n for n in notes)


def test_a_lookup_searches_every_transaction_and_gives_the_page():
    text, exp = make_statement(6_500, special_at=6_480)
    txns, _ = statement.parse(text)
    hit = statement.find(txns, "Find the payment to Zenith Motors")
    assert len(hit.txns) == 1 and hit.txns[0].page == exp["special_page"] == 541
    title, body = hit.section("big.pdf")
    assert "All 6500 transactions of the statement (pages 1 to 542) were searched" in body
    assert f"| {hit.txns[0].when:%d %b %Y} | 541 | {SPECIAL}" in body
    assert statement.find(txns, "What is the ABB?") is None              # nothing named: not a lookup


def test_a_lookup_by_amount_and_month():
    text, _ = make_statement(600)
    txns, _ = statement.parse(text)
    want = txns[300]
    hit = statement.find(txns, f"which transactions were {want.amount:,.2f} in {want.when:%B %Y}")
    assert want in hit.txns and all(t.when.month == want.when.month for t in hit.txns)


# ------------------------------------------------------------------ the budget in the model's terms
def test_windows_and_input_caps():
    assert cb.window("gpt-5-mini") == 400_000 and cb.input_cap("gpt-5") == 272_000
    assert cb.window("openai/gpt-oss-120b") == 131_072
    assert cb.window("some-new-model") == cb.DEFAULT_WINDOW
    # the gpt-6 family (OpenAI retired gpt-5 / gpt-5-mini on 2026-12-12) is never squeezed into the 32k default
    assert cb.window("gpt-6.2-astra") == 400_000 and cb.input_cap("gpt-6.2-sol") == 272_000
    assert cb.window("gpt-5.5") == 400_000 and cb.input_cap("gpt-5.4-mini") == 272_000


def test_gpt_6_models_get_the_reasoning_setting_not_a_temperature():
    from app.rag import providers
    p = providers.REGISTRY["openai"]
    for model in ("gpt-6.2-astra", "gpt-6.2-sol", "gpt-5.5", "gpt-5.4-mini"):
        params = providers._params(p, "rag", model, None)
        assert "reasoning_effort" in params and "temperature" not in params, model
    assert (p.fast, p.answer) == ("gpt-5.4-mini", "gpt-5.5")     # never the retired gpt-5 / gpt-5-mini


def test_what_fits_each_model():
    # gpt-5: min(400,000 − 7,000, 272,000) − (30,000 ÷ 3 + 1) − 2,000 = 259,999 tokens × 3 = 779,997 characters
    assert cb.fits("gpt-5", 7000, 30_000) == 779_997
    # gpt-oss-120b: 131,072 − 7,000 − 10,001 − 2,000 = 112,071 tokens × 3 = 336,213 characters
    assert cb.fits("openai/gpt-oss-120b", 7000, 30_000) == 336_213


@pytest.mark.parametrize("setting,chars,limited_by,fallback", [
    (100_000, 100_000, "setting", 100_000), (200_000, 200_000, "setting", 200_000),
    (300_000, 300_000, "setting", 300_000), (1_000_000, 779_997, "model", 336_213)])
def test_the_setting_is_a_ceiling_the_models_can_lower(monkeypatch, setting, chars, limited_by, fallback):
    from app.rag import llm
    monkeypatch.setattr(llm, "provider", lambda: "openai")
    monkeypatch.setattr(llm, "fallback_provider", lambda: "groq")
    monkeypatch.setattr(llm, "model_for", lambda kind, prov=None: "gpt-5" if prov == "openai" else "openai/gpt-oss-120b")
    b = cb.plan(setting, 7000, 30_000)
    assert (b.chars, b.limited_by, b.fallback_chars) == (chars, limited_by, fallback)
    assert b.meta()["est_tokens"] == chars // 3 + 1


# ------------------------------------------------------------------ manifest and coverage
def test_the_manifest_names_pages_without_text():
    P = lambda page, text="", rows=(), ocr=False: SimpleNamespace(page=page, text=text, rows=list(rows), ocr=ocr)
    parts = [P(1, "Account statement"), P(2, "rows"), P(4, "scanned", ocr=True), P(5, rows=["Date: 1 | Amount: 2"])]
    m = manifest_of(parts, 6, "x" * 500, [1, 2, 3])
    assert m == {"pages": 6, "pages_read": 4, "chars": 500, "chunks": 3, "ocr_pages": [4], "tables": 1,
                 "pages_without_text": [3, 6]}


def _coverage(monkeypatch, text, chunks, man, question, passages, whole=False):
    from app.rag import doc_calc, doc_chat_search
    from app.services import doc_chat_process
    monkeypatch.setattr(doc_chat_search, "full_text", lambda f: text)
    monkeypatch.setattr(doc_chat_search, "_load", lambda f: (chunks, None))
    monkeypatch.setattr(doc_chat_process, "manifest", lambda f: man)
    doc_calc._analyses.clear()
    return doc_coverage.report([{"id": "f1", "name": "big.pdf", "extractor_version": 1}], passages, question, whole)[1]


def test_coverage_says_when_only_passages_were_given(monkeypatch):
    text, exp = make_statement(1_180)
    chunks = [{"label": f"Page {i}", "text": "t"} for i in range(1, 400)]
    ps = [SimpleNamespace(file_id="f1", label=f"Page {p}") for p in (3, 4, 5, 60)]
    man = {"pages": 99, "pages_without_text": [12, 13, 14, 40], "ocr_pages": [7]}
    body = _coverage(monkeypatch, text, chunks, man, "Find Zenith Motors", ps)
    assert "99 page(s); 95 with text; NO TEXT on page(s) 12–14, 40" in body
    assert "1 page(s) read by OCR" in body
    assert "4 of 399 passages (search results) from page(s) 3–5, 60; the rest of the text was NOT given to you" in body
    assert f"the app read ALL {exp['rows']} transactions, 01 Apr 2024 to {exp['last']:%d %b %Y} (pages 1–99)" in body


def test_coverage_of_a_whole_document_and_a_period_outside_it(monkeypatch):
    text, exp = make_statement(470)                       # 01 Apr 2024 to 26 Aug 2024
    body = _coverage(monkeypatch, text, [{"label": "Page 1", "text": "t"}], {}, "Total credits in July 2024 and March 2026?",
                     [], whole=True)
    assert "the WHOLE extracted text" in body
    assert "the question names Mar 2026, outside the statement's dates" in body and "Jul 2024" not in body.split("names")[1]


def test_coverage_of_an_old_file_uses_its_page_lines(monkeypatch):
    text = "Page 1\nhello\nPage 2\nworld\nPage 4\nend\n"
    body = _coverage(monkeypatch, text, [{"label": "Page 1", "text": "t"}], {}, "what?", [], whole=True)
    assert "NO TEXT on page(s) 3" in body


def test_financial_year_questions_name_twelve_months():
    assert doc_coverage.asked_months("ABB for FY 2025-26")[0] == (2025, 4)
    assert len(doc_coverage.asked_months("ABB for FY 2025-26")) == 12


def test_paid_to_means_debits_and_received_from_credits():
    """On the real 63-page statement "EMI paid to Bajaj Finance" once listed six loan credits FROM Bajaj Finance
    (they named both words; the EMI debits read "BAJAJ_AUTO_CD"): the question's direction now decides."""
    rows = [f"Page 1"] + [
        f"S.no: {i} | Transaction date: {i:02d}-Apr-2026 | Description: {d} | {col}: {amt:.2f} | Available Balance: {bal:.2f}"
        for i, (d, col, amt, bal) in enumerate([
            ("RTGS-BAJAJ FINANCE LIMITED", "Deposit (Cr)", 250000, 350000), ("CMS/BAJAJ_AUTO_CD_SME", "Withdrawal (Dr)", 1102, 348898),
            ("NEFT/VENDOR A", "Withdrawal (Dr)", 1000, 347898), ("NEFT/VENDOR B", "Withdrawal (Dr)", 1000, 346898),
            ("NEFT/VENDOR C", "Withdrawal (Dr)", 1000, 345898), ("NEFT/VENDOR D", "Withdrawal (Dr)", 1000, 344898),
            ("NEFT/VENDOR E", "Withdrawal (Dr)", 1000, 343898), ("NEFT/VENDOR F", "Withdrawal (Dr)", 1000, 342898),
            ("NEFT/VENDOR G", "Withdrawal (Dr)", 1000, 341898), ("CMS/BAJAJ_AUTO_CD_SME", "Withdrawal (Dr)", 1102, 340796)], 1)]
    txns, _ = statement.parse("\n".join(rows))
    paid = statement.find(txns, "Find the EMI paid to Bajaj Finance")
    assert [(t.direction, t.amount) for t in paid.txns] == [("D", 1102.0), ("D", 1102.0)]
    got = statement.find(txns, "payments received from Bajaj Finance")
    assert [(t.direction, t.amount) for t in got.txns] == [("C", 250000.0)]
