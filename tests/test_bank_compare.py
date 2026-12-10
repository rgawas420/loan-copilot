"""Lender comparison (app/intelligence/bank_compare.py, Stage 3): cells only from lender rules, approved facts and
verified parameters ("Not in policy data" otherwise), the case's profile and loan size pick the fact, why / why-not
from the rules engine only, missing details ranked, documents, the app-built table."""
from contextlib import closing
from datetime import date

import pytest

from app.intelligence import bank_compare as bcmp, fit_score as fs
from app.intelligence.bank_case import Lender, RM_LIST, lender_key
from app.intelligence.bands import CONDITIONAL, ELIGIBLE, NOT_ELIGIBLE, NOT_VERIFIED
from app.rag import rules
from app.rag.policies import Program
from app.services import policy_facts

TODAY = date(2026, 11, 29)
ALPHA = Program(id="alpha", lender="Alpha Finance", name="HL", loan_type="Home Loan", profiles=["Salaried"],
                min_cibil=700, no_overdue=True, no_settled=True, foir=0.5, roi=9.5, roi_min=8.5, roi_max=9.5,
                tenure_years=25, ltv_slabs=[[30e5, 0.9], [75e5, 0.8], [None, 0.75]], amount_max=5e7,
                policy_last_verified=TODAY)
BETA = Program(id="beta", lender="Beta Bank", name="HL", loan_type="Home Loan", min_cibil=800, foir=0.5,
               max_ltv=0.8, amount_min=1e6, policy_last_verified=TODAY)
CASE = {"loan_type": "Home Loan", "profile": "Salaried", "age": "35", "cibil": "760", "overdue": "No", "settled": "No",
        "net_salary": "100000", "existing_emi": "0", "loan_amount": 40e5, "agreement_value": 60e5}


def scores(case=CASE):
    return fs.rank(fs.score(rules.evaluate(p, case, TODAY), p, None, TODAY) for p in (ALPHA, BETA))


# ------------------------------------------------------------------ cells from a loaded rule
def test_rule_cells():
    c = lambda col, amount=40e5: bcmp._from_program(col, ALPHA, amount)
    assert c("rate").show() == "8.5%-9.5%" and c("rate").status == bcmp.RULE
    assert c("ltv").show() == "80% (₹30,00,000 to ₹75,00,000)"          # the slab holding ₹40 lakh
    assert c("ltv", 20e5).show() == "90% (up to ₹30,00,000)" and c("ltv", 9e6).show() == "75% (above ₹75,00,000)"
    assert c("ltv", None).text.startswith("90% up to")                  # no amount: the whole table
    assert c("tenure").text == "25 years" and c("max_amount").text == "₹5,00,00,000" and c("foir").text == "50%"
    assert c("fee") is None and c("min_income") is None                 # the rule says nothing: not invented


# ------------------------------------------------------------------ cells from approved facts
@pytest.fixture
def facts():
    rows = [  # lender, product, fact, value, category, amount_min, amount_max
        ("Gamma Housing", "Home Loan", "roi", "8.9% onwards", "", None, None),
        ("Gamma Housing", "Home Loan", "processing_fee", "0.5% + GST", "", None, None),
        ("Gamma Housing", "Home Loan", "foir", "65%", "Salaried", None, None),
        ("Gamma Housing", "Home Loan", "foir", "55%", "Self-employed", None, None),
        ("Gamma Housing", "Home Loan", "ltv", "90%", "", None, 30e5),
        ("Gamma Housing", "Home Loan", "ltv", "80%", "", 30e5, 75e5),
        ("Gamma Housing", "Home Loan", "payout", "1.2%", "", None, None),
        ("Gamma Housing", "Home Loan", "documents", "Last 2 years ITR; 6 months bank statement", "", None, None),
        ("Gamma Housing", "", "roi", "15%", "", None, None),                       # no product: not this loan's
        ("Gamma Housing", "LAP", "tenure", "15 years", "", None, None),            # another loan's
        ("Delta Finance", "Home Loan", "roi", "9.1%", "", None, None),
        ("Delta Finance", "Home Loan", "roi", "9.1 %*", "", None, None),            # the same value written twice
        ("Delta Finance", "Home Loan", "roi", "9.6%", "Income Program", None, None),
        ("Delta Finance", "Home Loan", "tenure", "20 years", "", None, None),
        ("Delta Finance", "Home Loan", "tenure", "30 years", "", None, None),
        ("Alpha Finance", "Home Loan", "processing_fee", "₹10,000 flat", "", None, None),
    ]
    with closing(policy_facts._db()) as db:
        db.executemany("INSERT INTO policy_facts(lender, lender_key, product, fact, value, customer_category, amount_min, "
                       "amount_max, status, source) VALUES (?,?,?,?,?,?,?,?, 'approved', 'bank-compare-test')",
                       [(l, lender_key(l), p, f, v, c, lo, hi) for l, p, f, v, c, lo, hi in rows])
        db.commit()
    yield
    with closing(policy_facts._db()) as db:
        db.execute("DELETE FROM policy_facts WHERE source='bank-compare-test'")
        db.commit()


