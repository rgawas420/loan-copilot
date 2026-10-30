"""Document Chat answers as PDF reports: one header and footer for every document type and page, the body from the
answer (numbered sections, tables, sources), and only the owner's own answers."""
import uuid

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services import accounts, doc_chat_report as report, doc_chat_store as store

BANK = """YOT LOGISTICS · Current Account · 01 Apr 2026 to 30 Jun 2026

**Summary:** ABB ₹3,96,648 [D1]; BTO per month ₹11,39,404.

### Monthly credits and debits
| Month | Credits (no.) | Credit amount | Debits (no.) | Debit amount | Month-end balance | ABB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
""" + "\n".join(f"| M{i} | {i} | ₹{i},00,000 | {i} | ₹{i},10,000 | ₹{i},20,000 | ₹{i},30,000 |" for i in range(1, 60)) + """

### Points to check
- Overdrawn on 31 days [D2]
"""
SOURCES = [{"ref": "D1", "file": "Statement_Apr-Jun.pdf", "label": "Page 3", "excerpt": "Closing balance 3,96,648"},
           {"ref": "D2", "file": "Statement_Apr-Jun.pdf", "label": "Page 9", "excerpt": "OD limit exceeded"}]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "doc_chat_dir", tmp_path / "doc_chat")
    monkeypatch.setattr(s, "doc_chat_db", tmp_path / "doc_chat.db")
    monkeypatch.setattr(s, "doc_chat_enabled", True)


def _user(admin=False):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"dr-{uuid.uuid4().hex[:8]}@example.com", "name": "Asha Rao",
                                           "password": "correct-horse"})
    u = r.json()["user"]
    if admin and u["role"] != "admin":
        accounts.update_user(u["id"], -1, role="admin")
    elif not admin and u["role"] == "admin":              # the very first account is an admin: take another one
        return _user(admin)
    return c, u


def _chat(question="Calculate ABB and BTO from the bank statement", answer=BANK, sources=SOURCES, admin=True):
    c, u = _user(admin)
    sid = c.post("/api/doc-chat/sessions", json={}).json()["id"]
    store.add_message(u["id"], sid, "user", question)
    mid = store.add_message(u["id"], sid, "assistant", answer, sources, {"unsupported": ["₹9,99,999"]})
    return c, sid, mid


def _frame_text(page):
    """The header and footer bands' words: everything above the body's top or below its bottom."""
    h = page.rect.height
    return [w[4] for w in page.get_text("words") if w[3] < report.TOP - 10 or w[1] > h - report.BOTTOM + 5]


