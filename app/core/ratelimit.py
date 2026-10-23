"""Sliding-window rate limit for the LLM-backed endpoints.

Logged-in users are limited per account: partners in one office share a public IP, so a per-IP limit would let
one busy branch lock out its colleagues. Requests without a valid session are limited per client IP. The user
comes from the validated session (the same lookup the endpoint uses), so a made-up cookie gives no new bucket.

In-process by default. With REDIS_URL set the windows live in Redis, so a user has one limit across every web
process and server; if Redis cannot be reached the in-process limit applies (for REDIS_RETRY_S) and it is logged.
"""
import logging
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request

from app.api.deps import optional_user
from app.core.config import get_settings

log = logging.getLogger(__name__)

_hits: dict = defaultdict(deque)
_lock = threading.Lock()
_SWEEP_AT = 5000                      # drop idle buckets once there are this many
REDIS_RETRY_S = 30
_redis = None
_redis_down_at = 0.0


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def rate_limited(request: Request, user=Depends(optional_user)):
    key = f"user:{user['id']}" if user else "ip:" + _ip(request)
    _hit(key, get_settings().rate_limit_per_min)


def auth_rate_limited(request: Request):
    """Separate, stricter bucket for login and register (slows password guessing)."""
    _hit("auth:" + _ip(request), get_settings().auth_rate_limit_per_min)


KEY_TESTS_PER_MIN, KEY_TESTS_PER_DAY = 5, 30


def key_test_limited(user=Depends(optional_user)):
    """Checking an own API key calls the provider: a few a minute and a day per account (keys are not guessable
    through us, and a stolen session cannot hammer a provider)."""
    if user:
        _hit(f"keytest:{user['id']}", KEY_TESTS_PER_MIN, message="Too many key checks. Wait a minute and try again.")
        _hit(f"keytest-day:{user['id']}", KEY_TESTS_PER_DAY, window=86400,
             message="You have checked keys too many times today. Try again tomorrow.")


def _redis_client():
    """The Redis connection when REDIS_URL is set and Redis has not just failed, else None."""
    global _redis
    url = (get_settings().redis_url or "").strip()
    if not url or time.monotonic() - _redis_down_at < REDIS_RETRY_S:
        return None
    if _redis is None:
        import redis
        _redis = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
    return _redis


def _redis_allows(r, key: str, limit: int, window: int) -> bool:
    """One hit in Redis's window for key: True when within the limit. A refused hit is not counted (as in-process)."""
    now = time.time()
    k, member = f"ratelimit:{key}", f"{now:.6f}:{secrets.token_hex(4)}"
    p = r.pipeline(transaction=True)
    p.zremrangebyscore(k, 0, now - window)
    p.zadd(k, {member: now})
    p.zcard(k)
    p.expire(k, window + 1)
    n = p.execute()[2]
    if n > limit:
        r.zrem(k, member)
        return False
    return True


def _hit(key: str, limit: int, window: int = 60, message: str = "Too many requests. Wait a minute and try again."):
    global _redis_down_at
    r = _redis_client()
    if r is not None:
        try:
            allowed = _redis_allows(r, key, limit, window)
        except Exception as e:
            _redis_down_at = time.monotonic()
            log.warning("Redis rate limit unavailable (%s); limiting in this process for %ss", type(e).__name__,
                        REDIS_RETRY_S)
        else:
            if not allowed:
                raise HTTPException(429, message)
            return
    now = time.monotonic()
    with _lock:
        if len(_hits) > _SWEEP_AT:
            for k in [k for k, q in _hits.items()
                      if not q or now - q[-1] > (86400 if k.startswith("keytest-day:") else 60)]:
                del _hits[k]
        q = _hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, message)
        q.append(now)
