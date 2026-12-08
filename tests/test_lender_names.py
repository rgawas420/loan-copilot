"""Lender and product names however they are written: "L&T", "L & T", "L and T"; dotted acronyms; product short
forms. Distinct lenders stay distinct, and short names never match inside other words."""
import pytest

from app.rag import entities, lookup
from app.rag.retrieval import understand
from app.services import aliases
from app.services import banker_directory as bd


@pytest.mark.parametrize("text", ["L&T", "L & T", "L and T", "l&t finance", "L & T Finance", "L and T Finance",
                                  "L  &  T", "L&T FINANCE", "LTFS"])
def test_every_spelling_of_l_and_t_is_one_lender(text):
    assert entities.find_banks(text) == ["L&T Finance"]
    assert bd.canonical_lender(text) == ("L&T Finance", True)


def test_the_spaced_spelling_in_a_question_finds_the_lender_and_product():
    for q in ["L & T personal loan RM in Pune", "L and T PL contact number", "Who is the RM for L&T personal loan?",
              "eligibility criteria for L & T PL?"]:
        plan = understand(q, None, None, use_llm=False)
        assert plan.banks == ["L&T Finance"], q
        assert plan.products == ["Personal Loan"], q


def test_a_spreadsheet_row_spelling_matches_the_lender():
    row = "Lender Name: L & T | Bank/ NBFC RM Name: Amol | Policies: 25k cat a / address proof req / pf compulsory"
    assert entities.mentions(row, ["L&T Finance"], entities.table("bank"))
    assert entities.page_lender(row) == "L&T Finance"
    # the lookup filters on the lender separately: its name is not left over as a word to match
    assert lookup.filter_words("L & T personal loan contact Pune", ["L&T Finance"], ["Personal Loan"]) == ["pune"]


def test_unverified_relations_stay_separate():
    for text in ["L&T Housing Finance", "L & T Housing Finance", "L and T Housing Finance"]:
        assert entities.find_banks(text) == ["L&T Housing Finance"], text
        assert bd.canonical_lender(text) == ("L&T Housing Finance", True), text
    assert entities.page_lender("L & T Housing Finance home loan policy, L & T Housing Finance") == "L&T Housing Finance"
    assert bd.canonical_lender("L&T- NBFC (Digital)")[1] is False
    assert bd.canonical_lender("L & T Digital")[1] is False
    assert bd.canonical_lender("L & T Consulting")[1] is False
    # proposed, not verified: not an alias yet
    assert entities.find_banks("Larsen & Toubro Finance") == []


@pytest.mark.parametrize("text", ["BL T", "ALTTRANS", "ltd", "plt", "Apply and track loans", "salt and tea",
                                  "col and t", "HL&T", "L&TT"])
def test_short_names_do_not_match_inside_other_words(text):
    assert entities.find_banks(text) == []


def test_and_and_ampersand_are_the_same_for_every_lender():
    assert entities.find_banks("Punjab and Sind Bank") == entities.find_banks("Punjab & Sind Bank") == ["Punjab & Sind Bank"]
    assert entities.find_banks("Mahindra and Mahindra Financial") == ["Mahindra Finance"]
    # the HFC subsidiary is its own lender (LENDER_RULES_AUDIT.md decision 9)
    assert entities.find_banks("MAS Rural Housing & Mortgage") == ["MAS Rural Housing Finance"]


def test_dotted_acronyms_are_read_as_one_word():
    assert entities.find_banks("H.D.F.C Bank home loan") == ["HDFC Bank"]
    assert entities.find_banks("I.C.I.C.I. Bank") == ["ICICI Bank"]
    assert entities.find_products("L&T P.L. contact") == ["Personal Loan"]
    assert entities._norm("rate 8.5% p.a. for 1.5 years") == "rate 8.5% pa for 1.5 years"


@pytest.mark.parametrize("text, product", [("PL", "Personal Loan"), ("personal loan", "Personal Loan"),
                                           ("BL", "Business Loan"), ("business loan", "Business Loan"),
                                           ("HL", "Home Loan"), ("home loan", "Home Loan"),
                                           ("LAP", "LAP"), ("loan against property", "LAP")])
def test_product_short_forms(text, product):
    assert entities.find_products(f"L&T {text} details") == [product]


def test_products_are_kept_apart():
    assert entities.find_products("L & T personal loan contact") == ["Personal Loan"]
    assert entities.find_products("L & T business loan contact") == ["Business Loan"]
    assert entities.find_products("Compare L&T personal loan and business loan") == ["Personal Loan", "Business Loan"]
    assert entities.find_products("L&T Finance") == []


def test_an_admin_alias_cannot_take_a_spelling_of_another_lender(monkeypatch):
    monkeypatch.setattr(bd, "rebuild_quietly", lambda: None)
    try:
        for spelling in ("L & T", "l and t"):
            with pytest.raises(ValueError, match="already means L&T Finance"):
                aliases.add("bank", spelling, "HDFC Bank")
    finally:
        for a in aliases.listing():
            aliases.remove(a["kind"], a["alias"])
