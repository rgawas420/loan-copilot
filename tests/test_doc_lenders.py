"""Document Chat: which lenders can fund this customer (app/rag/doc_lenders.py). The profile comes from what the
partner typed and the documents' figures (each with its source and status; bank credits are never income or
turnover), the lenders from New Chat's RM lists and rules engine; inferred figures never make a policy match, and
without a loan type or city the app asks."""
from app.rag import bankers, doc_calc, doc_lenders, lender_eligibility as le
from app.rag.bankers import Banker, Match
from tests.test_doc_chat_answer import FakeLLM, _ask, _setup, isolated  # noqa: F401  (isolated: autouse fixture)


def _fact(key, value, status="read and checked", period="AY 2025-26", source="itr.pdf, page 1", label=""):
    return doc_calc.Fact(id=key, key=key, label=label or key, value=value, unit="₹", period=period, source=source,
                         status=status)


def test_lender_questions_are_recognised():
    for q in ("Based on these documents, which banks can provide LAP to this customer?", "Which lenders can fund this profile?",
              "suggest suitable NBFCs", "Can any bank give a home loan to him?"):
        assert doc_lenders.wanted(q), q
    for q in ("What is the average monthly balance?", "Calculate FOIR",
              "Which lenders are in Goa?",                     # a question about an uploaded list's rows
              "Which lenders does this policy allow? Check the customer against the uploaded policy"):
        assert not doc_lenders.wanted(q), q


def test_a_salaried_profile_from_slips_and_inferred_emis():
    fields, basis = doc_lenders.profile({"loan_type": "Home Loan"}, [
        _fact("slip.net_pay_latest", 85000, period="2026-03", source="slip.pdf"),
        _fact("statement.salary_latest", 84000, status="inferred", source="hdfc.pdf; narration"),
        _fact("statement.emi:HDFC", 12000, status="inferred", source="hdfc.pdf"),
        _fact("statement.total_credits", 900000, status="computed", source="hdfc.pdf")])
    assert fields == {"loan_type": "Home Loan", "employment": "Salaried", "monthly_income": "₹85,000",
                      "existing_emi": "₹12,000"}
    status = {b.field: b.status for b in basis}
    assert status["monthly_income"] == "read and checked" and status["employment"] == "inferred"
    assert status["existing_emi"].startswith("inferred")


def test_bank_credits_are_never_income_or_turnover():
    fields, _ = doc_lenders.profile({}, [_fact("statement.total_credits", 9600000, status="computed"),
                                         _fact("statement.credits_by_month", 800000, status="computed")])
    assert "monthly_income" not in fields and "annual_turnover" not in fields


def test_a_self_employed_profile_from_the_itr_and_full_year_gst():
    fields, basis = doc_lenders.profile({"employment": "Self-employed"}, [
        _fact("itr.total_income:AY 2024-25", 1500000), _fact("itr.total_income:AY 2025-26", 1800000),
        _fact("gst.turnover:FY 2024-25", 7500000, status="computed from the returns", period="FY 2024-25",
              label="GST total outward supplies, FY 2024-25, 12 of 12 months"),
        _fact("gst.turnover:FY 2025-26", 2000000, status="inferred (part-year)", period="FY 2025-26",
              label="GST total outward supplies, FY 2025-26 — PART-YEAR, not an annual figure"),
        _fact("sanction.emi:Bajaj", 30000, status="read and checked (sanctioned; not proof of disbursement)")])
    assert fields["monthly_income"] == "₹1,50,000" and fields["annual_income"] == "₹18,00,000"     # latest AY
    assert fields["annual_turnover"] == "₹75,00,000"                                               # full year only
    assert fields["existing_emi"] == "₹30,000"
    assert {b.field: b.source for b in basis}["employment"] == "typed by the partner"


def test_typed_details_win_over_the_documents():
    fields, basis = doc_lenders.profile({"monthly_income": "₹2,00,000", "loan_type": "LAP"},
                                        [_fact("slip.net_pay_latest", 85000)])
    assert fields["monthly_income"] == "₹2,00,000"
    assert [b.source for b in basis if b.field == "monthly_income"] == ["typed by the partner"]


def _lender_kb(monkeypatch, results):
    calls = []
    top = [Banker(lender="Bank A", name="Asha RM", phone="9800000001", match="Strong", path="rm.xlsx", title="RM list",
                  recency=202610, priority=50)]
    monkeypatch.setattr(bankers, "find", lambda lt, city, *a, **k: calls.append((lt, city)) or
                        Match(loan_type=lt, city=city, top=top, also=["Bank B"]))
    monkeypatch.setattr(doc_lenders.le, "evaluate_all", lambda fields, lenders: results(fields, lenders))
    return calls