def _comparison(**kw):
    universe = [Lender("Alpha Finance", lender_key("Alpha Finance"), [RM_LIST], "Private Bank"),
                Lender("Gamma Housing", lender_key("Gamma Housing"), [RM_LIST]),
                Lender("Delta Finance", lender_key("Delta Finance"), [RM_LIST], "HFC")]
    return bcmp.build("Home Loan", scores(), CASE, programs=[ALPHA, BETA], universe=universe,
                      rm_lenders=["Alpha Finance", "Delta Finance"], codes={"Alpha Finance": "UM-A1"}, **kw)


def test_rows_scored_first_then_lenders_without_rules(facts):
    comp = _comparison()
    assert [(r.rank, r.lender, r.band) for r in comp.rows] == [
        (1, "Alpha Finance", ELIGIBLE), (2, "Beta Bank", NOT_ELIGIBLE),
        (3, "Gamma Housing", NOT_VERIFIED), (4, "Delta Finance", NOT_VERIFIED)]
    assert comp.rows[0].score.startswith("100/100") and comp.rows[2].score.startswith("Policy not loaded")
    assert [r.rm for r in comp.rows] == [True, False, False, True] and comp.rows[0].code == "UM-A1"
    assert comp.rows[0].lender_type == "Private Bank" and comp.rows[2].lender_type == ""


def test_fact_cells_follow_the_customer_and_the_loan_size(facts):
    g = {r.lender: r for r in _comparison().rows}["Gamma Housing"].cells
    assert g["rate"].show() == "8.9% onwards" and g["rate"].status == bcmp.FACT     # not the no-product 15%
    assert g["foir"].show() == "65% (salaried)"                                     # the salaried customer's value
    assert g["ltv"].show() == "80% (₹30,00,000 to ₹75,00,000)"                      # the ₹40 lakh slab
    assert g["fee"].text == "0.5% + GST" and g["tenure"].text == bcmp.NOT_IN_DATA   # LAP tenure is not HL's


def test_rule_first_then_fact_and_conflicts_are_marked(facts):
    rows = {r.lender: r for r in _comparison().rows}
    a = rows["Alpha Finance"].cells
    assert a["rate"].status == bcmp.RULE and a["fee"].status == bcmp.FACT and a["fee"].text == "₹10,000 flat"
    d = rows["Delta Finance"].cells
    assert d["rate"].show() == "9.1%"                          # everyone's value before a program's ("Income Program")
    assert d["tenure"].note == "values differ: confirm" and "20 years" in d["tenure"].text and "30 years" in d["tenure"].text


def test_payout_is_never_a_column(facts):
    comp = _comparison()
    assert all("payout" not in str(r.cells).lower() and "1.2%" not in str(r.cells) for r in comp.rows)
    assert "Payout" not in bcmp.table(comp, top=10)


