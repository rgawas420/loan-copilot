"""Document Chat policy checks (app/rag/doc_policy.py): conditions are kept only when the uploaded policy states
them (quote in the text, threshold in the quote), the customer's figures are checked like calculation inputs,
and the statuses follow from the comparisons: an inferred figure or a condition for another customer type never
confirms a match, missing figures are "could not be verified", never a pass or a fail."""
import pytest

from app.rag import doc_calc, doc_policy, llm as llm_mod, statement
from app.rag.doc_calc import Pick, Value
from app.rag.doc_policy import Check, Condition, Cond, PolicyRead, ProfilePlan
from app.services import doc_chat_store as store
from tests.test_doc_calc import _statement
from tests.test_doc_chat_answer import FakeLLM, _ask, _setup, isolated  # noqa: F401  (isolated: autouse fixture)

POLICY = b"""ABC Finance - Home Loan Policy (Version 3.2, effective 01-Apr-2026)
Eligibility criteria
Minimum net monthly income: Rs. 25,000 for salaried applicants.
Self-employed: minimum income Rs. 6,00,000 p.a.
Minimum CIBIL score of 700.
Maximum FOIR 50%.
Age: 21 years to 60 years at loan maturity.
Processing fee 1% of loan amount. Rate of interest 8.75% p.a. Tenure up to 30 years.
"""
POLICY_B = b"""XYZ Bank Home Loan eligibility policy
Minimum CIBIL score 750. Maximum FOIR 55%. Rate of interest 9% p.a. Processing fee 0.5%. Tenure 25 years.
Age at maturity up to 65 years.
"""


def _reading(quote_page="P1"):
    return PolicyRead(lender="ABC Finance", product="Home Loan", version="3.2, effective 01-Apr-2026", conditions=[
        Cond(parameter="min_cibil", value="700", passage=quote_page, quote="Minimum CIBIL score of 700"),
        Cond(parameter="max_foir", value="50%", passage=quote_page, quote="Maximum FOIR 50%"),
        Cond(parameter="min_age", value="21 years", passage=quote_page, quote="21 years to 60 years"),
        Cond(parameter="max_age", value="60 years", passage=quote_page, quote="21 years to 60 years"),
        Cond(parameter="min_income", value="6,00,000", period="annual", applies_to="Self-employed",
             passage=quote_page, quote="Self-employed: minimum income Rs. 6,00,000 p.a."),
        Cond(parameter="min_cibil", value="750", passage=quote_page, quote="CIBIL of 750 for top-up"),   # not in the policy
        Cond(parameter="max_ltv", value="90%", passage=quote_page, quote="Maximum FOIR 50%"),             # value not in quote
    ])


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    monkeypatch.setattr(statement, "_model_labels", lambda *a, **k: None)
    doc_calc._analyses.clear()
    state = {"reads": 0, "profile": ProfilePlan(values=[]), "reading": _reading(), "prompts": []}

    def structured(llm, schema, prompt):
        state["prompts"].append(prompt)
        if schema is PolicyRead:
            state["reads"] += 1
            return state["reading"] if "ABC Finance" in prompt else PolicyRead(conditions=[
                Cond(parameter="min_cibil", value="750", passage="P1", quote="Minimum CIBIL score 750"),
                Cond(parameter="max_foir", value="55%", passage="P1", quote="Maximum FOIR 55%")])
        if schema is ProfilePlan:
            return state["profile"]
        return doc_calc.Plan()
    monkeypatch.setattr(llm_mod, "get_llm", lambda kind="fast", max_tokens=None: object())
    monkeypatch.setattr(llm_mod, "structured", structured)
    return state


