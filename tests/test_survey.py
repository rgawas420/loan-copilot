"""Which lenders accept R-Zone (app/rag/survey.py), and lender flyer collections tagged per page."""
from app.rag import entities, survey
from app.services.ingestion import Part, chunk_parts, page_banks
from tests.test_lookup import FakeLLM, _client, _events, folder  # noqa: F401  (fixture)

import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.services import knowledge_base as kb


def test_ocr_run_together_names_are_found():
    assert entities.page_lender("ICICIBank India's Most Trusted Home Loans ICICIBank") == "ICICI Bank"
    assert entities.page_lender("Sapno ka ICICIHome Finance GharKiBaat ICICI Home Finance") == "ICICI Home Finance"
    assert entities.page_lender("YESBANK MicroLAP") == "Yes Bank"
    assert entities.page_lender("TRUHOME formerly Shriram Housing Finance") == "TruHome Finance"
    assert entities.page_lender("taxis and buses") == ""                 # a short alias never matches inside words


def test_a_collection_of_flyers_is_tagged_page_by_page():
    parts = [Part(label=f"Page {i}", page=i, text=t) for i, t in enumerate(
        ["Standard Chartered home loans", "Credit Saison LAP: FCU positive of RZone certificate",
         "Kotak Vishwas: Gunthewari, Gaothan", "PEOPLE PROGRESS"], 1)]
    assert page_banks(parts) == {1: "Standard Chartered", 2: "Credit Saison", 3: "Kotak Mahindra Bank", 4: ""}
    docs = chunk_parts(parts, "flyers.pdf", {"title": "flyers", "bank": "Standard Chartered"})
    assert [d.metadata["bank"] for d in docs] == ["Standard Chartered", "Credit Saison", "Kotak Mahindra Bank", ""]
    assert "Bank: Credit Saison" in docs[1].page_content and "Standard Chartered" not in docs[1].page_content
    one = [Part(label="Page 1", page=1, text="HDFC Bank policy"), Part(label="Page 2", page=2, text="ICICI Bank rate")]
    assert page_banks(one) == {}                                         # two lenders: not a collection


def test_topics_of_a_which_lenders_question():
    assert survey.detect("R zone plot property doing lenders in maharashtra", []) == ["R-Zone"]
    assert survey.detect("Which banks fund RZone and gunthewari?", []) == ["R-Zone", "Gunthewari"]
    assert survey.detect("HDFC R zone policy", ["HDFC Bank"]) == []      # one lender's policy: the usual search
    assert survey.detect("lenders for LAP in Pune", []) == []             # no surveyed topic


def test_a_which_lenders_question_gets_a_passage_per_lender(folder, monkeypatch):
    (folder / "Credit Saison.txt").write_text("Credit Saison LAP. FCU positive of RZone certificate. NA Plot Purchase.")
    (folder / "Hero.txt").write_text("Hero FinCorp LAP. Residential Zone (R Zone) properties doable.")
    (folder / "Kotak.txt").write_text("Kotak Vishwas: Gram Panchayat, Gunthewari, R-Zone properties covered.")
    (folder / "Other.txt").write_text("Axis Bank home loan for salaried customers.")
    kb.sync()
    s = survey.find("R zone property lenders", [])
    assert sorted(s.lenders) == ["Credit Saison", "Hero FinCorp", "Kotak Mahindra Bank"]

    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    llm = FakeLLM(["| Credit Saison [S1] |"])
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    _events(_client().post("/api/chat/stream", json={"mode": "kb", "question": "R zone property doing lenders"}).text)
    prompt = llm.prompts[0]
    assert "accept a kind of property or case (R-Zone)" in prompt
    assert all(f"Lender: {b}" in prompt for b in ("Credit Saison", "Hero FinCorp", "Kotak Mahindra Bank"))
    assert "Axis Bank" not in prompt


def _flyers(folder):
    (folder / "Credit Saison.txt").write_text("Credit Saison LAP. FCU positive of RZone certificate.\n\n"
                                              "Share your cases 95032 22622")
    (folder / "Hero.txt").write_text("Hero FinCorp LAP. Residential Zone (R Zone) properties doable.")


def test_without_a_city_the_flyers_own_number_is_given(folder):
    _flyers(folder)
    kb.sync()
    s = survey.find("R zone lenders in maharashtra", [])
    by = {d.metadata["bank"]: d.page_content for d in s.docs}
    assert s.city == "" and s.bankers is None
    assert "Number on this lender's flyer: 9503222622" in by["Credit Saison"] or "95032 22622" in by["Credit Saison"]
    assert "Number on this lender's flyer" not in by["Hero FinCorp"]       # no number on its flyer: none invented


def test_with_a_city_each_lender_gets_one_rm_from_the_directory(folder, monkeypatch):
    from tests.test_lookup import _xlsx
    _flyers(folder)
    _xlsx(folder / "rms.xlsx", [["Bank", "Product", "City", "RM Name", "Mobile"],
                                ["Credit Saison (Kisetsu Saison Finance (India) Pvt Ltd)", "LAP", "Pune", "Nikhil Thorat", "9503222622"],
                                ["Hero FinCorp", "LAP", "Pune", "Shrikant Bhagale", "7875718914"],
                                ["Hero FinCorp", "LAP", "Pune", "Second Person", "7875718915"],
                                ["Axis Bank", "LAP", "Pune", "Not Asked", "9800000001"]])
    kb.sync()
    s = survey.find("R zone lenders in Pune with RM contacts", [])
    assert s.city == "Pune"
    assert sorted(b.lender for b in s.bankers.top) == ["Credit Saison", "Hero FinCorp"]     # one RM each, no Axis
    assert ("Credit Saison", "Nikhil Thorat") in [(b.lender, b.name) for b in s.bankers.top]
    assert "BANKER MATCH" in s.documents()[-1].page_content

    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    llm = FakeLLM(["| Credit Saison [S1] |"])
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    _events(_client().post("/api/chat/stream", json={"mode": "kb", "question": "R zone lenders in Pune with RM contacts"}).text)
    prompt = llm.prompts[0]
    assert "Lender: Credit Saison" in prompt and "Nikhil Thorat" in prompt and "Not Asked" not in prompt   # not the banker path
    assert "Check before login" in prompt and "Residential zone or Red zone" in prompt


def test_bracketed_list_names_are_one_lender():
    from app.services.banker_directory import canonical_lender
    assert canonical_lender("SHRIRAM (Truhome Finance)") == ("TruHome Finance", True)
    assert canonical_lender("Credit Saison (Kisetsu Saison Finance (India) Pvt Ltd)") == ("Credit Saison", True)
    assert canonical_lender("HDFC Credila Financial Services")[1] is False


def test_keyword_search_finds_words_ocr_ran_together(folder):
    joined = kb.joined_terms("Does ICICI Bank fund R zone NA plot?")
    assert {"rzone", "naplot"} <= set(joined) and "icicibank" not in joined      # a bank name: bank-filtered search
    (folder / "Saison.txt").write_text("Credit Saison: FCU positive of RZone certificate, NAPlot purchase allowed.")
    (folder / "Other.txt").write_text("Axis Bank zone office list.")
    kb.sync()
    hits = kb.lexical_search("R zone NA plot", 5)
    assert hits and "Saison.txt" in hits[0].metadata["source"]
