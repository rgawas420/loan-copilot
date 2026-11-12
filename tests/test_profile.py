"""Customer -> banker recommendations: detection, the app's eligibility figures and tables, and the answer path
(app-chosen bankers, focused policy query, format rules, never a bare "not found")."""
from langchain_core.documents import Document

import pytest
import app.rag.bankers as bankers
import app.rag.chat as chat
import app.rag.profile as profile
import app.rag.retrieval as retrieval

PROFILE_Q = ("The customer is a salaried individual with a monthly salary of ₹1,45,000. He is looking for a home "
             "loan of ₹98,00,000 for a property in Pune. CIBIL Score: 845. Existing EMIs: None. "
             "Give banker list in Pune")
FIELDS = {"loan_type": "Home Loan", "employment": "Salaried", "monthly_income": "₹1,45,000",
          "loan_amount": "₹98,00,000", "cibil": "845", "existing_emi": "None", "property_location": "Pune"}


def test_detects_a_described_customer_who_needs_lenders():
    assert profile.detect(PROFILE_Q)
    assert profile.detect("Salaried, 32, 85k in hand, wants 40 lakh HL in Pune, CIBIL 760, no EMIs. Which banks should I approach?")


def test_employer_and_residence_details_count_as_a_described_customer():
    # Partner's real question (2026-11-04): only one figure, the rest is employer / payroll / residence detail.
    assert profile.detect("Please tell me which bank will do loan,salary is 25 thousand company is not listed, "
                          "customer has own house,pf is deducted")
    assert profile.detect("Which banks will do salary 40k customer, unlisted company, stays on rent, PF deducted?")
    assert not profile.detect("Which banks give personal loan to unlisted company employees?")   # no customer


def test_a_can_he_get_this_loan_question_is_a_customer_case():
    assert profile.detect("Customer net salary 50k, existing ICICI personal loan of 4 lakh running, requirement 5 lakh "
                          "more. Can this loan be done?")
    for q in ["What is the eligibility criteria for HDFC personal loan salary?", "Is it possible to get HDFC HL code?"]:
        assert not profile.detect(q), q                                    # no customer described


def test_a_running_loan_with_no_emi_is_not_called_within_eligibility():
    f = {"loan_type": "Personal Loan", "monthly_income": "50k net", "existing_loans": "ICICI personal loan 4 lakh",
         "loan_amount": "5 lakh"}
    c = profile.compute(f)
    assert c["verdict"].startswith("not yet known") and "existing EMI can be up to" in c["verdict"]
    p = profile.Profile(question="q", fields=f, calc=c)
    asked = p.missing_for_eligibility()
    assert any("EMI of the existing loan" in m for m in asked) and any("CIBIL" in m for m in asked)
    reply = p.ask_answer()
    assert "Also needed for an accurate eligibility check" in reply and "not a lender's approval" in reply
    assert profile.compute({**f, "existing_emi": "9000"})["verdict"].startswith("within")   # known EMI: judged


def test_ordinary_questions_are_not_profiles():
    for q in ["home loan RM list Pune", "who is the RM for Bajaj in Pune", "explain payout capping and clawback rules",
              "What is the minimum CIBIL score and salary for HDFC home loan?", "give me name prime minister of india"]:
        assert not profile.detect(q), q


def test_eligibility_is_computed_by_the_app():
    c = profile.compute(FIELDS)
    assert c["computed"] and c["existing_emi"] == 0 and c["existing_emi_known"]
    assert c["emi_capacity"] == 79750                       # 55% FOIR (app policy for home loans)
    assert c["emi_requested"] == 80570                      # ₹98 lakh at the app default 8.75% for 25 years
    assert c["covers"] is False and c["roi_source"] == "app default"
    assert "| EMI Capacity | ₹79,750 |" in c["table"] and "| Requested Loan EMI | ₹80,570 |" in c["table"]
    assert c["verdict"].startswith("above indicative eligibility by ₹99,749")