def test_only_conditions_the_policy_states_are_kept_and_read_once(monkeypatch, fakes):
    c, u, sid, llm = _setup(monkeypatch, files=(("abc-policy.txt", POLICY),))
    _ask(c, sid, "What are the minimum salary and CIBIL requirements mentioned in this policy?")
    p = llm.prompts[-1]
    assert "POLICY CONDITIONS (read by the app" in p
    assert "Minimum CIBIL / credit score: 700" in p and "Minimum CIBIL / credit score: 750" not in p
    assert "Maximum LTV" not in p and "2 condition(s) the reading suggested were left out" in p
    assert "applies to: Self-employed" in p and "version / date: 3.2, effective 01-Apr-2026" in p
    _ask(c, sid, "What is the maximum FOIR in the policy?")
    assert fakes["reads"] == 1                                                       # kept with the file
    pol = doc_policy._read(store.session_files(u["id"], sid)[0], False)
    income = next(x for x in pol.conditions if x.parameter == "min_income")
    assert income.threshold == pytest.approx(50000)                                  # 6,00,000 a year = 50,000 a month


def _check(monkeypatch, fakes, values, files=(("abc-policy.txt", POLICY),), question="Is this customer eligible as per this policy?"):
    c, u, sid, llm = _setup(monkeypatch, files=files)
    fakes["profile"] = ProfilePlan(values=values)
    _ask(c, sid, question)
    return c, u, sid, llm, store.messages(u["id"], sid)[-1]["meta"]["policy"]


def test_all_conditions_met_on_stated_figures_but_a_scoped_one_keeps_it_conditional(monkeypatch, fakes):
    q = "Is the customer eligible as per this policy? CIBIL 760, age 35, FOIR 40%, income 75,000 a month"
    vals = [Pick(input="cibil", source="user", value="760"), Pick(input="age", source="user", value="35"),
            Pick(input="foir", source="user", value="40%"), Pick(input="income", source="user", value="75,000")]
    c, u, sid, llm, meta = _check(monkeypatch, fakes, vals, question=q)
    assert meta["status"] == doc_policy.CONDITIONAL                                  # the income rule is for self-employed
    assert "customer type to confirm" in meta["reason"]
    p = llm.prompts[-1]
    assert "POLICY CHECK" in p and "#### Overall: Conditional Match" in p and "Met (if the customer is: Self-employed)" in p
    fakes["reading"] = PolicyRead(conditions=[c_ for c_ in _reading().conditions if c_.parameter in ("min_cibil", "max_foir")])
    c2, u2, sid2, llm2, meta2 = _check(monkeypatch, fakes, vals, question=q)
    assert meta2["status"] == doc_policy.POLICY_MATCH


def test_a_stated_figure_that_fails_is_not_suitable(monkeypatch, fakes):
    q = "Is the customer eligible as per this policy with CIBIL 680?"
    c, u, sid, llm, meta = _check(monkeypatch, fakes, [Pick(input="cibil", source="user", value="680")], question=q)
    assert meta["status"] == doc_policy.NOT_SUITABLE and "Minimum CIBIL" in meta["reason"]
    assert "Could not be verified" in llm.prompts[-1]                               # age, FOIR, income not given


def test_nothing_given_is_unverified_never_a_pass(monkeypatch, fakes):
    c, u, sid, llm, meta = _check(monkeypatch, fakes, [Pick(input="cibil", source="user", value="800")])
    assert meta["status"] == doc_policy.UNVERIFIED                                    # "800" is not in the question
    assert all(x["outcome"] == "unknown" for x in meta["conditions"])
    assert "\"800\" is not in your message" in llm.prompts[-1]


