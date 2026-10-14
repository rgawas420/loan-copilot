"""Drafting requests (WhatsApp, email, training notes): detected, written under drafting rules from the passages
only, never "not found", customer drafts kept free of internal data, and no claim-check rewrite of the wording."""
import app.rag.calc_question as cq
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.rag import drafting, live_check


def test_detects_drafting_requests():
    cases = {"Draft a WhatsApp message for my customer about HDFC home loan documents": "whatsapp",
             "write a training note on LAP eligibility for new partners": "training",
             "create an email to a customer about BT benefits": "email",
             "make an instagram caption on gold loan": "social",
             "send me a follow-up message for leads": "message",
             "compose an SMS reminder for EMI": "sms"}
    for q, kind in cases.items():
        assert drafting.detect(q) == kind, q
    for q in ["what is the HDFC home loan ROI", "what documents are needed for LAP", "write the RM list in a table",
              "post disbursal documents for SBI", "give me the text of the RBI circular", "SBI customer care number"]:
        assert drafting.detect(q) is None, q


def test_audience_decides_what_a_draft_may_contain():
    customer = drafting.rules("whatsapp", "WhatsApp message for my customer about HDFC payout")
    assert "CUSTOMER" in customer and "never include payouts" in customer
    unknown = drafting.rules("whatsapp", "WhatsApp message about HDFC home loan")
    assert "never include payouts" in unknown                               # unknown audience: the safe side
    internal = drafting.rules("whatsapp", "WhatsApp broadcast for partners about the new payout grid")
    assert "partners or the team" in internal
    assert "[ROI]" in customer and "Never promise approval" in customer


def _prep(monkeypatch, question):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(cq, "compute", lambda q, use_llm=True: None)
    return chat.Prepared("kb", question, {}, {}, None, [], [], "", use_llm=False)


def test_a_draft_is_written_even_without_passages(monkeypatch):
    prep = _prep(monkeypatch, "Draft a WhatsApp good morning message for my customers")
    assert prep.draft == "whatsapp" and not prep.not_found
    system = prep.messages[0].content
    assert "DRAFT a WhatsApp message" in system and "generic" in system
    assert prep.trace("x", prep.finish("x"), None, {})["draft"] == "whatsapp"


def test_ordinary_questions_are_unchanged(monkeypatch):
    prep = _prep(monkeypatch, "what is the HDFC home loan ROI")
    assert prep.draft is None and prep.not_found and "DRAFT" not in prep.messages[0].content


def test_drafts_skip_the_claim_check(monkeypatch):
    prep = _prep(monkeypatch, "Draft a WhatsApp message for my customers about home loans")
    assert live_check.check(prep, "Hello! We are happy to help. Based on: general wording only", llm=None) is None