def test_without_a_city_the_app_asks_and_no_model_is_called(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    monkeypatch.setattr(doc_calc, "facts", lambda files, use_llm=True: ([_fact("itr.total_income:AY 2025-26", 1800000)], {}))
    calls = _lender_kb(monkeypatch, lambda f, l: [])
    _ask(c, sid, "Analyse these documents for a LAP loan.")
    n = len(llm.prompts)
    ev, text, _ = _ask(c, sid, "Which banks can fund this customer?")
    assert text.startswith("To match lenders I need the city") and "₹1,50,000" in text and "ITR total income" in text
    assert len(llm.prompts) == n and calls == []


def test_lenders_are_matched_with_the_rm_lists_and_rules_and_inferred_figures_stay_conditional(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    monkeypatch.setattr(doc_calc, "facts", lambda files, use_llm=True: (
        [_fact("statement.salary_latest", 90000, status="inferred", source="hdfc.pdf")], {}))
    seen = {}

    def results(fields, lenders):
        seen.update(fields=fields, lenders=lenders)
        return [{"lender": "Bank A", "outcome": le.ELIGIBLE, "label": le.LABELS[le.ELIGIBLE], "failed": [], "missing": [],
                 "deviations": []},
                {"lender": "Bank B", "outcome": le.NO_POLICY, "label": le.LABELS[le.NO_POLICY]}]
    calls = _lender_kb(monkeypatch, results)
    _ask(c, sid, "The customer is salaried, LAP needed in Pune.")
    ev, text, _ = _ask(c, sid, "Based on these documents, which banks can provide LAP to this customer?")
    assert calls == [("LAP", "Pune")] and seen["lenders"] == ["Bank A", "Bank B"]
    assert seen["fields"]["monthly_income"] == "₹90,000" and seen["fields"]["employment"] == "Salaried"
    p = llm.prompts[-1]
    assert "LENDER MATCHING (by the app; not an approval)" in p and "**Eligibility Gaps**" in p
    assert "| Bank A | Conditional Match - passes the loaded rules on inferred figures" in p     # never a policy match
    assert "rules are not loaded (nothing concluded about them): Bank B" in p
    assert "| Bank A | Asha RM | 9800000001 |" in p and "NOT GIVEN" in p and "CIBIL" in p
    meta = __import__("app.services.doc_chat_store", fromlist=["x"]).messages(u["id"], sid)[-1]["meta"]
    assert meta["lenders"]["outcomes"][0] == {"lender": "Bank A", "outcome": "eligible"}
    assert meta["lenders"]["inferred"] == ["monthly_income"]


def test_a_what_if_cibil_is_used_for_the_matching_but_not_stored(monkeypatch):
    c, u, sid, llm = _setup(monkeypatch)
    monkeypatch.setattr(doc_calc, "facts", lambda files, use_llm=True: ([], {}))
    seen = {}
    _lender_kb(monkeypatch, lambda f, l: seen.update(fields=f) or [])
    _ask(c, sid, "LAP in Pune for this customer. Customer's CIBIL score is 720.")
    _ask(c, sid, "What if the CIBIL is 780, which lenders can fund?")
    assert seen["fields"]["cibil"] == "780"
    from app.services import loan_cases
    assert loan_cases.cases(u["id"], loan_cases.doc_scope(sid))[0].facts["cibil"] == "720"


def test_the_matched_lenders_approved_values_are_checked_against_the_profile(monkeypatch):
    from contextlib import closing
    from app.services import policy_facts
    policy_facts.import_csv(
        "lender,product,fact,value,customer_category,source,source_url,source_type\n"
        "HDFC Bank,LAP,roi,9.50%,,HDFC LAP page,https://www.hdfcbank.com/lap,lender_official\n"
        "HDFC Bank,LAP,min_cibil,750,,HDFC LAP policy.pdf,,\n"
        "HDFC Bank,LAP,min_cibil,650,Self-Employed,HDFC LAP policy.pdf,,\n"
        "ICICI Bank,LAP,min_cibil,700,,ICICI LAP page,https://www.icicibank.com/lap,lender_official\n"
        "Axis Bank,LAP,min_cibil,600,,Axis LAP policy.pdf,,\n")
    policy_facts.approve([f["fact_id"] for f in policy_facts.listing("pending")])
    with closing(policy_facts._db()) as db:
        db.execute("UPDATE policy_facts SET missing_since='2026-11-01T00:00:00' WHERE source_url LIKE '%icici%'")
        db.commit()
    monkeypatch.setattr(doc_calc, "facts", lambda files, use_llm=True: ([], {}))
    _lender_kb(monkeypatch, lambda f, l: [
        {"lender": "HDFC Bank", "outcome": le.NOT_ELIGIBLE, "label": le.LABELS[le.NOT_ELIGIBLE], "failed": ["CIBIL"]},
        {"lender": "ICICI Bank", "outcome": le.NO_POLICY, "label": le.LABELS[le.NO_POLICY]}])
    monkeypatch.setattr(bankers, "find", lambda lt, city, *a, **k: Match(loan_type=lt, city=city, top=[],
                                                                            also=["HDFC Bank", "ICICI Bank"]))
    try:
        out = doc_lenders.run({"loan_type": "LAP", "property_location": "Pune", "employment": "Salaried",
                               "cibil": "720", "loan_amount": "₹50,00,000", "tenure": "15 years"}, [], use_llm=False)
        _, text = out.section()
    finally:
        policy_facts.delete([f["fact_id"] for f in policy_facts.listing()])
    assert "APPROVED LENDER VALUES" in text and "Axis" not in text          # only the matched lenders
    assert "| HDFC Bank | Minimum CIBIL | 750 | Does not meet (CIBIL 720 vs minimum 750) | HDFC LAP policy.pdf |" in text
    assert "| 650 |" not in text                                            # a self-employed value: not this customer
    roi = next(ln for ln in text.splitlines() if "| HDFC Bank | Rate of interest |" in ln)
    assert "HDFC LAP page (https://www.hdfcbank.com/lap)" in roi and "EMI (app's calculation) for ₹50,00,000 over 15 years" in roi
    icici = next(ln for ln in text.splitlines() if "| ICICI Bank | Minimum CIBIL |" in ln)
    assert "Meets (CIBIL 720 vs minimum 700)" in icici and "Check with the lender: the official page no longer states it" in icici
    assert "rules are not loaded but who have approved values below" in text and "ICICI Bank" in text
    assert "nothing concluded about them" not in text