def test_an_inferred_statement_figure_never_confirms_a_match(monkeypatch, fakes):
    fakes["reading"] = PolicyRead(conditions=[Cond(parameter="min_income", value="25,000", passage="P1",
                                                   quote="Minimum net monthly income: Rs. 25,000")])
    c, u, sid, llm = _setup(monkeypatch, files=(("abc-policy.txt", POLICY), ("statement.txt", _statement())))
    stmt = [f for f in store.session_files(u["id"], sid) if f["name"] == "statement.txt"][0]
    fs, _ = doc_calc.facts([stmt], use_llm=True)
    sal = next(x.id for x in fs if x.key == "statement.salary_latest")
    fakes["profile"] = ProfilePlan(values=[Pick(input="income", source="fact", fact=sal)])
    _ask(c, sid, "Is this customer eligible as per this policy?")
    meta = store.messages(u["id"], sid)[-1]["meta"]["policy"]
    assert meta["conditions"][0]["outcome"] == "pass" and meta["status"] == doc_policy.CONDITIONAL
    assert "inferred" in meta["reason"]


def test_an_earlier_foir_calculation_is_used(monkeypatch, fakes):
    hist = [{"role": "assistant", "text": "", "meta": {"calc": [{"formula_id": "loan.foir", "result": {"value": 0.62},
                                                                 "hypothetical": False}]}}]
    earlier = doc_policy._earlier(hist)
    assert earlier["foir"]["value"] == 0.62 and "calculated earlier" in earlier["foir"]["source"]


def _cond(param, threshold, applies=""):
    return Condition(param, doc_policy.PARAMS[param][0], threshold, str(threshold), applies, "f", "p.txt", "Page 1", "q")


def test_overall_statuses():
    stated = lambda v: Value(v, str(v), "your message", "given by you")
    inferred = lambda v: Value(v, str(v), "statement", "inferred (narration)")
    ok = Check(_cond("min_cibil", 700), stated(760), "pass")
    assert doc_policy.overall([ok])[0] == doc_policy.POLICY_MATCH
    assert doc_policy.overall([])[0] == doc_policy.UNVERIFIED
    assert doc_policy.overall([Check(_cond("min_cibil", 700), None, "unknown")])[0] == doc_policy.UNVERIFIED
    assert doc_policy.overall([ok, Check(_cond("max_foir", 0.5), None, "unknown")])[0] == doc_policy.CONDITIONAL
    assert doc_policy.overall([ok, Check(_cond("max_foir", 0.5), stated(0.6), "fail")])[0] == doc_policy.NOT_SUITABLE
    assert doc_policy.overall([ok, Check(_cond("min_income", 25000), inferred(20000), "fail")])[0] == doc_policy.CONDITIONAL
    assert doc_policy.overall([ok, Check(_cond("min_income", 25000, "salaried"), stated(20000), "fail")])[0] == doc_policy.CONDITIONAL
    hyp = Value(0.4, "40%", "your message", "given by you", hypothetical=True)
    assert doc_policy.overall([Check(_cond("max_foir", 0.5), hyp, "pass")])[1].startswith("HYPOTHETICAL")


def test_the_rules_engine_statuses_map_explicitly_and_uncertain_is_never_a_match():
    assert doc_policy.from_rules_engine("Strong Match") == doc_policy.POLICY_MATCH
    assert doc_policy.from_rules_engine("Possible – Credit Check Required") == doc_policy.CONDITIONAL
    assert doc_policy.from_rules_engine("Not Suitable") == doc_policy.NOT_SUITABLE
    assert doc_policy.from_rules_engine("anything else") == doc_policy.UNVERIFIED
    assert doc_policy.from_lender_outcome("missing_input") == doc_policy.CONDITIONAL
    assert doc_policy.from_lender_outcome("policy_unavailable") == doc_policy.UNVERIFIED


def test_the_same_year_from_two_financial_statements_with_different_figures_is_reported():
    from app.rag import financials as fin
    a = fin.Financials(sources=["audited.pdf"], years=[fin.Year("FY 2024-25", 202503, {"revenue": 100e5, "pat": 8e5}, {}, 0, "audited.pdf")])
    b = fin.Financials(sources=["provisional.pdf"], years=[fin.Year("FY 2024-25", 202503, {"revenue": 120e5, "pat": 8e5}, {}, 1, "provisional.pdf")])
    merged = fin.merge([a, b])
    msgs = [m for m in merged.unverified if "differ" in m]
    assert len(msgs) == 1 and "audited.pdf" in msgs[0] and "provisional.pdf" in msgs[0] and "Revenue" in msgs[0]
    assert merged.years[0].values["revenue"] == 100e5                               # its current year wins, but it is said


