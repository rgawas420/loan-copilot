"""The reranker service: the same scores as in-process, requests that arrive together scored in one model run, and
the app falling back to its own model when the service cannot be reached."""
import math
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.rag import rerank


def _fake_logits(pairs):
    return [float(len(t) % 7) - 3 for _, t in pairs]


@pytest.fixture
def service(monkeypatch):
    from app import rerank_service
    runs = []
    monkeypatch.setattr(rerank, "_load", lambda: object())
    monkeypatch.setattr(rerank, "_model", object())
    monkeypatch.setattr(rerank, "logits", lambda pairs: runs.append(len(pairs)) or _fake_logits(pairs))
    monkeypatch.setattr(rerank_service, "BATCH_WAIT_S", 0.2)
    with TestClient(rerank_service.app) as c:
        yield c, runs


def test_the_service_returns_the_models_logits(service):
    c, runs = service
    texts = ["fee 1%", "rate of interest 9.5%", ""]
    got = c.post("/rerank", json={"query": "processing fee", "texts": texts}).json()
    assert got["logits"] == _fake_logits([("q", t) for t in texts]) and runs == [3]
    assert c.post("/rerank", json={"query": "q", "texts": []}).json()["logits"] == []
    assert c.get("/health").json()["ok"] is True


def test_requests_arriving_together_are_scored_in_one_run(service):
    c, runs = service
    out = {}

    def ask(n):
        out[n] = c.post("/rerank", json={"query": f"q{n}", "texts": [f"text {n}"] * (n + 1)}).json()["logits"]
    threads = [threading.Thread(target=ask, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(runs) == 1 + 2 + 3 + 4 and len(runs) < 4                     # merged into fewer model runs
    assert all(out[n] == _fake_logits([("q", f"text {n}")] * (n + 1)) for n in range(4))   # each got its own


def test_the_app_maps_the_services_logits_like_its_own(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "reranker", "cross-encoder/ms-marco-MiniLM-L-6-v2")
    monkeypatch.setattr(s, "reranker_url", "http://reranker:8100")
    monkeypatch.setattr(rerank, "_service_failed_at", 0.0)
    seen = []

    def handler(req):
        import json
        body = json.loads(req.content)
        seen.append(str(req.url))
        return httpx.Response(200, json={"logits": _fake_logits([(body["query"], t) for t in body["texts"]])})
    monkeypatch.setattr(rerank, "_client", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(rerank, "_load", lambda: pytest.fail("the local model must not load"))
    scores, used = rerank.score("processing fee", ["fee 1%", "rate 9.5%"])
    want = [round(1 / (1 + math.exp(-x)), 4) for x in _fake_logits([("", "fee 1%"), ("", "rate 9.5%")])]
    assert scores == want and used == s.reranker and seen == ["http://reranker:8100/rerank"]


def test_the_app_uses_its_own_model_when_the_service_is_down(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "reranker", "cross-encoder/ms-marco-MiniLM-L-6-v2")
    monkeypatch.setattr(s, "reranker_url", "http://reranker:8100")
    monkeypatch.setattr(rerank, "_service_failed_at", 0.0)
    calls = []

    def down(req):
        calls.append(1)
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(rerank, "_client", httpx.Client(transport=httpx.MockTransport(down)))
    monkeypatch.setattr(rerank, "_load", lambda: object())
    monkeypatch.setattr(rerank, "logits", _fake_logits)
    first, _ = rerank.score("q", ["a", "bb"])
    second, _ = rerank.score("q", ["a", "bb"])
    assert first == second == [round(1 / (1 + math.exp(-x)), 4) for x in _fake_logits([("", "a"), ("", "bb")])]
    assert calls == [1]                                                   # not tried again for SERVICE_RETRY_S
    assert "service" not in rerank.describe()