def test_columns_nobody_states_are_left_out(facts):
    comp = _comparison()
    assert "property" not in comp.columns and "Property accepted" in comp.unstated
    assert comp.columns[:3] == ["rate", "ltv", "foir"]


def test_unverified_parameters_are_never_shown(monkeypatch):
    from app.rag import lender_params as lp
    sets = {"Alpha Finance": {"status": lp.PENDING, "params": {"foir": 0.8}},
            "Beta Bank": {"status": lp.VERIFIED, "params": {"foir": 0.7, "max_loan": 2e7}}}
    monkeypatch.setattr(lp, "find", lambda lender, product, segment=None: sets.get(lender))
    assert bcmp._param_cell("foir", "Alpha Finance", "Home Loan", 40e5) is None
    assert bcmp._param_cell("foir", "Beta Bank", "Home Loan", 40e5).show() == "70%"
    assert bcmp._param_cell("max_amount", "Beta Bank", "Home Loan", 40e5).text == "₹2,00,00,000"
    assert bcmp._param_cell("foir", "Beta Bank", "Personal Loan", 40e5) is None    # no Document Chat product


# ------------------------------------------------------------------ why, missing details, documents, table
def test_why_lines_come_from_the_lenders_own_checks():
    alpha, beta = scores()
    why, cond = bcmp.why_lines(alpha)
    assert "covers the request" in why and "760 meets 700+" in why and cond == ""
    why, cond = bcmp.why_lines(beta)
    assert cond.startswith("Fails: 760 is below the minimum 800")
    why, cond = bcmp.why_lines(fs.unscored("Gamma Housing"), "Home Loan")
    assert why == "" and "ask the RM for Gamma Housing's Home Loan criteria" in cond


def test_why_lines_never_quote_checks_that_are_not_the_lenders_rules():
    p = Program(id="x", lender="X", name="HL", loan_type="Home Loan", min_cibil=700, max_ltv=0.8, amount_max=1e8,
                policy_last_verified=TODAY)                         # no FOIR rule: the FOIR estimate is not a reason
    why, _ = bcmp.why_lines(fs.score(rules.evaluate(p, CASE, TODAY), p, None, TODAY))
    assert "Indicative maximum" not in why and "760 meets 700+" in why


def test_missing_details_most_decisive_first():
    open_case = {**CASE, "cibil": "Not Checked", "agreement_value": None, "overdue": None}
    out = bcmp.missing_details(scores(open_case))
    assert [d["criterion"] for d in out][:2] == ["CIBIL", "LTV"]           # both lenders need them
    cibil = out[0]
    assert cibil["lenders"] == ["Alpha Finance", "Beta Bank"] and cibil["points"] > 0
    assert cibil["text"].startswith("CIBIL score: needed by 2 lenders' rules; up to")
    assert any(d["criterion"] == "Current overdue / DPD" and d["lenders"] for d in out)
    why, cond = bcmp.why_lines(scores(open_case)[0])
    assert "To confirm: CIBIL score" in cond


def test_documents_standard_list_and_each_lenders_own(facts):
    from app.services import doc_checklist
    doc_checklist.init_db()                                   # done at startup in the app
    comp = _comparison(subcategory="Resale")
    assert comp.documents and any("PAN" in i for items in comp.documents.values() for i in items)
    assert comp.lender_documents == {"Gamma Housing": ["Last 2 years ITR; 6 months bank statement"]}


def test_the_table(facts):
    md = bcmp.table(_comparison(), top=3)
    lines = md.splitlines()
    assert lines[0] == "| # | Lender | Fit | Rate | Max LTV | FOIR | Max loan | Max tenure | Min CIBIL | Processing fee | RM in city | UM code |"
    assert len(lines) == 2 + 3                                             # header, rule, top 3 rows
    assert lines[2].startswith("| 1 | Alpha Finance (Private Bank) | Eligible, 100/100 | 8.5%-9.5% |")
    assert "| Gamma Housing | Not verified |" in lines[4] and bcmp.NOT_IN_DATA in lines[3]
    assert bcmp.table(bcmp.Comparison("Home Loan", [], [])) == ""