def test_the_customers_rate_and_tenure_are_used_when_given():
    c = profile.compute({**FIELDS, "interest_rate": "8.5%", "tenure": "30 years"})
    assert (c["roi"], c["roi_source"], c["years"], c["tenure_source"]) == (8.5, "customer", 30, "customer")
    assert "8.5% (customer)" in c["table"] and "30 years (customer)" in c["table"]


def test_a_missing_existing_emi_is_not_assumed():
    c = profile.compute({k: v for k, v in FIELDS.items() if k != "existing_emi"})
    assert not c["existing_emi_known"]
    assert "Not provided (not deducted)" in c["table"] and "EMI Capacity (before existing EMIs)" in c["table"]
    assert "existing EMIs were not provided" in c["verdict"]


def test_ltv_needs_a_property_value():
    assert "ltv" not in profile.compute(FIELDS)
    c = profile.compute({**FIELDS, "property_value": "1.25 crore"})
    assert c["ltv"] == 0.784 and "78.4%" in c["table"]


def test_eligibility_needs_income():
    c = profile.compute({"loan_type": "Home Loan", "loan_amount": "50 lakh"})
    assert c["computed"] is False and c["reason"] == "monthly income not provided"


def test_profile_table_shows_core_fields_and_only_given_extras():
    t = profile.Profile(question="", fields={"loan_type": "Home Loan", "property_location": "Pune", "age": "32"}).profile_table()
    assert "| Monthly Income | Not provided |" in t and "| Property Location | Pune |" in t and "| Age | 32 |" in t
    assert "Down Payment" not in t


def test_location_is_the_property_else_the_job():
    assert profile.Profile(question="", fields={"job_location": "Mumbai", "property_location": "Pune"}).city == "Pune"
    assert profile.Profile(question="", fields={"job_location": "Mumbai"}).city == "Mumbai"


def test_extraction_accepts_a_string_for_other():
    assert profile.ExtractedProfile(other="age 32; 5 years in job", cibil=845).model_dump()["other"] == ["age 32", "5 years in job"]


def _profile():
    p = profile.Profile(question=PROFILE_Q, fields=dict(FIELDS))
    p.calc = profile.compute(p.fields)
    return p


AUG = "03 - Banker & RM Lists/Pan India RM List Aug 2026.xlsx"


def _match(rows):
    return bankers.rank(bankers.Match(loan_type="Home Loan", city="Pune"), rows, {AUG: {"title": "Pan India RM List Aug 2026"}}, {})


