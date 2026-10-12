"""A slow vector store does not hold up the answer."""
import time

import app.rag.vectorstore as vectorstore
from app.core.config import get_settings


class Slow:
    def similarity_search_with_score(self, query, k, filter=None):
        time.sleep(1.0)
        return [("late", 0.9)]


def test_slow_vector_search_is_skipped(monkeypatch, caplog):
    monkeypatch.setattr(vectorstore, "is_pinecone", lambda: True)
    monkeypatch.setattr(get_settings(), "vector_timeout_s", 0.2)
    t = time.perf_counter()
    assert vectorstore._scored(Slow(), "q", 5, None) == []
    assert time.perf_counter() - t < 0.8 and "longer than 0.2s" in caplog.text
    monkeypatch.setattr(get_settings(), "vector_timeout_s", 0)
    assert vectorstore._scored(Slow(), "q", 5, None) == [("late", 0.9)]



class ByVector:
    def __init__(self):
        self.vectors = []

    def similarity_search_by_vector_with_score(self, vec, k, filter=None):
        self.vectors.append(vec)
        return [("hit", 0.8)]


def test_one_embedding_per_query_text(monkeypatch):
    calls = []

    class Emb:
        def embed_query(self, q):
            calls.append(q)
            return [0.1, 0.2]
    monkeypatch.setattr(vectorstore, "is_pinecone", lambda: True)
    monkeypatch.setattr(vectorstore, "get_embeddings", lambda: Emb())
    vectorstore._query_vector.cache_clear()
    store = ByVector()
    for flt in (None, {"corpus": "x"}, {"bank": {"$in": ["HDFC"]}}):     # primary, other sources, bank-scoped
        assert vectorstore._scored(store, "hdfc home loan roi", 5, flt) == [("hit", 0.8)]
    assert calls == ["hdfc home loan roi"] and store.vectors == [[0.1, 0.2]] * 3
    vectorstore._query_vector.cache_clear()