def test_an_answer_downloads_as_a_branded_report():
    c, sid, mid = _chat()
    r = c.get(f"/api/doc-chat/sessions/{sid}/messages/{mid}/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert 'filename="9paisa-Bank-Statement-Analysis-Report-' in r.headers["content-disposition"]
    doc = pymupdf.open("pdf", r.content)
    assert doc.page_count >= 2 and doc.metadata["title"] == "Bank Statement Analysis Report"
    text = "".join(p.get_text() for p in doc)
    for want in ("Bank Statement Analysis Report", "02 | Question", "Calculate ABB and BTO", "03 | Answer",
                 "04 | Monthly credits and debits", "05 | Points to check", "06 | Sources and document trail",
                 "₹3,96,648", "Closing balance 3,96,648", "Page 9", "₹9,99,999", "Asha Rao", "Not a credit approval"):
        assert want in text, want
    for i, page in enumerate(doc):                                    # the same header and footer on every page
        frame = " ".join(_frame_text(page))
        assert "9PAISA | CREDIT INTELLIGENCE" in frame and f"Page {i + 1} of {doc.page_count}" in frame
        assert "9paisa.com" in frame and "9P-DC-" in frame
        assert page.get_images(), "the logo"


def test_the_header_and_footer_never_change_with_the_document():
    pages = {}
    for q, a, kind in [("Calculate ABB from the bank statement", BANK, "Bank Statement Analysis Report"),
                       ("Summarise the GSTR-3B turnover", "### Turnover\n| Month | 3.1(a) |\n| --- | --- |\n| Apr | ₹10 lakh |",
                        "GST Return Analysis Report"),
                       ("What is the PAT in the ITR?", "PAT was ₹12 lakh.", "Income Tax Return Analysis Report"),
                       ("What does this say?", "It is a letter.", "Document Analysis Report")]:
        c, sid, mid = _chat(q, a, [])
        doc = pymupdf.open("pdf", c.get(f"/api/doc-chat/sessions/{sid}/messages/{mid}/pdf").content)
        assert doc.metadata["title"] == kind
        page = doc[0]
        h = page.rect.height
        frame = [(round(w[0]), round(w[1]), w[4]) for w in page.get_text("words")
                 if (w[3] < report.TOP - 10 or w[1] > h - report.BOTTOM + 5) and not w[4][0].isdigit()
                 and not w[4].startswith("9P-")]                      # the report's own id, date and page count vary
        pages[kind] = frame
    first = next(iter(pages.values()))
    assert first and all(f == first for f in pages.values())


def test_earlier_pages_shading_is_not_painted_again():
    """pymupdf's Story repaints earlier pages' CSS backgrounds on later pages: the report paints its own."""
    c, sid, mid = _chat()
    doc = pymupdf.open("pdf", c.get(f"/api/doc-chat/sessions/{sid}/messages/{mid}/pdf").content)
    label = report.SHADES["k"]
    shaded = [sum(1 for d in p.get_drawings() if d.get("fill") and all(abs(a - b) < .01 for a, b in zip(d["fill"], label)))
              for p in doc]
    assert shaded[0] >= 6 and shaded[1:] == [0] * (len(shaded) - 1)      # the details table's label cells: page 1 only


def _pdf_text(c, sid, mid, query=""):
    r = c.get(f"/api/doc-chat/sessions/{sid}/messages/{mid}/pdf{query}")
    assert r.status_code == 200
    doc = pymupdf.open("pdf", r.content)
    return doc, "".join(p.get_text() for p in doc)


def test_a_non_admin_report_has_the_whole_answer_and_no_sources():
    c, sid, mid = _chat(admin=False)
    for query in ("", "?sources=true", "?sources=1&with_sources=true&role=admin"):   # parameters change nothing
        doc, text = _pdf_text(c, sid, mid, query)
        for gone in ("Sources and document trail", "Passage used", "Cited as", "Statement_Apr-Jun.pdf",
                     "Closing balance 3,96,648", "OD limit exceeded", "Page 9", "[D1]", "[D2]", "D1", "D2"):
            assert gone not in text, gone
        for kept in ("Bank Statement Analysis Report", "02 | Question", "Calculate ABB and BTO",
                     "04 | Monthly credits and debits", "05 | Points to check", "Overdrawn on 31 days",
                     "₹3,96,648", "₹59,00,000", "₹9,99,999", "Not a credit approval", "Important:"):
            assert kept in text, kept
        assert "06 |" not in text                                            # no section after the answer's own
        assert all("9PAISA | CREDIT INTELLIGENCE" in " ".join(_frame_text(p)) for p in doc)


def test_an_admin_report_has_only_the_real_sources_and_can_leave_them_out():
    c, sid, mid = _chat()
    _, text = _pdf_text(c, sid, mid)
    assert "06 | Sources and document trail" in text and text.count("Statement_Apr-Jun.pdf") >= 3
    assert "D3" not in text                                                  # the two it has, none invented
    _, without = _pdf_text(c, sid, mid, "?sources=false")
    assert "Sources and document trail" not in without and "Closing balance 3,96,648" not in without
    assert "₹3,96,648" in without and "05 | Points to check" in without


def test_the_history_gives_sources_to_admins_only():
    c, sid, mid = _chat(admin=False)
    got = c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"]
    assert got[1]["sources"] == [] and "[D1]" in got[1]["text"]             # the stored answer itself is unchanged
    c, sid, mid = _chat()
    assert c.get(f"/api/doc-chat/sessions/{sid}/messages").json()["messages"][1]["sources"] == SOURCES


def test_only_my_own_answers():
    c, sid, mid = _chat()
    other, _ = _user()
    assert other.get(f"/api/doc-chat/sessions/{sid}/messages/{mid}/pdf").status_code == 404
    assert c.get(f"/api/doc-chat/sessions/{sid}/messages/{mid - 1}/pdf").status_code == 404     # a question
    assert c.get(f"/api/doc-chat/sessions/{sid}/messages/999999/pdf").status_code == 404
    assert TestClient(app).get(f"/api/doc-chat/sessions/{sid}/messages/{mid}/pdf").status_code == 401


def test_sections_follow_the_answers_own_headings():
    assert report.sections("Just text.") == [("Answer", "Just text.")]
    got = report.sections("Lead\n\n## One\na\n### Sub\nb\n## **Two**\n```\n## not a heading\n```")
    assert [t for t, _ in got] == ["Answer", "One", "Two"] and "### Sub" in got[1][1] and "## not a heading" in got[2][1]
    assert [t for t, _ in report.sections("### Only\nx")] == ["Only"]


def test_the_title_follows_the_document_type():
    assert report.kind("", "", ["GSTR3B_Apr.pdf"]) == "GST Return Analysis"
    assert report.kind("", "", ["ITR-V 2025.pdf"]) == "Income Tax Return Analysis"
    assert report.kind("", "", ["CIBIL report.pdf"]) == "Credit Bureau Report Analysis"
    assert report.kind("check the balance sheet", "", ["fy25.pdf"]) == "Financial Statement Analysis"
    assert report.kind("", "", ["Sanction letter HDFC.pdf"]) == "Loan Document Review"
    assert report.kind("", "GST is mentioned once", ["Bank statement SBI.pdf"]) == "Bank Statement Analysis"
    assert report.kind("hello", "world", ["scan.pdf"]) == "Document Analysis"
