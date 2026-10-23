"""The reranker service: the app's cross-encoder in its own process, for every web process and server.

    uvicorn app.rerank_service:app --host 0.0.0.0 --port 8100        (docker compose --profile workers: "reranker")

POST /rerank {"query": "...", "texts": ["...", ...]} -> {"logits": [...], "model": "..."}: the raw logits of
app/rag/rerank.logits (the caller maps them to 0..1, so scores are the same as in-process). Requests that arrive
together are scored in one model run (up to MAX_PAIRS pairs, waiting at most BATCH_WAIT_S for company), which is
where a cross-encoder on CPU gains most. GET /health says whether the model is loaded.

Only the web processes reach it (docker-compose does not publish its port). It keeps nothing: the passages are
scored and forgotten."""
import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import List, Tuple

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.rag import rerank

log = logging.getLogger("rerank_service")

MAX_PAIRS = 256                      # pairs scored in one model run
BATCH_WAIT_S = 0.005                 # how long the first request of a batch waits for others
MAX_TEXTS = 500                      # per request


class RerankIn(BaseModel):
    query: str = Field(max_length=8000)
    texts: List[str] = Field(max_length=MAX_TEXTS)


@dataclass
class _Job:
    pairs: List[Tuple[str, str]]
    done: asyncio.Future = field(default=None)


_queue: "asyncio.Queue[_Job]" = None


async def _batcher():
    loop = asyncio.get_running_loop()
    while True:
        batch = [await _queue.get()]
        n, deadline = len(batch[0].pairs), loop.time() + BATCH_WAIT_S
        while n < MAX_PAIRS:
            wait = deadline - loop.time()
            if wait <= 0:
                break
            try:
                job = await asyncio.wait_for(_queue.get(), wait)
            except asyncio.TimeoutError:
                break
            batch.append(job)
            n += len(job.pairs)
        try:
            out = await loop.run_in_executor(None, rerank.logits, [p for j in batch for p in j.pairs])
        except Exception as e:
            log.exception("Scoring a batch of %s pairs failed", n)
            for j in batch:
                if not j.done.done():
                    j.done.set_exception(e)
            continue
        i = 0
        for j in batch:
            if not j.done.done():                     # (a caller that gave up)
                j.done.set_result(out[i:i + len(j.pairs)])
            i += len(j.pairs)


@asynccontextmanager
async def lifespan(_app):
    global _queue
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    _queue = asyncio.Queue()
    await asyncio.get_running_loop().run_in_executor(None, rerank._load)
    task = asyncio.create_task(_batcher())
    log.info("Reranker service ready: %s", rerank.describe())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="Urban Money reranker", lifespan=lifespan)


@app.post("/rerank")
async def score(body: RerankIn):
    if rerank._model is None:
        raise HTTPException(503, "The reranker model is not loaded.")
    if not body.texts:
        return {"logits": [], "model": get_settings().reranker}
    job = _Job([(body.query, t) for t in body.texts], asyncio.get_running_loop().create_future())
    await _queue.put(job)
    return {"logits": await job.done, "model": get_settings().reranker}


@app.get("/health")
def health():
    return {"ok": rerank._model is not None, "model": rerank.describe()}