def test_profile_uses_the_app_bankers_and_a_focused_policy_query(monkeypatch):
    queries = []
    policy = Document(page_content="Source: HL policy.pdf\nHome loan FOIR up to 60%.", metadata={"source": "HL policy.pdf",
                                                                                                "corpus": "urban_money"}, id="p1")
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: queries.append(q) or [(policy, 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(bankers, "find", lambda lt, city: _match([
        (AUG, "Lender Name: Axis Bank | Type of Loan: Home Loan | City*: Pune | Bank/ NBFC RM Name: Ajit | "
              "Bank/ NBFC RM Contact No: 8983240885")]))
    prep = chat.Prepared("kb", PROFILE_Q, {}, {}, None, [], [], "", use_llm=False, profile=_profile())
    assert queries and all("Pune" in q and "Home Loan" in q and "1,45,000" not in q for q in queries)   # never the paragraph
    prompt = "\n".join(m.content for m in prep.messages)
    assert "| 1 | Axis Bank | Ajit [S1] | 8983240885 |" in prompt                    # the bankers' list is S1
    assert "| Contact | UM code |" not in prompt                                      # codes only when asked
    assert "### Eligibility calculation" in prompt and "| Maximum total monthly EMIs | ₹72,500 | ₹87,000 |" in prompt
    assert "| Monthly Income | ₹1,45,000 |" in prompt and PROFILE_Q in prompt
    assert prep.refs[0]["source"] == AUG
    # the app's figures and the bankers' numbers pass the source check
    assert prep.finish("EMI limit ₹72,500; Ajit 8983240885 [S1]")["unsupported_figures"] == []


def test_profile_without_bankers_is_still_answered(monkeypatch):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(bankers, "find", lambda lt, city: _match([]))
    prep = chat.Prepared("kb", PROFILE_Q, {}, {}, None, [], [], "", use_llm=False, profile=_profile())
    assert not prep.not_found
    assert bankers.NOT_FOUND in "\n".join(m.content for m in prep.messages)


def test_profile_without_a_city_asks_for_it_and_searches_nothing(monkeypatch):
    monkeypatch.setattr(retrieval, "vector_hits", lambda *a, **k: pytest.fail("searched"))
    monkeypatch.setattr(bankers, "find", lambda *a, **k: pytest.fail("bankers matched without a city"))
    p = profile.Profile(question=PROFILE_Q, fields={k: v for k, v in FIELDS.items() if k != "property_location"})
    p.calc = profile.compute(p.fields)
    prep = chat.Prepared("kb", PROFILE_Q, {}, {}, None, [], [], "", use_llm=False, profile=p)
    assert prep.direct.startswith("I can list the bankers") and "the city where the property is" in prep.direct
    assert "| Maximum total monthly EMIs | ₹72,500 | ₹87,000 |" in prep.direct and "the loan type" not in prep.direct
    assert prep.finish(prep.direct) == {"sources": [], "unsupported_figures": [], "contact_mismatches": [],
                                        "invalid_citations": [], "not_found": False}


def test_bankers_table_states_how_it_was_ranked(monkeypatch):
    key = "RANKING BASIS (state it in one short line under the bankers table)"
    assert "check each lender's program status" in dict(_profile().sections(_match([])))[key]   # sample HL policies
    import app.rag.policies as policies
    monkeypatch.setattr(policies, "programs_for", lambda lt: [])
    assert "not by each lender's eligibility rules" in dict(_profile().sections(_match([])))[key]


def test_implausible_income_is_flagged_not_used_silently():
    c = profile.compute({"loan_type": "Home Loan", "monthly_income": "₹90,00,000", "loan_amount": "1 crore"})
    assert c["warnings"] and "unusually high" in c["verdict"]


def test_eligibility_is_shown_as_scenarios_with_the_funding_the_property_allows():
    c = profile.compute({"loan_type": "Home Loan", "monthly_income": "1 lakh", "existing_emi": "20k",
                         "property_value": "50 lakh"})
    assert c["headline"] == "₹34–51 lakh"
    assert "8.75% interest (app default), existing EMI ₹20,000, total EMIs limited to 50%-60%" in c["assumptions"]
    assert "| Available for the new loan's EMI | ₹30,000 | ₹40,000 |" in c["scenario_table"]
    assert "| Eligibility: 20 years | ₹33.95 lakh | ₹45.26 lakh |" in c["scenario_table"]
    assert "up to 80% of a ₹50.00 lakh property: a loan of up to ₹40.00 lakh" in c["funding"]
    assert "| 25 years | ₹32,886 | ₹52,886 | 52.9% |" in c["funding"]
    assert profile.home_ltv_limit(20e5) == 18e5 and profile.home_ltv_limit(35e5) == 30e5     # RBI: 90% up to 30 lakh
    assert profile.home_ltv_limit(200e5) == 150e5
    own = profile.compute({"loan_type": "Home Loan", "monthly_income": "1 lakh", "tenure": "15 years"})
    assert "Eligibility: 15 years" in own["scenario_table"] and "20 years" not in own["scenario_table"]
    assert "funding" not in own and "not provided (none deducted)" in own["assumptions"]
    assert profile.Profile(question="q", fields={"loan_type": "Home Loan"}).trace()["fields"] == {"loan_type": "Home Loan"}


def test_codes_come_from_the_newest_code_book(monkeypatch):
    from types import SimpleNamespace
    from app.rag import lookup
    rows = {"HDFC Bank": ["Sheet: codes: BANK NAME: HDFC Bank | PRODUCT: HL | CODE: 111 | SOURCE TITLE: Code Book-4.xlsx",
                          "Sheet: codes: BANK NAME: HDFC Bank | PRODUCT: HL | CODE: 616973 | SOURCE TITLE: Code Book-6.xlsx",
                          "Sheet: codes: BANK NAME: HDFC Consulting | PRODUCT: HL | CODE: 478626 | SOURCE TITLE: Code Book-6.xlsx"],
            "Kotak Mahindra Bank": ["Sheet: codes: BANK NAME: Kotak Bank (Bharat Mortgages) | PRODUCT: HL | CODE: 17 | SOURCE TITLE: Code Book-6.xlsx",
                                    "Sheet: codes: BANK NAME: Kotak Bank | PRODUCT: HL | CODE: 17 | SOURCE TITLE: Code Book-6.xlsx"]}

    def find(q, banks, products):
        if banks[0] == "Axis Bank":
            return SimpleNamespace(files=[{"rows": ["BANK NAME: Axis Bank | PRODUCT: PL | CODE: 9"]}], filters={"product": []})
        return SimpleNamespace(files=[{"rows": rows.get(banks[0], [])}], filters={"product": products})
    monkeypatch.setattr(lookup, "find", find)
    got = profile.um_codes(["HDFC Bank", "Kotak Mahindra Bank", "Axis Bank", "Bandhan Bank"], "Home Loan")
    assert got == {"HDFC Bank": "616973 (HDFC Bank); 478626 (HDFC Consulting)", "Kotak Mahindra Bank": "17",
                   "Axis Bank": "Not in code book", "Bandhan Bank": "Not in code book"}   # Axis: another product only


def test_the_table_shows_the_first_bankers_and_the_rest_go_to_also_check():
    from app.rag import followup
    top = [bankers.Banker(lender=f"Lender {i}", name=f"RM {i}", phone=f"98000000{i:02d}", match="Strong", path=AUG,
                          title="t", recency=1, priority=1) for i in range(7)]
    m = bankers.Match(loan_type="Home Loan", city="Pune", top=top, also=["Aavas Financiers"])
    table = profile.bankers_table(m, {"Lender 0": "616973"})
    assert table.count("\n| ") == profile.TOP_SHOWN and "| 1 | Lender 0 | RM 0 | 9800000000 | 616973 |" in table
    assert "| 2 | Lender 1 | RM 1 | 9800000001 | Not in code book |" in table
    assert profile.also_check(m) == ["Lender 5", "Lender 6", "Aavas Financiers"]
    answer = (f"### Pune bankers and Urban Money codes\n{table}\n\n**Also check:** Lender 5, Lender 6, Aavas Financiers"
              f"\n\n### Customer Profile\n| Field | Details |\n|---|---|\n| Loan Type | Home Loan |")
    assert followup.read_lenders(answer) == ([f"Lender {i}" for i in range(5)], ["Lender 5", "Lender 6", "Aavas Financiers"])
    assert followup.read_table(answer)[0]["loan_type"] == "Home Loan"     # follow-ups still find the customer


SCHOOL_Q = ("I have customer who has school business. he has annual turnover of 2.5 cr he earns 50% margin from "
            "business. He has already taken loan from avanse finance for 13%ROI, he has given total property of 13 cr "
            "value. now he want to trasfer loan to other bank for lower rate of interest. Property type is sheti "
            "navikas property, which bank or finace will pride loan. location Pune")


def test_a_stated_margin_is_not_repayment_income():
    f = {"annual_income": "2.5 cr", "property_location": "Pune"}
    profile._fix_turnover(SCHOOL_Q, f)
    assert f == {"annual_turnover": "2.5 cr", "profit_margin": "50%", "property_location": "Pune"}
    c = profile.compute({**f, "loan_type": "LAP", "interest_rate": "13%"})
    assert not c["computed"] and "scenario_table" not in c                       # no eligibility on a stated margin
    assert c["income_basis"] == "margin" and round(c["implied_income"]) == 1041667   # shown as stated: 1.25 cr / 12
    assert "not verified repayment income" in c["reason"] and "audited accounts" in c["reason"]
    only = profile.compute({"annual_turnover": "2.5 cr"})                         # no margin: nothing assumed
    assert not only["computed"] and "turnover is not income" in only["reason"]
    verified = profile.compute({**f, "annual_income": "90 lakh", "loan_type": "LAP"})    # a stated profit is used
    assert verified["computed"] and round(verified["income"]) == 750000


def test_a_school_takeover_is_a_balance_transfer_case_with_its_figures():
    f = {"loan_type": "LAP", "property_location": "Pune", "existing_loans": "loan from avanse finance",
         "interest_rate": "13%ROI", "property_value": "13 cr", "annual_turnover": "2.5 cr", "profit_margin": "50%",
         "property_type": "sheti navikas property", "business_details": "school business"}
    p = profile.Profile(question=SCHOOL_Q, fields=f, calc=profile.compute(f))
    assert p.balance_transfer and "School / educational institution" in p.case_topics()
    assert "balance transfer" in p.case_type() and "school" in p.search and "balance transfer" in p.search
    t = p.figures_table()
    for row in ("| Particular | As stated (not yet verified) |",
                "| Surplus the stated margin implies (a year) | ₹1.25 crore |",
                "| Surplus the stated margin implies (a month) | ₹10.42 lakh |",
                "| Existing interest rate | 13% |", "| Property value (collateral, not the loan) | ₹13.00 crore |"):
        assert row in t, row
    missing = p.missing_for_eligibility()
    assert any("outstanding amount, current EMI, remaining tenure" in m for m in missing)
    assert any("who borrows" in m for m in missing) and any("property is in" in m for m in missing)
    assert any("net profit" in m for m in missing)                               # the margin does not replace it
    names = [n for n, _ in p.sections()]
    assert names[0].startswith("CASE TYPE") and names[1].startswith("CASE FIGURES")
    assert names[2].startswith("BALANCE TRANSFER CHECK") and names[3].startswith("CASE CHECKS")
    assert "needs the outstanding amount" in p.transfer_check() and "foreclosure" in p.transfer_check()
    checks = " ".join(p.case_checks())
    assert "trust, society" in checks and "Charity Commissioner" in checks and "audited accounts" in checks


def test_balance_transfer_saving_is_at_the_same_tenure_and_before_costs():
    f = {"loan_type": "LAP", "existing_loans": "Avanse loan", "interest_rate": "13%", "existing_outstanding": "3 cr",
         "remaining_tenure": "10 years", "borrower_constitution": "trust", "property_owner": "the trust"}
    p = profile.Profile(question="transfer the Avanse loan to another lender", fields=f, calc=profile.compute(f))
    t = p.transfer_check()
    assert "| 13% (current) |" in t and "| 12% |" in t and "| 11% |" in t and "not a lender's offer" in t
    old, new = profile.emi(3e7, 13, 10), profile.emi(3e7, 12, 10)
    assert f"| 12% | {profile.rupees(new)} | {profile.rupees(old - new)} | {profile.lakh((old - new) * 120)} |" in t
    assert "longer tenure is not a saving" in t
    assert not any("who borrows" in m or "outstanding" in m for m in p.missing_for_eligibility())


def test_a_plain_salaried_case_has_no_case_type():
    p = profile.Profile(question=PROFILE_Q, fields=FIELDS, calc=profile.compute(FIELDS))
    assert not p.balance_transfer and p.case_topics() == [] and p.case_type() == "" and p.find_fit() == []
    assert not any(n.startswith(("CASE TYPE", "CASE FIGURES", "FIT LENDERS")) for n, _ in p.sections())


def test_fit_lenders_are_ranked_by_how_many_case_topics_their_material_names(monkeypatch):
    import app.rag.survey as survey
    doc = lambda l: Document(id=l, page_content=f"Lender: {l}\nschool")
    found = {'"school"': {"A Bank": doc("A Bank"), "B Bank": doc("B Bank")}, '"agricultural"': {"B Bank": doc("B Bank")}}
    monkeypatch.setattr(survey, "best_by_lender",
                        lambda match, limit=0: (next((v for k, v in found.items() if k in match), {}), 0))
    p = profile.Profile(question="school on agricultural land", fields={})
    assert p.find_fit() == ["B Bank", "A Bank"] and set(p.fit) == {"A Bank", "B Bank"}
