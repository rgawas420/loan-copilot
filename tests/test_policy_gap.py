"""A lender's product with no policy in the knowledge base: the app says so and shows only what it holds for exactly
that lender and product (approved facts, pending facts marked so, RM counts), never another product's terms."""
from types import SimpleNamespace

import pytest

from app.rag import official_answer, policy_gap, states
from app.rag.retrieval import understand
from app.services import knowledge_base as kb
from app.services import policy_facts
from tests.test_banker_directory import LT, _xlsx, folder  # noqa: F401  (fixture)

FACTS = """lender,product,fact,value,customer_category,effective_until,source
L&T Finance,Personal Loan,payout,3% up to 5 Cr,,,Slab Book Unsecured July 2026.xlsx
L&T Finance,Personal Loan,roi,11.5%,,2026-01-31,Old Rate Card.xlsx
L&T Finance,Personal Loan,min_cibil,725,,,ChatGPT paste
L&T Finance,Salaried,foir,80%,,,SME LAP flyer
L&T Finance,,min_cibil,750+,,,SME LAP flyer
L&T Finance,Business Loan,min_cibil,700,,,BL flyer
"""


@pytest.fixture
def kb_with_lt(folder):  # noqa: F811
    (folder / "01 - Policies").mkdir()
    (folder / "01 - Policies" / "L&T Finance Business Loan Policy.txt").write_text(
        "L&T Finance business loan for self-employed: vintage 3 years, turnover above 1 Cr.", encoding="utf-8")
    (folder / "01 - Policies" / "HDFC Bank Personal Loan Policy.txt").write_text(
        "HDFC Bank personal loan for salaried: minimum salary 25,000.", encoding="utf-8")
    _xlsx(folder / "03 - Banker & RM Lists" / "Pan India RM list Aug 2026.xlsx", LT)
    kb.sync()
    policy_facts.import_csv(FACTS)
    policy_facts.approve([r["fact_id"] for r in policy_facts.listing() if r["fact"] in ("payout", "roi")])
    return folder


def _gap(question, selected=()):
    return policy_gap.find(question, understand(question, None, None, use_llm=False), list(selected))


def test_the_gap_shows_only_what_is_held_for_this_lender_and_product(kb_with_lt):
    gap = _gap("personal loan of L&T Finance for salary person")
    assert gap is not None and (gap.lender, gap.product) == ("L&T Finance", "Personal Loan")
    text = gap.text()
    assert "A complete L&T Finance Personal Loan eligibility policy was not found in the knowledge base" in text
    assert "**Payout** (approved; source: Slab Book Unsecured July 2026.xlsx): 3% up to 5 Cr" in text
    assert "Minimum CIBIL (**pending review, not confirmed**; source: ChatGPT paste): 725" in text
    assert "11.5%" not in text                                      # approved but expired
    for other in ("80%", "750+", "700"):                            # "Salaried", no product, Business Loan
        assert other not in text, other
    assert "**RMs:** 3 L&T Finance Personal Loan RMs for 2 cities (most in Pune 2, Mumbai 1)" in text
    assert not any(n in text for n in ("Amol", "Sana", "Ravi", "98000001"))
    assert 'Business Loan (1: "L&T Finance Business Loan Policy")' in text
    assert "None of them is a Personal Loan policy" in text
    for invented in ("salary", "minimum salary", "25,000"):         # nothing inferred, nothing from HDFC
        assert invented not in text.lower().replace("minimum income", "")
    assert gap.chips() == [states.action("Personal Loan RMs", "L&T Finance Personal Loan RM")]
    prep = SimpleNamespace(profile=None, route_obj=None, state=states.KNOWLEDGE_BASE_GAP, refs=[], bankers=None,
                           rm_cities=None, gap=gap)
    assert states.decide(prep, {}, None)["actions"] == gap.chips()


@pytest.mark.parametrize("question", ["What are the eligibility criteria for L & T PL?",
                                      "Do we have any L and T personal loan policy document?"])
def test_spellings_and_wordings_reach_the_same_gap(kb_with_lt, question):
    gap = _gap(question)
    assert gap is not None and gap.what == "L&T Finance Personal Loan"


def test_no_gap_when_the_policy_exists_or_was_found(kb_with_lt):
    assert _gap("HDFC Bank personal loan eligibility") is None                      # tagged policy document
    found = SimpleNamespace(bank_match=True, product_match=True)
    assert _gap("L&T personal loan eligibility", [found]) is None                   # a passage names both
    other = SimpleNamespace(bank_match=True, product_match=False)
    assert _gap("L&T personal loan eligibility", [other]) is not None               # a business-loan passage


@pytest.mark.parametrize("question", ["L&T personal loan payout", "L&T personal loan RM", "L&T PL code",
                                      "Compare L&T personal loan and business loan", "L&T and HDFC personal loan",
                                      "personal loan eligibility", "L&T Finance details"])
def test_other_questions_are_not_gaps(kb_with_lt, question):
    assert _gap(question) is None


def test_an_untagged_document_naming_the_product_is_not_a_gap(kb_with_lt):
    (kb_with_lt / "01 - Policies" / "L&T Finance Product Note.txt").write_text(
        "L&T Finance: personal loan for salaried employees of listed companies.", encoding="utf-8")
    kb.sync()
    assert _gap("L&T personal loan eligibility") is None


def test_nothing_held_or_the_website_fallback_on_means_the_normal_answer(kb_with_lt, monkeypatch):
    assert _gap("Axis Bank gold loan eligibility") is None                           # nothing at all for Axis
    monkeypatch.setattr(official_answer, "enabled", lambda: True)
    assert _gap("L&T personal loan eligibility") is None