def test_which_documents_are_missing_lists_what_is_here_and_the_checklist(monkeypatch, fakes):
    slip = b"Salary slip April 2026\nNet Pay: Rs. 65,000\n"
    c, u, sid, llm = _setup(monkeypatch, files=(("statement.txt", _statement()), ("slip.txt", slip), ("abc-policy.txt", POLICY)))
    _ask(c, sid, "Which required documents are missing for a home loan for a salaried customer?")
    p = llm.prompts[-1]
    assert "DOCUMENTS (recognised by the app" in p
    assert "statement.txt: bank statement" in p and "3 full month(s) (lenders usually ask for 6 to 12)" in p
    assert "slip.txt: salary slip" in p and "abc-policy.txt: loan policy" in p
    assert "Standard checklist for Home Loan, Salaried" in p
    _ask(c, sid, "Which documents are missing?")
    assert "must name the loan type" in llm.prompts[-1]


def test_two_policies_are_compared_condition_by_condition(monkeypatch, fakes):
    c, u, sid, llm = _setup(monkeypatch, files=(("abc-policy.txt", POLICY), ("xyz-policy.txt", POLICY_B)))
    _ask(c, sid, "Compare these two bank loan policies")
    p = llm.prompts[-1]
    assert "POLICY COMPARISON" in p and "| Minimum CIBIL / credit score | 700 | 750 |" in p
    assert "| Minimum age | 21 years | not stated |" in p


def _turnover_check(monkeypatch, fakes, entries):
    from app.rag import gst
    from tests.test_gst import _text
    monkeypatch.setattr(gst, "_model_read", lambda text: {"entries": [dict(e) for e in entries]})
    policy = POLICY + b"\nMinimum annual turnover of Rs. 1,00,00,000 as per GST returns.\n"
    fakes["reading"] = PolicyRead(lender="ABC Finance", product="Business Loan", conditions=[
        Cond(parameter="min_turnover", value="1,00,00,000", passage="P1",
             quote="Minimum annual turnover of Rs. 1,00,00,000 as per GST returns")])
    c, u, sid, llm = _setup(monkeypatch, files=(("abc-policy.txt", policy), ("gst.txt", _text(entries).encode())))
    files = [f for f in store.session_files(u["id"], sid) if f["name"] == "gst.txt"]
    fs, _ = doc_calc.facts(files, use_llm=True)
    fact = next(x.id for x in fs if x.key.startswith("gst.turnover:"))
    fakes["profile"] = ProfilePlan(values=[Pick(input="turnover", source="fact", fact=fact)])
    _ask(c, sid, "Does this business meet the lender's turnover requirement as per this policy?")
    return store.messages(u["id"], sid)[-1]["meta"]["policy"]


def test_a_full_year_of_gst_turnover_meets_the_policy(monkeypatch, fakes):
    from tests.test_gst import _full_year
    meta = _turnover_check(monkeypatch, fakes, _full_year(2024, "10,00,000.00"))   # 12 × 10 L = 1.2 Cr
    assert meta["status"] == doc_policy.POLICY_MATCH
    assert meta["conditions"][0]["outcome"] == "pass" and "₹1,20,00,000" in meta["conditions"][0]["customer"]


def test_a_part_year_of_gst_turnover_never_decides_alone(monkeypatch, fakes):
    from tests.test_gst import _full_year
    meta = _turnover_check(monkeypatch, fakes, _full_year(2024, "10,00,000.00")[:4])   # 40 L in 4 months
    assert meta["status"] == doc_policy.CONDITIONAL                                  # inferred: never Not Suitable
    assert meta["conditions"][0]["outcome"] == "fail"
