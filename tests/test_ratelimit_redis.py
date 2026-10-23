"""Rate limits in Redis: one window per user across processes, refused hits not counted, and the in-process limit
when Redis cannot be reached."""
import pytest
from fastapi import HTTPException

from app.core import ratelimit
from app.core.config import get_settings

fakeredis = pytest.importorskip("fakeredis")


@pytest.fixture
def redis_on(monkeypatch):
    server = fakeredis.FakeServer()
    monkeypatch.setattr(get_settings(), "redis_url", "redis://redis:6379/0")
    monkeypatch.setattr(ratelimit, "_redis", fakeredis.FakeRedis(server=server))
    monkeypatch.setattr(ratelimit, "_redis_down_at", 0.0)
    monkeypatch.setattr(ratelimit, "_hits", type(ratelimit._hits)(ratelimit._hits.default_factory))
    return server


def test_the_limit_is_shared_by_every_process(redis_on):
    other_process = fakeredis.FakeRedis(server=redis_on)             # another web process, the same Redis
    for _ in range(3):
        ratelimit._hit("user:7", 5)
    assert ratelimit._redis_allows(other_process, "user:7", 5, 60) and ratelimit._redis_allows(other_process, "user:7", 5, 60)
    with pytest.raises(HTTPException) as e:
        ratelimit._hit("user:7", 5)                                   # 3 here + 2 there = the limit
    assert e.value.status_code == 429
    assert other_process.zcard("ratelimit:user:7") == 5               # the refused hit was not counted
    ratelimit._hit("user:8", 5)                                       # another user: their own window
    assert not ratelimit._hits                                        # nothing kept in this process


def test_redis_down_falls_back_to_the_in_process_limit(redis_on, monkeypatch, caplog):
    class Down:
        def pipeline(self, **_):
            raise ConnectionError("refused")
    monkeypatch.setattr(ratelimit, "_redis", Down())
    for _ in range(2):
        ratelimit._hit("user:9", 2)
    with pytest.raises(HTTPException):
        ratelimit._hit("user:9", 2)
    assert len(ratelimit._hits["user:9"]) == 2 and "Redis rate limit unavailable" in caplog.text
    assert caplog.text.count("Redis rate limit unavailable") == 1     # not retried for REDIS_RETRY_S
