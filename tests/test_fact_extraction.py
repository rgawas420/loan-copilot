"""Policy facts read from rate sheets / eligibility notes: only values that occur in the document survive, OCR
noise is tolerated, every kept fact is PENDING with its quote, and a document is read once per version."""
import uuid
from contextlib import closing

from fastapi.testclient import TestClient

import app.services.fact_extraction as fe
from app.main import app
from app.services import accounts, policy_facts

OCR = """Source: Poonawalla Machine Loan PAN India.png | Page 1
Upto Loan Amount 10 Cr   Upto100%Funding
Average ROl Range 14%   CIBILscore650+
Tenure Upto 6 Years   ProcessingFee 2%+GST"""


def _doc(path=None, sha="s1", bank="Poonawalla Fincorp", product="Machinery Loan", text=OCR):
    return {"path": path or f"test-{uuid.uuid4().hex[:6]}.png", "sha": sha, "bank": bank, "product": product,
            "doc_type": "Rate sheet", "text": text}


def P(**kw):
    return fe.ProposedFact(**kw)


def test_values_must_occur_in_the_text_despite_ocr_noise():
    t = fe._norm(OCR)
    ok, why = fe.check(P(fact="roi", value="14%", quote="ROI Range 14%"), _doc(), t)   # ROl / ROI folded
    assert why is None and ok["lender"] == "Poonawalla Fincorp" and ok["product"] == "Machinery Loan"
    assert fe.check(P(fact="min_cibil", value="650+", quote="CIBIL score 650+"), _doc(), t)[1] is None  # lost spaces
    assert "not in the text" in fe.check(P(fact="roi", value="12.5%"), _doc(), t)[1]      # invented value
    assert fe.check(P(fact="roi", value="14%", quote="ROI is 14% flat"), _doc(), t)[1] == "quote not in the text"
    assert "unknown fact" in fe.check(P(fact="colour", value="14%"), _doc(), t)[1]
    assert fe.check(P(fact="payout", value="14%"), _doc(), t)[1].startswith("unknown fact")  # payouts: grids only
    assert fe.check(P(fact="roi", value="TBD"), _doc(text=OCR + " TBD"), fe._norm(OCR + " TBD"))[1] == "no value"
    assert fe.check(P(fact="roi", value="14%"), _doc(bank=""), t)[1] == "lender unknown"


class FakeLLM:
    def __init__(self, facts):
        self.facts, self.calls = facts, 0


def _run(monkeypatch, doc, facts, **kw):
    fake = FakeLLM(facts)

    def call(llm, prompt, wait):
        fake.calls += 1
        assert doc["text"][:40] in prompt and "unknown" not in prompt.split("TEXT:")[0].split("filed under")[1][:20]
        return fe.Proposed(facts=fake.facts)
    monkeypatch.setattr(fe, "documents", lambda paths=None: [doc])
    monkeypatch.setattr(fe, "_call", call)
    return fe.extract(llm=fake, **kw), fake


def _rows(path):
    with closing(policy_facts._db()) as db:
        return [dict(r) for r in db.execute("SELECT * FROM policy_facts WHERE source=?", (path,))]


def test_kept_facts_are_pending_with_their_quote_and_read_once(monkeypatch):
    doc = _doc()
    facts = [P(fact="roi", value="14%", quote="ROl Range 14%"), P(fact="max_amount", value="10 Cr"),
             P(fact="min_cibil", value="700+")]                                  # 700+ is not in the text
    report, fake = _run(monkeypatch, doc, facts)
    assert report["added"] == 2 and report["rejected"] == 1 and report["files"][0]["rejected"] == {"value": 1}
    rows = _rows(doc["path"])
    assert {r["status"] for r in rows} == {"pending"} and {r["by"] for r in rows} == {fe.BY}
    assert next(r for r in rows if r["fact"] == "roi")["evidence"] == "ROl Range 14%"
    assert rows[0]["page"] == "OCR text"
    again, fake2 = _run(monkeypatch, doc, facts)                                  # same version: not read again
    assert again["skipped"] == 1 and fake2.calls == 0
    forced, _ = _run(monkeypatch, doc, facts, force=True)                         # forced: no duplicate rows
    assert forced["added"] == 0 and len(_rows(doc["path"])) == 2
    changed, _ = _run(monkeypatch, {**doc, "sha": "s2"}, facts)                   # a new version is read again
    assert changed["documents"] == 1


def test_a_failed_document_is_reported_and_retried_next_time(monkeypatch):
    doc = _doc()
    monkeypatch.setattr(fe, "documents", lambda paths=None: [doc])
    monkeypatch.setattr(fe, "_call", lambda llm, prompt, wait: (_ for _ in ()).throw(RuntimeError("boom")))
    report = fe.extract(llm=object())
    assert report["errors"] == 1 and "boom" in report["files"][0]["error"]
    monkeypatch.setattr(fe, "_call", lambda llm, prompt, wait: fe.Proposed(facts=[P(fact="tenure", value="6 Years")]))
    assert fe.extract(llm=object())["added"] == 1                                 # not marked done after a failure