# ------------------------------------------------------------------ the compact comparison (KNOWLEDGE_GAPS decision 12)
def test_the_compact_table_has_short_rows_and_no_per_cell_not_in_data(facts):
    from app.intelligence import lender_status as ls
    comp = _comparison()
    md = bcmp.compact_table(comp, top=4)
    lines = md.splitlines()
    assert lines[0] == "| # | Lender | Fit | Status | Next step | RM in city | UM code |"
    assert bcmp.NOT_IN_DATA not in md                                       # grouped in the detail lines instead
    by = {r.lender: r for r in comp.rows}
    assert by["Alpha Finance"].status_code == ls.STRONG_MATCH and "Strong match" in lines[2]
    assert by["Beta Bank"].status_code == ls.DOES_NOT_MATCH and by["Beta Bank"].next_step.startswith("Not met:")
    assert by["Gamma Housing"].status_code == ls.POLICY_NOT_AVAILABLE
    assert "Policy not available" in lines[4] and "Ask the RM for the Home Loan criteria" in lines[4]
    assert "not a rejection" in bcmp.COMPACT_LEGEND
    assert bcmp.compact_table(bcmp.Comparison("Home Loan", [], [])) == ""


def test_detail_line_states_values_then_one_grouped_unstated_line(facts):
    by = {r.lender: r for r in _comparison().rows}
    g = by["Gamma Housing"].details
    assert g.startswith("Rate 8.9% onwards") and g.count(bcmp.NOT_IN_DATA) == 1
    assert "Min CIBIL" in g.split(bcmp.NOT_IN_DATA)[1]                    # a shown column Gamma does not state
    assert by["Alpha Finance"].details.startswith("Rate 8.5%-9.5%")


def test_next_step_for_each_status():
    from app.intelligence import lender_status as ls
    s = lambda code, findings=(): fs.FitScore("L", "", status_code=code, findings=list(findings))
    assert bcmp.next_step(s(ls.MORE_INFORMATION_REQUIRED, [("CIBIL", rules.UNKNOWN, "")]), "LAP") == "Share: CIBIL score"
    assert bcmp.next_step(s(ls.POSSIBLE_MATCH, [("LTV", rules.DEV, "LTV 85% above 80%")])).startswith("Needs approval: LTV")
    assert "current LAP criteria" in bcmp.next_step(s(ls.POLICY_OUTDATED), "LAP")
    assert "disagree" in bcmp.next_step(s(ls.POLICY_CONFLICT))
    assert "could not be read" in bcmp.next_step(s(ls.RETRIEVAL_FAILURE))
    assert "does not state" in bcmp.next_step(s(ls.MORE_INFORMATION_REQUIRED))


@pytest.mark.parametrize("mode,role,compact", [("off", "admin", False), ("admin", "admin", True),
                                               ("admin", "user", False), ("on", "user", True)])
def test_the_compact_layout_follows_the_viewer(monkeypatch, mode, role, compact):
    import contextvars
    from app.core.config import get_settings
    from app.intelligence import bank_recommend, lender_status
    monkeypatch.setattr(get_settings(), "knowledge_gaps", mode)

    def run():
        lender_status.set_viewer({"role": role})
        adv = bank_recommend.Advice("Home Loan", "", "", _comparison_plain(), [], compact=lender_status.shown())
        return adv
    adv = contextvars.copy_context().run(run)                       # the viewer never leaks out of its request
    assert adv.compact is compact and lender_status._viewer.get() is None
    assert ("| Status | Next step |" in adv.table()) is compact
    assert adv.record()["compact"] is compact and "status_code" in adv.record()["rows"][0]
    rules_text = "\n".join(b for _, b in bank_recommend.sections(adv))
    assert (bcmp.COMPACT_LEGEND in rules_text) is compact


def _comparison_plain():
    return bcmp.build("Home Loan", scores(), CASE, programs=[ALPHA, BETA], universe=[])
