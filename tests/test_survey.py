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
