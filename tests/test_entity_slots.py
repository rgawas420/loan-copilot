"""Passages naming the asked lender AND product: reranked even when the hybrid search ranked them below the pool,
and allowed into free slots below the relevance threshold, without counting as evidence for "sufficient"."""
from types import SimpleNamespace

import pytest
from langchain_core.documents import Document

from app.core.config import get_settings
from app.rag import policy_gap, rerank, retrieval
from app.services import kb_versions

SCORES = {"generic a": 0.9, "generic b": 0.8, "generic c": 0.7, "lt pl row": 0.5, "lt pl weak": 0.1,
          "lt pl weaker": 0.08, "lt pl weakest": 0.06, "lt pl noise": 0.01, "lt only": 0.6, "low generic": 0.1}


@pytest.fixture(autouse=True)
def stub(monkeypatch):
    monkeypatch.setattr(rerank, "score", lambda q, texts, weights=None: ([SCORES[t] for t in texts], "stub"))
    monkeypatch.setattr(retrieval, "_authority", lambda: {})
    monkeypatch.setattr(get_settings(), "rag_top_k", 6)
    monkeypatch.setattr(get_settings(), "rag_min_relevance", 0.2)


def _cands(*specs):
    """(text, fused, bank_match, product_match) -> candidates, each from its own file."""
    out = {}
    for i, (text, fused, bank, product) in enumerate(specs):
        c = retrieval.Candidate(doc=Document(page_content=text, metadata={"source": f"f{i}.md"}), key=text,
                                fused=fused, bank_match=bank, product_match=product)
        out[text] = c
    return out


def _plan(banks=("L&T Finance",), products=("Personal Loan",)):
    return retrieval.Plan(question="q", standalone="q", queries=["q"], banks=list(banks), products=list(products))


def test_lender_and_product_passages_below_the_pool_are_reranked():
    cands = _cands(("generic a", 0.9, True, False), ("generic b", 0.8, True, False), ("generic c", 0.7, True, False),
                   ("lt only", 0.6, True, False), ("lt pl row", 0.5, True, True))
    info = retrieval.rerank_and_select(_plan(), cands, pool_size=3)
    assert cands["lt pl row"].reserved and cands["lt pl row"].rerank == 0.5 and cands["lt pl row"].selected
    assert cands["lt only"].rerank is None and not cands["lt only"].reserved      # the lender alone: no slot
    assert info["reserved"] == ["lt pl row"] and info["pool"] == 4

    cands = _cands(("generic a", 0.9, True, False), ("lt pl row", 0.5, True, True))
    retrieval.rerank_and_select(_plan(products=()), cands, pool_size=1)           # no product asked: no slot
    assert cands["lt pl row"].rerank is None


def test_free_slots_take_weak_lender_and_product_passages_only():
    cands = _cands(("generic a", 0.9, True, False), ("lt pl weak", 0.5, True, True), ("lt pl weaker", 0.4, True, True),
                   ("lt pl weakest", 0.35, True, True), ("lt pl noise", 0.3, True, True), ("low generic", 0.2, True, False))
    info = retrieval.rerank_and_select(_plan(), cands)
    assert [c.key for c in cands.values() if c.selected] == ["generic a", "lt pl weak", "lt pl weaker"]
    assert info["below_threshold"] == ["lt pl weak", "lt pl weaker"]               # at most 2
    assert not cands["lt pl noise"].selected                                       # under the floor
    assert not cands["low generic"].selected                                       # not the lender's product

    sel = [c for c in cands.values() if c.selected]
    assert retrieval.validate(_plan(), sel)["sufficient"]                         # "generic a" is evidence
    only_weak = [cands["lt pl weak"], cands["lt pl weaker"]]
    assert not retrieval.validate(_plan(), only_weak)["sufficient"]               # weak ones never are


def test_no_free_slot_no_weak_passage(monkeypatch):
    monkeypatch.setattr(get_settings(), "rag_top_k", 2)
    cands = _cands(("generic a", 0.9, True, False), ("generic b", 0.8, True, False), ("lt pl weak", 0.5, True, True))
    retrieval.rerank_and_select(_plan(), cands)
    assert not cands["lt pl weak"].selected


def test_a_contact_list_row_does_not_count_as_the_lenders_policy(monkeypatch):
    monkeypatch.setattr(kb_versions, "authority_map", lambda: {"rm.xlsx": {"doc_type": "Contacts"},
                                                              "policy.md": {"doc_type": "Policy"}})
    row = SimpleNamespace(doc=Document(page_content="L & T | Personal Loan | Amol", metadata={"source": "rm.xlsx"}))
    policy = SimpleNamespace(doc=Document(page_content="L&T personal loan policy", metadata={"source": "policy.md"}))
    unknown = SimpleNamespace(doc=Document(page_content="uploaded", metadata={"source": "upload.pdf"}))
    assert not policy_gap._is_policy(row)
    assert policy_gap._is_policy(policy) and policy_gap._is_policy(unknown)


def test_best_keyword_only_matches_are_reranked_when_switched_on(monkeypatch):
    """ACCURACY_PROMPT.md Stage 2: the Aavas poster had the top keyword score, was found by keyword search only, so
    rank fusion left it out of the pool and it was never reranked. RAG_KEYWORD_RESERVED=N reranks the N best."""
    def cands():
        out = _cands(("generic a", 0.9, True, False), ("generic b", 0.8, True, False), ("lt only", 0.01, True, False),
                     ("low generic", 0.02, False, False), ("lt pl noise", 0.015, True, False))
        out["lt only"].keyword_score, out["low generic"].keyword_score, out["lt pl noise"].keyword_score = 24.6, 30.0, 5.0
        return out

    c = cands()
    retrieval.rerank_and_select(_plan(products=()), c, pool_size=2)               # off (default): not reranked
    assert c["lt only"].rerank is None
    monkeypatch.setattr(get_settings(), "rag_keyword_reserved", 1)
    c = cands()
    info = retrieval.rerank_and_select(_plan(products=()), c, pool_size=2)
    # the lender is named: only its own passages; of those, the best keyword score
    assert c["lt only"].reserved and c["lt only"].selected and c["low generic"].rerank is None
    assert c["lt pl noise"].rerank is None and info["pool"] == 3
    c = cands()
    retrieval.rerank_and_select(_plan(banks=(), products=()), c, pool_size=2)    # no lender: the best overall
    assert c["low generic"].reserved and c["lt only"].rerank is None