def test_rate_limits_are_waited_out(monkeypatch):
    waits, attempts = [], []

    class RateLimitError(Exception):
        pass

    def structured(llm, schema, prompt):
        attempts.append(1)
        if len(attempts) < 3:
            raise RateLimitError("Rate limit reached. Please try again in 2.5s")
        return fe.Proposed()
    monkeypatch.setattr("app.rag.llm.structured", structured)
    assert fe._call(object(), "p", waits.append).facts == []
    assert waits == [5.5, 5.5]


def test_admin_can_start_a_run_and_see_its_status(monkeypatch):
    monkeypatch.setattr(fe, "extract", lambda force=False, progress=None: {"documents": 0, "skipped": 0, "proposed": 0,
                                                                            "added": 0, "rejected": 0, "errors": 0, "files": []})
    c = TestClient(app)
    u = c.post("/api/auth/register", json={"email": f"fx-{uuid.uuid4().hex[:8]}@example.com", "name": "Fx",
                                           "password": "correct-horse"}).json()["user"]
    accounts.update_user(u["id"], -1, role="admin")
    assert c.post("/api/admin/kb/facts/extract").status_code == 200
    import time
    for _ in range(100):
        s = c.get("/api/admin/kb/facts/extract").json()
        if not s["running"]:
            break
        time.sleep(0.05)
    assert s["report"]["added"] == 0 and s["by"].startswith("fx-")


CHOLA = """APPLICANT CIBIL Minimum675forloansupto10Lakh Minimum725forloans>10Lakh
Lap ROI- 9.25% - 10.50%  Salary>75K FOIR 70%  Loan 35 Lakh to 75 Lakh"""


def test_labels_are_not_conditions_and_amount_bands_are_read():
    t = fe._norm(CHOLA)
    d = _doc(bank="Cholamandalam (Chola)", product="LAP", text=CHOLA)
    low, _ = fe.check(P(fact="min_cibil", value="675", amount_band="upto10Lakh", quote="Minimum675forloansupto10Lakh"), d, t)
    high, _ = fe.check(P(fact="min_cibil", value="725", amount_band=">10Lakh"), d, t)
    assert (low["amount_min"], low["amount_max"]) == (None, 1e6) and (high["amount_min"], high["amount_max"]) == (1e6, None)
    mid, _ = fe.check(P(fact="roi", value="9.25% - 10.50%", amount_band="35 Lakh to 75 Lakh"), d, t)
    assert (mid["amount_min"], mid["amount_max"]) == (3.5e6, 7.5e6)
    invented, _ = fe.check(P(fact="roi", value="9.25% - 10.50%", amount_band="up to 5 Cr"), d, t)
    assert invented["amount_max"] is None                                       # not in the text: no band
    for label in ("Lap ROI", "ROI", "PF", "Loan Amout", "Standard Norms", "LAP", "Minimum Credit Parametrs"):
        row, _ = fe.check(P(fact="roi", value="9.25% - 10.50%", condition=label), d, t)
        assert row["customer_category"] == "", label
    real, _ = fe.check(P(fact="foir", value="70%", condition="Salary>75K"), d, t)
    assert real["customer_category"] == "Salary>75K"
    assert fe.band("50 Lakh") is None and fe.band("") is None                   # no direction: not guessed


def test_an_amount_band_given_as_the_condition_is_moved_and_amount_facts_keep_their_own_range():
    t = fe._norm(CHOLA)
    d = _doc(bank="Cholamandalam (Chola)", product="LAP", text=CHOLA)
    row, _ = fe.check(P(fact="min_cibil", value="675", condition="loansupto10Lakh"), d, t)
    assert (row["customer_category"], row["amount_max"]) == ("", 1e6)
    salary, _ = fe.check(P(fact="foir", value="70%", condition="Salary>75K"), d, t)
    assert salary["customer_category"] == "Salary>75K" and salary["amount_min"] is None    # income, not loan amount
    amt, _ = fe.check(P(fact="max_amount", value="75 Lakh", amount_band="35 Lakh to 75 Lakh"), d, t)
    assert (amt["amount_min"], amt["amount_max"]) == (None, None)


def test_currency_marks_are_ignored_but_words_ending_in_rs_are_kept():
    t = fe._norm("Tenure up to 30 years. Fee Rs. 5,000 or Rs 7,500")
    assert fe._occurs("30 years", t) and fe._occurs("5,000", t) and fe._occurs("₹7,500", t)
